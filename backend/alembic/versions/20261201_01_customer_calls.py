"""Mijozlar bilan bog'lanish: customer_calls table + customer_calls permission

Revision ID: 20261201_01
Revises: 20261123_01
Create Date: 2026-12-01

One NEW table. The only change to existing rows: roles that hold a sales (`orders`)
permission get the same verbs on the new `customer_calls` module (orders:* →
customer_calls:*, orders:read → customer_calls:read, ...), so the sales team sees
the new page on deploy. Wildcard roles (`*`, `*:*`, `*:read`) are covered already
and are left alone.
"""
import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261201_01"
down_revision: Union[str, None] = "20261123_01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SRC = "orders"
DST = "customer_calls"


def _load(perms):
    if perms is None:
        return [], None
    data = perms
    if isinstance(data, str):
        data = json.loads(data)
    if isinstance(data, dict):
        return list(data.get("permissions") or []), data
    if isinstance(data, list):
        return list(data), None
    return [], None


def _save(conn, rid, items, container):
    if container is not None:
        container = dict(container)
        container["permissions"] = items
        newval = container
    else:
        newval = items
    conn.execute(
        sa.text("UPDATE roles SET permissions = CAST(:p AS jsonb) WHERE id = CAST(:id AS uuid)"),
        {"p": json.dumps(newval), "id": str(rid)},
    )


def upgrade() -> None:
    op.create_table(
        "customer_calls",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("unit_no", sa.Integer(), server_default="1", nullable=False),
        sa.Column("status", sa.String(20), server_default="not_called", nullable=False),
        sa.Column("source", sa.String(20), nullable=True),
        sa.Column("rating", sa.SmallInteger(), nullable=True),
        sa.Column("coal_amount", sa.Numeric(10, 2), nullable=True),
        sa.Column("coal_period", sa.String(10), nullable=True),
        sa.Column("coal_note", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("called_by_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("called_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("order_id", "unit_no", name="uq_customer_calls_order_unit"),
        sa.CheckConstraint("rating IS NULL OR (rating BETWEEN 1 AND 5)", name="ck_customer_calls_rating"),
        sa.CheckConstraint("unit_no >= 1", name="ck_customer_calls_unit_no"),
    )
    op.create_index("ix_customer_calls_order_id", "customer_calls", ["order_id"])
    op.create_index("ix_customer_calls_status", "customer_calls", ["status"])
    op.create_index("ix_customer_calls_source", "customer_calls", ["source"])

    grant_permissions(op.get_bind())


def downgrade() -> None:
    revoke_permissions(op.get_bind())
    op.drop_table("customer_calls")


def grant_permissions(conn) -> None:
    """Give every role the customer_calls verbs it already has on orders."""
    for rid, perms in conn.execute(sa.text("SELECT id, permissions FROM roles")).fetchall():
        items, container = _load(perms)
        verbs = [p.split(":", 1)[1] for p in items
                 if isinstance(p, str) and p.startswith(f"{SRC}:")]
        add = [f"{DST}:{v}" for v in verbs if f"{DST}:{v}" not in items]
        if add:
            _save(conn, rid, items + add, container)


def revoke_permissions(conn) -> None:
    for rid, perms in conn.execute(sa.text("SELECT id, permissions FROM roles")).fetchall():
        items, container = _load(perms)
        kept = [p for p in items if not (isinstance(p, str) and p.startswith(f"{DST}:"))]
        if len(kept) != len(items):
            _save(conn, rid, kept, container)
