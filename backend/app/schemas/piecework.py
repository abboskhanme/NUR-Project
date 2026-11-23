"""Ishbay / KPI Pydantic schemas."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.schemas.common import ORMBase

Department = Literal["assembly", "production", "office"]


class KpiEmployee(BaseModel):
    id: uuid.UUID
    full_name: str
    department_type: str


class PieceRateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    product_label: Optional[str] = Field(None, max_length=50)
    department_type: Department = "assembly"
    price: Decimal = Field(..., gt=0)


class PieceRateUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    product_label: Optional[str] = Field(None, max_length=50)
    department_type: Optional[Department] = None
    price: Optional[Decimal] = Field(None, gt=0)
    status: Optional[Literal["active", "archived"]] = None


class PieceRateOut(ORMBase):
    id: uuid.UUID
    name: str
    product_label: Optional[str] = None
    department_type: str
    price: Decimal
    status: str
    updated_at: datetime


class PieceWorkIn(BaseModel):
    work_date: date
    employee_id: uuid.UUID
    rate_id: uuid.UUID
    quantity: int = Field(..., ge=1, le=10000)
    unit_code: Optional[str] = Field(None, max_length=50)
    notes: Optional[str] = None


class PieceWorkOut(BaseModel):
    id: uuid.UUID
    work_date: date
    employee_id: uuid.UUID
    employee_name: str
    department_type: str
    rate_id: uuid.UUID
    rate_name: str
    quantity: int
    unit_price: Decimal
    amount: Decimal
    unit_code: Optional[str] = None
    notes: Optional[str] = None
    created_by_name: Optional[str] = None
    created_at: datetime


class KpiWorkItem(BaseModel):
    rate_id: uuid.UUID
    rate_name: str
    quantity: int
    amount: Decimal


class KpiEmployeeRow(BaseModel):
    employee_id: uuid.UUID
    full_name: str
    department_type: str
    work_days: int
    quantity: int
    amount: Decimal
    items: list[KpiWorkItem]


class KpiSummary(BaseModel):
    date_from: date
    date_to: date
    employees: list[KpiEmployeeRow]
    total_quantity: int
    total_amount: Decimal
