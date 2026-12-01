"""Mijozlar bilan bog'lanish — /customer-calls.

Guarantees:
  - RBAC: the list needs any customer_calls permission, saving needs
    customer_calls:write, Excel needs customer_calls:export.
  - Rows come from sales: one row per sold boiler piece (quantity 2 → 2 rows);
    additional products, rejected orders and orders outside the period are left out.
  - Results are keyed by (order, N-th boiler), so editing the order's items (which
    re-creates them) keeps the results.
  - Default period is the last 30 days.
  - Saving stamps who called and when; "not_called" clears the stamp.
  - Filters (status incl. rows without a record, source, rating, phone search) and
    the summary (avg rating, sources, avg coal with month → day conversion).
  - Migration grants customer_calls verbs to roles that hold orders verbs.

Integration test — needs Postgres (TEST_DATABASE_URL).
"""
import importlib.util
import uuid
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import requires_db
from tests.test_queue_stage import _auth, _user

pytestmark = requires_db

API = "/api/v1/customer-calls"
DAY = date(2031, 5, 10)
PERIOD = {"date_from": "2031-05-01", "date_to": "2031-05-31"}


def _session(db_engine):
    return async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)


async def _seed(db_engine, *, day: date = DAY):
    """Two customers; Ali bought 2 boilers in one item (+ an extra product),
    Vali bought 1. A rejected order and an order outside the period are noise."""
    from app.models.customer import Customer
    from app.models.order import Order, OrderItem
    from app.models.product import Product

    async with _session(db_engine)() as db:
        boiler = Product(product_type="main", model="ULTRA", kvm=300, status="active")
        extra = Product(product_type="additional", name="Turba", status="active")
        ali = Customer(full_name="Ali Valiyev", phone="+998 90 111 22 33",
                       region="Toshkent", city="Chirchiq", address="Navoiy 5")
        vali = Customer(full_name="Vali Aliyev", phone="+998 91 444 55 66")
        db.add_all([boiler, extra, ali, vali])
        await db.flush()

        def order(code, customer, status="delivered", d=day):
            o = Order(code=code, customer_id=customer.id, order_date=d, status=status)
            db.add(o)
            return o

        o1 = order("2031-C1", ali)
        o2 = order("2031-C2", vali, status="new")
        o_rej = order("2031-C3", vali, status="rejected")
        o_old = order("2031-C4", vali, d=day - timedelta(days=90))
        o_add = order("2031-C5", vali)
        await db.flush()
        two = OrderItem(order_id=o1.id, product_id=boiler.id, quantity=2,
                        bunker_direction="right", total_uzs=Decimal(1))
        add = OrderItem(order_id=o1.id, product_id=extra.id, quantity=3, total_uzs=Decimal(1))
        one = OrderItem(order_id=o2.id, product_id=boiler.id, quantity=1, total_uzs=Decimal(1))
        rej = OrderItem(order_id=o_rej.id, product_id=boiler.id, quantity=1, total_uzs=Decimal(1))
        old = OrderItem(order_id=o_old.id, product_id=boiler.id, quantity=1, total_uzs=Decimal(1))
        only_add = OrderItem(order_id=o_add.id, product_id=extra.id, quantity=1,
                             total_uzs=Decimal(1))
        db.add_all([two, add, one, rej, old, only_add])
        await db.commit()
        return {"two": o1.id, "add": o_add.id, "one": o2.id, "rej": o_rej.id,
                "boiler": boiler.id, "extra": extra.id}


async def test_rbac(client, db_engine):
    ids = await _seed(db_engine)
    c = _auth(client, await _user(db_engine, ["orders:read"]))
    assert (await c.get(API, params=PERIOD)).status_code == 403

    c = _auth(client, await _user(db_engine, ["customer_calls:read"]))
    assert (await c.get(API, params=PERIOD)).status_code == 200
    r = await c.put(f"{API}/{ids['one']}/1", json={"status": "called"})
    assert r.status_code == 403
    assert (await c.get(f"{API}/export.xlsx", params=PERIOD)).status_code == 403

    c = _auth(client, await _user(db_engine, ["customer_calls:read", "customer_calls:export"]))
    r = await c.get(f"{API}/export.xlsx", params=PERIOD)
    assert r.status_code == 200
    assert r.content[:2] == b"PK"  # xlsx (zip)


async def test_rows_come_from_sales(client, db_engine):
    ids = await _seed(db_engine)
    c = _auth(client, await _user(db_engine, ["customer_calls:read"]))
    r = await c.get(API, params=PERIOD)
    assert r.status_code == 200, r.text
    items = r.json()["items"]

    keys = sorted(i["key"] for i in items)
    assert keys == sorted([f"{ids['two']}:1", f"{ids['two']}:2", f"{ids['one']}:1"])
    ali = next(i for i in items if i["key"] == f"{ids['two']}:1")
    assert ali["customer_name"] == "Ali Valiyev"
    assert ali["address"] == "Chirchiq, Navoiy 5"
    assert ali["product_name"].startswith("ULTRA")
    assert ali["order_date"] == DAY.isoformat()
    assert ali["status"] == "not_called" and ali["called_by_name"] is None
    assert r.json()["summary"]["total"] == 3
    assert r.json()["summary"]["not_called"] == 3


async def test_default_period_is_last_30_days(client, db_engine):
    from app.api.v1.customer_calls import _today

    await _seed(db_engine, day=_today() - timedelta(days=5))
    c = _auth(client, await _user(db_engine, ["customer_calls:read"]))
    body = (await c.get(API)).json()
    assert body["date_to"] == _today().isoformat()
    assert body["date_from"] == (_today() - timedelta(days=30)).isoformat()
    assert len(body["items"]) == 3  # the 90-days-old order is outside


async def test_save_stamps_caller_and_filters(client, db_engine):
    ids = await _seed(db_engine)
    user = await _user(db_engine, ["customer_calls:read", "customer_calls:write"])
    c = _auth(client, user)

    r = await c.put(f"{API}/{ids['two']}/1", json={
        "status": "called", "source": "instagram", "rating": 5,
        "coal_amount": 20, "coal_period": "day", "coal_note": " qishda ko'proq ", "note": "Mamnun",
    })
    assert r.status_code == 200, r.text
    row = r.json()
    assert row["called_by_name"] == "Test" and row["called_at"]
    assert row["coal_note"] == "qishda ko'proq"
    await c.put(f"{API}/{ids['two']}/2", json={
        "status": "called", "source": "referral", "rating": 4,
        "coal_amount": 900, "coal_period": "month",
    })
    await c.put(f"{API}/{ids['one']}/1", json={"status": "no_answer"})

    body = (await c.get(API, params=PERIOD)).json()
    s = body["summary"]
    assert s["total"] == 3 and s["called"] == 2 and s["no_answer"] == 1 and s["not_called"] == 0
    assert s["avg_rating"] == 4.5
    assert {x["key"]: x["count"] for x in s["sources"]} == {"instagram": 1, "referral": 1}
    # 20 kg/day and 900 kg/month (= 30 kg/day) → 25 kg/day, 750 kg/month
    assert s["avg_coal_per_day"] == 25.0 and s["avg_coal_per_month"] == 750.0

    f = (await c.get(API, params={**PERIOD, "source": "instagram"})).json()
    assert [i["key"] for i in f["items"]] == [f"{ids['two']}:1"]
    f = (await c.get(API, params={**PERIOD, "rating": 4})).json()
    assert [i["key"] for i in f["items"]] == [f"{ids['two']}:2"]
    f = (await c.get(API, params={**PERIOD, "status": "no_answer"})).json()
    assert [i["key"] for i in f["items"]] == [f"{ids['one']}:1"]
    assert f["summary"]["total"] == 1

    # Back to "not called" — the stamp is cleared, the row counts as not called
    r = await c.put(f"{API}/{ids['one']}/1", json={"status": "not_called"})
    assert r.json()["called_by_name"] is None and r.json()["called_at"] is None
    f = (await c.get(API, params={**PERIOD, "status": "not_called"})).json()
    assert [i["key"] for i in f["items"]] == [f"{ids['one']}:1"]


async def test_search_by_name_and_phone_digits(client, db_engine):
    ids = await _seed(db_engine)
    c = _auth(client, await _user(db_engine, ["customer_calls:read"]))
    f = (await c.get(API, params={**PERIOD, "search": "914445"})).json()
    assert [i["key"] for i in f["items"]] == [f"{ids['one']}:1"]
    f = (await c.get(API, params={**PERIOD, "search": "ali val"})).json()
    assert len(f["items"]) == 2


async def test_save_rejects_bad_targets_and_values(client, db_engine):
    ids = await _seed(db_engine)
    c = _auth(client, await _user(db_engine, ["customer_calls:read", "customer_calls:write"]))
    ok = {"status": "called"}
    assert (await c.put(f"{API}/{ids['two']}/3", json=ok)).status_code == 404   # only 2 pieces
    assert (await c.put(f"{API}/{ids['two']}/0", json=ok)).status_code == 404
    assert (await c.put(f"{API}/{ids['add']}/1", json=ok)).status_code == 404   # only extras
    assert (await c.put(f"{API}/{ids['rej']}/1", json=ok)).status_code == 404   # rejected order
    assert (await c.put(f"{API}/{uuid.uuid4()}/1", json=ok)).status_code == 404
    r = await c.put(f"{API}/{ids['one']}/1", json={"status": "called", "rating": 6})
    assert r.status_code == 422
    r = await c.put(f"{API}/{ids['one']}/1", json={"status": "called", "source": "facebook"})
    assert r.status_code == 422


async def test_migration_grants_mirror_orders_verbs(db_engine):
    """Run the migration's role update against real rows."""
    import sqlalchemy as sa

    from app.models.user import Role

    async with _session(db_engine)() as db:
        sales = Role(name="sales", permissions={"permissions": ["orders:read", "orders:write"]})
        boss = Role(name="boss", permissions={"permissions": ["orders:*", "finance:read"]})
        hr = Role(name="hr", permissions={"permissions": ["hr:*"]})
        db.add_all([sales, boss, hr])
        await db.commit()

    path = (Path(__file__).resolve().parents[1] / "alembic" / "versions"
            / "20261201_01_customer_calls.py")
    spec = importlib.util.spec_from_file_location("mig_customer_calls", path)
    mig = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig)

    def _run(sync_conn):
        mig.grant_permissions(sync_conn)
        mig.grant_permissions(sync_conn)  # idempotent
        rows = sync_conn.execute(sa.text("SELECT name, permissions FROM roles")).fetchall()
        return {n: p["permissions"] for n, p in rows}

    async with db_engine.begin() as conn:
        perms = await conn.run_sync(_run)
    assert perms["sales"] == ["orders:read", "orders:write",
                              "customer_calls:read", "customer_calls:write"]
    assert perms["boss"] == ["orders:*", "finance:read", "customer_calls:*"]
    assert perms["hr"] == ["hr:*"]


async def test_results_survive_order_item_edit(client, db_engine):
    ids = await _seed(db_engine)
    c = _auth(client, await _user(db_engine, ["customer_calls:read", "customer_calls:write",
                                              "orders:read", "orders:write"]))
    r = await c.put(f"{API}/{ids['one']}/1", json={"status": "called", "rating": 3})
    assert r.status_code == 200, r.text

    # Editing the (not delivered) order re-creates its items
    r = await c.patch(f"/api/v1/orders/{ids['one']}", json={"items": [{
        "product_id": str(ids["boiler"]), "quantity": 1, "bunker_direction": "left",
        "unit_price_uzs": 1000, "unit_price_usd": 0,
    }]})
    assert r.status_code == 200, r.text

    rows = (await c.get(API, params={**PERIOD, "search": "914445"})).json()["items"]
    assert len(rows) == 1
    assert rows[0]["key"] == f"{ids['one']}:1"
    assert rows[0]["status"] == "called" and rows[0]["rating"] == 3
    assert rows[0]["bunker_direction"] == "left"
