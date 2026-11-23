"""Ishbay / KPI: piece_rates + piece_work_entries

Revision ID: 20261123_01
Revises: 20261009_01
Create Date: 2026-11-23

Two NEW tables only. No existing table or row is changed.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261123_01"
down_revision: Union[str, None] = "20261009_01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _timestamps():
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "piece_rates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("product_label", sa.String(50), nullable=True),
        sa.Column("department_type", sa.String(20), server_default="assembly", nullable=False),
        sa.Column("price", sa.Numeric(14, 2), nullable=False),
        sa.Column("status", sa.String(10), server_default="active", nullable=False),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        *_timestamps(),
    )
    op.create_index("ix_piece_rates_status", "piece_rates", ["status"])

    op.create_table(
        "piece_work_entries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("work_date", sa.Date(), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rate_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("piece_rates.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price", sa.Numeric(14, 2), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("unit_code", sa.String(50), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("status", sa.String(10), server_default="active", nullable=False),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        *_timestamps(),
    )
    op.create_index("ix_piece_work_entries_work_date", "piece_work_entries", ["work_date"])
    op.create_index("ix_piece_work_entries_employee_id", "piece_work_entries", ["employee_id"])
    op.create_index("ix_piece_work_entries_rate_id", "piece_work_entries", ["rate_id"])
    op.create_index("ix_piece_work_entries_status", "piece_work_entries", ["status"])


def downgrade() -> None:
    op.drop_table("piece_work_entries")
    op.drop_table("piece_rates")
