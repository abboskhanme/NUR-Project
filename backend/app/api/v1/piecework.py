"""Ishbay / KPI — daily piece-work log of workers and its per-employee tally.

Mounted under /production/kpi and guarded by the `production` module, so the same
people who keep the production log keep this one. Standalone: nothing here feeds
HR salary calculations.
"""
import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import CurrentUser
from app.core.permissions import module_guard, require_permission
from app.db.session import get_db
from app.models.hr import Employee
from app.models.piecework import PieceRate, PieceWork
from app.models.user import User
from app.schemas.piecework import (
    KpiEmployee,
    KpiEmployeeRow,
    KpiSummary,
    KpiWorkItem,
    PieceRateIn,
    PieceRateOut,
    PieceRateUpdate,
    PieceWorkIn,
    PieceWorkOut,
)

router = APIRouter(dependencies=[Depends(module_guard("production"))])

DeptFilter = Optional[Literal["assembly", "production", "office", "all"]]


def _dept_clause(department: DeptFilter):
    """Employee.department_type filter; NULL counts as 'production' (HR default)."""
    if not department or department == "all":
        return None
    col = func.coalesce(Employee.department_type, "production")
    return col == department


# --------------------------------------------------------------------------- #
# Employees to pick from (production users may not have HR access)
# --------------------------------------------------------------------------- #
@router.get("/employees", response_model=list[KpiEmployee])
async def kpi_employees(db: Annotated[AsyncSession, Depends(get_db)], _: CurrentUser,
                        department: DeptFilter = None):
    q = select(Employee).where(Employee.status == "active").order_by(Employee.full_name)
    clause = _dept_clause(department)
    if clause is not None:
        q = q.where(clause)
    rows = (await db.execute(q)).scalars().all()
    return [KpiEmployee(id=e.id, full_name=e.full_name,
                        department_type=e.department_type or "production") for e in rows]


# --------------------------------------------------------------------------- #
# Rates (kinds of work and their price)
# --------------------------------------------------------------------------- #
@router.get("/rates", response_model=list[PieceRateOut])
async def list_rates(db: Annotated[AsyncSession, Depends(get_db)], _: CurrentUser,
                     include_archived: bool = False):
    q = select(PieceRate).order_by(PieceRate.status, PieceRate.department_type, PieceRate.name)
    if not include_archived:
        q = q.where(PieceRate.status == "active")
    return [PieceRateOut.model_validate(r) for r in (await db.execute(q)).scalars().all()]


@router.post("/rates", response_model=PieceRateOut, status_code=201,
             dependencies=[Depends(require_permission("production:write"))])
async def create_rate(payload: PieceRateIn, user: CurrentUser,
                      db: Annotated[AsyncSession, Depends(get_db)]):
    rate = PieceRate(
        name=payload.name.strip(),
        product_label=(payload.product_label or "").strip() or None,
        department_type=payload.department_type,
        price=payload.price,
        created_by_id=user.id,
    )
    db.add(rate)
    await db.commit()
    await db.refresh(rate)
    return PieceRateOut.model_validate(rate)


@router.patch("/rates/{rate_id}", response_model=PieceRateOut,
              dependencies=[Depends(require_permission("production:write"))])
async def update_rate(rate_id: uuid.UUID, payload: PieceRateUpdate, _: CurrentUser,
                      db: Annotated[AsyncSession, Depends(get_db)]):
    rate = (await db.execute(select(PieceRate).where(PieceRate.id == rate_id))).scalar_one_or_none()
    if not rate:
        raise HTTPException(404, "Ish turi topilmadi")
    data = payload.model_dump(exclude_unset=True)
    if "name" in data and data["name"] is not None:
        rate.name = data["name"].strip()
    if "product_label" in data:
        rate.product_label = (data["product_label"] or "").strip() or None
    for key in ("department_type", "price", "status"):
        if data.get(key) is not None:
            setattr(rate, key, data[key])
    # Past entries keep their own unit_price — a new price applies to new lines only.
    await db.commit()
    await db.refresh(rate)
    return PieceRateOut.model_validate(rate)


# --------------------------------------------------------------------------- #
# Daily log
# --------------------------------------------------------------------------- #
def _entries_query(date_from: Optional[date], date_to: Optional[date], department: DeptFilter):
    q = (
        select(PieceWork, Employee.full_name, Employee.department_type,
               PieceRate.name, User.full_name)
        .join(Employee, Employee.id == PieceWork.employee_id)
        .join(PieceRate, PieceRate.id == PieceWork.rate_id)
        .outerjoin(User, User.id == PieceWork.created_by_id)
        .where(PieceWork.status == "active")
    )
    if date_from:
        q = q.where(PieceWork.work_date >= date_from)
    if date_to:
        q = q.where(PieceWork.work_date <= date_to)
    clause = _dept_clause(department)
    if clause is not None:
        q = q.where(clause)
    return q


def _entry_out(w: PieceWork, emp_name: str, dept: Optional[str], rate_name: str,
               by: Optional[str]) -> PieceWorkOut:
    return PieceWorkOut(
        id=w.id, work_date=w.work_date, employee_id=w.employee_id, employee_name=emp_name,
        department_type=dept or "production", rate_id=w.rate_id, rate_name=rate_name,
        quantity=w.quantity, unit_price=w.unit_price, amount=w.amount,
        unit_code=w.unit_code, notes=w.notes, created_by_name=by, created_at=w.created_at,
    )


@router.get("/entries", response_model=list[PieceWorkOut])
async def list_entries(db: Annotated[AsyncSession, Depends(get_db)], _: CurrentUser,
                       date_from: Optional[date] = None, date_to: Optional[date] = None,
                       department: DeptFilter = None,
                       limit: int = Query(1000, ge=1, le=5000)):
    q = _entries_query(date_from, date_to, department) \
        .order_by(PieceWork.work_date.desc(), PieceWork.created_at).limit(limit)
    return [_entry_out(*row) for row in (await db.execute(q)).all()]


@router.post("/entries", response_model=PieceWorkOut, status_code=201,
             dependencies=[Depends(require_permission("production:write"))])
async def create_entry(payload: PieceWorkIn, user: CurrentUser,
                       db: Annotated[AsyncSession, Depends(get_db)]):
    emp = (await db.execute(
        select(Employee).where(Employee.id == payload.employee_id))).scalar_one_or_none()
    if not emp or emp.status != "active":
        raise HTTPException(400, "Xodim topilmadi yoki ishlamayapti")
    rate = (await db.execute(
        select(PieceRate).where(PieceRate.id == payload.rate_id))).scalar_one_or_none()
    if not rate or rate.status != "active":
        raise HTTPException(400, "Ish turi topilmadi yoki arxivda")

    price = Decimal(rate.price)
    w = PieceWork(
        work_date=payload.work_date,
        employee_id=emp.id,
        rate_id=rate.id,
        quantity=payload.quantity,
        unit_price=price,
        amount=price * payload.quantity,
        unit_code=(payload.unit_code or "").strip() or None,
        notes=(payload.notes or "").strip() or None,
        created_by_id=user.id,
    )
    db.add(w)
    await db.commit()
    await db.refresh(w)
    return _entry_out(w, emp.full_name, emp.department_type, rate.name, user.full_name)


@router.delete("/entries/{entry_id}", status_code=204,
               dependencies=[Depends(require_permission("production:delete"))])
async def void_entry(entry_id: uuid.UUID, _: CurrentUser,
                     db: Annotated[AsyncSession, Depends(get_db)]):
    """Soft delete — the line stays in the table as 'void' and drops out of every total."""
    w = (await db.execute(select(PieceWork).where(PieceWork.id == entry_id))).scalar_one_or_none()
    if not w:
        raise HTTPException(404, "Yozuv topilmadi")
    if w.status != "void":
        w.status = "void"
        await db.commit()


# --------------------------------------------------------------------------- #
# Per-employee tally for a period (the "Oylik KPI" view)
# --------------------------------------------------------------------------- #
@router.get("/summary", response_model=KpiSummary)
async def kpi_summary(db: Annotated[AsyncSession, Depends(get_db)], _: CurrentUser,
                      date_from: date, date_to: date, department: DeptFilter = None):
    if date_from > date_to:
        raise HTTPException(422, "Sana oralig'i noto'g'ri")
    rows = (await db.execute(_entries_query(date_from, date_to, department))).all()

    by_emp: dict[uuid.UUID, dict] = {}
    for w, emp_name, dept, rate_name, _by in rows:
        e = by_emp.setdefault(w.employee_id, {
            "full_name": emp_name, "dept": dept or "production",
            "days": set(), "qty": 0, "amount": Decimal(0), "items": {},
        })
        e["days"].add(w.work_date)
        e["qty"] += w.quantity
        e["amount"] += Decimal(w.amount)
        it = e["items"].setdefault(w.rate_id, {"name": rate_name, "qty": 0, "amount": Decimal(0)})
        it["qty"] += w.quantity
        it["amount"] += Decimal(w.amount)

    employees = [
        KpiEmployeeRow(
            employee_id=eid, full_name=e["full_name"], department_type=e["dept"],
            work_days=len(e["days"]), quantity=e["qty"], amount=e["amount"],
            items=sorted(
                (KpiWorkItem(rate_id=rid, rate_name=i["name"], quantity=i["qty"], amount=i["amount"])
                 for rid, i in e["items"].items()),
                key=lambda x: x.amount, reverse=True),
        )
        for eid, e in by_emp.items()
    ]
    employees.sort(key=lambda r: (-r.amount, r.full_name))
    return KpiSummary(
        date_from=date_from, date_to=date_to, employees=employees,
        total_quantity=sum(r.quantity for r in employees),
        total_amount=sum((r.amount for r in employees), Decimal(0)),
    )
