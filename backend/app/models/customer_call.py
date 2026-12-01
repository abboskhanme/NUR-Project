"""Mijozlar bilan bog'lanish — follow-up call log for every sold boiler.

The list of rows is NOT stored: it is read live from sales (order_items of main
products in non-rejected orders). One sold boiler = one row, so an order with two
boilers gives rows unit_no=1 and unit_no=2. A `CustomerCall` record is created only
when a caller writes a result for that row; a row without a record counts as
"not called".

The record is keyed by (order_id, unit_no) — NOT by order_item_id — because editing
an order's items deletes and re-creates them, which would wipe call results.
"""
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    CheckConstraint, DateTime, ForeignKey, Integer, Numeric, SmallInteger, String, Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

# Call status
CALL_STATUSES = (
    "not_called",  # Qo'ng'iroq qilinmagan
    "called",      # Qo'ng'iroq qilindi (gaplashildi)
    "no_answer",   # Ko'tarmadi
    "callback",    # Qayta qo'ng'iroq qilish kerak
)

# Where the customer heard about us
CALL_SOURCES = (
    "instagram",
    "youtube",
    "telegram",
    "referral",   # Tanish-tavsiya
    "other",      # Boshqa
    "unknown",    # Esida yo'q
)

# Coal consumption is entered per day or per month (kg)
COAL_PERIODS = ("day", "month")


class CustomerCall(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "customer_calls"
    __table_args__ = (
        UniqueConstraint("order_id", "unit_no", name="uq_customer_calls_order_unit"),
        CheckConstraint("rating IS NULL OR (rating BETWEEN 1 AND 5)",
                        name="ck_customer_calls_rating"),
        CheckConstraint("unit_no >= 1", name="ck_customer_calls_unit_no"),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    # Which boiler of the order (1..number of main-product pieces)
    unit_no: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)

    status: Mapped[str] = mapped_column(
        String(20), default="not_called", server_default="not_called", nullable=False, index=True
    )
    source: Mapped[Optional[str]] = mapped_column(String(20), index=True)
    rating: Mapped[Optional[int]] = mapped_column(SmallInteger)

    # Coal consumption: amount in kg per `coal_period` (day / month) + free note
    coal_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2))
    coal_period: Mapped[Optional[str]] = mapped_column(String(10))
    coal_note: Mapped[Optional[str]] = mapped_column(Text)

    note: Mapped[Optional[str]] = mapped_column(Text)

    # Stamped automatically when a call result is saved
    called_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    called_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
