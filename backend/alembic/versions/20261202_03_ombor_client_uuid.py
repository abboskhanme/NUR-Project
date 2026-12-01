"""Kirim-chiqim: idempotency key for receipts and issues

Revision ID: 20261202_03
Revises: 20261202_02
Create Date: 2026-12-01

A phone on a flaky network may send the same "Tasdiqlash" twice (the first POST
committed but the answer never arrived). The form generates one `client_uuid`;
the second POST returns the already-created document instead of a duplicate.
Additive: two nullable columns with unique indexes.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261202_03"
down_revision: Union[str, None] = "20261202_02"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for t in ("ombor_receipts", "ombor_issues"):
        op.add_column(t, sa.Column("client_uuid", sa.UUID(), nullable=True))
        op.create_index(f"ux_{t}_client_uuid", t, ["client_uuid"], unique=True)


def downgrade() -> None:
    for t in ("ombor_receipts", "ombor_issues"):
        op.drop_index(f"ux_{t}_client_uuid", table_name=t)
        op.drop_column(t, "client_uuid")
