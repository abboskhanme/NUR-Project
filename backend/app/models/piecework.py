"""Ishbay / KPI — workers are paid per piece of work they did.

  - PieceRate  — a kind of work and its price for one piece ("Obshivka" — 30 000).
                 Never deleted, only archived, so old entries keep their name.
  - PieceWork  — one line of the daily log: who, which work, how many, on which day.
                 `unit_price` is copied from the rate when the line is written, so a
                 later price change does not rewrite past days.

This is a standalone tally: it does NOT touch HR salary calculations (user decision
2026-11-23 — "hozircha oylikka ta'sir qilmasin").
"""
import uuid
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy import Date, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class PieceRate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "piece_rates"

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    # Which product the work belongs to (free text: "Kotyol", "Bunker", ...)
    product_label: Mapped[Optional[str]] = mapped_column(String(50))
    # Employee group the work is for: assembly (yig'uv) / production / office
    department_type: Mapped[str] = mapped_column(
        String(20), default="assembly", server_default="assembly", nullable=False
    )
    price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    # active / archived
    status: Mapped[str] = mapped_column(
        String(10), default="active", server_default="active", nullable=False, index=True
    )
    created_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class PieceWork(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "piece_work_entries"

    work_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    rate_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("piece_rates.id", ondelete="RESTRICT"),
        nullable=False, index=True,
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    # Price of one piece at the moment of writing (copied from the rate)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    # Optional boiler ID the work was done on (production_records.unit_code)
    unit_code: Mapped[Optional[str]] = mapped_column(String(50))
    notes: Mapped[Optional[str]] = mapped_column(Text)
    # active / void (wrong line — cancelled, stays in history)
    status: Mapped[str] = mapped_column(
        String(10), default="active", server_default="active", nullable=False, index=True
    )
    created_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
