"""Mijozlar bilan bog'lanish (tahlil jadvali) Pydantic schemas."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, Field

CallStatus = Literal["not_called", "called", "no_answer", "callback"]
CallSource = Literal["instagram", "youtube", "telegram", "referral", "other", "unknown"]
CoalPeriod = Literal["day", "month"]


class CustomerCallIn(BaseModel):
    """Result of a call. The whole record is replaced by what is sent."""
    status: CallStatus
    source: Optional[CallSource] = None
    rating: Optional[int] = Field(None, ge=1, le=5)
    coal_amount: Optional[Decimal] = Field(None, ge=0, le=100000)
    coal_period: Optional[CoalPeriod] = None
    coal_note: Optional[str] = Field(None, max_length=1000)
    note: Optional[str] = Field(None, max_length=2000)


class CustomerCallRow(BaseModel):
    """One sold boiler (N-th main-product piece of an order) with its call result."""
    key: str                         # "<order_id>:<unit_no>"
    order_id: uuid.UUID
    unit_no: int
    units_in_order: int              # boilers in this order
    order_code: str
    order_date: date
    delivered_at: Optional[date] = None
    order_status: str
    customer_id: uuid.UUID
    customer_name: str
    phone: Optional[str] = None
    phone2: Optional[str] = None
    region: Optional[str] = None
    address: Optional[str] = None
    product_name: str
    bunker_direction: Optional[str] = None
    unit_uid: Optional[str] = None

    status: CallStatus = "not_called"
    source: Optional[str] = None
    rating: Optional[int] = None
    coal_amount: Optional[Decimal] = None
    coal_period: Optional[str] = None
    coal_note: Optional[str] = None
    note: Optional[str] = None
    called_by_name: Optional[str] = None
    called_at: Optional[datetime] = None


class CountItem(BaseModel):
    key: str
    count: int


class CustomerCallSummary(BaseModel):
    total: int = 0
    called: int = 0                  # status = called
    not_called: int = 0              # no record or status = not_called
    no_answer: int = 0
    callback: int = 0
    rated: int = 0
    avg_rating: Optional[float] = None
    sources: list[CountItem] = []
    coal_reported: int = 0
    # Average coal per day / per month (kg), month entries converted with 30 days
    avg_coal_per_day: Optional[float] = None
    avg_coal_per_month: Optional[float] = None


class CustomerCallList(BaseModel):
    date_from: date
    date_to: date
    items: list[CustomerCallRow]
    summary: CustomerCallSummary
