"""Ishbay / KPI — /production/kpi/*.

Guarantees:
  - RBAC: read needs any production permission, writing needs production:write,
    voiding needs production:delete.
  - An entry copies the rate's price; a later price change leaves past entries alone.
  - Voided entries drop out of the list and the summary.
  - The summary groups by employee and filters by department and period.
  - HR salary is untouched by piece work (standalone tally).

Integration test — needs Postgres (TEST_DATABASE_URL).
"""
import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import requires_db

pytestmark = requires_db

API = "/api/v1/production/kpi"


def _session(db_engine):
    return async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)


async def _user(db_engine, permissions: list[str], *, name: str = "Menejer"):
    from app.models.user import Role, User

    async with _session(db_engine)() as db:
        role = Role(name=f"role-{uuid.uuid4().hex[:8]}", permissions={"permissions": permissions})
        db.add(role)
        await db.flush()
        user = User(phone=f"+9989{uuid.uuid4().int % 10**8:08d}", password_hash="x",
                    full_name=name, is_active=True, token_version=0)
        user.roles = [role]
        db.add(user)
        await db.commit()
        await db.refresh(user)
        return user


def _auth(client, user):
    from app.core.dependencies import get_current_user
    from app.main import app

    async def _override():
        return user

    app.dependency_overrides[get_current_user] = _override
    return client


async def _employees(db_engine):
    from app.models.hr import Employee

    async with _session(db_engine)() as db:
        a = Employee(full_name="Jasur", department_type="assembly", salary_type="kpi",
                     salary_amount=Decimal(0), hire_date=date(2026, 1, 1))
        b = Employee(full_name="Bobur", department_type="assembly", salary_type="kpi",
                     salary_amount=Decimal(0), hire_date=date(2026, 1, 1))
        p = Employee(full_name="Rustam", department_type="production", salary_type="daily",
                     salary_amount=Decimal(140_000), hire_date=date(2026, 1, 1))
        gone = Employee(full_name="Ketgan", department_type="assembly", status="terminated",
                        hire_date=date(2026, 1, 1))
        db.add_all([a, b, p, gone])
        await db.commit()
        return a, b, p, gone


async def test_requires_production_permission(client, db_engine):
    c = _auth(client, await _user(db_engine, ["orders:read"]))
    assert (await c.get(f"{API}/rates")).status_code == 403
    assert (await c.get(f"{API}/employees")).status_code == 403
    r = await c.post(f"{API}/rates", json={"name": "Obshivka", "price": 30000})
    assert r.status_code == 403


async def test_read_only_user_cannot_write_or_void(client, db_engine):
    c = _auth(client, await _user(db_engine, ["production:read"]))
    assert (await c.get(f"{API}/rates")).status_code == 200
    r = await c.post(f"{API}/rates", json={"name": "Obshivka", "price": 30000})
    assert r.status_code == 403
    assert (await c.delete(f"{API}/entries/{uuid.uuid4()}")).status_code == 403


async def test_entry_copies_price_and_survives_price_change(client, db_engine):
    a, *_ = await _employees(db_engine)
    c = _auth(client, await _user(db_engine, ["production:read", "production:write"]))

    rate = (await c.post(f"{API}/rates", json={
        "name": "Obshivka", "product_label": "Kotyol", "department_type": "assembly", "price": 30000,
    })).json()
    r = await c.post(f"{API}/entries", json={
        "work_date": "2026-11-20", "employee_id": str(a.id), "rate_id": rate["id"], "quantity": 3,
    })
    assert r.status_code == 201, r.text
    e = r.json()
    assert Decimal(e["unit_price"]) == 30000 and Decimal(e["amount"]) == 90000
    assert e["employee_name"] == "Jasur" and e["rate_name"] == "Obshivka"

    # Price goes up — the old line keeps 30 000, the new one uses 35 000
    assert (await c.patch(f"{API}/rates/{rate['id']}", json={"price": 35000})).status_code == 200
    await c.post(f"{API}/entries", json={
        "work_date": "2026-11-21", "employee_id": str(a.id), "rate_id": rate["id"], "quantity": 1,
    })
    rows = (await c.get(f"{API}/entries", params={"date_from": "2026-11-01",
                                                 "date_to": "2026-11-30"})).json()
    amounts = sorted(Decimal(x["amount"]) for x in rows)
    assert amounts == [Decimal(35000), Decimal(90000)]


async def test_rejects_archived_rate_and_inactive_employee(client, db_engine):
    a, _, _, gone = await _employees(db_engine)
    c = _auth(client, await _user(db_engine, ["production:read", "production:write"]))
    rate = (await c.post(f"{API}/rates", json={"name": "Bo'yash", "price": 10000})).json()

    r = await c.post(f"{API}/entries", json={
        "work_date": "2026-11-20", "employee_id": str(gone.id), "rate_id": rate["id"], "quantity": 1,
    })
    assert r.status_code == 400

    await c.patch(f"{API}/rates/{rate['id']}", json={"status": "archived"})
    r = await c.post(f"{API}/entries", json={
        "work_date": "2026-11-20", "employee_id": str(a.id), "rate_id": rate["id"], "quantity": 1,
    })
    assert r.status_code == 400
    # Archived rates are hidden by default, shown on request
    assert (await c.get(f"{API}/rates")).json() == []
    assert len((await c.get(f"{API}/rates", params={"include_archived": True})).json()) == 1

    # Quantity must be positive
    r = await c.post(f"{API}/entries", json={
        "work_date": "2026-11-20", "employee_id": str(a.id), "rate_id": rate["id"], "quantity": 0,
    })
    assert r.status_code == 422


async def test_summary_groups_filters_and_skips_void(client, db_engine):
    a, b, p, _ = await _employees(db_engine)
    c = _auth(client, await _user(
        db_engine, ["production:read", "production:write", "production:delete"]))
    obsh = (await c.post(f"{API}/rates", json={"name": "Obshivka", "price": 30000})).json()
    bun = (await c.post(f"{API}/rates", json={"name": "Bunker", "price": 25000})).json()
    tana = (await c.post(f"{API}/rates", json={
        "name": "Tana", "price": 40000, "department_type": "production"})).json()

    async def add(emp, rate, qty, day):
        r = await c.post(f"{API}/entries", json={
            "work_date": day, "employee_id": str(emp.id), "rate_id": rate["id"], "quantity": qty})
        assert r.status_code == 201, r.text
        return r.json()

    await add(a, obsh, 3, "2026-11-20")
    await add(a, obsh, 2, "2026-11-21")
    await add(a, bun, 1, "2026-11-21")
    await add(b, bun, 4, "2026-11-20")
    wrong = await add(b, obsh, 9, "2026-11-20")
    await add(p, tana, 2, "2026-11-20")
    await add(a, obsh, 5, "2026-10-31")  # previous month — outside the period

    assert (await c.delete(f"{API}/entries/{wrong['id']}")).status_code == 204

    s = (await c.get(f"{API}/summary", params={
        "date_from": "2026-11-01", "date_to": "2026-11-30", "department": "assembly"})).json()
    rows = {r["full_name"]: r for r in s["employees"]}
    assert set(rows) == {"Jasur", "Bobur"}
    assert rows["Jasur"]["work_days"] == 2
    assert rows["Jasur"]["quantity"] == 6
    assert Decimal(rows["Jasur"]["amount"]) == 3 * 30000 + 2 * 30000 + 25000
    assert Decimal(rows["Bobur"]["amount"]) == 100000  # voided Obshivka ×9 excluded
    assert s["employees"][0]["full_name"] == "Jasur"  # highest amount first
    assert Decimal(s["total_amount"]) == 175000 + 100000

    s_all = (await c.get(f"{API}/summary", params={
        "date_from": "2026-11-01", "date_to": "2026-11-30", "department": "all"})).json()
    assert {r["full_name"] for r in s_all["employees"]} == {"Jasur", "Bobur", "Rustam"}

    day = (await c.get(f"{API}/entries", params={
        "date_from": "2026-11-20", "date_to": "2026-11-20"})).json()
    assert wrong["id"] not in {x["id"] for x in day}

    emps = (await c.get(f"{API}/employees", params={"department": "assembly"})).json()
    assert {e["full_name"] for e in emps} == {"Jasur", "Bobur"}  # terminated hidden


async def test_hr_salary_is_not_affected(client, db_engine):
    from app.api.v1.hr import _month_aggregate
    from app.models.hr import Employee

    a, *_ = await _employees(db_engine)
    async with _session(db_engine)() as db:
        emp = await db.get(Employee, a.id)
        before = await _month_aggregate(db, emp, 2026, 11)

    c = _auth(client, await _user(db_engine, ["production:read", "production:write"]))
    rate = (await c.post(f"{API}/rates", json={"name": "Obshivka", "price": 30000})).json()
    await c.post(f"{API}/entries", json={
        "work_date": "2026-11-20", "employee_id": str(a.id), "rate_id": rate["id"], "quantity": 10})

    async with _session(db_engine)() as db:
        emp = await db.get(Employee, a.id)
        after = await _month_aggregate(db, emp, 2026, 11)
    assert before == after
