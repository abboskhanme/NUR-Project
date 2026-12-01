"""Ta'minot: one common supply — merge «tashqi» into «ichki»

Revision ID: 20261202_04
Revises: 20261202_03
Create Date: 2026-12-01

User decision: no more ichki/tashqi split — one Ta'minot. Nothing is deleted:
  - every tashqi supplier / product / purchase list keeps its origin in a new
    `legacy_scope` column, then gets scope = 'ichki' (the single storage scope);
  - a tashqi supplier whose name already exists in ichki is renamed «<name> (tashqi)»
    (unique index on (scope, lower(name)));
  - roles holding supply_tashqi:<verb> also get supply_ichki:<verb>, so nobody
    loses access to suppliers they could see before.
Downgrade restores the scope from `legacy_scope` (role grants are left as they are).
"""
import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261202_04"
down_revision: Union[str, None] = "20261202_03"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = ("taminot_suppliers", "taminot_products", "taminot_purchase_lists")


def _load(perms):
    data = json.loads(perms) if isinstance(perms, str) else perms
    if isinstance(data, dict):
        return list(data.get("permissions") or []), data
    if isinstance(data, list):
        return list(data), None
    return [], None


def upgrade() -> None:
    for t in TABLES:
        op.add_column(t, sa.Column("legacy_scope", sa.String(10), nullable=True))
        op.execute(f"UPDATE {t} SET legacy_scope = scope WHERE scope = 'tashqi'")
    op.execute("""
        UPDATE taminot_suppliers t SET name = t.name || ' (tashqi)'
        WHERE t.scope = 'tashqi' AND EXISTS (
            SELECT 1 FROM taminot_suppliers i WHERE i.scope = 'ichki' AND lower(i.name) = lower(t.name))
    """)
    for t in TABLES:
        op.execute(f"UPDATE {t} SET scope = 'ichki' WHERE scope = 'tashqi'")

    conn = op.get_bind()
    for rid, perms in conn.execute(sa.text("SELECT id, permissions FROM roles")).fetchall():
        items, container = _load(perms)
        verbs = [p.split(":", 1)[1] for p in items if isinstance(p, str) and p.startswith("supply_tashqi:")]
        add = [f"supply_ichki:{v}" for v in verbs if f"supply_ichki:{v}" not in items]
        if add:
            new = items + add
            val = dict(container, permissions=new) if container is not None else new
            conn.execute(sa.text("UPDATE roles SET permissions = CAST(:p AS jsonb) WHERE id = CAST(:id AS uuid)"),
                         {"p": json.dumps(val), "id": str(rid)})


def downgrade() -> None:
    for t in TABLES:
        op.execute(f"UPDATE {t} SET scope = legacy_scope WHERE legacy_scope IS NOT NULL")
        op.drop_column(t, "legacy_scope")
