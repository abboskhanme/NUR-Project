"""Kirim-chiqim (ombor nazorati) Pydantic schemas."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, Field

ReceiptSource = Literal["supplier", "return", "other"]
IssuePurpose = Literal["production", "service", "order", "other"]
OwnerType = Literal["receipt", "issue", "count"]
StockStatus = Literal["none", "ok", "low", "out"]


# ---------------------------------------------------------------------------
# Stock
# ---------------------------------------------------------------------------
class StockRow(BaseModel):
    product_id: uuid.UUID
    name: str
    unit: str
    scope: str
    supplier_id: uuid.UUID
    supplier_name: Optional[str] = None
    qty: float
    min_qty: float
    unit_price: float
    currency: str
    value: float
    status: StockStatus
    moves: int
    last_move_at: Optional[datetime] = None
    archived: bool = False
    photo_v: Optional[str] = None    # photo version (cache-buster); None = no photo


class CurrencyAmount(BaseModel):
    currency: str
    amount: float


class OmborSummary(BaseModel):
    live: bool
    pending_enabled: bool = False             # Ta'minot purchases → pending loads (off by default)
    started_at: Optional[datetime] = None
    products: int
    low: int
    out: int
    stock_value: list[CurrencyAmount]
    pending_loads: int
    pending_old: int                    # pending for more than 2 days
    receipts_today: int
    issues_today: int
    draft_counts: int


# ---------------------------------------------------------------------------
# Pending loads (Ta'minot purchases not yet counted by the omborchi)
# ---------------------------------------------------------------------------
class PendingLine(BaseModel):
    taminot_tx_id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    unit: str
    qty: float
    unit_price: float
    currency: str
    note: Optional[str] = None


class PendingLoad(BaseModel):
    key: str
    supplier_id: uuid.UUID
    supplier_name: str
    scope: str
    created_at: datetime
    created_by_name: Optional[str] = None
    lines: list[PendingLine]


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------
class ReceiptLineIn(BaseModel):
    product_id: uuid.UUID
    qty: Decimal = Field(..., ge=0, le=10_000_000)
    weight_kg: Optional[Decimal] = Field(None, ge=0, le=10_000_000)
    taminot_tx_id: Optional[uuid.UUID] = None
    note: Optional[str] = Field(None, max_length=500)


class ReceiptCreate(BaseModel):
    client_uuid: Optional[uuid.UUID] = None   # idempotency key (one per opened form)
    doc_date: Optional[date] = None           # IGNORED: a kirim is always dated today
    source: ReceiptSource
    supplier_id: Optional[uuid.UUID] = None   # IGNORED: each line's supplier is its product's
    employee_id: Optional[uuid.UUID] = None
    delivered_by: Optional[str] = Field(None, max_length=255)
    note: Optional[str] = Field(None, max_length=2000)
    lines: list[ReceiptLineIn] = Field(..., min_length=1, max_length=300)


class IssueLineIn(BaseModel):
    product_id: uuid.UUID
    qty: Decimal = Field(..., gt=0, le=10_000_000)
    note: Optional[str] = Field(None, max_length=500)


class IssueCreate(BaseModel):
    client_uuid: Optional[uuid.UUID] = None   # idempotency key (one per opened form)
    doc_date: Optional[date] = None
    employee_id: uuid.UUID
    purpose: IssuePurpose
    service_ticket_id: Optional[uuid.UUID] = None
    order_id: Optional[uuid.UUID] = None
    note: Optional[str] = Field(None, max_length=2000)
    lines: list[IssueLineIn] = Field(..., min_length=1, max_length=300)


class CancelIn(BaseModel):
    reason: str = Field(..., min_length=3, max_length=1000)


class CountCreate(BaseModel):
    count_date: Optional[date] = None
    scope: Optional[Literal["ichki", "tashqi"]] = None
    supplier_id: Optional[uuid.UUID] = None
    product_ids: Optional[list[uuid.UUID]] = Field(None, max_length=2000)
    responsible_employee_id: Optional[uuid.UUID] = None
    note: Optional[str] = Field(None, max_length=2000)


class CountLineIn(BaseModel):
    product_id: uuid.UUID
    counted_qty: Optional[Decimal] = Field(None, ge=0, le=10_000_000)
    note: Optional[str] = Field(None, max_length=500)


class CountUpdate(BaseModel):
    count_date: Optional[date] = None
    responsible_employee_id: Optional[uuid.UUID] = None
    note: Optional[str] = Field(None, max_length=2000)
    # Full replacement of the draft's lines when given — unless `merge`:
    # then only the given lines are updated/added and nothing is removed, so two
    # people counting different shelves never wipe each other's figures.
    lines: Optional[list[CountLineIn]] = Field(None, max_length=2000)
    merge: bool = False


class AttachmentOut(BaseModel):
    id: uuid.UUID
    line_id: Optional[uuid.UUID] = None
    filename: str
    content_type: str
    size_bytes: int
    created_at: datetime
    uploaded_by_name: Optional[str] = None


class DocLineOut(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    unit: str
    supplier_name: Optional[str] = None      # the product's supplier (lines may differ)
    qty: float                       # counted / issued / counted (count)
    expected_qty: Optional[float] = None   # receipt: from purchase; count: system qty
    diff: Optional[float] = None           # receipt: qty-expected; count: counted-system
    unit_price: float
    currency: str
    value: float
    taminot_tx_id: Optional[uuid.UUID] = None
    note: Optional[str] = None
    weight_kg: Optional[float] = None
    photo_v: Optional[str] = None            # product catalog photo
    attachments: list["AttachmentOut"] = []  # photos of THIS line


class DocOut(BaseModel):
    """Receipt, issue or count — one shape so the UI renders them alike."""
    id: uuid.UUID
    doc_type: OwnerType
    number: int
    code: str                        # K-000012 / C-000012 / INV-000012
    doc_date: date
    status: str
    source: Optional[str] = None     # receipt
    purpose: Optional[str] = None    # issue
    scope: Optional[str] = None      # count
    supplier_id: Optional[uuid.UUID] = None
    supplier_name: Optional[str] = None
    employee_id: Optional[uuid.UUID] = None
    employee_name: Optional[str] = None
    delivered_by: Optional[str] = None
    service_ticket_id: Optional[uuid.UUID] = None
    service_ticket_code: Optional[str] = None
    order_id: Optional[uuid.UUID] = None
    order_code: Optional[str] = None
    note: Optional[str] = None
    line_count: int
    totals: list[CurrencyAmount]
    shortage: list[CurrencyAmount] = []   # count: value of negative diffs
    has_discrepancy: bool = False
    attachment_count: int = 0
    created_at: datetime
    created_by_id: Optional[uuid.UUID] = None
    created_by_name: Optional[str] = None
    confirmed_at: Optional[datetime] = None
    confirmed_by_name: Optional[str] = None
    cancelled_at: Optional[datetime] = None
    cancelled_by_name: Optional[str] = None
    cancel_reason: Optional[str] = None
    lines: Optional[list[DocLineOut]] = None
    attachments: Optional[list[AttachmentOut]] = None


# ---------------------------------------------------------------------------
# Ledger + reports
# ---------------------------------------------------------------------------
class MovementOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    occurred_on: date
    product_id: uuid.UUID
    product_name: str
    unit: str
    qty: float
    balance: Optional[float] = None  # running balance (only when one product is filtered)
    kind: str
    doc_type: str
    doc_id: Optional[uuid.UUID] = None
    doc_code: Optional[str] = None
    unit_price: float
    currency: str
    value: float
    employee_name: Optional[str] = None
    created_by_name: Optional[str] = None


class EmployeeProductRow(BaseModel):
    product_id: uuid.UUID
    product_name: str
    unit: str
    issued: float
    returned: float
    net: float
    currency: str
    value: float


class EmployeeReportRow(BaseModel):
    employee_id: uuid.UUID
    employee_name: str
    position: Optional[str] = None
    issue_docs: int
    totals: list[CurrencyAmount]
    products: list[EmployeeProductRow]


class NormRow(BaseModel):
    product_id: uuid.UUID
    product_name: str
    unit: str
    expected: float
    issued: float
    diff: float                      # issued - expected (positive = overuse)
    diff_pct: Optional[float] = None
    currency: str
    diff_value: float


class NormUnmatched(BaseModel):
    model: Optional[str] = None
    kvm: Optional[int] = None
    count: int


class NormUnlinked(BaseModel):
    material_id: uuid.UUID
    material_name: str
    expected_qty: float
    unit: Optional[str] = None


class NormReport(BaseModel):
    date_from: date
    date_to: date
    produced: int
    matched: int
    rows: list[NormRow]
    unmatched_production: list[NormUnmatched]
    unlinked_materials: list[NormUnlinked]
    issued_unplanned: list[NormRow]  # production issues of products no recipe needs


class ShortageRow(BaseModel):
    count_id: uuid.UUID
    count_code: str
    count_date: date
    responsible_name: Optional[str] = None
    product_id: uuid.UUID
    product_name: str
    unit: str
    system_qty: float
    counted_qty: float
    diff: float
    currency: str
    value: float


class ShortageByPerson(BaseModel):
    responsible_name: str
    totals: list[CurrencyAmount]
    surplus: list[CurrencyAmount]


class ShortageReport(BaseModel):
    rows: list[ShortageRow]
    by_person: list[ShortageByPerson]


class ReconcileRow(BaseModel):
    product_id: uuid.UUID
    product_name: str
    supplier_name: Optional[str] = None
    unit: str
    purchased: float                 # Ta'minot said it was bought
    received: float                  # omborchi counted (for those purchases)
    pending: float                   # not yet counted
    missing: float                   # purchased - received - pending (>0 = came short)
    extra: float                     # received without a purchase (supplier source)
    currency: str
    missing_value: float


class ReconcileReport(BaseModel):
    rows: list[ReconcileRow]
    pending_old: list[PendingLoad]


class TurnoverRow(BaseModel):
    """Aylanma (oborotka): one product over the period."""
    product_id: uuid.UUID
    name: str
    unit: str
    scope: str
    supplier_name: Optional[str] = None
    currency: str
    unit_price: float
    opening: float                   # qoldiq at the start of the period
    receipt: float                   # kirim (net of storno)
    issue: float                     # chiqim (net of storno), positive number
    adjust: float                    # inventarizatsiya difference (signed)
    closing: float                   # opening + receipt − issue + adjust
    receipt_value: float
    issue_value: float
    adjust_value: float
    closing_value: float


class TurnoverReport(BaseModel):
    date_from: date
    date_to: date
    rows: list[TurnoverRow]
    receipt_total: list[CurrencyAmount]
    issue_total: list[CurrencyAmount]
    adjust_total: list[CurrencyAmount]
    closing_total: list[CurrencyAmount]


class NormLinkRow(BaseModel):
    material_id: uuid.UUID
    material_name: str
    material_unit: Optional[str] = None
    used_in_recipes: int
    product_id: Optional[uuid.UUID] = None
    product_name: Optional[str] = None
    product_unit: Optional[str] = None
    factor: float = 1


class NormLinkIn(BaseModel):
    product_id: Optional[uuid.UUID] = None  # None = unlink
    factor: Decimal = Field(Decimal("1"), gt=0, le=1_000_000)


class LookupItem(BaseModel):
    id: uuid.UUID
    label: str
    hint: Optional[str] = None


class ProductCreate(BaseModel):
    """New catalog item added by the omborchi while receiving a load."""
    supplier_id: uuid.UUID
    name: str = Field(..., min_length=2, max_length=255)
    unit: str = Field("dona", min_length=1, max_length=20)
    unit_price: Decimal = Field(Decimal("0"), ge=0, le=10_000_000_000)
    currency: Literal["UZS", "USD"] = "UZS"
    min_qty: Decimal = Field(Decimal("0"), ge=0, le=10_000_000)
    note: Optional[str] = Field(None, max_length=1000)
