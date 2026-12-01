"""Kirim-chiqim (ombor nazorati) — /ombor. See docs/SPEC.md.

RBAC — module `ombor`:
  read     all lists and reports (any ombor verb is enough to read)
  write    receipts (incl. accepting pending loads), issues, count drafts, attachments
  approve  confirm counts, storno (cancel) any document, norm links
  export   Excel

Invariants enforced here:
  - stock (Σ ombor_movements.qty) never goes below zero
  - confirmed documents are never edited or deleted; storno writes reversing
    movements and keeps the document (status=cancelled, reason, who, when)
  - every issue names the employee who received the parts
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo
from typing import Annotated, Iterable, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.dependencies import CurrentUser
from app.core.permissions import has_permission, require_permission
from app.db.session import get_db
from app.models.costing import CostingMaterial, ProductRecipe, ProductRecipeItem
from app.models.hr import Employee, Position
from app.models.ombor import (
    OmborAttachment, OmborCount, OmborCountLine, OmborIssue, OmborIssueLine, OmborMovement,
    OmborNormLink, OmborProductPhoto, OmborReceipt, OmborReceiptLine,
)
from app.models.order import Order
from app.models.product import Product
from app.models.production import ProductionRecord
from app.models.service import ServiceTicket
from app.models.taminot import TaminotProduct, TaminotSupplier, TaminotTransaction
from app.models.user import User
from app.schemas.ombor import (
    AttachmentOut, CancelIn, CountCreate, CountUpdate, CurrencyAmount, DocLineOut, DocOut,
    EmployeeProductRow, EmployeeReportRow, IssueCreate, LookupItem, MovementOut, NormLinkIn,
    NormLinkRow, NormReport, NormRow, NormUnlinked, NormUnmatched, OmborSummary, OwnerType,
    PendingLine, PendingLoad, ProductCreate, ReceiptCreate, ReconcileReport, ReconcileRow, ShortageByPerson,
    ShortageReport, ShortageRow, StockRow, TurnoverReport, TurnoverRow,
)
from app.services import excel_service
from app.services import ombor_service as svc

router = APIRouter()

READ = Depends(require_permission("ombor:read", "ombor:write", "ombor:approve", "ombor:export"))
WRITE = Depends(require_permission("ombor:write"))
APPROVE = Depends(require_permission("ombor:approve"))
EXPORT = Depends(require_permission("ombor:export"))

DB = Annotated[AsyncSession, Depends(get_db)]
XLSX_MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ZERO = Decimal("0")
PENDING_OLD_DAYS = 2
MAX_FILE = 15 * 1024 * 1024        # photo / pdf
MAX_VIDEO = 150 * 1024 * 1024      # phone video of the load
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"}
VIDEO_TYPES = {"video/mp4", "video/quicktime", "video/webm", "video/3gpp", "video/x-m4v"}
ATTACHMENT_TYPES = IMAGE_TYPES | VIDEO_TYPES | {"application/pdf"}
EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/heic": ".heic",
       "image/heif": ".heif", "video/mp4": ".mp4", "video/quicktime": ".mov", "video/webm": ".webm",
       "video/3gpp": ".3gp", "video/x-m4v": ".m4v", "application/pdf": ".pdf"}
CODE_PREFIX = {"receipt": "K", "issue": "C", "count": "INV"}
SOURCE_LABEL = {"supplier": "Yetkazib beruvchidan", "return": "Xodim qaytardi", "other": "Boshqa"}
PURPOSE_LABEL = {"production": "Ishlab chiqarish", "service": "Servis", "order": "Buyurtma",
                 "other": "Boshqa"}
KIND_LABEL = {"opening": "Boshlang'ich qoldiq", "receipt": "Kirim", "issue": "Chiqim",
              "count": "Inventarizatsiya", "cancel": "Storno"}


def _f(v) -> float:
    return round(float(v or 0), 3)


def _upload_root() -> Path:
    return Path(settings.UPLOAD_DIR).resolve()


async def _save_upload(file: UploadFile, allowed: set[str], folder: str) -> tuple[str, str, int]:
    """Stream an upload to UPLOAD_DIR/ombor/<folder>/<uuid><ext> → (key, content_type, size).
    Never holds a whole video in memory (the droplet has 1 GB RAM)."""
    ctype = (file.content_type or "").lower()
    if ctype not in allowed:
        raise HTTPException(422, f"Fayl turi qo'llab-quvvatlanmaydi: {ctype or '?'}")
    limit = MAX_VIDEO if ctype in VIDEO_TYPES else MAX_FILE
    key = f"ombor/{folder}/{uuid.uuid4().hex}{EXT.get(ctype, '')}"
    path = _upload_root() / key
    path.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    try:
        with open(path, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(422, f"Fayl {limit // (1024 * 1024)} MB dan katta")
                out.write(chunk)
        if size == 0:
            raise HTTPException(422, "Fayl bo'sh")
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return key, ctype, size


def _file_path(key: str) -> Path:
    root = _upload_root()
    path = (root / key).resolve()
    if root not in path.parents:  # never serve outside UPLOAD_DIR
        raise HTTPException(404, "Fayl topilmadi")
    return path


def _remove_file(key: Optional[str]) -> None:
    if key:
        try:
            _file_path(key).unlink(missing_ok=True)
        except HTTPException:
            pass


async def _photo_versions(db: AsyncSession, product_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, str]:
    ids = set(product_ids)
    if not ids:
        return {}
    rows = (await db.execute(select(OmborProductPhoto.product_id, OmborProductPhoto.updated_at)
                             .where(OmborProductPhoto.product_id.in_(ids)))).all()
    return {r[0]: str(int(r[1].timestamp())) for r in rows}


def _code(doc_type: str, number: int) -> str:
    return f"{CODE_PREFIX[doc_type]}-{number:06d}"


def _totals(pairs: Iterable[tuple[str, Decimal]]) -> list[CurrencyAmount]:
    acc: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for cur, amount in pairs:
        acc[cur or "UZS"] += amount
    return [CurrencyAmount(currency=c, amount=round(float(a), 2))
            for c, a in sorted(acc.items()) if a]


def _check_date(d: Optional[date]) -> date:
    t = svc.today()
    d = d or t
    if d > t:
        raise HTTPException(422, "Hujjat sanasi kelajakda bo'lishi mumkin emas")
    if d < t - timedelta(days=31):
        raise HTTPException(422, "Hujjat sanasi 31 kundan eski bo'lishi mumkin emas")
    return d


def _period(date_from: Optional[date], date_to: Optional[date], days: int = 30) -> tuple[date, date]:
    d_to = date_to or svc.today()
    d_from = date_from or (d_to - timedelta(days=days))
    if d_from > d_to:
        raise HTTPException(422, "Sana oralig'i noto'g'ri")
    return d_from, d_to


async def _user_names(db: AsyncSession, ids: Iterable[Optional[uuid.UUID]]) -> dict[uuid.UUID, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    rows = (await db.execute(select(User.id, User.full_name).where(User.id.in_(ids)))).all()
    return {r.id: r.full_name for r in rows}


async def _employees(db: AsyncSession, ids: Iterable[Optional[uuid.UUID]]) -> dict[uuid.UUID, tuple[str, Optional[str]]]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    rows = (await db.execute(
        select(Employee.id, Employee.full_name, Position.name)
        .outerjoin(Position, Position.id == Employee.position_id)
        .where(Employee.id.in_(ids))
    )).all()
    return {r[0]: (r[1], r[2]) for r in rows}


async def _products(db: AsyncSession, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, TaminotProduct]:
    ids = set(ids)
    if not ids:
        return {}
    rows = (await db.execute(select(TaminotProduct).where(TaminotProduct.id.in_(ids)))).scalars().all()
    return {p.id: p for p in rows}


async def _supplier_names(db: AsyncSession, ids: Iterable[Optional[uuid.UUID]]) -> dict[uuid.UUID, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    rows = (await db.execute(
        select(TaminotSupplier.id, TaminotSupplier.name).where(TaminotSupplier.id.in_(ids))
    )).all()
    return {r.id: r.name for r in rows}


async def _active_employee(db: AsyncSession, employee_id: uuid.UUID) -> Employee:
    e = (await db.execute(select(Employee).where(Employee.id == employee_id))).scalar_one_or_none()
    if not e:
        raise HTTPException(404, "Xodim topilmadi")
    if e.status != "active":
        raise HTTPException(422, f"«{e.full_name}» faol xodim emas")
    return e


async def _require_live(db: AsyncSession) -> datetime:
    started = await svc.started_at(db)
    if started is None:
        raise HTTPException(409, "Kirim-chiqim moduli hali ishga tushirilmagan (migratsiya kerak)")
    return started


# ---------------------------------------------------------------------------
# Document → DocOut
# ---------------------------------------------------------------------------
async def _attachments_count(db: AsyncSession, owner_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not owner_ids:
        return {}
    rows = (await db.execute(
        select(OmborAttachment.owner_id, func.count(OmborAttachment.id))
        .where(OmborAttachment.owner_id.in_(owner_ids))
        .group_by(OmborAttachment.owner_id)
    )).all()
    return {r[0]: r[1] for r in rows}


async def _docs_out(db: AsyncSession, doc_type: OwnerType, docs: list, with_lines: bool = False) -> list[DocOut]:
    if not docs:
        return []
    all_lines = [ln for d in docs for ln in d.lines]
    prods = await _products(db, [ln.product_id for ln in all_lines])
    line_sup_names = await _supplier_names(db, [p.supplier_id for p in prods.values()])
    users = await _user_names(db, [x for d in docs for x in (
        d.created_by_id, d.cancelled_by_id, getattr(d, "confirmed_by_id", None))])
    emp_ids = [getattr(d, "employee_id", None) or getattr(d, "responsible_employee_id", None) for d in docs]
    emps = await _employees(db, emp_ids)
    sups = await _supplier_names(db, [getattr(d, "supplier_id", None) for d in docs])
    atts = await _attachments_count(db, [d.id for d in docs])

    tickets: dict[uuid.UUID, str] = {}
    orders: dict[uuid.UUID, str] = {}
    if doc_type == "issue":
        t_ids = {d.service_ticket_id for d in docs if d.service_ticket_id}
        o_ids = {d.order_id for d in docs if d.order_id}
        if t_ids:
            tickets = dict((await db.execute(
                select(ServiceTicket.id, ServiceTicket.code).where(ServiceTicket.id.in_(t_ids)))).all())
        if o_ids:
            orders = dict((await db.execute(select(Order.id, Order.code).where(Order.id.in_(o_ids)))).all())

    att_rows: dict[uuid.UUID, list[AttachmentOut]] = defaultdict(list)
    line_atts: dict[uuid.UUID, list[AttachmentOut]] = defaultdict(list)
    photos: dict[uuid.UUID, str] = {}
    if with_lines:
        rows = (await db.execute(
            select(OmborAttachment.id, OmborAttachment.owner_id, OmborAttachment.line_id,
                   OmborAttachment.filename, OmborAttachment.content_type, OmborAttachment.size_bytes,
                   OmborAttachment.created_at, OmborAttachment.uploaded_by_id)
            .where(OmborAttachment.owner_id.in_([d.id for d in docs]))
            .order_by(OmborAttachment.created_at)
        )).all()
        up = await _user_names(db, [r.uploaded_by_id for r in rows])
        for r in rows:
            a = AttachmentOut(
                id=r.id, line_id=r.line_id, filename=r.filename, content_type=r.content_type,
                size_bytes=r.size_bytes, created_at=r.created_at, uploaded_by_name=up.get(r.uploaded_by_id))
            (line_atts[r.line_id] if r.line_id else att_rows[r.owner_id]).append(a)
        photos = await _photo_versions(db, [ln.product_id for ln in all_lines])

    out: list[DocOut] = []
    for d in docs:
        lines_out: list[DocLineOut] = []
        totals: list[tuple[str, Decimal]] = []
        shortage: list[tuple[str, Decimal]] = []
        discrepancy = False
        for ln in d.lines:
            p = prods.get(ln.product_id)
            if doc_type == "count":
                qty = ln.counted_qty if ln.counted_qty is not None else ZERO
                expected = ln.system_qty
                diff = ln.diff if d.status == "confirmed" else (
                    (ln.counted_qty - ln.system_qty) if ln.counted_qty is not None else None)
                if diff:
                    discrepancy = True
                    if diff < 0:
                        shortage.append((ln.currency, -diff * ln.unit_price))
                value = (diff or ZERO) * ln.unit_price
            else:
                qty = ln.qty
                expected = getattr(ln, "expected_qty", None)
                diff = (qty - expected) if expected is not None else None
                if diff:
                    discrepancy = True
                value = qty * ln.unit_price
            totals.append((ln.currency, value))
            if with_lines:
                lines_out.append(DocLineOut(
                    id=ln.id, product_id=ln.product_id,
                    product_name=p.name if p else "?", unit=p.unit if p else "",
                    supplier_name=line_sup_names.get(p.supplier_id) if p else None,
                    qty=_f(qty), expected_qty=_f(expected) if expected is not None else None,
                    diff=_f(diff) if diff is not None else None,
                    unit_price=_f(ln.unit_price), currency=ln.currency, value=round(float(value), 2),
                    taminot_tx_id=getattr(ln, "taminot_tx_id", None), note=ln.note,
                    weight_kg=_f(ln.weight_kg) if getattr(ln, "weight_kg", None) is not None else None,
                    photo_v=photos.get(ln.product_id), attachments=line_atts.get(ln.id, []),
                ))
        emp_id = getattr(d, "employee_id", None) or getattr(d, "responsible_employee_id", None)
        emp = emps.get(emp_id) if emp_id else None
        out.append(DocOut(
            id=d.id, doc_type=doc_type, number=d.number, code=_code(doc_type, d.number),
            doc_date=getattr(d, "doc_date", None) or d.count_date, status=d.status,
            source=getattr(d, "source", None), purpose=getattr(d, "purpose", None),
            scope=getattr(d, "scope", None),
            supplier_id=getattr(d, "supplier_id", None),
            supplier_name=sups.get(getattr(d, "supplier_id", None)) or (
                ", ".join(sorted({line_sup_names.get(prods[ln.product_id].supplier_id, "")
                                  for ln in d.lines if ln.product_id in prods} - {""})) or None
                if getattr(d, "source", None) == "supplier" else None),
            employee_id=emp_id, employee_name=emp[0] if emp else None,
            delivered_by=getattr(d, "delivered_by", None),
            service_ticket_id=getattr(d, "service_ticket_id", None),
            service_ticket_code=tickets.get(getattr(d, "service_ticket_id", None)),
            order_id=getattr(d, "order_id", None), order_code=orders.get(getattr(d, "order_id", None)),
            note=d.note, line_count=len(d.lines), totals=_totals(totals), shortage=_totals(shortage),
            has_discrepancy=discrepancy, attachment_count=atts.get(d.id, 0),
            created_at=d.created_at, created_by_id=d.created_by_id, created_by_name=users.get(d.created_by_id),
            confirmed_at=getattr(d, "confirmed_at", None),
            confirmed_by_name=users.get(getattr(d, "confirmed_by_id", None)),
            cancelled_at=d.cancelled_at, cancelled_by_name=users.get(d.cancelled_by_id),
            cancel_reason=d.cancel_reason,
            lines=lines_out if with_lines else None,
            attachments=att_rows.get(d.id, []) if with_lines else None,
        ))
    return out


async def _load(db: AsyncSession, model, doc_id: uuid.UUID, lock: bool = False):
    from sqlalchemy.orm import selectinload
    q = (select(model).options(selectinload(model.lines)).where(model.id == doc_id)
         .execution_options(populate_existing=True))
    if lock:
        q = q.with_for_update()
    doc = (await db.execute(q)).scalar_one_or_none()
    if not doc:
        raise HTTPException(404, "Hujjat topilmadi")
    return doc


async def _replayed(db: AsyncSession, doc_type: OwnerType, model, client_uuid: Optional[uuid.UUID]) -> Optional[DocOut]:
    """Same form sent twice (lost answer on a flaky phone network) → the first document."""
    if not client_uuid:
        return None
    doc_id = (await db.execute(select(model.id).where(model.client_uuid == client_uuid))).scalar_one_or_none()
    return await _one_out(db, doc_type, model, doc_id) if doc_id else None


async def _commit_once(db: AsyncSession, doc_type: OwnerType, model, client_uuid: Optional[uuid.UUID]) -> Optional[DocOut]:
    """Commit; if a parallel duplicate won the unique client_uuid race, return its document."""
    try:
        await db.commit()
        return None
    except IntegrityError:
        await db.rollback()
        dup = await _replayed(db, doc_type, model, client_uuid)
        if dup is None:
            raise
        return dup


async def _one_out(db: AsyncSession, doc_type: OwnerType, model, doc_id: uuid.UUID) -> DocOut:
    doc = await _load(db, model, doc_id)
    return (await _docs_out(db, doc_type, [doc], with_lines=True))[0]


# ---------------------------------------------------------------------------
# Summary + stock
# ---------------------------------------------------------------------------
def _status(qty: Decimal, min_qty: Decimal, moves: int) -> str:
    if not moves:
        return "none"
    if qty <= 0:
        return "out"
    if min_qty and qty <= min_qty:
        return "low"
    return "ok"


async def _stock_rows(db: AsyncSession, scope: Optional[str] = None, supplier_id: Optional[uuid.UUID] = None,
                      search: Optional[str] = None, include_archived: bool = False) -> list[StockRow]:
    q = select(TaminotProduct, TaminotSupplier.name).join(
        TaminotSupplier, TaminotSupplier.id == TaminotProduct.supplier_id)
    if scope:
        q = q.where(TaminotProduct.scope == scope)
    if supplier_id:
        q = q.where(TaminotProduct.supplier_id == supplier_id)
    if search and search.strip():
        q = q.where(TaminotProduct.name.ilike(f"%{search.strip()}%"))
    rows = (await db.execute(q.order_by(TaminotProduct.name))).all()
    stock = await svc.stock_map(db, [p.id for p, _ in rows])
    photos = await _photo_versions(db, [p.id for p, _ in rows])
    out: list[StockRow] = []
    for p, sname in rows:
        s = stock.get(p.id, {})
        qty = s.get("qty", ZERO)
        if p.deleted_at is not None and not include_archived and not qty:
            continue
        out.append(StockRow(
            product_id=p.id, name=p.name, unit=p.unit or "dona", scope=p.scope,
            supplier_id=p.supplier_id, supplier_name=sname, qty=_f(qty), min_qty=_f(p.min_qty),
            unit_price=_f(p.unit_price), currency=p.currency or "UZS",
            value=round(float(max(qty, ZERO) * (p.unit_price or ZERO)), 2),
            status=_status(qty, p.min_qty or ZERO, s.get("moves", 0)), moves=s.get("moves", 0),
            last_move_at=s.get("last_at"), archived=p.deleted_at is not None,
            photo_v=photos.get(p.id),
        ))
    return out


@router.get("/summary", response_model=OmborSummary, dependencies=[READ])
async def summary(db: DB):
    started = await svc.started_at(db)
    rows = await _stock_rows(db)
    pending = await _pending(db, started) if started else []
    old_cut = datetime.now(timezone.utc) - timedelta(days=PENDING_OLD_DAYS)
    t = svc.today()
    receipts_today = (await db.execute(select(func.count(OmborReceipt.id)).where(
        OmborReceipt.doc_date == t, OmborReceipt.status == "confirmed"))).scalar_one()
    issues_today = (await db.execute(select(func.count(OmborIssue.id)).where(
        OmborIssue.doc_date == t, OmborIssue.status == "confirmed"))).scalar_one()
    drafts = (await db.execute(select(func.count(OmborCount.id)).where(
        OmborCount.status == "draft"))).scalar_one()
    return OmborSummary(
        live=started is not None, started_at=started, products=len(rows),
        pending_enabled=await svc.pending_enabled(db),
        low=sum(1 for r in rows if r.status == "low"),
        out=sum(1 for r in rows if r.status == "out"),
        stock_value=_totals((r.currency, Decimal(str(r.value))) for r in rows),
        pending_loads=len(pending),
        pending_old=sum(1 for g in pending if g.created_at < old_cut),
        receipts_today=receipts_today, issues_today=issues_today, draft_counts=drafts,
    )


@router.get("/stock", response_model=list[StockRow], dependencies=[READ])
async def stock_list(
    db: DB,
    scope: Optional[str] = Query(None, pattern="^(ichki|tashqi)$"),
    supplier_id: Optional[uuid.UUID] = None,
    search: Optional[str] = Query(None, max_length=100),
    status: Optional[str] = Query(None, pattern="^(none|ok|low|out)$"),
    include_archived: bool = False,
):
    rows = await _stock_rows(db, scope, supplier_id, search, include_archived)
    if status:
        rows = [r for r in rows if r.status == status]
    return rows


@router.get("/stock/export.xlsx", dependencies=[EXPORT])
async def stock_export(db: DB, scope: Optional[str] = Query(None, pattern="^(ichki|tashqi)$")):
    rows = await _stock_rows(db, scope)
    C = excel_service.Col
    data = excel_service.build_xlsx("Qoldiq", [
        C("Mahsulot", lambda r: r.name, width=34),
        C("Yetkazib beruvchi", lambda r: r.supplier_name, width=24),
        C("Ta'minot", lambda r: r.scope),
        C("Qoldiq", lambda r: r.qty),
        C("Birlik", lambda r: r.unit),
        C("Min.", lambda r: r.min_qty),
        C("Narx", lambda r: r.unit_price),
        C("Valyuta", lambda r: r.currency),
        C("Qiymat", lambda r: r.value),
        C("Holat", lambda r: {"ok": "Yetarli", "low": "Kam qoldi", "out": "Tugagan",
                               "none": "Harakat yo'q"}[r.status]),
    ], rows)
    return Response(content=data, media_type=XLSX_MEDIA,
                    headers={"Content-Disposition": 'attachment; filename="ombor-qoldiq.xlsx"'})


# ---------------------------------------------------------------------------
# Pending loads
# ---------------------------------------------------------------------------
async def _pending(db: AsyncSession, started: datetime, scope: Optional[str] = None,
                   older_than: Optional[datetime] = None) -> list[PendingLoad]:
    if not await svc.pending_enabled(db):
        return []
    received = select(OmborReceiptLine.taminot_tx_id).join(
        OmborReceipt, OmborReceipt.id == OmborReceiptLine.receipt_id
    ).where(OmborReceipt.status == "confirmed", OmborReceiptLine.taminot_tx_id.is_not(None))
    q = (select(TaminotTransaction, TaminotProduct, TaminotSupplier)
         .join(TaminotProduct, TaminotProduct.id == TaminotTransaction.product_id)
         .join(TaminotSupplier, TaminotSupplier.id == TaminotTransaction.supplier_id)
         .where(TaminotTransaction.kind == "purchase",
                TaminotTransaction.deleted_at.is_(None),
                TaminotTransaction.created_at >= started,
                TaminotTransaction.qty > 0,
                TaminotTransaction.id.not_in(received))
         .order_by(TaminotTransaction.created_at, TaminotProduct.name))
    if scope:
        q = q.where(TaminotSupplier.scope == scope)
    if older_than:
        q = q.where(TaminotTransaction.created_at < older_than)
    rows = (await db.execute(q)).all()
    users = await _user_names(db, [tx.created_by_id for tx, _, _ in rows])
    groups: dict[str, PendingLoad] = {}
    for tx, p, sp in rows:
        # One Ta'minot request = one DB transaction = one created_at → one delivery
        key = f"{sp.id}:{tx.created_at.isoformat()}"
        g = groups.get(key)
        if g is None:
            g = groups[key] = PendingLoad(
                key=key, supplier_id=sp.id, supplier_name=sp.name, scope=sp.scope,
                created_at=tx.created_at, created_by_name=users.get(tx.created_by_id), lines=[])
        g.lines.append(PendingLine(
            taminot_tx_id=tx.id, product_id=p.id, product_name=p.name, unit=p.unit or "dona",
            qty=_f(tx.qty), unit_price=_f(tx.unit_price), currency=tx.currency or "UZS", note=tx.note))
    return sorted(groups.values(), key=lambda g: g.created_at, reverse=True)


@router.get("/pending", response_model=list[PendingLoad], dependencies=[READ])
async def pending_loads(db: DB, scope: Optional[str] = Query(None, pattern="^(ichki|tashqi)$")):
    started = await svc.started_at(db)
    return await _pending(db, started, scope) if started else []


# ---------------------------------------------------------------------------
# Receipts (Kirim)
# ---------------------------------------------------------------------------
@router.get("/receipts", response_model=list[DocOut], dependencies=[READ])
async def list_receipts(
    db: DB,
    date_from: Optional[date] = None, date_to: Optional[date] = None,
    source: Optional[str] = Query(None, pattern="^(supplier|return|other)$"),
    supplier_id: Optional[uuid.UUID] = None,
    status: Optional[str] = Query(None, pattern="^(confirmed|cancelled)$"),
    product_id: Optional[uuid.UUID] = None,
    limit: int = Query(1000, ge=1, le=3000),
):
    from sqlalchemy.orm import selectinload
    d_from, d_to = _period(date_from, date_to)
    q = (select(OmborReceipt).options(selectinload(OmborReceipt.lines))
         .where(OmborReceipt.doc_date.between(d_from, d_to)))
    if source:
        q = q.where(OmborReceipt.source == source)
    if supplier_id:
        q = q.where(OmborReceipt.id.in_(
            select(OmborReceiptLine.receipt_id)
            .join(TaminotProduct, TaminotProduct.id == OmborReceiptLine.product_id)
            .where(TaminotProduct.supplier_id == supplier_id)))
    if status:
        q = q.where(OmborReceipt.status == status)
    if product_id:
        q = q.where(OmborReceipt.id.in_(select(OmborReceiptLine.receipt_id).where(
            OmborReceiptLine.product_id == product_id)))
    docs = (await db.execute(q.order_by(OmborReceipt.number.desc()).limit(limit))).scalars().all()
    return await _docs_out(db, "receipt", list(docs))


@router.get("/receipts/{doc_id}", response_model=DocOut, dependencies=[READ])
async def get_receipt(doc_id: uuid.UUID, db: DB):
    return await _one_out(db, "receipt", OmborReceipt, doc_id)


@router.post("/receipts", response_model=DocOut, status_code=201, dependencies=[WRITE])
async def create_receipt(payload: ReceiptCreate, user: CurrentUser, db: DB, bg: BackgroundTasks):
    """Kirim. For a pending load send each purchase as a line with its
    `taminot_tx_id` and the COUNTED qty (0 = did not arrive). Expected qty and
    price are taken from the purchase, never from the client."""
    started = await _require_live(db)
    if (dup := await _replayed(db, "receipt", OmborReceipt, payload.client_uuid)):
        return dup
    # Kirim is always dated TODAY (Tashkent) — no back/forward dating of a load;
    # a date sent by the client is ignored.
    doc_date = svc.today()
    # One kirim = one batch (partiya). A truck may bring parts of several suppliers:
    # every line carries its own supplier (the product's); no doc-level supplier needed.
    if payload.source == "return" and not payload.employee_id:
        raise HTTPException(422, "Qaysi xodim qaytarganini tanlang")
    if payload.source == "other" and not (payload.note or "").strip():
        raise HTTPException(422, "«Boshqa» kirim uchun izoh majburiy")
    if payload.source != "supplier" and any(ln.taminot_tx_id for ln in payload.lines):
        raise HTTPException(422, "Xarid faqat yetkazib beruvchi kirimiga bog'lanadi")
    employee = await _active_employee(db, payload.employee_id) if payload.employee_id else None
    if payload.source != "return":
        employee = None
    prods = await svc.lock_products(db, [ln.product_id for ln in payload.lines])
    # Doc-level supplier = the only supplier of the lines (NULL when several)
    line_sups = {p.supplier_id for p in prods.values()}
    single_supplier = next(iter(line_sups)) if payload.source == "supplier" and len(line_sups) == 1 else None

    # Purchases being received: lock them so two omborchis cannot take the same one
    tx_ids = [ln.taminot_tx_id for ln in payload.lines if ln.taminot_tx_id]
    if len(tx_ids) != len(set(tx_ids)):
        raise HTTPException(422, "Bitta xarid ikki marta qo'shilgan")
    txs: dict[uuid.UUID, TaminotTransaction] = {}
    if tx_ids:
        txs = {t.id: t for t in (await db.execute(
            select(TaminotTransaction).where(TaminotTransaction.id.in_(tx_ids))
            .order_by(TaminotTransaction.id).with_for_update()
        )).scalars().all()}
        taken = set((await db.execute(
            select(OmborReceiptLine.taminot_tx_id)
            .join(OmborReceipt, OmborReceipt.id == OmborReceiptLine.receipt_id)
            .where(OmborReceipt.status == "confirmed", OmborReceiptLine.taminot_tx_id.in_(tx_ids))
        )).scalars().all())
        if taken:
            raise HTTPException(409, "Bu yuk allaqachon qabul qilingan — sahifani yangilang")

    if not any(ln.qty > 0 for ln in payload.lines) and not tx_ids:
        raise HTTPException(422, "Kamida bitta qatorda miqdor bo'lishi kerak")

    rc = OmborReceipt(
        id=uuid.uuid4(), doc_date=doc_date, source=payload.source,
        supplier_id=single_supplier,
        employee_id=employee.id if employee else None,
        delivered_by=(payload.delivered_by or "").strip() or None,
        note=(payload.note or "").strip() or None, status="confirmed", created_by_id=user.id,
        client_uuid=payload.client_uuid,
    )
    db.add(rc)
    await db.flush()
    alerts: list[str] = []
    for i, ln in enumerate(payload.lines):
        p = prods.get(ln.product_id)
        if not p:
            raise HTTPException(404, "Mahsulot topilmadi")
        expected = None
        price, currency = p.unit_price or ZERO, p.currency or "UZS"
        if ln.taminot_tx_id:
            tx = txs.get(ln.taminot_tx_id)
            if (not tx or tx.kind != "purchase" or tx.deleted_at is not None
                    or tx.supplier_id != p.supplier_id or tx.product_id != p.id
                    or tx.created_at < started):
                raise HTTPException(422, f"«{p.name}»: xarid bu yukka tegishli emas")
            expected, price, currency = tx.qty, tx.unit_price, tx.currency or currency
        else:
            if p.deleted_at is not None:
                raise HTTPException(422, f"«{p.name}» arxivda")
        line = OmborReceiptLine(
            id=uuid.uuid4(), receipt_id=rc.id, product_id=p.id, expected_qty=expected,
            qty=ln.qty, weight_kg=ln.weight_kg, unit_price=price, currency=currency,
            taminot_tx_id=ln.taminot_tx_id,
            note=(ln.note or "").strip() or None, sort_order=i,
        )
        db.add(line)
        if ln.qty > 0:
            db.add(svc.movement(
                product_id=p.id, qty=ln.qty, kind="receipt", doc_type="receipt", doc_id=rc.id,
                line_id=line.id, occurred_on=doc_date, unit_price=price, currency=currency,
                employee_id=rc.employee_id, user_id=user.id))
        if expected is not None and ln.qty != expected:
            word = "KAM" if ln.qty < expected else "ORTIQ"
            alerts.append(f"• {svc.esc(p.name)}: kutilgan {svc.fmt_qty(expected)}, "
                          f"sanaldi {svc.fmt_qty(ln.qty)} {svc.esc(p.unit)} — <b>{word}</b>")
    if (dup := await _commit_once(db, "receipt", OmborReceipt, payload.client_uuid)):
        return dup
    out = await _one_out(db, "receipt", OmborReceipt, rc.id)
    if alerts:
        bg.add_task(svc.send_alert,
                    f"⚠️ <b>Yuk farq bilan qabul qilindi</b> {out.code}\n"
                    f"Yetkazib beruvchi: {svc.esc(out.supplier_name)}\n"
                    f"Qabul qildi: {svc.esc(user.full_name)}\n" + "\n".join(alerts))
    return out


# ---------------------------------------------------------------------------
# Issues (Chiqim)
# ---------------------------------------------------------------------------
@router.get("/issues", response_model=list[DocOut], dependencies=[READ])
async def list_issues(
    db: DB,
    date_from: Optional[date] = None, date_to: Optional[date] = None,
    employee_id: Optional[uuid.UUID] = None,
    purpose: Optional[str] = Query(None, pattern="^(production|service|order|other)$"),
    status: Optional[str] = Query(None, pattern="^(confirmed|cancelled)$"),
    product_id: Optional[uuid.UUID] = None,
    limit: int = Query(1000, ge=1, le=3000),
):
    from sqlalchemy.orm import selectinload
    d_from, d_to = _period(date_from, date_to)
    q = (select(OmborIssue).options(selectinload(OmborIssue.lines))
         .where(OmborIssue.doc_date.between(d_from, d_to)))
    if employee_id:
        q = q.where(OmborIssue.employee_id == employee_id)
    if purpose:
        q = q.where(OmborIssue.purpose == purpose)
    if status:
        q = q.where(OmborIssue.status == status)
    if product_id:
        q = q.where(OmborIssue.id.in_(select(OmborIssueLine.issue_id).where(
            OmborIssueLine.product_id == product_id)))
    docs = (await db.execute(q.order_by(OmborIssue.number.desc()).limit(limit))).scalars().all()
    return await _docs_out(db, "issue", list(docs))


@router.get("/issues/{doc_id}", response_model=DocOut, dependencies=[READ])
async def get_issue(doc_id: uuid.UUID, db: DB):
    return await _one_out(db, "issue", OmborIssue, doc_id)


@router.post("/issues", response_model=DocOut, status_code=201, dependencies=[WRITE])
async def create_issue(payload: IssueCreate, user: CurrentUser, db: DB, bg: BackgroundTasks):
    await _require_live(db)
    if (dup := await _replayed(db, "issue", OmborIssue, payload.client_uuid)):
        return dup
    doc_date = _check_date(payload.doc_date)
    if payload.purpose == "other" and not (payload.note or "").strip():
        raise HTTPException(422, "«Boshqa» chiqim uchun izoh majburiy (nima uchun berildi?)")
    employee = await _active_employee(db, payload.employee_id)
    if payload.service_ticket_id and not (await db.execute(select(ServiceTicket.id).where(
            ServiceTicket.id == payload.service_ticket_id))).scalar_one_or_none():
        raise HTTPException(404, "Servis arizasi topilmadi")
    if payload.order_id and not (await db.execute(select(Order.id).where(
            Order.id == payload.order_id))).scalar_one_or_none():
        raise HTTPException(404, "Buyurtma topilmadi")

    prods = await svc.lock_products(db, [ln.product_id for ln in payload.lines])
    need: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    for ln in payload.lines:
        if ln.product_id not in prods:
            raise HTTPException(404, "Mahsulot topilmadi")
        need[ln.product_id] += ln.qty
    stock = await svc.stock_map(db, need.keys())
    short = []
    for pid, q in need.items():
        have = stock.get(pid, {}).get("qty", ZERO)
        if q > have:
            p = prods[pid]
            short.append(f"«{p.name}»: omborda {svc.fmt_qty(have)} {p.unit}, so'raldi {svc.fmt_qty(q)}")
    if short:
        raise HTTPException(422, "Omborda yetarli emas — " + "; ".join(short))

    doc = OmborIssue(
        id=uuid.uuid4(), doc_date=doc_date, employee_id=employee.id, purpose=payload.purpose,
        service_ticket_id=payload.service_ticket_id if payload.purpose == "service" else None,
        order_id=payload.order_id if payload.purpose == "order" else None,
        note=(payload.note or "").strip() or None, status="confirmed", created_by_id=user.id,
        client_uuid=payload.client_uuid,
    )
    db.add(doc)
    await db.flush()
    for i, ln in enumerate(payload.lines):
        p = prods[ln.product_id]
        line = OmborIssueLine(
            id=uuid.uuid4(), issue_id=doc.id, product_id=p.id, qty=ln.qty,
            unit_price=p.unit_price or ZERO, currency=p.currency or "UZS",
            note=(ln.note or "").strip() or None, sort_order=i)
        db.add(line)
        db.add(svc.movement(
            product_id=p.id, qty=-ln.qty, kind="issue", doc_type="issue", doc_id=doc.id,
            line_id=line.id, occurred_on=doc_date, unit_price=line.unit_price, currency=line.currency,
            employee_id=employee.id, user_id=user.id))
    if (dup := await _commit_once(db, "issue", OmborIssue, payload.client_uuid)):
        return dup
    out = await _one_out(db, "issue", OmborIssue, doc.id)

    # Alerts: big issue, and products that fell to/below their minimum
    rate = await svc.usd_rate(db)
    value_uzs = sum((svc.to_uzs(Decimal(str(t.amount)), t.currency, rate) for t in out.totals), ZERO)
    limit = await svc.issue_alert_limit(db)
    msgs = []
    if value_uzs >= limit:
        msgs.append(
            f"📦 <b>Katta chiqim</b> {out.code} — {svc.fmt_money(value_uzs)}\n"
            f"Kimga: {svc.esc(employee.full_name)} · {PURPOSE_LABEL[doc.purpose]}\n"
            f"Berdi: {svc.esc(user.full_name)}\n"
            + "\n".join(f"• {svc.esc(ln.product_name)}: {svc.fmt_qty(ln.qty)} {svc.esc(ln.unit)}"
                        for ln in (out.lines or [])))
    after = await svc.stock_map(db, need.keys())
    low = []
    for pid in need:
        p = prods[pid]
        q = after.get(pid, {}).get("qty", ZERO)
        if p.min_qty and q <= p.min_qty:
            low.append(f"• {svc.esc(p.name)}: {svc.fmt_qty(q)} {svc.esc(p.unit)} "
                       f"(min. {svc.fmt_qty(p.min_qty)})")
    if low:
        msgs.append("🔻 <b>Kam qoldi</b> (chiqimdan keyin)\n" + "\n".join(low))
    for m in msgs:
        bg.add_task(svc.send_alert, m)
    return out


# ---------------------------------------------------------------------------
# Storno
# ---------------------------------------------------------------------------
def _not_own(user: User, created_by_id: Optional[uuid.UUID], what: str = "hujjatni") -> None:
    """Separation of duties: whoever entered a document cannot undo it (nor remove
    its evidence) — even holding ombor:approve. Only a true super-admin may."""
    if created_by_id and created_by_id == user.id and not user.is_superadmin:
        raise HTTPException(403, f"O'zingiz kiritgan {what} o'zingiz bekor qila olmaysiz — "
                                 "buni rahbar (boshqa tasdiqlovchi) qiladi.")


async def _check_reversal(db: AsyncSession, deltas: dict[uuid.UUID, Decimal],
                          prods: dict[uuid.UUID, TaminotProduct]) -> None:
    """deltas = change the storno would apply; refuse if any stock goes below 0."""
    stock = await svc.stock_map(db, deltas.keys())
    bad = []
    for pid, d in deltas.items():
        have = stock.get(pid, {}).get("qty", ZERO)
        if have + d < 0:
            p = prods.get(pid)
            bad.append(f"«{p.name if p else '?'}»: omborda {svc.fmt_qty(have)}, "
                       f"storno {svc.fmt_qty(-d)} ni ayiradi")
    if bad:
        raise HTTPException(
            409, "Storno qoldiqni manfiy qiladi — avval inventarizatsiya qiling. " + "; ".join(bad))


async def _cancel(db: AsyncSession, user: User, doc, doc_type: str, reason: str,
                  sign_of_line) -> None:
    deltas: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    for ln in doc.lines:
        d = sign_of_line(ln)
        if d:
            deltas[ln.product_id] += d
    prods = await svc.lock_products(db, deltas.keys())
    await _check_reversal(db, deltas, prods)
    t = svc.today()
    for ln in doc.lines:
        d = sign_of_line(ln)
        if d:
            db.add(svc.movement(
                product_id=ln.product_id, qty=d, kind="cancel", doc_type=doc_type, doc_id=doc.id,
                line_id=ln.id, occurred_on=t, unit_price=ln.unit_price, currency=ln.currency,
                employee_id=getattr(doc, "employee_id", None) or getattr(doc, "responsible_employee_id", None),
                user_id=user.id))
    doc.status = "cancelled"
    doc.cancelled_at = datetime.now(timezone.utc)
    doc.cancelled_by_id = user.id
    doc.cancel_reason = reason.strip()


def _storno_alert(bg: BackgroundTasks, out: DocOut, user: User) -> None:
    title = {"receipt": "Kirim", "issue": "Chiqim", "count": "Inventarizatsiya"}[out.doc_type]
    bg.add_task(svc.send_alert,
                f"↩️ <b>Storno</b>: {title} {out.code} ({out.doc_date:%d.%m.%Y})\n"
                f"Kim: {svc.esc(user.full_name)}\nSabab: {svc.esc(out.cancel_reason)}\n"
                + "\n".join(f"• {svc.esc(ln.product_name)}: {svc.fmt_qty(ln.qty)} {svc.esc(ln.unit)}"
                            for ln in (out.lines or [])[:20]))


@router.post("/receipts/{doc_id}/cancel", response_model=DocOut, dependencies=[APPROVE])
async def cancel_receipt(doc_id: uuid.UUID, payload: CancelIn, user: CurrentUser, db: DB, bg: BackgroundTasks):
    doc = await _load(db, OmborReceipt, doc_id, lock=True)
    if doc.status != "confirmed":
        raise HTTPException(409, "Hujjat allaqachon bekor qilingan")
    _not_own(user, doc.created_by_id, "kirimni")
    await _cancel(db, user, doc, "receipt", payload.reason, lambda ln: -ln.qty)
    await db.commit()
    out = await _one_out(db, "receipt", OmborReceipt, doc_id)
    _storno_alert(bg, out, user)
    return out


@router.post("/issues/{doc_id}/cancel", response_model=DocOut, dependencies=[APPROVE])
async def cancel_issue(doc_id: uuid.UUID, payload: CancelIn, user: CurrentUser, db: DB, bg: BackgroundTasks):
    doc = await _load(db, OmborIssue, doc_id, lock=True)
    if doc.status != "confirmed":
        raise HTTPException(409, "Hujjat allaqachon bekor qilingan")
    _not_own(user, doc.created_by_id, "chiqimni")
    await _cancel(db, user, doc, "issue", payload.reason, lambda ln: ln.qty)
    await db.commit()
    out = await _one_out(db, "issue", OmborIssue, doc_id)
    _storno_alert(bg, out, user)
    return out


# ---------------------------------------------------------------------------
# Inventory counts (Inventarizatsiya)
# ---------------------------------------------------------------------------
@router.get("/counts", response_model=list[DocOut], dependencies=[READ])
async def list_counts(
    db: DB,
    user: CurrentUser,
    status: Optional[str] = Query(None, pattern="^(draft|confirmed|cancelled)$"),
    limit: int = Query(100, ge=1, le=500),
):
    from sqlalchemy.orm import selectinload
    q = select(OmborCount).options(selectinload(OmborCount.lines))
    if status:
        q = q.where(OmborCount.status == status)
    docs = (await db.execute(q.order_by(OmborCount.number.desc()).limit(limit))).scalars().all()
    return [_blind(o, user) for o in await _docs_out(db, "count", list(docs))]


def _blind(out: DocOut, user: User) -> DocOut:
    """A draft count is BLIND for counters: without ombor:approve the system qty
    (and the diff that would reveal it) is never sent — people write what they see.
    diff stays 0 for counted lines so the UI still knows which lines are done."""
    if out.status == "draft" and not has_permission(user, "ombor:approve"):
        for ln in out.lines or []:
            ln.expected_qty = None
            ln.diff = 0 if ln.diff is not None else None
            ln.value = 0
        out.totals, out.shortage, out.has_discrepancy = [], [], False
    return out


@router.get("/counts/{doc_id}", response_model=DocOut, dependencies=[READ])
async def get_count(doc_id: uuid.UUID, user: CurrentUser, db: DB):
    return _blind(await _one_out(db, "count", OmborCount, doc_id), user)


@router.post("/counts", response_model=DocOut, status_code=201, dependencies=[WRITE])
async def create_count(payload: CountCreate, user: CurrentUser, db: DB):
    """Draft count. Products: the given ids, else every live product of the
    scope/supplier (all live products when neither is given)."""
    await _require_live(db)
    if payload.responsible_employee_id:
        await _active_employee(db, payload.responsible_employee_id)
    q = select(TaminotProduct)
    if payload.product_ids:
        q = q.where(TaminotProduct.id.in_(payload.product_ids))
    if payload.scope:
        q = q.where(TaminotProduct.scope == payload.scope)
    if payload.supplier_id:
        q = q.where(TaminotProduct.supplier_id == payload.supplier_id)
    cand = (await db.execute(q.order_by(TaminotProduct.name))).scalars().all()
    stock = await svc.stock_map(db, [p.id for p in cand])
    # Archived products are counted too while they still hold stock
    prods = [p for p in cand if p.deleted_at is None or stock.get(p.id, {}).get("qty", ZERO) != 0]
    if not prods:
        raise HTTPException(422, "Sanash uchun mahsulot topilmadi")
    doc = OmborCount(
        id=uuid.uuid4(), count_date=_check_date(payload.count_date), scope=payload.scope,
        responsible_employee_id=payload.responsible_employee_id,
        note=(payload.note or "").strip() or None, status="draft", created_by_id=user.id)
    db.add(doc)
    await db.flush()
    for i, p in enumerate(prods):
        db.add(OmborCountLine(
            count_id=doc.id, product_id=p.id, system_qty=stock.get(p.id, {}).get("qty", ZERO),
            counted_qty=None, diff=ZERO, unit_price=p.unit_price or ZERO,
            currency=p.currency or "UZS", sort_order=i))
    await db.commit()
    return _blind(await _one_out(db, "count", OmborCount, doc.id), user)


@router.patch("/counts/{doc_id}", response_model=DocOut, dependencies=[WRITE])
async def update_count(doc_id: uuid.UUID, payload: CountUpdate, user: CurrentUser, db: DB):
    doc = await _load(db, OmborCount, doc_id, lock=True)
    if doc.status != "draft":
        raise HTTPException(409, "Tasdiqlangan inventarizatsiyani o'zgartirib bo'lmaydi")
    data = payload.model_dump(exclude_unset=True)
    if "count_date" in data:
        doc.count_date = _check_date(payload.count_date)
    if "responsible_employee_id" in data:
        if payload.responsible_employee_id:
            await _active_employee(db, payload.responsible_employee_id)
        doc.responsible_employee_id = payload.responsible_employee_id
    if "note" in data:
        doc.note = (payload.note or "").strip() or None
    if payload.lines is not None:
        if len({ln.product_id for ln in payload.lines}) != len(payload.lines):
            raise HTTPException(422, "Bitta mahsulot ikki marta kiritilgan")
        existing = {ln.product_id: ln for ln in doc.lines}
        new_ids = [ln.product_id for ln in payload.lines if ln.product_id not in existing]
        next_order = max((ln.sort_order for ln in doc.lines), default=-1) + 1
        prods = await _products(db, new_ids)
        # The system qty is snapshotted at the moment a line is COUNTED: an issue
        # made after counting must not turn into a phantom surplus at confirm.
        stock = await svc.stock_map(db, [li.product_id for li in payload.lines])
        keep = set()
        for i, li in enumerate(payload.lines):
            ln = existing.get(li.product_id)
            if ln is None:
                p = prods.get(li.product_id)
                if not p:
                    raise HTTPException(404, "Mahsulot topilmadi")
                ln = OmborCountLine(
                    count_id=doc.id, product_id=p.id,
                    system_qty=stock.get(p.id, {}).get("qty", ZERO), diff=ZERO,
                    unit_price=p.unit_price or ZERO, currency=p.currency or "UZS")
                doc.lines.append(ln)
            if li.counted_qty is not None and li.counted_qty != ln.counted_qty:
                ln.system_qty = stock.get(li.product_id, {}).get("qty", ZERO)
            ln.counted_qty = li.counted_qty
            ln.diff = (li.counted_qty - ln.system_qty) if li.counted_qty is not None else ZERO
            ln.note = (li.note or "").strip() or None
            if payload.merge:
                if ln.sort_order is None or li.product_id in new_ids:
                    ln.sort_order = next_order
                    next_order += 1
            else:
                ln.sort_order = i
            keep.add(li.product_id)
        if not payload.merge:
            for ln in list(doc.lines):
                if ln.product_id not in keep:
                    doc.lines.remove(ln)
    await db.commit()
    return _blind(await _one_out(db, "count", OmborCount, doc_id), user)


@router.post("/counts/{doc_id}/confirm", response_model=DocOut, dependencies=[APPROVE])
async def confirm_count(doc_id: uuid.UUID, user: CurrentUser, db: DB, bg: BackgroundTasks):
    doc = await _load(db, OmborCount, doc_id, lock=True)
    if doc.status != "draft":
        raise HTTPException(409, "Bu inventarizatsiya allaqachon yopilgan")
    if not doc.lines:
        raise HTTPException(422, "Ro'yxat bo'sh")
    missing = [ln for ln in doc.lines if ln.counted_qty is None]
    if missing:
        raise HTTPException(422, f"{len(missing)} ta mahsulot hali sanalmagan")
    prods = await svc.lock_products(db, [ln.product_id for ln in doc.lines])
    stock = await svc.stock_map(db, prods.keys())
    # diff = counted − system qty AT COUNTING TIME (snapshotted by update_count);
    # movements made since then stay valid, the diff is applied on top of them.
    bad = []
    for ln in doc.lines:
        ln.diff = ln.counted_qty - ln.system_qty
        now = stock.get(ln.product_id, {}).get("qty", ZERO)
        if now + ln.diff < 0:
            p = prods.get(ln.product_id)
            bad.append(f"«{p.name if p else '?'}»")
    if bad:
        raise HTTPException(409, "Sanoqdan keyin chiqim bo'lgan, natija manfiy bo'ladi — qayta sanang: "
                                 + ", ".join(bad))
    shortage = []
    for ln in doc.lines:
        if ln.diff:
            db.add(svc.movement(
                product_id=ln.product_id, qty=ln.diff, kind="count", doc_type="count", doc_id=doc.id,
                line_id=ln.id, occurred_on=doc.count_date, unit_price=ln.unit_price,
                currency=ln.currency, employee_id=doc.responsible_employee_id, user_id=user.id))
        if ln.diff < 0:
            p = prods.get(ln.product_id)
            shortage.append(f"• {svc.esc(p.name if p else '?')}: {svc.fmt_qty(ln.diff)} "
                            f"{svc.esc(p.unit if p else '')} = "
                            f"{svc.fmt_money(-ln.diff * ln.unit_price, ln.currency)}")
    doc.status = "confirmed"
    doc.confirmed_at = datetime.now(timezone.utc)
    doc.confirmed_by_id = user.id
    await db.commit()
    out = await _one_out(db, "count", OmborCount, doc_id)
    if shortage:
        total = ", ".join(svc.fmt_money(t.amount, t.currency) for t in out.shortage)
        bg.add_task(svc.send_alert,
                    f"🚨 <b>Kamomad</b> — inventarizatsiya {out.code}\n"
                    f"Mas'ul: {svc.esc(out.employee_name or '—')} · Jami: {total}\n"
                    + "\n".join(shortage[:30]))
    return out


@router.post("/counts/{doc_id}/cancel", response_model=DocOut, dependencies=[APPROVE])
async def cancel_count(doc_id: uuid.UUID, payload: CancelIn, user: CurrentUser, db: DB, bg: BackgroundTasks):
    doc = await _load(db, OmborCount, doc_id, lock=True)
    if doc.status == "cancelled":
        raise HTTPException(409, "Allaqachon bekor qilingan")
    was_confirmed = doc.status == "confirmed"
    if was_confirmed:
        _not_own(user, doc.created_by_id, "inventarizatsiyani")
    if was_confirmed:
        await _cancel(db, user, doc, "count", payload.reason, lambda ln: -ln.diff)
    else:
        doc.status = "cancelled"
        doc.cancelled_at = datetime.now(timezone.utc)
        doc.cancelled_by_id = user.id
        doc.cancel_reason = payload.reason.strip()
    await db.commit()
    out = await _one_out(db, "count", OmborCount, doc_id)
    if was_confirmed:
        _storno_alert(bg, out, user)
    return out


# ---------------------------------------------------------------------------
# Attachments (nakladnoy / photo)
# ---------------------------------------------------------------------------
_OWNER_MODEL = {"receipt": OmborReceipt, "issue": OmborIssue, "count": OmborCount}


@router.post("/{owner_type}/{owner_id}/attachments", response_model=AttachmentOut,
             status_code=201, dependencies=[WRITE])
async def upload_attachment(
    owner_type: OwnerType, owner_id: uuid.UUID, user: CurrentUser, db: DB,
    file: Annotated[UploadFile, File(description="Rasm / video / PDF (rasm ≤ 15 MB, video ≤ 150 MB)")],
    line_id: Annotated[Optional[uuid.UUID], Form()] = None,
):
    """Evidence for a document — the whole load (line_id empty) or one product line."""
    model = _OWNER_MODEL[owner_type]
    doc = (await db.execute(select(model.id, model.status).where(model.id == owner_id))).first()
    if not doc:
        raise HTTPException(404, "Hujjat topilmadi")
    if doc.status == "cancelled":
        raise HTTPException(409, "Bekor qilingan hujjatga fayl qo'shib bo'lmaydi")
    if line_id:
        line_model = {"receipt": OmborReceiptLine, "issue": OmborIssueLine, "count": OmborCountLine}[owner_type]
        fk = {"receipt": OmborReceiptLine.receipt_id, "issue": OmborIssueLine.issue_id,
              "count": OmborCountLine.count_id}[owner_type]
        ok = (await db.execute(select(line_model.id).where(line_model.id == line_id, fk == owner_id))).first()
        if not ok:
            raise HTTPException(422, "Qator bu hujjatga tegishli emas")
    key, ctype, size = await _save_upload(file, ATTACHMENT_TYPES, owner_type)
    att = OmborAttachment(owner_type=owner_type, owner_id=owner_id, line_id=line_id,
                          filename=(file.filename or "fayl")[:255], content_type=ctype,
                          size_bytes=size, storage_key=key, uploaded_by_id=user.id)
    db.add(att)
    try:
        await db.commit()
    except Exception:
        _remove_file(key)
        raise
    await db.refresh(att)
    return AttachmentOut(id=att.id, line_id=att.line_id, filename=att.filename,
                         content_type=att.content_type, size_bytes=att.size_bytes,
                         created_at=att.created_at, uploaded_by_name=user.full_name)


@router.get("/attachments/{att_id}", dependencies=[READ])
async def get_attachment(att_id: uuid.UUID, db: DB):
    att = (await db.execute(select(OmborAttachment).where(OmborAttachment.id == att_id))).scalar_one_or_none()
    if not att:
        raise HTTPException(404, "Fayl topilmadi")
    headers = {"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"}
    if att.storage_key:
        path = _file_path(att.storage_key)
        if not path.exists():
            raise HTTPException(404, "Fayl diskda topilmadi")
        return FileResponse(path, media_type=att.content_type, headers=headers)
    return Response(content=att.data or b"", media_type=att.content_type, headers=headers)


@router.delete("/attachments/{att_id}", status_code=204, dependencies=[APPROVE])
async def delete_attachment(att_id: uuid.UUID, user: CurrentUser, db: DB):
    """Only approvers — an attachment is evidence — and never the person who
    uploaded it or entered its document."""
    att = (await db.execute(select(OmborAttachment).where(OmborAttachment.id == att_id))).scalar_one_or_none()
    if not att:
        raise HTTPException(404, "Fayl topilmadi")
    _not_own(user, att.uploaded_by_id, "faylni")
    owner = _OWNER_MODEL[att.owner_type]
    creator = (await db.execute(select(owner.created_by_id).where(owner.id == att.owner_id))).scalar_one_or_none()
    _not_own(user, creator, "hujjat faylini")
    key = att.storage_key
    await db.delete(att)
    await db.commit()
    _remove_file(key)


# ---------------------------------------------------------------------------
# Catalog: product photo + new product while receiving
# ---------------------------------------------------------------------------
@router.post("/products", response_model=StockRow, status_code=201, dependencies=[WRITE])
async def create_product(payload: ProductCreate, user: CurrentUser, db: DB):
    """A part the catalog does not have yet arrives — the omborchi adds it on the spot.
    It joins that supplier's Ta'minot catalog (scope from the supplier)."""
    sp = (await db.execute(select(TaminotSupplier).where(
        TaminotSupplier.id == payload.supplier_id))).scalar_one_or_none()
    if not sp:
        raise HTTPException(404, "Yetkazib beruvchi topilmadi")
    name = " ".join(payload.name.split())
    dup = (await db.execute(select(TaminotProduct.id).where(
        TaminotProduct.supplier_id == sp.id, TaminotProduct.deleted_at.is_(None),
        func.lower(TaminotProduct.name) == name.lower()))).first()
    if dup:
        raise HTTPException(409, f"«{name}» bu yetkazib beruvchida allaqachon bor")
    p = TaminotProduct(scope=sp.scope, supplier_id=sp.id, name=name, unit=payload.unit.strip(),
                       unit_price=payload.unit_price, currency=payload.currency,
                       min_qty=payload.min_qty, note=payload.note, created_by_id=user.id)
    db.add(p)
    await db.commit()
    rows = await _stock_rows(db, supplier_id=sp.id)
    return next(r for r in rows if r.product_id == p.id)


@router.put("/products/{product_id}/photo", status_code=204, dependencies=[WRITE])
async def set_product_photo(
    product_id: uuid.UUID, user: CurrentUser, db: DB,
    file: Annotated[UploadFile, File(description="Mahsulot rasmi (≤ 15 MB)")],
):
    p = (await db.execute(select(TaminotProduct.id).where(TaminotProduct.id == product_id))).first()
    if not p:
        raise HTTPException(404, "Mahsulot topilmadi")
    key, ctype, size = await _save_upload(file, IMAGE_TYPES, "products")
    ph = (await db.execute(select(OmborProductPhoto).where(
        OmborProductPhoto.product_id == product_id))).scalar_one_or_none()
    old = None
    if ph is None:
        db.add(OmborProductPhoto(product_id=product_id, content_type=ctype, size_bytes=size,
                                 storage_key=key, uploaded_by_id=user.id))
    else:
        old = ph.storage_key
        ph.content_type, ph.size_bytes, ph.storage_key, ph.uploaded_by_id = ctype, size, key, user.id
        ph.updated_at = datetime.now(timezone.utc)
    try:
        await db.commit()
    except Exception:
        _remove_file(key)
        await db.rollback()
        raise HTTPException(409, "Rasm bir vaqtda ikki marta yuklandi — qayta urinib ko'ring")
    _remove_file(old)


@router.get("/products/{product_id}/photo", dependencies=[READ])
async def get_product_photo(product_id: uuid.UUID, db: DB):
    ph = (await db.execute(select(OmborProductPhoto).where(
        OmborProductPhoto.product_id == product_id))).scalar_one_or_none()
    if not ph:
        raise HTTPException(404, "Rasm yo'q")
    path = _file_path(ph.storage_key)
    if not path.exists():
        raise HTTPException(404, "Rasm diskda topilmadi")
    return FileResponse(path, media_type=ph.content_type,
                        headers={"Cache-Control": "private, max-age=604800", "X-Content-Type-Options": "nosniff"})


# ---------------------------------------------------------------------------
# Ledger
# ---------------------------------------------------------------------------
async def _movements(db: AsyncSession, product_id, kind, employee_id, date_from, date_to,
                     limit: int) -> list[MovementOut]:
    d_from, d_to = _period(date_from, date_to)
    # Balance after each movement in entry order, over the product's WHOLE ledger,
    # so filters (kind, employee, backdated dates) never distort it.
    bal = func.sum(OmborMovement.qty).over(
        partition_by=OmborMovement.product_id,
        order_by=(OmborMovement.created_at, OmborMovement.id)).label("bal")
    inner = select(OmborMovement.id.label("mid"), bal)
    if product_id:
        inner = inner.where(OmborMovement.product_id == product_id)
    inner = inner.subquery()
    q = (select(OmborMovement, inner.c.bal).join(inner, inner.c.mid == OmborMovement.id)
         .where(OmborMovement.occurred_on.between(d_from, d_to)))
    if product_id:
        q = q.where(OmborMovement.product_id == product_id)
    if kind:
        q = q.where(OmborMovement.kind == kind)
    if employee_id:
        q = q.where(OmborMovement.employee_id == employee_id)
    pairs = (await db.execute(
        q.order_by(OmborMovement.created_at.desc(), OmborMovement.id.desc()).limit(limit)
    )).all()
    rows = [m for m, _ in pairs]
    balances = {m.id: b for m, b in pairs}
    prods = await _products(db, [m.product_id for m in rows])
    users = await _user_names(db, [m.created_by_id for m in rows])
    emps = await _employees(db, [m.employee_id for m in rows])
    numbers: dict[uuid.UUID, str] = {}
    for dt, model in (("receipt", OmborReceipt), ("issue", OmborIssue), ("count", OmborCount)):
        ids = {m.doc_id for m in rows if m.doc_type == dt and m.doc_id}
        if ids:
            for i, n in (await db.execute(select(model.id, model.number).where(model.id.in_(ids)))).all():
                numbers[i] = _code(dt, n)
    out = []
    for m in rows:
        p = prods.get(m.product_id)
        out.append(MovementOut(
            id=m.id, created_at=m.created_at, occurred_on=m.occurred_on, product_id=m.product_id,
            product_name=p.name if p else "?", unit=p.unit if p else "", qty=_f(m.qty),
            balance=_f(balances.get(m.id)),
            kind=m.kind, doc_type=m.doc_type, doc_id=m.doc_id, doc_code=numbers.get(m.doc_id),
            unit_price=_f(m.unit_price), currency=m.currency,
            value=round(float(m.qty * m.unit_price), 2),
            employee_name=(emps.get(m.employee_id) or (None,))[0],
            created_by_name=users.get(m.created_by_id),
        ))
    return out


@router.get("/movements", response_model=list[MovementOut], dependencies=[READ])
async def list_movements(
    db: DB,
    product_id: Optional[uuid.UUID] = None,
    kind: Optional[str] = Query(None, pattern="^(opening|receipt|issue|count|cancel)$"),
    employee_id: Optional[uuid.UUID] = None,
    date_from: Optional[date] = None, date_to: Optional[date] = None,
    limit: int = Query(500, ge=1, le=5000),
):
    return await _movements(db, product_id, kind, employee_id, date_from, date_to, limit)


@router.get("/movements/export.xlsx", dependencies=[EXPORT])
async def movements_export(
    db: DB,
    product_id: Optional[uuid.UUID] = None,
    kind: Optional[str] = Query(None, pattern="^(opening|receipt|issue|count|cancel)$"),
    employee_id: Optional[uuid.UUID] = None,
    date_from: Optional[date] = None, date_to: Optional[date] = None,
):
    rows = await _movements(db, product_id, kind, employee_id, date_from, date_to, 20000)
    C = excel_service.Col
    data = excel_service.build_xlsx("Harakatlar", [
        C("Vaqt", lambda r: r.created_at.astimezone().strftime("%d.%m.%Y %H:%M"), width=17),
        C("Sana", lambda r: r.occurred_on, "date"),
        C("Hujjat", lambda r: r.doc_code or KIND_LABEL.get(r.kind)),
        C("Turi", lambda r: KIND_LABEL.get(r.kind, r.kind)),
        C("Mahsulot", lambda r: r.product_name, width=32),
        C("Miqdor", lambda r: r.qty),
        C("Birlik", lambda r: r.unit),
        C("Qoldiq", lambda r: r.balance),
        C("Qiymat", lambda r: r.value),
        C("Valyuta", lambda r: r.currency),
        C("Xodim", lambda r: r.employee_name, width=22),
        C("Kim kiritdi", lambda r: r.created_by_name, width=22),
    ], rows)
    return Response(content=data, media_type=XLSX_MEDIA,
                    headers={"Content-Disposition": 'attachment; filename="ombor-harakatlar.xlsx"'})


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------
async def _turnover(db: AsyncSession, d_from: date, d_to: date, scope: Optional[str],
                    supplier_id: Optional[uuid.UUID], search: Optional[str],
                    include_zero: bool) -> TurnoverReport:
    """Classic warehouse turnover (aylanma vedomost) by `occurred_on`.

    Storno movements carry the doc_type of the document they reverse, so a
    cancelled receipt nets out of kirim and a cancelled issue out of chiqim.
    The go-live opening balance always counts as opening, never as kirim."""
    M = OmborMovement
    is_open = M.doc_type == "opening"
    in_period = M.occurred_on.between(d_from, d_to)

    def ssum(cond, expr=M.qty):
        return func.coalesce(func.sum(case((cond, expr), else_=0)), 0)

    q = select(
        M.product_id,
        ssum(or_(M.occurred_on < d_from, and_(is_open, M.occurred_on <= d_to))).label("opening"),
        ssum(and_(in_period, M.doc_type == "receipt")).label("receipt"),
        ssum(and_(in_period, M.doc_type == "issue")).label("issue"),
        ssum(and_(in_period, M.doc_type == "count")).label("adjust"),
        ssum(and_(in_period, M.doc_type == "receipt"), M.qty * M.unit_price).label("receipt_v"),
        ssum(and_(in_period, M.doc_type == "issue"), M.qty * M.unit_price).label("issue_v"),
        ssum(and_(in_period, M.doc_type == "count"), M.qty * M.unit_price).label("adjust_v"),
    ).where(M.occurred_on <= d_to).group_by(M.product_id)
    agg = {r.product_id: r for r in (await db.execute(q)).all()}

    pq = select(TaminotProduct, TaminotSupplier.name).join(
        TaminotSupplier, TaminotSupplier.id == TaminotProduct.supplier_id)
    if scope:
        pq = pq.where(TaminotProduct.scope == scope)
    if supplier_id:
        pq = pq.where(TaminotProduct.supplier_id == supplier_id)
    if search and search.strip():
        pq = pq.where(TaminotProduct.name.ilike(f"%{search.strip()}%"))
    rows: list[TurnoverRow] = []
    for p, sname in (await db.execute(pq.order_by(TaminotProduct.name))).all():
        a = agg.get(p.id)
        opening = Decimal(a.opening) if a else ZERO
        rec = Decimal(a.receipt) if a else ZERO
        iss = -Decimal(a.issue) if a else ZERO
        adj = Decimal(a.adjust) if a else ZERO
        closing = opening + rec - iss + adj
        if not include_zero and not (opening or rec or iss or adj):
            continue
        if p.deleted_at is not None and not (opening or rec or iss or adj):
            continue
        price = p.unit_price or ZERO
        rows.append(TurnoverRow(
            product_id=p.id, name=p.name, unit=p.unit or "dona", scope=p.scope, supplier_name=sname,
            currency=p.currency or "UZS", unit_price=_f(price),
            opening=_f(opening), receipt=_f(rec), issue=_f(iss), adjust=_f(adj), closing=_f(closing),
            receipt_value=round(float(a.receipt_v), 2) if a else 0.0,
            issue_value=round(float(-a.issue_v), 2) if a else 0.0,
            adjust_value=round(float(a.adjust_v), 2) if a else 0.0,
            closing_value=round(float(max(closing, ZERO) * price), 2),
        ))
    return TurnoverReport(
        date_from=d_from, date_to=d_to, rows=rows,
        receipt_total=_totals((r.currency, Decimal(str(r.receipt_value))) for r in rows),
        issue_total=_totals((r.currency, Decimal(str(r.issue_value))) for r in rows),
        adjust_total=_totals((r.currency, Decimal(str(r.adjust_value))) for r in rows),
        closing_total=_totals((r.currency, Decimal(str(r.closing_value))) for r in rows),
    )


@router.get("/reports/turnover", response_model=TurnoverReport, dependencies=[READ])
async def report_turnover(
    db: DB, date_from: Optional[date] = None, date_to: Optional[date] = None,
    scope: Optional[str] = Query(None, pattern="^(ichki|tashqi)$"),
    supplier_id: Optional[uuid.UUID] = None,
    search: Optional[str] = Query(None, max_length=100),
    include_zero: bool = False,
):
    d_from, d_to = _period(date_from, date_to)
    return await _turnover(db, d_from, d_to, scope, supplier_id, search, include_zero)


@router.get("/reports/turnover/export.xlsx", dependencies=[EXPORT])
async def report_turnover_export(
    db: DB, date_from: Optional[date] = None, date_to: Optional[date] = None,
    scope: Optional[str] = Query(None, pattern="^(ichki|tashqi)$"),
    supplier_id: Optional[uuid.UUID] = None,
):
    d_from, d_to = _period(date_from, date_to)
    rep = await _turnover(db, d_from, d_to, scope, supplier_id, None, False)
    C = excel_service.Col
    data = excel_service.build_xlsx(f"Aylanma {d_from:%d.%m}-{d_to:%d.%m.%Y}", [
        C("Mahsulot", lambda r: r.name, width=34),
        C("Yetkazib beruvchi", lambda r: r.supplier_name, width=22),
        C("Birlik", lambda r: r.unit),
        C("Boshlang'ich", lambda r: r.opening),
        C("Kirim", lambda r: r.receipt),
        C("Chiqim", lambda r: r.issue),
        C("Inventarizatsiya", lambda r: r.adjust),
        C("Yakuniy", lambda r: r.closing),
        C("Narx", lambda r: r.unit_price),
        C("Valyuta", lambda r: r.currency),
        C("Kirim summasi", lambda r: r.receipt_value),
        C("Chiqim summasi", lambda r: r.issue_value),
        C("Yakuniy summa", lambda r: r.closing_value),
    ], rep.rows)
    return Response(content=data, media_type=XLSX_MEDIA, headers={
        "Content-Disposition": f'attachment; filename="ombor-aylanma-{d_from}_{d_to}.xlsx"'})


@router.get("/reports/by-employee", response_model=list[EmployeeReportRow], dependencies=[READ])
async def report_by_employee(db: DB, date_from: Optional[date] = None, date_to: Optional[date] = None):
    """Net parts per employee in the period: issued − returned (confirmed docs)."""
    d_from, d_to = _period(date_from, date_to)
    issued = (await db.execute(
        select(OmborIssue.employee_id, OmborIssueLine.product_id, OmborIssueLine.currency,
               func.sum(OmborIssueLine.qty), func.sum(OmborIssueLine.qty * OmborIssueLine.unit_price),
               func.count(func.distinct(OmborIssue.id)))
        .join(OmborIssue, OmborIssue.id == OmborIssueLine.issue_id)
        .where(OmborIssue.status == "confirmed", OmborIssue.doc_date.between(d_from, d_to))
        .group_by(OmborIssue.employee_id, OmborIssueLine.product_id, OmborIssueLine.currency)
    )).all()
    returned = (await db.execute(
        select(OmborReceipt.employee_id, OmborReceiptLine.product_id,
               func.sum(OmborReceiptLine.qty), func.sum(OmborReceiptLine.qty * OmborReceiptLine.unit_price))
        .join(OmborReceipt, OmborReceipt.id == OmborReceiptLine.receipt_id)
        .where(OmborReceipt.status == "confirmed", OmborReceipt.source == "return",
               OmborReceipt.doc_date.between(d_from, d_to))
        .group_by(OmborReceipt.employee_id, OmborReceiptLine.product_id)
    )).all()
    doc_counts = dict((await db.execute(
        select(OmborIssue.employee_id, func.count(OmborIssue.id))
        .where(OmborIssue.status == "confirmed", OmborIssue.doc_date.between(d_from, d_to))
        .group_by(OmborIssue.employee_id))).all())
    cell: dict[tuple, dict] = {}
    for emp, pid, cur, q, v, _ in issued:
        c = cell.setdefault((emp, pid), {"cur": cur, "issued": ZERO, "returned": ZERO, "iv": ZERO, "rv": ZERO})
        c["issued"] += q or ZERO
        c["iv"] += v or ZERO
    for emp, pid, q, v in returned:
        c = cell.setdefault((emp, pid), {"cur": None, "issued": ZERO, "returned": ZERO, "iv": ZERO, "rv": ZERO})
        c["returned"] += q or ZERO
        c["rv"] += v or ZERO
    prods = await _products(db, [k[1] for k in cell])
    emps = await _employees(db, [k[0] for k in cell])
    per_emp: dict[uuid.UUID, list[EmployeeProductRow]] = defaultdict(list)
    for (emp, pid), c in cell.items():
        p = prods.get(pid)
        cur = c["cur"] or (p.currency if p else "UZS")
        per_emp[emp].append(EmployeeProductRow(
            product_id=pid, product_name=p.name if p else "?", unit=p.unit if p else "",
            issued=_f(c["issued"]), returned=_f(c["returned"]), net=_f(c["issued"] - c["returned"]),
            currency=cur, value=round(float(c["iv"] - c["rv"]), 2)))
    out = []
    for emp, items in per_emp.items():
        name, pos = emps.get(emp, ("?", None))
        items.sort(key=lambda r: -r.value)
        out.append(EmployeeReportRow(
            employee_id=emp, employee_name=name, position=pos, issue_docs=doc_counts.get(emp, 0),
            totals=_totals((r.currency, Decimal(str(r.value))) for r in items), products=items))
    out.sort(key=lambda r: -sum(t.amount for t in r.totals if t.currency == "UZS"))
    return out


def _norm_key(model: Optional[str], kvm: Optional[int]) -> tuple[str, Optional[int]]:
    return (" ".join((model or "").upper().split()), kvm)


@router.get("/reports/norm", response_model=NormReport, dependencies=[READ])
async def report_norm(db: DB, date_from: Optional[date] = None, date_to: Optional[date] = None):
    """Kotyols produced in the period × recipe → expected parts; vs production issues."""
    d_from, d_to = _period(date_from, date_to)
    produced = (await db.execute(
        select(Product.model, Product.kvm, func.sum(ProductionRecord.quantity))
        .join(Product, Product.id == ProductionRecord.product_id)
        .where(ProductionRecord.category == "kotyol",
               ProductionRecord.production_date.between(d_from, d_to))
        .group_by(Product.model, Product.kvm)
    )).all()
    recipes = (await db.execute(
        select(Product.model, Product.kvm, ProductRecipe.id)
        .join(Product, Product.id == ProductRecipe.product_id)
        .where(Product.product_type == "main")
    )).all()
    recipe_by_key: dict[tuple, uuid.UUID] = {}
    for model, kvm, rid in recipes:
        recipe_by_key.setdefault(_norm_key(model, kvm), rid)
    items = (await db.execute(
        select(ProductRecipeItem.recipe_id, ProductRecipeItem.material_id, ProductRecipeItem.qty)
        .where(ProductRecipeItem.material_id.is_not(None), ProductRecipeItem.entry_mode == "qty",
               ProductRecipeItem.kind == "material")
    )).all()
    by_recipe: dict[uuid.UUID, list[tuple[uuid.UUID, Decimal]]] = defaultdict(list)
    for rid, mid, q in items:
        by_recipe[rid].append((mid, Decimal(q or 0)))
    links = {l.material_id: l for l in (await db.execute(select(OmborNormLink))).scalars().all()}

    total = matched = 0
    unmatched: list[NormUnmatched] = []
    material_need: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    for model, kvm, n in produced:
        n = int(n or 0)
        total += n
        rid = recipe_by_key.get(_norm_key(model, kvm))
        if not rid:
            unmatched.append(NormUnmatched(model=model, kvm=kvm, count=n))
            continue
        matched += n
        for mid, q in by_recipe.get(rid, []):
            material_need[mid] += q * n

    expected: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    unlinked_ids = []
    for mid, q in material_need.items():
        ln = links.get(mid)
        if ln:
            expected[ln.product_id] += q * ln.factor
        else:
            unlinked_ids.append(mid)
    mats = {m.id: m for m in (await db.execute(
        select(CostingMaterial).where(CostingMaterial.id.in_(unlinked_ids or [uuid.uuid4()])))).scalars().all()}

    issued = dict((await db.execute(
        select(OmborIssueLine.product_id, func.sum(OmborIssueLine.qty))
        .join(OmborIssue, OmborIssue.id == OmborIssueLine.issue_id)
        .where(OmborIssue.status == "confirmed", OmborIssue.purpose == "production",
               OmborIssue.doc_date.between(d_from, d_to))
        .group_by(OmborIssueLine.product_id))).all())
    prods = await _products(db, set(expected) | set(issued))

    def row(pid) -> NormRow:
        p = prods.get(pid)
        e = expected.get(pid, ZERO)
        i = Decimal(issued.get(pid) or 0)
        diff = i - e
        return NormRow(
            product_id=pid, product_name=p.name if p else "?", unit=p.unit if p else "",
            expected=_f(e), issued=_f(i), diff=_f(diff),
            diff_pct=round(float(diff / e * 100), 1) if e else None,
            currency=p.currency if p else "UZS",
            diff_value=round(float(diff * (p.unit_price if p else ZERO)), 2))

    rows = sorted((row(pid) for pid in expected), key=lambda r: -abs(r.diff_value))
    unplanned = sorted((row(pid) for pid in issued if pid not in expected), key=lambda r: -r.diff_value)
    return NormReport(
        date_from=d_from, date_to=d_to, produced=total, matched=matched, rows=rows,
        unmatched_production=unmatched,
        unlinked_materials=[NormUnlinked(material_id=mid, material_name=mats[mid].name if mid in mats else "?",
                                         expected_qty=_f(material_need[mid]),
                                         unit=mats[mid].unit if mid in mats else None)
                            for mid in unlinked_ids],
        issued_unplanned=unplanned,
    )


@router.get("/reports/shortage", response_model=ShortageReport, dependencies=[READ])
async def report_shortage(db: DB, date_from: Optional[date] = None, date_to: Optional[date] = None):
    d_from, d_to = _period(date_from, date_to, days=90)
    rows = (await db.execute(
        select(OmborCount, OmborCountLine)
        .join(OmborCountLine, OmborCountLine.count_id == OmborCount.id)
        .where(OmborCount.status == "confirmed", OmborCount.count_date.between(d_from, d_to),
               OmborCountLine.diff != 0)
        .order_by(OmborCount.count_date.desc(), OmborCount.number.desc())
    )).all()
    prods = await _products(db, [ln.product_id for _, ln in rows])
    emps = await _employees(db, [c.responsible_employee_id for c, _ in rows])
    out_rows = []
    short: dict[str, list] = defaultdict(list)
    surplus: dict[str, list] = defaultdict(list)
    for c, ln in rows:
        p = prods.get(ln.product_id)
        name = (emps.get(c.responsible_employee_id) or ("Mas'ul ko'rsatilmagan",))[0]
        value = ln.diff * ln.unit_price
        out_rows.append(ShortageRow(
            count_id=c.id, count_code=_code("count", c.number), count_date=c.count_date,
            responsible_name=name, product_id=ln.product_id, product_name=p.name if p else "?",
            unit=p.unit if p else "", system_qty=_f(ln.system_qty), counted_qty=_f(ln.counted_qty),
            diff=_f(ln.diff), currency=ln.currency, value=round(float(value), 2)))
        (short if ln.diff < 0 else surplus)[name].append((ln.currency, abs(value)))
    people = sorted(set(short) | set(surplus))
    return ShortageReport(rows=out_rows, by_person=[
        ShortageByPerson(responsible_name=n, totals=_totals(short.get(n, [])),
                         surplus=_totals(surplus.get(n, []))) for n in people])


@router.get("/reports/reconcile", response_model=ReconcileReport, dependencies=[READ])
async def report_reconcile(db: DB, date_from: Optional[date] = None, date_to: Optional[date] = None):
    """Ta'minot ↔ Ombor: what Ta'minot says was bought vs what the omborchi counted."""
    started = await svc.started_at(db)
    if not started:
        return ReconcileReport(rows=[], pending_old=[])
    d_from, d_to = _period(date_from, date_to)
    tz = ZoneInfo(settings.TIMEZONE)
    t_from = max(started, datetime.combine(d_from, datetime.min.time(), tzinfo=tz))
    t_to = datetime.combine(d_to + timedelta(days=1), datetime.min.time(), tzinfo=tz)
    txs = (await db.execute(
        select(TaminotTransaction.id, TaminotTransaction.product_id, TaminotTransaction.qty,
               TaminotTransaction.unit_price)
        .where(TaminotTransaction.kind == "purchase", TaminotTransaction.deleted_at.is_(None),
               TaminotTransaction.product_id.is_not(None), TaminotTransaction.qty > 0,
               TaminotTransaction.created_at >= t_from, TaminotTransaction.created_at < t_to)
    )).all()
    lines = {}
    if txs:
        lines = {r[0]: r[1] for r in (await db.execute(
            select(OmborReceiptLine.taminot_tx_id, OmborReceiptLine.qty)
            .join(OmborReceipt, OmborReceipt.id == OmborReceiptLine.receipt_id)
            .where(OmborReceipt.status == "confirmed",
                   OmborReceiptLine.taminot_tx_id.in_([t.id for t in txs])))).all()}
    extra = dict((await db.execute(
        select(OmborReceiptLine.product_id, func.sum(OmborReceiptLine.qty))
        .join(OmborReceipt, OmborReceipt.id == OmborReceiptLine.receipt_id)
        .where(OmborReceipt.status == "confirmed", OmborReceipt.source == "supplier",
               OmborReceiptLine.taminot_tx_id.is_(None),
               OmborReceipt.doc_date.between(d_from, d_to))
        .group_by(OmborReceiptLine.product_id))).all())
    acc: dict[uuid.UUID, dict] = defaultdict(lambda: {"p": ZERO, "r": ZERO, "pend": ZERO, "missv": ZERO})
    for t in txs:
        a = acc[t.product_id]
        a["p"] += t.qty
        if t.id in lines:
            a["r"] += lines[t.id]
            if lines[t.id] < t.qty:
                a["missv"] += (t.qty - lines[t.id]) * t.unit_price
        else:
            a["pend"] += t.qty
    for pid in extra:
        acc[pid]  # noqa: B018 — make the row exist
    prods = await _products(db, acc.keys())
    sups = await _supplier_names(db, [p.supplier_id for p in prods.values()])
    rows = []
    for pid, a in acc.items():
        p = prods.get(pid)
        missing = a["p"] - a["r"] - a["pend"]
        rows.append(ReconcileRow(
            product_id=pid, product_name=p.name if p else "?",
            supplier_name=sups.get(p.supplier_id) if p else None, unit=p.unit if p else "",
            purchased=_f(a["p"]), received=_f(a["r"]), pending=_f(a["pend"]), missing=_f(missing),
            extra=_f(Decimal(extra.get(pid) or 0)), currency=p.currency if p else "UZS",
            missing_value=round(float(a["missv"]), 2)))
    rows.sort(key=lambda r: (-r.missing_value, -r.missing, r.product_name))
    old = await _pending(db, started, older_than=datetime.now(timezone.utc) - timedelta(days=PENDING_OLD_DAYS))
    return ReconcileReport(rows=rows, pending_old=old)


# ---------------------------------------------------------------------------
# Norm links (costing material → Ta'minot product)
# ---------------------------------------------------------------------------
@router.get("/norm-links", response_model=list[NormLinkRow], dependencies=[READ])
async def list_norm_links(db: DB):
    mats = (await db.execute(
        select(CostingMaterial).where(CostingMaterial.is_active.is_(True)).order_by(CostingMaterial.name)
    )).scalars().all()
    used = dict((await db.execute(
        select(ProductRecipeItem.material_id, func.count(func.distinct(ProductRecipeItem.recipe_id)))
        .where(ProductRecipeItem.material_id.is_not(None)).group_by(ProductRecipeItem.material_id))).all())
    links = {l.material_id: l for l in (await db.execute(select(OmborNormLink))).scalars().all()}
    prods = await _products(db, [l.product_id for l in links.values()])
    out = []
    for m in mats:
        ln = links.get(m.id)
        p = prods.get(ln.product_id) if ln else None
        out.append(NormLinkRow(
            material_id=m.id, material_name=m.name, material_unit=m.unit, used_in_recipes=used.get(m.id, 0),
            product_id=p.id if p else None, product_name=p.name if p else None,
            product_unit=p.unit if p else None, factor=float(ln.factor) if ln else 1.0))
    return out


@router.put("/norm-links/{material_id}", response_model=NormLinkRow, dependencies=[APPROVE])
async def set_norm_link(material_id: uuid.UUID, payload: NormLinkIn, user: CurrentUser, db: DB):
    m = (await db.execute(select(CostingMaterial).where(CostingMaterial.id == material_id))).scalar_one_or_none()
    if not m:
        raise HTTPException(404, "Material topilmadi")
    ln = (await db.execute(select(OmborNormLink).where(OmborNormLink.material_id == material_id))).scalar_one_or_none()
    p = None
    if payload.product_id is None:
        if ln:
            await db.delete(ln)
    else:
        p = (await db.execute(select(TaminotProduct).where(TaminotProduct.id == payload.product_id))).scalar_one_or_none()
        if not p:
            raise HTTPException(404, "Mahsulot topilmadi")
        if ln is None:
            ln = OmborNormLink(material_id=material_id, product_id=p.id, factor=payload.factor,
                               created_by_id=user.id)
            db.add(ln)
        else:
            ln.product_id, ln.factor = p.id, payload.factor
    await db.commit()
    used = (await db.execute(select(func.count(func.distinct(ProductRecipeItem.recipe_id))).where(
        ProductRecipeItem.material_id == material_id))).scalar_one()
    return NormLinkRow(
        material_id=m.id, material_name=m.name, material_unit=m.unit, used_in_recipes=used,
        product_id=p.id if p else None, product_name=p.name if p else None,
        product_unit=p.unit if p else None, factor=float(payload.factor) if p else 1.0)


# ---------------------------------------------------------------------------
# Lookups (so omborchi needs no hr/orders/service rights)
# ---------------------------------------------------------------------------
@router.get("/lookups/employees", response_model=list[LookupItem], dependencies=[READ])
async def lookup_employees(db: DB):
    rows = (await db.execute(
        select(Employee.id, Employee.full_name, Position.name)
        .outerjoin(Position, Position.id == Employee.position_id)
        .where(Employee.status == "active").order_by(Employee.full_name)
    )).all()
    return [LookupItem(id=r[0], label=r[1], hint=r[2]) for r in rows]


@router.get("/lookups/suppliers", response_model=list[LookupItem], dependencies=[READ])
async def lookup_suppliers(db: DB):
    rows = (await db.execute(
        select(TaminotSupplier.id, TaminotSupplier.name, TaminotSupplier.scope).order_by(TaminotSupplier.name)
    )).all()
    return [LookupItem(id=r[0], label=r[1], hint=r[2]) for r in rows]


@router.get("/lookups/tickets", response_model=list[LookupItem], dependencies=[READ])
async def lookup_tickets(db: DB, q: str = Query("", max_length=50)):
    stmt = select(ServiceTicket.id, ServiceTicket.code, ServiceTicket.status).order_by(
        ServiceTicket.created_at.desc()).limit(15)
    if q.strip():
        stmt = stmt.where(ServiceTicket.code.ilike(f"%{q.strip()}%"))
    return [LookupItem(id=r[0], label=r[1], hint=r[2]) for r in (await db.execute(stmt)).all()]


@router.get("/lookups/orders", response_model=list[LookupItem], dependencies=[READ])
async def lookup_orders(db: DB, q: str = Query("", max_length=50)):
    stmt = select(Order.id, Order.code, Order.status).order_by(Order.created_at.desc()).limit(15)
    if q.strip():
        stmt = stmt.where(Order.code.ilike(f"%{q.strip()}%"))
    return [LookupItem(id=r[0], label=r[1], hint=r[2]) for r in (await db.execute(stmt)).all()]
