"""Kirim-chiqim (ombor nazorati) — every unit that enters or leaves the warehouse.

See docs/SPEC.md. Items are Ta'minot products (`taminot_products`); this module
adds signed documents and an append-only ledger on top of them:

  - OmborReceipt / OmborReceiptLine — Kirim: a load counted and confirmed by the
    omborchi (usually a Ta'minot purchase = "pending load"), or a return/other.
  - OmborIssue / OmborIssueLine     — Chiqim: parts handed to a named employee.
  - OmborCount / OmborCountLine     — Inventarizatsiya: physical count vs system.
  - OmborMovement                   — LEDGER. Never updated or deleted:
                                          qoldiq(product) = Σ qty
  - OmborAttachment                 — nakladnoy / photo of a document.
  - OmborNormLink                   — costing material → Ta'minot product, for the
                                      "norma vs fakt" report.

Confirmed documents are immutable. A mistake is undone only by a storno
(status=cancelled + reversing movements, reason required); the original stays.
"""
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    BigInteger, CheckConstraint, Date, DateTime, ForeignKey, Identity, Integer, LargeBinary,
    Numeric, String, Text, func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

RECEIPT_SOURCES = ("supplier", "return", "other")
ISSUE_PURPOSES = ("production", "service", "order", "other")
DOC_STATUSES = ("confirmed", "cancelled")
COUNT_STATUSES = ("draft", "confirmed", "cancelled")
MOVEMENT_KINDS = ("opening", "receipt", "issue", "count", "cancel")
DOC_TYPES = ("opening", "receipt", "issue", "count")


def _user_fk() -> Mapped[Optional[uuid.UUID]]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


def _product_fk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("taminot_products.id", ondelete="RESTRICT"),
        nullable=False, index=True,
    )


class _CancelAudit:
    """Storno stamp shared by receipts, issues and counts."""
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    cancelled_by_id: Mapped[Optional[uuid.UUID]] = _user_fk()
    cancel_reason: Mapped[Optional[str]] = mapped_column(Text)


class OmborReceipt(UUIDPrimaryKeyMixin, TimestampMixin, _CancelAudit, Base):
    __tablename__ = "ombor_receipts"

    number: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True, nullable=False)
    doc_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    supplier_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("taminot_suppliers.id", ondelete="RESTRICT"), index=True
    )
    # Return from this employee (source=return)
    employee_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("employees.id", ondelete="RESTRICT"), index=True
    )
    delivered_by: Mapped[Optional[str]] = mapped_column(String(255))
    note: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(12), default="confirmed", server_default="confirmed", nullable=False, index=True
    )
    # Idempotency key from the form: a re-sent POST returns this document
    client_uuid: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), unique=True)
    created_by_id: Mapped[Optional[uuid.UUID]] = _user_fk()

    lines: Mapped[list["OmborReceiptLine"]] = relationship(
        back_populates="receipt", cascade="all, delete-orphan", order_by="OmborReceiptLine.sort_order",
    )


class OmborReceiptLine(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "ombor_receipt_lines"
    __table_args__ = (CheckConstraint("qty >= 0", name="ck_ombor_receipt_lines_qty"),)

    receipt_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ombor_receipts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[uuid.UUID] = _product_fk()
    # What Ta'minot said was bought (NULL = not from a purchase / extra item)
    expected_qty: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 3))
    # What the omborchi counted and accepted
    qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    # Optional weight of the whole line (e.g. metal counted in pieces, weighed in kg)
    weight_kg: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 3))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=0, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="UZS", nullable=False)
    # The Ta'minot purchase this line receives. Once per CONFIRMED receipt (checked
    # under row locks in the API); a storno releases it to be received again.
    taminot_tx_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("taminot_transactions.id", ondelete="RESTRICT"), index=True
    )
    note: Mapped[Optional[str]] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)

    receipt: Mapped["OmborReceipt"] = relationship(back_populates="lines")


class OmborIssue(UUIDPrimaryKeyMixin, TimestampMixin, _CancelAudit, Base):
    __tablename__ = "ombor_issues"

    number: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True, nullable=False)
    doc_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    # Who physically received the parts
    employee_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    purpose: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    service_ticket_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("service_tickets.id", ondelete="SET NULL"), index=True
    )
    order_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="SET NULL"), index=True
    )
    note: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(12), default="confirmed", server_default="confirmed", nullable=False, index=True
    )
    # Idempotency key from the form: a re-sent POST returns this document
    client_uuid: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), unique=True)
    created_by_id: Mapped[Optional[uuid.UUID]] = _user_fk()

    lines: Mapped[list["OmborIssueLine"]] = relationship(
        back_populates="issue", cascade="all, delete-orphan", order_by="OmborIssueLine.sort_order",
    )


class OmborIssueLine(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "ombor_issue_lines"
    __table_args__ = (CheckConstraint("qty > 0", name="ck_ombor_issue_lines_qty"),)

    issue_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ombor_issues.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[uuid.UUID] = _product_fk()
    qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=0, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="UZS", nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)

    issue: Mapped["OmborIssue"] = relationship(back_populates="lines")


class OmborCount(UUIDPrimaryKeyMixin, TimestampMixin, _CancelAudit, Base):
    __tablename__ = "ombor_counts"

    number: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True, nullable=False)
    count_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    scope: Mapped[Optional[str]] = mapped_column(String(10))
    # Shortage is attributed to this person
    responsible_employee_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("employees.id", ondelete="RESTRICT"), index=True
    )
    note: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(12), default="draft", server_default="draft", nullable=False, index=True
    )
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    confirmed_by_id: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_by_id: Mapped[Optional[uuid.UUID]] = _user_fk()

    lines: Mapped[list["OmborCountLine"]] = relationship(
        back_populates="count", cascade="all, delete-orphan", order_by="OmborCountLine.sort_order",
    )


class OmborCountLine(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "ombor_count_lines"
    __table_args__ = (
        CheckConstraint("counted_qty IS NULL OR counted_qty >= 0", name="ck_ombor_count_lines_counted"),
    )

    count_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ombor_counts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[uuid.UUID] = _product_fk()
    # Re-snapshotted at confirm time (stock may move while people count)
    system_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=0, nullable=False)
    counted_qty: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 3))
    diff: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=0, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=0, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="UZS", nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)

    count: Mapped["OmborCount"] = relationship(back_populates="lines")


class OmborMovement(UUIDPrimaryKeyMixin, Base):
    """Append-only ledger row. qoldiq = Σ qty per product. Never UPDATE / DELETE."""
    __tablename__ = "ombor_movements"

    product_id: Mapped[uuid.UUID] = _product_fk()
    qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    kind: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    doc_type: Mapped[str] = mapped_column(String(12), nullable=False)
    doc_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), index=True)
    line_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True))
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=0, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="UZS", nullable=False)
    # Employee involved (issue: receiver, return: giver, count: responsible)
    employee_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("employees.id", ondelete="SET NULL"), index=True
    )
    created_by_id: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )


class OmborAttachment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "ombor_attachments"

    owner_type: Mapped[str] = mapped_column(String(12), nullable=False)  # receipt|issue|count
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    # Photo of one product line of the document (NULL = the whole document)
    line_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    # Files live on disk (UPLOAD_DIR/<storage_key>) — videos are too big for the DB.
    # `data` is only for rows written before 20261202_02.
    storage_key: Mapped[Optional[str]] = mapped_column(String(255))
    data: Mapped[Optional[bytes]] = mapped_column(LargeBinary)
    uploaded_by_id: Mapped[Optional[uuid.UUID]] = _user_fk()


class OmborNormLink(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Costing material ↔ Ta'minot product. `factor` converts recipe units into
    product units (recipe says 2 kg, product is counted in list → factor)."""
    __tablename__ = "ombor_norm_links"
    __table_args__ = (CheckConstraint("factor > 0", name="ck_ombor_norm_links_factor"),)

    material_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("costing_materials.id", ondelete="CASCADE"),
        unique=True, nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("taminot_products.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    factor: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=1, server_default="1", nullable=False)
    created_by_id: Mapped[Optional[uuid.UUID]] = _user_fk()


class OmborProductPhoto(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Catalog photo of a Ta'minot product — shown in pickers so the omborchi
    recognises the part by sight. One per product, file on disk."""
    __tablename__ = "ombor_product_photos"

    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("taminot_products.id", ondelete="CASCADE"),
        unique=True, nullable=False,
    )
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False)
    uploaded_by_id: Mapped[Optional[uuid.UUID]] = _user_fk()
