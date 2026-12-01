"""Kirim-chiqim (ombor nazorati) — ledger helpers and Telegram alerts.

The ledger (`ombor_movements`) is append-only: qoldiq = Σ qty per product.
Every write path locks the affected Ta'minot product rows first (FOR UPDATE, in a
stable order), so two omborchis cannot issue the same last pieces twice.
"""
from __future__ import annotations

import logging
import uuid
from collections.abc import Iterable
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.settings_store import as_bool, as_chat_ids, get_values, read_values
from app.models.finance import ExchangeRate
from app.models.ombor import OmborMovement
from app.models.taminot import TaminotProduct

logger = logging.getLogger(__name__)

KEY_STARTED = "OMBOR_STARTED_AT"
KEY_ALERTS = "OMBOR_ALERTS_ENABLED"
KEY_PENDING = "OMBOR_PENDING_LOADS"
KEY_ISSUE_LIMIT = "OMBOR_ALERT_ISSUE_UZS"
DEFAULT_ISSUE_LIMIT_UZS = Decimal("5000000")
QTY = Decimal("0.001")


def today() -> date:
    try:
        return datetime.now(ZoneInfo(settings.TIMEZONE)).date()
    except Exception:  # noqa: BLE001 — a bad TZ setting must not break the page
        return date.today()


def fmt_qty(v) -> str:
    d = Decimal(str(v or 0)).quantize(QTY).normalize()
    return format(d, "f")


def fmt_money(v, currency: str = "UZS") -> str:
    n = Decimal(str(v or 0))
    if currency == "USD":
        return f"${n:,.2f}"
    return f"{n:,.0f}".replace(",", " ") + " so'm"


# ---------------------------------------------------------------------------
# Go-live
# ---------------------------------------------------------------------------
async def started_at(db: AsyncSession) -> Optional[datetime]:
    """When the module went live (written by migration 20261202_01). None = not live:
    Ta'minot keeps its old stock arithmetic (and its tests) untouched."""
    raw = (await get_values(db, KEY_STARTED))[KEY_STARTED]
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.strip())
    except ValueError:
        logger.error("OMBOR_STARTED_AT noto'g'ri formatda: %r", raw)
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


async def pending_enabled(db: AsyncSession) -> bool:
    """Do Ta'minot-qarzlari purchases become «pending loads» for the omborchi?
    Off by default (user, 2026-12-02): there is no separate ta'minotchi — goods are
    entered directly as one kirim; the debt menu is money only."""
    return as_bool((await get_values(db, KEY_PENDING))[KEY_PENDING], default=False)


# ---------------------------------------------------------------------------
# Stock
# ---------------------------------------------------------------------------
async def stock_map(
    db: AsyncSession, product_ids: Optional[Iterable[uuid.UUID]] = None,
) -> dict[uuid.UUID, dict]:
    """product_id -> {"qty": Decimal, "moves": int, "last_at": datetime}."""
    q = select(
        OmborMovement.product_id,
        func.coalesce(func.sum(OmborMovement.qty), 0).label("qty"),
        func.count(OmborMovement.id).label("moves"),
        func.max(OmborMovement.created_at).label("last_at"),
    ).group_by(OmborMovement.product_id)
    if product_ids is not None:
        ids = list(product_ids)
        if not ids:
            return {}
        q = q.where(OmborMovement.product_id.in_(ids))
    rows = (await db.execute(q)).all()
    return {
        r.product_id: {"qty": Decimal(r.qty), "moves": int(r.moves), "last_at": r.last_at}
        for r in rows
    }


async def stock_of(db: AsyncSession, product_id: uuid.UUID) -> Decimal:
    return (await stock_map(db, [product_id])).get(product_id, {}).get("qty", Decimal("0"))


async def lock_products(db: AsyncSession, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, TaminotProduct]:
    """Row-lock the products (stable order → no deadlocks) and return them."""
    uniq = sorted(set(ids), key=str)
    if not uniq:
        return {}
    rows = (await db.execute(
        select(TaminotProduct)
        .where(TaminotProduct.id.in_(uniq))
        .order_by(TaminotProduct.id)
        .with_for_update()
    )).scalars().all()
    return {p.id: p for p in rows}


def movement(
    *, product_id: uuid.UUID, qty: Decimal, kind: str, doc_type: str,
    doc_id: Optional[uuid.UUID], line_id: Optional[uuid.UUID], occurred_on: date,
    unit_price: Decimal, currency: str, employee_id: Optional[uuid.UUID],
    user_id: Optional[uuid.UUID],
) -> OmborMovement:
    return OmborMovement(
        id=uuid.uuid4(), product_id=product_id, qty=qty, kind=kind, doc_type=doc_type,
        doc_id=doc_id, line_id=line_id, occurred_on=occurred_on,
        unit_price=unit_price or Decimal("0"), currency=currency or "UZS",
        employee_id=employee_id, created_by_id=user_id,
    )


async def usd_rate(db: AsyncSession) -> Decimal:
    rate = (await db.execute(
        select(ExchangeRate.usd_to_uzs).order_by(ExchangeRate.date.desc()).limit(1)
    )).scalar_one_or_none()
    return Decimal(rate) if rate else Decimal("12700")


def to_uzs(amount: Decimal, currency: str, rate: Decimal) -> Decimal:
    return amount * rate if currency == "USD" else amount


async def issue_alert_limit(db: AsyncSession) -> Decimal:
    raw = (await get_values(db, KEY_ISSUE_LIMIT))[KEY_ISSUE_LIMIT]
    try:
        v = Decimal(str(raw).replace(" ", "")) if raw else DEFAULT_ISSUE_LIMIT_UZS
        return v if v > 0 else DEFAULT_ISSUE_LIMIT_UZS
    except Exception:  # noqa: BLE001
        return DEFAULT_ISSUE_LIMIT_UZS


# ---------------------------------------------------------------------------
# Telegram alerts (best effort — never break the request)
# ---------------------------------------------------------------------------
async def send_alert(text: str) -> None:
    """Send to «ERP Telegram boti → Hisobot oluvchilar». Runs as a background task
    after the response, with its own DB session."""
    try:
        vals = await read_values("ERP_BOT_TOKEN", "ERP_BOT_ADMIN_CHAT_IDS", KEY_ALERTS)
        if not as_bool(vals[KEY_ALERTS], default=True):
            return
        token = (vals["ERP_BOT_TOKEN"] or "").strip()
        chats = as_chat_ids(vals["ERP_BOT_ADMIN_CHAT_IDS"])
        if not token or not chats:
            return
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        async with httpx.AsyncClient(timeout=10) as client:
            for chat_id in chats:
                try:
                    await client.post(url, json={
                        "chat_id": chat_id, "text": text[:4000], "parse_mode": "HTML",
                        "disable_web_page_preview": True,
                    })
                except httpx.HTTPError as e:
                    logger.warning("Ombor ogohlantirishi yuborilmadi (%s): %s", chat_id, e)
    except Exception:  # noqa: BLE001
        logger.exception("Ombor ogohlantirishi xatosi")


def esc(s: Optional[str]) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
