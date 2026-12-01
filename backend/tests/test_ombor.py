"""Kirim-chiqim (ombor nazorati) — /ombor. See docs/SPEC.md.

Guarantees:
  - RBAC: any ombor verb reads; write creates receipts/issues/count drafts;
    approve confirms counts and does storno; export downloads Excel.
  - A Ta'minot purchase after go-live is a "pending load"; stock grows only when
    the omborchi confirms the COUNTED qty. Expected ≠ counted is a discrepancy and
    alerts. One purchase cannot be received twice.
  - Stock never goes negative: an over-issue or a storno that would do it is refused.
  - Storno keeps the document (cancelled + reason) and writes reversing movements.
  - Inventory confirm re-snapshots system qty, writes the diff, reports shortage.
  - Once live, Ta'minot shows the ombor qoldiq and refuses consume/to'g'rilash.
  - Before go-live (no OMBOR_STARTED_AT) Ta'minot keeps its old arithmetic.
  - Norm report: produced kotyols × recipe (matched by model+kvm) × link factor.

Integration test — needs Postgres (TEST_DATABASE_URL).
"""
import importlib.util
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import requires_db
from tests.test_queue_stage import _auth, _user

pytestmark = requires_db

API = "/api/v1/ombor"
TAM = "/api/v1/taminot"
ALL = ["ombor:read", "ombor:write", "ombor:approve", "ombor:export",
       "supply_ichki:read", "supply_ichki:write", "supply_ichki:delete"]


def _session(db_engine):
    return async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)


@pytest.fixture
def alerts(monkeypatch):
    sent: list[str] = []

    async def fake(text: str) -> None:
        sent.append(text)

    from app.services import ombor_service
    monkeypatch.setattr(ombor_service, "send_alert", fake)
    return sent


async def _go_live(db_engine, at: datetime | None = None, pending: bool = True):
    from app.models.system import SystemSetting
    async with _session(db_engine)() as db:
        at = at or (datetime.now(timezone.utc) - timedelta(minutes=1))
        db.add(SystemSetting(key="OMBOR_STARTED_AT", value=at.isoformat()))
        # most tests exercise the (optional) Ta'minot → pending-load flow
        db.add(SystemSetting(key="OMBOR_PENDING_LOADS", value="ha" if pending else "yo'q"))
        await db.commit()


async def _employee(db_engine, name="Ishchi Karim", status="active"):
    from app.models.hr import Employee
    async with _session(db_engine)() as db:
        e = Employee(full_name=name, status=status)
        db.add(e)
        await db.commit()
        return e.id


async def _setup(client, db_engine, *, live=True, min_qty=0):
    """Admin client, an ichki supplier with two products, one employee."""
    if live:
        await _go_live(db_engine)
    # super-admin: the "cannot undo your own document" rule is tested separately
    admin = await _user(db_engine, ALL, superadmin=True)
    c = _auth(client, admin)
    sp = (await c.post(f"{TAM}/suppliers", json={"scope": "ichki", "name": "Metall"})).json()
    a = (await c.post(f"{TAM}/products", json={
        "scope": "ichki", "supplier_id": sp["id"], "name": "Nasos", "unit": "dona",
        "unit_price": 100000, "currency": "UZS", "min_qty": min_qty})).json()
    b = (await c.post(f"{TAM}/products", json={
        "scope": "ichki", "supplier_id": sp["id"], "name": "List 3mm", "unit": "list",
        "unit_price": 50, "currency": "USD"})).json()
    emp = await _employee(db_engine)
    return c, sp, a, b, emp


async def _buy(c, sp, items):
    r = await c.post(f"{TAM}/suppliers/{sp['id']}/purchase",
                     json={"items": [{"product_id": p["id"], "qty": q} for p, q in items]})
    assert r.status_code == 201, r.text


async def _stock(c, product):
    rows = (await c.get(f"{API}/stock")).json()
    return next(r["qty"] for r in rows if r["product_id"] == product["id"])


async def _receive_all(c, sp, counted: dict | None = None):
    load = (await c.get(f"{API}/pending")).json()[0]
    counted = counted or {}
    r = await c.post(f"{API}/receipts", json={
        "source": "supplier", "supplier_id": sp["id"], "delivered_by": "Haydovchi",
        "lines": [{"product_id": ln["product_id"], "taminot_tx_id": ln["taminot_tx_id"],
                   "qty": counted.get(ln["product_id"], ln["qty"])} for ln in load["lines"]]})
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------------------
async def test_rbac(client, db_engine, alerts):
    await _go_live(db_engine)
    emp = await _employee(db_engine)
    nobody = _auth(client, await _user(db_engine, ["orders:read"]))
    assert (await nobody.get(f"{API}/stock")).status_code == 403

    reader = _auth(client, await _user(db_engine, ["ombor:read"]))
    assert (await reader.get(f"{API}/stock")).status_code == 200
    assert (await reader.get(f"{API}/summary")).status_code == 200
    r = await reader.post(f"{API}/issues", json={
        "employee_id": str(emp), "purpose": "production",
        "lines": [{"product_id": str(uuid.uuid4()), "qty": 1}]})
    assert r.status_code == 403
    assert (await reader.get(f"{API}/stock/export.xlsx")).status_code == 403

    writer = _auth(client, await _user(db_engine, ["ombor:write"]))
    r = await writer.post(f"{API}/issues/{uuid.uuid4()}/cancel", json={"reason": "xato"})
    assert r.status_code == 403
    assert (await writer.post(f"{API}/counts/{uuid.uuid4()}/confirm")).status_code == 403
    r = await writer.put(f"{API}/norm-links/{uuid.uuid4()}", json={"product_id": None})
    assert r.status_code == 403

    exporter = _auth(client, await _user(db_engine, ["ombor:export"]))
    r = await exporter.get(f"{API}/stock/export.xlsx")
    assert r.status_code == 200 and r.content[:2] == b"PK"


async def test_pending_load_is_counted_before_it_becomes_stock(client, db_engine, alerts):
    c, sp, a, b, _ = await _setup(client, db_engine)
    await _buy(c, sp, [(a, 10), (b, 5)])

    # Bought, but nobody counted it yet → no stock, one pending delivery
    assert await _stock(c, a) == 0
    loads = (await c.get(f"{API}/pending")).json()
    assert len(loads) == 1 and len(loads[0]["lines"]) == 2
    assert (await c.get(f"{API}/summary")).json()["pending_loads"] == 1

    rc = await _receive_all(c, sp, counted={a["id"]: 8})
    assert rc["code"].startswith("K-") and rc["has_discrepancy"] is True
    line = next(ln for ln in rc["lines"] if ln["product_id"] == a["id"])
    assert line["expected_qty"] == 10 and line["qty"] == 8 and line["diff"] == -2
    assert await _stock(c, a) == 8 and await _stock(c, b) == 5
    assert (await c.get(f"{API}/pending")).json() == []
    assert len(alerts) == 1 and "KAM" in alerts[0] and "Nasos" in alerts[0]

    # Same purchase cannot be received twice
    tx = line["taminot_tx_id"]
    r = await c.post(f"{API}/receipts", json={
        "source": "supplier", "supplier_id": sp["id"],
        "lines": [{"product_id": a["id"], "taminot_tx_id": tx, "qty": 2}]})
    assert r.status_code == 409

    # Reconcile: 10 bought, 8 counted → 2 missing worth 200 000
    rows = (await c.get(f"{API}/reports/reconcile")).json()["rows"]
    ra = next(r for r in rows if r["product_id"] == a["id"])
    assert (ra["purchased"], ra["received"], ra["pending"], ra["missing"]) == (10, 8, 0, 2)
    assert ra["missing_value"] == 200000


async def test_exact_receipt_sends_no_alert(client, db_engine, alerts):
    c, sp, a, _, _ = await _setup(client, db_engine)
    await _buy(c, sp, [(a, 4)])
    rc = await _receive_all(c, sp)
    assert rc["has_discrepancy"] is False and alerts == []


async def test_receipt_validation(client, db_engine, alerts):
    c, sp, a, _, emp = await _setup(client, db_engine)
    r = await c.post(f"{API}/receipts", json={"source": "return", "lines": [{"product_id": a["id"], "qty": 1}]})
    assert r.status_code == 422  # employee required
    r = await c.post(f"{API}/receipts", json={"source": "other", "lines": [{"product_id": a["id"], "qty": 1}]})
    assert r.status_code == 422  # note required
    # The date cannot be chosen: whatever is sent, a kirim is dated today
    from app.services.ombor_service import today
    for d in ((date.today() + timedelta(days=3)).isoformat(), (date.today() - timedelta(days=5)).isoformat()):
        r = await c.post(f"{API}/receipts", json={"source": "other", "note": "x", "doc_date": d,
                                                  "lines": [{"product_id": a["id"], "qty": 1}]})
        assert r.status_code == 201 and r.json()["doc_date"] == today().isoformat()
    r = await c.post(f"{API}/receipts", json={"source": "return", "employee_id": str(emp),
                                              "lines": [{"product_id": a["id"], "qty": 2}]})
    assert r.status_code == 201 and r.json()["employee_name"] == "Ishchi Karim"
    assert await _stock(c, a) == 4


async def test_issue_cannot_exceed_stock_and_names_the_employee(client, db_engine, alerts):
    c, sp, a, _, emp = await _setup(client, db_engine)
    await _buy(c, sp, [(a, 5)])
    await _receive_all(c, sp)

    def issue(qty, **kw):
        return c.post(f"{API}/issues", json={"employee_id": str(emp), "purpose": "production",
                                             "lines": [{"product_id": a["id"], "qty": qty}], **kw})

    r = await issue(6)
    assert r.status_code == 422 and "yetarli emas" in r.json()["detail"]
    # Two lines of the same product are summed against stock
    r = await c.post(f"{API}/issues", json={"employee_id": str(emp), "purpose": "production", "lines": [
        {"product_id": a["id"], "qty": 3}, {"product_id": a["id"], "qty": 3}]})
    assert r.status_code == 422
    r = await c.post(f"{API}/issues", json={"employee_id": str(emp), "purpose": "other",
                                            "lines": [{"product_id": a["id"], "qty": 1}]})
    assert r.status_code == 422  # "other" needs a reason

    r = await issue(5)
    assert r.status_code == 201
    doc = r.json()
    assert doc["code"].startswith("C-") and doc["employee_name"] == "Ishchi Karim"
    assert await _stock(c, a) == 0

    inactive = await _employee(db_engine, "Ketgan", status="terminated")
    r = await c.post(f"{API}/issues", json={"employee_id": str(inactive), "purpose": "production",
                                            "lines": [{"product_id": a["id"], "qty": 1}]})
    assert r.status_code == 422

    rows = (await c.get(f"{API}/reports/by-employee")).json()
    assert rows[0]["employee_name"] == "Ishchi Karim" and rows[0]["products"][0]["net"] == 5


async def test_big_issue_and_low_stock_alert(client, db_engine, alerts):
    c, sp, a, _, emp = await _setup(client, db_engine, min_qty=3)
    await _buy(c, sp, [(a, 60)])
    await _receive_all(c, sp)
    alerts.clear()
    r = await c.post(f"{API}/issues", json={"employee_id": str(emp), "purpose": "production",
                                            "lines": [{"product_id": a["id"], "qty": 58}]})
    assert r.status_code == 201
    # 58 × 100 000 = 5.8 mln ≥ default 5 mln limit; 2 left ≤ min 3
    assert any("Katta chiqim" in m for m in alerts)
    assert any("Kam qoldi" in m for m in alerts)


async def test_storno_keeps_document_and_guards_negative_stock(client, db_engine, alerts):
    c, sp, a, _, emp = await _setup(client, db_engine)
    await _buy(c, sp, [(a, 5)])
    rc = await _receive_all(c, sp)
    r = await c.post(f"{API}/issues", json={"employee_id": str(emp), "purpose": "service",
                                            "lines": [{"product_id": a["id"], "qty": 4}]})
    iss = r.json()

    # Storno of the receipt would leave −4 → refused
    r = await c.post(f"{API}/receipts/{rc['id']}/cancel", json={"reason": "xato yuk"})
    assert r.status_code == 409

    r = await c.post(f"{API}/issues/{iss['id']}/cancel", json={"reason": "noto'g'ri xodim"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "cancelled" and body["cancel_reason"] == "noto'g'ri xodim"
    assert await _stock(c, a) == 5
    assert any("Storno" in m for m in alerts)
    r = await c.post(f"{API}/issues/{iss['id']}/cancel", json={"reason": "yana"})
    assert r.status_code == 409

    # Now the receipt storno is allowed, and its purchase becomes pending again
    assert (await c.post(f"{API}/receipts/{rc['id']}/cancel", json={"reason": "qayta sanash"})).status_code == 200
    assert await _stock(c, a) == 0
    assert len((await c.get(f"{API}/pending")).json()) == 1
    # Cancelled documents stay in the list
    assert any(d["id"] == iss["id"] and d["status"] == "cancelled"
               for d in (await c.get(f"{API}/issues")).json())

    kinds = [m["kind"] for m in (await c.get(f"{API}/movements", params={"product_id": a["id"]})).json()]
    assert kinds.count("cancel") == 2 and kinds.count("issue") == 1 and kinds.count("receipt") == 1


async def test_inventory_count(client, db_engine, alerts):
    c, sp, a, b, emp = await _setup(client, db_engine)
    await _buy(c, sp, [(a, 10), (b, 4)])
    await _receive_all(c, sp)

    r = await c.post(f"{API}/counts", json={"scope": "ichki", "responsible_employee_id": str(emp)})
    assert r.status_code == 201
    cnt = r.json()
    assert cnt["status"] == "draft" and cnt["line_count"] == 2
    assert (await c.post(f"{API}/counts/{cnt['id']}/confirm")).status_code == 422  # not counted yet

    r = await c.patch(f"{API}/counts/{cnt['id']}", json={"lines": [
        {"product_id": a["id"], "counted_qty": 7}, {"product_id": b["id"], "counted_qty": 4}]})
    assert r.status_code == 200
    # Counted at 10 in the system → 7 on the shelf (−3). An issue made AFTER counting
    # is real and must not be swallowed: confirm applies −3 on top of it.
    await c.post(f"{API}/issues", json={"employee_id": str(emp), "purpose": "production",
                                        "lines": [{"product_id": a["id"], "qty": 1}]})
    r = await c.post(f"{API}/counts/{cnt['id']}/confirm")
    assert r.status_code == 200
    done = r.json()
    la = next(ln for ln in done["lines"] if ln["product_id"] == a["id"])
    assert la["expected_qty"] == 10 and la["qty"] == 7 and la["diff"] == -3
    assert done["shortage"] == [{"currency": "UZS", "amount": 300000.0}]
    assert await _stock(c, a) == 6 and await _stock(c, b) == 4
    assert any("Kamomad" in m for m in alerts)

    assert (await c.patch(f"{API}/counts/{cnt['id']}", json={"note": "x"})).status_code == 409
    rep = (await c.get(f"{API}/reports/shortage")).json()
    assert rep["by_person"][0]["responsible_name"] == "Ishchi Karim"

    # Storno of the count restores the stock without it
    assert (await c.post(f"{API}/counts/{cnt['id']}/cancel", json={"reason": "qayta sanaymiz"})).status_code == 200
    assert await _stock(c, a) == 9


async def test_count_is_blind_for_counters(client, db_engine, alerts):
    c, sp, a, _, emp = await _setup(client, db_engine)
    await _buy(c, sp, [(a, 10)])
    await _receive_all(c, sp)
    cnt = (await c.post(f"{API}/counts", json={"product_ids": [a["id"]]})).json()

    counter = _auth(client, await _user(db_engine, ["ombor:read", "ombor:write"]))
    r = await counter.patch(f"{API}/counts/{cnt['id']}", json={"lines": [{"product_id": a["id"], "counted_qty": 7}]})
    assert r.status_code == 200
    for body in (r.json(), (await counter.get(f"{API}/counts/{cnt['id']}")).json()):
        ln = body["lines"][0]
        assert ln["expected_qty"] is None and ln["diff"] == 0 and ln["qty"] == 7
        assert body["totals"] == [] and body["shortage"] == []
    listed = (await counter.get(f"{API}/counts")).json()[0]
    assert listed["totals"] == [] and listed["has_discrepancy"] is False

    boss = _auth(client, await _user(db_engine, ["ombor:read", "ombor:approve"]))
    ln = (await boss.get(f"{API}/counts/{cnt['id']}")).json()["lines"][0]
    assert ln["expected_qty"] == 10 and ln["diff"] == -3


async def test_turnover_report(client, db_engine, alerts):
    """opening + kirim − chiqim ± inventarizatsiya = closing; storno nets out of its column."""
    from app.models.ombor import OmborMovement

    from app.services.ombor_service import today as tashkent_today
    c, sp, a, _, emp = await _setup(client, db_engine)
    today = tashkent_today()   # documents are dated in Tashkent time, not UTC
    # Earlier history: 7 pieces received 10 days ago (before the period)
    async with _session(db_engine)() as db:
        db.add(OmborMovement(product_id=uuid.UUID(a["id"]), qty=Decimal("7"), kind="receipt",
                             doc_type="receipt", occurred_on=today - timedelta(days=10),
                             unit_price=Decimal("100000"), currency="UZS"))
        await db.commit()
    await _buy(c, sp, [(a, 10)])
    await _receive_all(c, sp)                                      # +10
    for q in (4, 2):
        r = await c.post(f"{API}/issues", json={"employee_id": str(emp), "purpose": "production",
                                                "lines": [{"product_id": a["id"], "qty": q}]})
    await c.post(f"{API}/issues/{r.json()['id']}/cancel", json={"reason": "xato"})  # −2 undone
    cnt = (await c.post(f"{API}/counts", json={"product_ids": [a["id"]]})).json()
    await c.patch(f"{API}/counts/{cnt['id']}", json={"lines": [{"product_id": a["id"], "counted_qty": 12}]})
    await c.post(f"{API}/counts/{cnt['id']}/confirm")              # 13 → 12

    d = (today - timedelta(days=2)).isoformat()
    rep = (await c.get(f"{API}/reports/turnover", params={"date_from": d, "date_to": today.isoformat()})).json()
    row = next(r for r in rep["rows"] if r["product_id"] == a["id"])
    assert (row["opening"], row["receipt"], row["issue"], row["adjust"], row["closing"]) == (7, 10, 4, -1, 12)
    assert row["receipt_value"] == 1000000 and row["issue_value"] == 400000
    assert row["closing_value"] == 1200000
    assert {"currency": "UZS", "amount": 1000000.0} in rep["receipt_total"]
    # Products without any movement are hidden unless asked
    names = [r["name"] for r in rep["rows"]]
    assert "List 3mm" not in names
    full = (await c.get(f"{API}/reports/turnover", params={"include_zero": True})).json()
    assert "List 3mm" in [r["name"] for r in full["rows"]]
    x = await c.get(f"{API}/reports/turnover/export.xlsx", params={"date_from": d})
    assert x.status_code == 200 and x.content[:2] == b"PK"


async def test_movements_running_balance(client, db_engine, alerts):
    c, sp, a, _, emp = await _setup(client, db_engine)
    await _buy(c, sp, [(a, 10)])
    await _receive_all(c, sp)
    for q in (2, 3):
        await c.post(f"{API}/issues", json={"employee_id": str(emp), "purpose": "production",
                                            "lines": [{"product_id": a["id"], "qty": q}]})
    rows = (await c.get(f"{API}/movements", params={"product_id": a["id"]})).json()
    assert [(r["qty"], r["balance"]) for r in rows] == [(-3, 5), (-2, 8), (10, 10)]
    assert rows[0]["doc_code"].startswith("C-") and rows[0]["employee_name"] == "Ishchi Karim"


async def test_taminot_uses_ombor_stock_when_live(client, db_engine, alerts):
    c, sp, a, _, _ = await _setup(client, db_engine)
    await _buy(c, sp, [(a, 10)])
    row = next(p for p in (await c.get(f"{TAM}/products", params={"scope": "ichki"})).json()
               if p["id"] == a["id"])
    assert row["stock"] == 0  # bought but not counted yet
    await _receive_all(c, sp, counted={a["id"]: 9})
    row = next(p for p in (await c.get(f"{TAM}/products", params={"scope": "ichki"})).json()
               if p["id"] == a["id"])
    assert row["stock"] == 9
    assert (await c.post(f"{TAM}/products/{a['id']}/consume", json={"qty": 1})).status_code == 409
    assert (await c.post(f"{TAM}/products/{a['id']}/stock", json={"qty": 1})).status_code == 409
    # Product with ombor stock cannot be deleted
    assert (await c.delete(f"{TAM}/products/{a['id']}")).status_code == 400


async def test_not_live_keeps_old_taminot_behaviour(client, db_engine, alerts):
    c, sp, a, _, emp = await _setup(client, db_engine, live=False)
    await _buy(c, sp, [(a, 10)])
    assert (await c.post(f"{TAM}/products/{a['id']}/consume", json={"qty": 4})).status_code == 201
    row = next(p for p in (await c.get(f"{TAM}/products", params={"scope": "ichki"})).json()
               if p["id"] == a["id"])
    assert row["stock"] == 6
    assert (await c.get(f"{API}/pending")).json() == []
    r = await c.post(f"{API}/issues", json={"employee_id": str(emp), "purpose": "production",
                                            "lines": [{"product_id": a["id"], "qty": 1}]})
    assert r.status_code == 409


async def test_norm_report(client, db_engine, alerts):
    from app.models.costing import CostingMaterial, ProductRecipe, ProductRecipeItem
    from app.models.product import Product
    from app.models.production import ProductionRecord

    c, sp, a, _, emp = await _setup(client, db_engine)
    async with _session(db_engine)() as db:
        main = Product(product_type="main", model="Ultra ", kvm=300, status="active")
        wh = Product(product_type="warehouse", model="ULTRA", kvm=300, status="active")
        other = Product(product_type="warehouse", model="MIR", kvm=100, status="active")
        mat = CostingMaterial(name="Nasos (tannarx)", unit="dona", unit_price=0, currency="UZS")
        db.add_all([main, wh, other, mat])
        await db.flush()
        rec = ProductRecipe(product_id=main.id)
        db.add(rec)
        await db.flush()
        db.add(ProductRecipeItem(recipe_id=rec.id, kind="material", material_id=mat.id,
                                 entry_mode="qty", qty=Decimal("2")))
        today = date.today()
        for i in range(3):
            db.add(ProductionRecord(category="kotyol", production_date=today, product_id=wh.id,
                                    unit_code=f"U-{uuid.uuid4().hex[:6]}"))
        db.add(ProductionRecord(category="kotyol", production_date=today, product_id=other.id,
                                unit_code=f"U-{uuid.uuid4().hex[:6]}"))
        await db.commit()
        mat_id = mat.id

    rep = (await c.get(f"{API}/reports/norm")).json()
    assert rep["produced"] == 4 and rep["matched"] == 3
    assert rep["unlinked_materials"][0]["expected_qty"] == 6
    assert rep["unmatched_production"][0]["model"] == "MIR"

    r = await c.put(f"{API}/norm-links/{mat_id}", json={"product_id": a["id"], "factor": 1})
    assert r.status_code == 200 and r.json()["product_name"] == "Nasos"

    await _buy(c, sp, [(a, 10)])
    await _receive_all(c, sp)
    await c.post(f"{API}/issues", json={"employee_id": str(emp), "purpose": "production",
                                        "lines": [{"product_id": a["id"], "qty": 8}]})
    rep = (await c.get(f"{API}/reports/norm")).json()
    row = rep["rows"][0]
    assert (row["expected"], row["issued"], row["diff"]) == (6, 8, 2)
    assert row["diff_value"] == 200000


async def test_attachments(client, db_engine, alerts):
    c, sp, a, _, _ = await _setup(client, db_engine)
    await _buy(c, sp, [(a, 1)])
    rc = await _receive_all(c, sp)
    r = await c.post(f"{API}/receipt/{rc['id']}/attachments",
                     files={"file": ("nakladnoy.jpg", b"\xff\xd8\xff fake", "image/jpeg")})
    assert r.status_code == 201
    att = r.json()
    r = await c.post(f"{API}/receipt/{rc['id']}/attachments",
                     files={"file": ("x.exe", b"MZ", "application/octet-stream")})
    assert r.status_code == 422
    got = await c.get(f"{API}/attachments/{att['id']}")
    assert got.status_code == 200 and got.content.startswith(b"\xff\xd8")
    detail = (await c.get(f"{API}/receipts/{rc['id']}")).json()
    assert detail["attachment_count"] == 1 and detail["attachments"][0]["filename"] == "nakladnoy.jpg"


async def test_line_photos_video_and_new_product(client, db_engine, alerts, tmp_path, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    c, sp, a, _, _ = await _setup(client, db_engine)

    # Omborchi adds a part the catalog lacks, with its photo
    r = await c.post(f"{API}/products", json={"supplier_id": sp["id"], "name": "Termostat  TR-90",
                                              "unit": "dona", "unit_price": 45000})
    assert r.status_code == 201 and r.json()["name"] == "Termostat TR-90" and r.json()["photo_v"] is None
    new = r.json()
    assert (await c.post(f"{API}/products", json={"supplier_id": sp["id"], "name": "termostat tr-90"})).status_code == 409
    r = await c.put(f"{API}/products/{new['product_id']}/photo",
                    files={"file": ("t.jpg", b"\xff\xd8\xff photo", "image/jpeg")})
    assert r.status_code == 204
    row = next(x for x in (await c.get(f"{API}/stock")).json() if x["product_id"] == new["product_id"])
    assert row["photo_v"]
    assert (await c.get(f"{API}/products/{new['product_id']}/photo")).content.startswith(b"\xff\xd8")

    # One combined load: two products, weight in kg on one line
    await _buy(c, sp, [(a, 3)])
    load = (await c.get(f"{API}/pending")).json()[0]
    r = await c.post(f"{API}/receipts", json={"source": "supplier", "supplier_id": sp["id"], "lines": [
        {"product_id": a["id"], "taminot_tx_id": load["lines"][0]["taminot_tx_id"], "qty": 3, "weight_kg": 12.5},
        {"product_id": new["product_id"], "qty": 10},
    ]})
    assert r.status_code == 201, r.text
    rc = r.json()
    line = rc["lines"][0]
    assert line["weight_kg"] == 12.5

    # Photo of one line + a video of the whole load, stored on disk
    r = await c.post(f"{API}/receipt/{rc['id']}/attachments", data={"line_id": line["id"]},
                     files={"file": ("nasos.jpg", b"\xff\xd8\xff line", "image/jpeg")})
    assert r.status_code == 201 and r.json()["line_id"] == line["id"]
    r = await c.post(f"{API}/receipt/{rc['id']}/attachments",
                     files={"file": ("yuk.mp4", b"\x00\x00\x00\x18ftypmp42 video", "video/mp4")})
    assert r.status_code == 201
    vid = r.json()
    assert list(tmp_path.rglob("*.mp4"))
    got = await c.get(f"{API}/attachments/{vid['id']}")
    assert got.status_code == 200 and b"ftyp" in got.content
    # A line of another document is refused
    r = await c.post(f"{API}/receipt/{rc['id']}/attachments", data={"line_id": str(uuid.uuid4())},
                     files={"file": ("x.jpg", b"\xff\xd8", "image/jpeg")})
    assert r.status_code == 422

    detail = (await c.get(f"{API}/receipts/{rc['id']}")).json()
    assert [x["filename"] for x in detail["attachments"]] == ["yuk.mp4"]
    assert [x["filename"] for x in detail["lines"][0]["attachments"]] == ["nasos.jpg"]
    assert detail["lines"][1]["photo_v"]


async def test_resent_form_never_creates_a_duplicate(client, db_engine, alerts):
    """Flaky phone network: the same form (one client_uuid) sent twice → one document."""
    c, sp, a, _, emp = await _setup(client, db_engine)
    await _buy(c, sp, [(a, 10)])
    await _receive_all(c, sp)
    key = str(uuid.uuid4())
    body = {"client_uuid": key, "employee_id": str(emp), "purpose": "production",
            "lines": [{"product_id": a["id"], "qty": 4}]}
    r1 = await c.post(f"{API}/issues", json=body)
    r2 = await c.post(f"{API}/issues", json=body)
    assert r1.status_code == r2.status_code == 201
    assert r1.json()["id"] == r2.json()["id"]
    assert await _stock(c, a) == 6            # deducted once, not twice
    rkey = str(uuid.uuid4())
    rb = {"client_uuid": rkey, "source": "other", "note": "topildi", "lines": [{"product_id": a["id"], "qty": 2}]}
    assert (await c.post(f"{API}/receipts", json=rb)).json()["id"] == (await c.post(f"{API}/receipts", json=rb)).json()["id"]
    assert await _stock(c, a) == 8


async def test_two_counters_do_not_overwrite_each_other(client, db_engine, alerts):
    c, sp, a, b, _ = await _setup(client, db_engine)
    await _buy(c, sp, [(a, 10), (b, 4)])
    await _receive_all(c, sp)
    cnt = (await c.post(f"{API}/counts", json={"scope": "ichki"})).json()
    # Counter 1 counts shelf A, counter 2 shelf B — each sends only its own lines
    await c.patch(f"{API}/counts/{cnt['id']}", json={"merge": True, "lines": [{"product_id": a["id"], "counted_qty": 9}]})
    await c.patch(f"{API}/counts/{cnt['id']}", json={"merge": True, "lines": [{"product_id": b["id"], "counted_qty": 4}]})
    lines = {ln["product_id"]: ln for ln in (await c.get(f"{API}/counts/{cnt['id']}")).json()["lines"]}
    assert len(lines) == 2
    assert lines[a["id"]]["qty"] == 9 and lines[a["id"]]["diff"] == -1
    assert lines[b["id"]]["qty"] == 4 and lines[b["id"]]["diff"] == 0


async def test_count_after_which_parts_left_cannot_go_negative(client, db_engine, alerts):
    c, sp, a, _, emp = await _setup(client, db_engine)
    await _buy(c, sp, [(a, 10)])
    await _receive_all(c, sp)
    cnt = (await c.post(f"{API}/counts", json={"product_ids": [a["id"]]})).json()
    await c.patch(f"{API}/counts/{cnt['id']}", json={"lines": [{"product_id": a["id"], "counted_qty": 2}]})  # −8
    await c.post(f"{API}/issues", json={"employee_id": str(emp), "purpose": "production",
                                        "lines": [{"product_id": a["id"], "qty": 5}]})                       # 5 left
    r = await c.post(f"{API}/counts/{cnt['id']}/confirm")
    assert r.status_code == 409 and "qayta sanang" in r.json()["detail"]
    assert await _stock(c, a) == 5


async def test_running_balance_is_right_under_filters(client, db_engine, alerts):
    c, sp, a, _, emp = await _setup(client, db_engine)
    await _buy(c, sp, [(a, 10)])
    await _receive_all(c, sp)
    other = await _employee(db_engine, "Boshqa ishchi")
    for e, q in ((emp, 2), (other, 3), (emp, 1)):
        await c.post(f"{API}/issues", json={"employee_id": str(e), "purpose": "production",
                                            "lines": [{"product_id": a["id"], "qty": q}]})
    rows = (await c.get(f"{API}/movements", params={"product_id": a["id"], "employee_id": str(emp)})).json()
    # emp's issues only, but each balance is the real qoldiq after that movement
    assert [(r["qty"], r["balance"]) for r in rows] == [(-1, 4), (-2, 8)]
    kinds = (await c.get(f"{API}/movements", params={"kind": "issue"})).json()
    assert all(r["balance"] is not None for r in kinds)


async def test_taminot_cannot_archive_a_received_purchase(client, db_engine, alerts):
    c, sp, a, _, _ = await _setup(client, db_engine)
    await _buy(c, sp, [(a, 3)])
    rc = await _receive_all(c, sp)
    tx = rc["lines"][0]["taminot_tx_id"]
    r = await c.delete(f"{TAM}/transactions/{tx}")
    assert r.status_code == 409 and rc["code"] in r.json()["detail"]
    await c.post(f"{API}/receipts/{rc['id']}/cancel", json={"reason": "xato yuk"})
    assert (await c.delete(f"{TAM}/transactions/{tx}")).status_code == 204


async def test_nobody_undoes_their_own_document(client, db_engine, alerts):
    """Separation of duties: the person who entered a kirim/chiqim cannot storno it
    or delete its evidence, even holding ombor:approve; another approver can."""
    c, sp, a, _, emp = await _setup(client, db_engine)
    await _buy(c, sp, [(a, 5)])
    await _receive_all(c, sp)
    clerk = await _user(db_engine, ["ombor:read", "ombor:write", "ombor:approve"])   # like production_manager on prod
    boss = await _user(db_engine, ["ombor:read", "ombor:approve"])

    cl = _auth(client, clerk)
    rc = (await cl.post(f"{API}/receipts", json={"source": "other", "note": "topildi",
                                                 "lines": [{"product_id": a["id"], "qty": 2}]})).json()
    att = (await cl.post(f"{API}/receipt/{rc['id']}/attachments",
                         files={"file": ("dalil.jpg", b"\xff\xd8\xff", "image/jpeg")})).json()
    iss = (await cl.post(f"{API}/issues", json={"employee_id": str(emp), "purpose": "production",
                                                "lines": [{"product_id": a["id"], "qty": 1}]})).json()
    for url in (f"{API}/receipts/{rc['id']}/cancel", f"{API}/issues/{iss['id']}/cancel"):
        r = await cl.post(url, json={"reason": "o'zim o'chiraman"})
        assert r.status_code == 403 and "rahbar" in r.json()["detail"]
    assert (await cl.delete(f"{API}/attachments/{att['id']}")).status_code == 403
    assert await _stock(cl, a) == 6

    bs = _auth(client, boss)
    assert (await bs.post(f"{API}/issues/{iss['id']}/cancel", json={"reason": "rahbar tekshirdi"})).status_code == 200
    assert (await bs.delete(f"{API}/attachments/{att['id']}")).status_code == 204
    assert (await bs.post(f"{API}/receipts/{rc['id']}/cancel", json={"reason": "rahbar tekshirdi"})).status_code == 200
    detail = (await bs.get(f"{API}/receipts/{rc['id']}")).json()
    assert detail["created_by_id"] == str(clerk.id) and detail["status"] == "cancelled"


async def test_one_batch_from_several_suppliers(client, db_engine, alerts):
    """One kirim (partiya) may hold parts of different suppliers: pending purchases of
    two suppliers + a part bought without a purchase — each line keeps its supplier."""
    c, sp, a, b, _ = await _setup(client, db_engine)
    sp2 = (await c.post(f"{TAM}/suppliers", json={"scope": "ichki", "name": "Kraska Savdo"})).json()
    k = (await c.post(f"{TAM}/products", json={"scope": "ichki", "supplier_id": sp2["id"], "name": "Kraska",
                                                "unit": "litr", "unit_price": 30000})).json()
    await _buy(c, sp, [(a, 4)])
    await _buy(c, sp2, [(k, 10)])
    pend = (await c.get(f"{API}/pending")).json()
    assert len(pend) == 2
    lines = [{"product_id": ln["product_id"], "taminot_tx_id": ln["taminot_tx_id"], "qty": ln["qty"]}
             for g in pend for ln in g["lines"]]
    lines.append({"product_id": b["id"], "qty": 3})              # no purchase
    r = await c.post(f"{API}/receipts", json={"source": "supplier", "lines": lines})
    assert r.status_code == 201, r.text
    rc = r.json()
    assert set(rc["supplier_name"].split(", ")) == {"Metall", "Kraska Savdo"}
    assert {ln["product_name"]: ln["supplier_name"] for ln in rc["lines"]} == {
        "Nasos": "Metall", "Kraska": "Kraska Savdo", "List 3mm": "Metall"}
    assert (await c.get(f"{API}/pending")).json() == []
    assert await _stock(c, a) == 4 and await _stock(c, k) == 10 and await _stock(c, b) == 3
    # Filtering receipts by a supplier finds the mixed batch
    for s_ in (sp, sp2):
        got = (await c.get(f"{API}/receipts", params={"supplier_id": s_["id"]})).json()
        assert any(d["id"] == rc["id"] for d in got)
    # A purchase line must still match its own product
    await _buy(c, sp2, [(k, 1)])
    tx = (await c.get(f"{API}/pending")).json()[0]["lines"][0]["taminot_tx_id"]
    r = await c.post(f"{API}/receipts", json={"source": "supplier", "lines": [
        {"product_id": a["id"], "taminot_tx_id": tx, "qty": 1}]})
    assert r.status_code == 422


async def test_pending_loads_are_off_by_default(client, db_engine, alerts):
    """No separate ta'minotchi: a purchase in Ta'minot qarzlari is money only and never
    appears as a pending load; goods are entered directly as a kirim."""
    from app.models.system import SystemSetting
    c, sp, a, _, _ = await _setup(client, db_engine)
    async with _session(db_engine)() as db:
        (await db.get(SystemSetting, "OMBOR_PENDING_LOADS")).value = None
        await db.commit()
    await _buy(c, sp, [(a, 5)])
    assert (await c.get(f"{API}/pending")).json() == []
    summ = (await c.get(f"{API}/summary")).json()
    assert summ["pending_enabled"] is False and summ["pending_loads"] == 0
    assert await _stock(c, a) == 0
    r = await c.post(f"{API}/receipts", json={"source": "supplier", "lines": [{"product_id": a["id"], "qty": 5}]})
    assert r.status_code == 201 and await _stock(c, a) == 5


def test_migration_module_loads():
    path = Path(__file__).resolve().parents[1] / "alembic/versions/20261202_01_ombor_kirim_chiqim.py"
    spec = importlib.util.spec_from_file_location("m20261202", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.down_revision == "20261201_01"
