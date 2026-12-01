"""Mijozlar bilan bog'lanish / Tahlil jadvali — /customer-calls.

Staff call customers who bought a boiler in the chosen period (default: last 30
days) and write down where the customer came from, a 1–5 rating, coal consumption
and a comment.

Rows come live from sales: every piece of a main-product order item in a
non-rejected order (rejected orders are not sales). An item with quantity 2 gives
two rows. A `customer_calls` record exists only once someone saved a result; it is
keyed by (order_id, N-th boiler of the order) so editing the order keeps it.

RBAC: module `customer_calls` — GET needs any verb of the module, saving needs
customer_calls:write, Excel needs customer_calls:export.
"""
import uuid
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.dependencies import CurrentUser
from app.core.permissions import module_guard, require_permission
from app.db.session import get_db
from app.models.customer import Customer
from app.models.customer_call import CustomerCall
from app.models.order import Order, OrderItem
from app.models.product import Product
from app.models.user import User
from app.schemas.customer_call import (
    CallSource,
    CallStatus,
    CountItem,
    CustomerCallIn,
    CustomerCallList,
    CustomerCallRow,
    CustomerCallSummary,
)
from app.services import excel_service

router = APIRouter(dependencies=[Depends(module_guard("customer_calls"))])

XLSX_MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DEFAULT_DAYS = 30
MAX_ROWS = 5000
DAYS_IN_MONTH = 30  # coal "per month" → per day


def _today() -> date:
    try:
        return datetime.now(ZoneInfo(settings.TIMEZONE)).date()
    except Exception:  # noqa: BLE001 — bad TZ setting must not break the page
        return date.today()


def _period(date_from: Optional[date], date_to: Optional[date]) -> tuple[date, date]:
    d_to = date_to or _today()
    d_from = date_from or (d_to - timedelta(days=DEFAULT_DAYS))
    if d_from > d_to:
        raise HTTPException(422, "Sana oralig'i noto'g'ri")
    return d_from, d_to


def _address(order: Order, customer: Customer) -> Optional[str]:
    """Same rule as the sales table: delivery address first, else the customer's."""
    if order.delivery_address and order.delivery_address.strip():
        return order.delivery_address.strip()
    parts = [p for p in (customer.city, customer.address) if p and p.strip()]
    return ", ".join(parts) or None


def _pieces_query():
    """Main-product items of non-rejected orders, in a stable per-order piece order.

    Editing an order re-creates its items in one flush (same created_at), so the
    tie-break uses the item content (model, direction, serial) before the random id.
    """
    return (
        select(OrderItem, Order, Customer, Product)
        .join(Order, Order.id == OrderItem.order_id)
        .join(Customer, Customer.id == Order.customer_id)
        .join(Product, Product.id == OrderItem.product_id)
        .where(Product.product_type != "additional")
        .where(Order.status != "rejected")
    )


_PIECE_ORDER = (
    OrderItem.created_at, Product.model, Product.year, Product.kvm,
    func.coalesce(OrderItem.bunker_direction, ""), func.coalesce(OrderItem.serial_id, ""),
    OrderItem.id,
)


async def _load_rows(
    db: AsyncSession, *, date_from: Optional[date], date_to: Optional[date],
    search: Optional[str] = None, order_id: Optional[uuid.UUID] = None,
) -> list[CustomerCallRow]:
    q = _pieces_query()
    if order_id:
        q = q.where(Order.id == order_id)
    if date_from:
        q = q.where(Order.order_date >= date_from)
    if date_to:
        q = q.where(Order.order_date <= date_to)
    if search and search.strip():
        s = f"%{search.strip()}%"
        conds = [Customer.full_name.ilike(s), Order.code.ilike(s)]
        digits = "".join(ch for ch in search if ch.isdigit())
        if digits:
            for col in (Customer.phone, Customer.phone2):
                conds.append(func.regexp_replace(func.coalesce(col, ""), "[^0-9]", "", "g")
                             .like(f"%{digits}%"))
        q = q.where(or_(*conds))
    q = q.order_by(Order.order_date.desc(), Order.code.desc(), *_PIECE_ORDER).limit(MAX_ROWS)
    rows = (await db.execute(q)).all()
    if not rows:
        return []

    order_ids = list({o.id for _, o, *_ in rows})
    calls: dict[tuple[uuid.UUID, int], tuple[CustomerCall, Optional[str]]] = {}
    for c, by in (await db.execute(
        select(CustomerCall, User.full_name)
        .outerjoin(User, User.id == CustomerCall.called_by_id)
        .where(CustomerCall.order_id.in_(order_ids))
    )).all():
        calls[(c.order_id, c.unit_no)] = (c, by)

    units_in_order: Counter = Counter()
    for item, order, *_ in rows:
        units_in_order[order.id] += max(int(item.quantity or 1), 1)

    out: list[CustomerCallRow] = []
    next_no: Counter = Counter()
    for item, order, customer, product in rows:
        for _ in range(max(int(item.quantity or 1), 1)):
            next_no[order.id] += 1
            n = next_no[order.id]
            c, by = calls.get((order.id, n), (None, None))
            out.append(CustomerCallRow(
                key=f"{order.id}:{n}",
                order_id=order.id, unit_no=n, units_in_order=units_in_order[order.id],
                order_code=order.code, order_date=order.order_date,
                delivered_at=order.delivered_at, order_status=order.status,
                customer_id=customer.id, customer_name=customer.full_name,
                phone=customer.phone, phone2=customer.phone2, region=customer.region,
                address=_address(order, customer),
                product_name=product.display_name,
                bunker_direction=item.bunker_direction,
                unit_uid=item.serial_id or order.unit_uid,
                status=c.status if c else "not_called",
                source=c.source if c else None,
                rating=c.rating if c else None,
                coal_amount=c.coal_amount if c else None,
                coal_period=c.coal_period if c else None,
                coal_note=c.coal_note if c else None,
                note=c.note if c else None,
                called_by_name=by,
                called_at=c.called_at if c else None,
            ))
    return out


def _filter(rows: list[CustomerCallRow], status: Optional[str], source: Optional[str],
            rating: Optional[int]) -> list[CustomerCallRow]:
    if status:
        rows = [r for r in rows if r.status == status]
    if source:
        rows = [r for r in rows if r.source == source]
    if rating:
        rows = [r for r in rows if r.rating == rating]
    return rows


def _per_day(r: CustomerCallRow) -> Optional[float]:
    if r.coal_amount is None or r.coal_amount <= 0 or r.coal_period not in ("day", "month"):
        return None
    amount = float(r.coal_amount)
    return amount if r.coal_period == "day" else amount / DAYS_IN_MONTH


def _summary(rows: list[CustomerCallRow]) -> CustomerCallSummary:
    st = Counter(r.status for r in rows)
    ratings = [r.rating for r in rows if r.rating]
    src = Counter(r.source for r in rows if r.source)
    coal = [v for v in (_per_day(r) for r in rows) if v is not None]
    avg_day = round(sum(coal) / len(coal), 2) if coal else None
    return CustomerCallSummary(
        total=len(rows),
        called=st.get("called", 0),
        not_called=st.get("not_called", 0),
        no_answer=st.get("no_answer", 0),
        callback=st.get("callback", 0),
        rated=len(ratings),
        avg_rating=round(sum(ratings) / len(ratings), 2) if ratings else None,
        sources=[CountItem(key=k, count=v) for k, v in src.most_common()],
        coal_reported=len(coal),
        avg_coal_per_day=avg_day,
        avg_coal_per_month=round(avg_day * DAYS_IN_MONTH, 1) if avg_day is not None else None,
    )


@router.get("", response_model=CustomerCallList)
async def list_customer_calls(
    db: Annotated[AsyncSession, Depends(get_db)], _: CurrentUser,
    date_from: Optional[date] = None, date_to: Optional[date] = None,
    status: Optional[CallStatus] = None, source: Optional[CallSource] = None,
    rating: Optional[int] = Query(None, ge=1, le=5),
    search: Optional[str] = None,
):
    d_from, d_to = _period(date_from, date_to)
    rows = await _load_rows(db, date_from=d_from, date_to=d_to, search=search)
    rows = _filter(rows, status, source, rating)
    return CustomerCallList(date_from=d_from, date_to=d_to, items=rows, summary=_summary(rows))


@router.get("/export.xlsx", dependencies=[Depends(require_permission("customer_calls:export"))])
async def export_customer_calls(
    db: Annotated[AsyncSession, Depends(get_db)], _: CurrentUser,
    date_from: Optional[date] = None, date_to: Optional[date] = None,
    status: Optional[CallStatus] = None, source: Optional[CallSource] = None,
    rating: Optional[int] = Query(None, ge=1, le=5),
    search: Optional[str] = None,
):
    d_from, d_to = _period(date_from, date_to)
    rows = await _load_rows(db, date_from=d_from, date_to=d_to, search=search)
    rows = _filter(rows, status, source, rating)
    data = excel_service.customer_calls_workbook(rows)
    return Response(
        content=data, media_type=XLSX_MEDIA,
        headers={"Content-Disposition":
                 f'attachment; filename="mijozlar-boglanish-{d_from}_{d_to}.xlsx"'},
    )


@router.put("/{order_id}/{unit_no}", response_model=CustomerCallRow,
            dependencies=[Depends(require_permission("customer_calls:write"))])
async def save_customer_call(
    order_id: uuid.UUID, unit_no: int, payload: CustomerCallIn, user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Create or replace the call result of one sold boiler (N-th boiler of an order).

    Saving a status other than "not_called" stamps who called and when; setting it
    back to "not_called" clears the stamp.
    """
    pieces = (await db.execute(
        _pieces_query().with_only_columns(func.coalesce(func.sum(OrderItem.quantity), 0))
        .where(Order.id == order_id)
    )).scalar() or 0
    if unit_no < 1 or unit_no > int(pieces):
        raise HTTPException(404, "Sotilgan qozon topilmadi")

    call = (await db.execute(
        select(CustomerCall).where(CustomerCall.order_id == order_id,
                                   CustomerCall.unit_no == unit_no)
    )).scalar_one_or_none()
    if call is None:
        call = CustomerCall(order_id=order_id, unit_no=unit_no)
        db.add(call)

    data = payload.model_dump()
    call.status = data["status"]
    call.source = data["source"]
    call.rating = data["rating"]
    amount = data["coal_amount"]
    call.coal_amount = amount if amount is not None and amount > 0 else None
    call.coal_period = (data["coal_period"] or "day") if call.coal_amount is not None else None
    call.coal_note = (data["coal_note"] or "").strip() or None
    call.note = (data["note"] or "").strip() or None
    if call.status == "not_called":
        call.called_by_id = None
        call.called_at = None
    else:
        call.called_by_id = user.id
        call.called_at = datetime.now(timezone.utc)
    await db.commit()

    for r in await _load_rows(db, date_from=None, date_to=None, order_id=order_id):
        if r.unit_no == unit_no:
            return r
    raise HTTPException(404, "Sotilgan qozon topilmadi")  # pragma: no cover
