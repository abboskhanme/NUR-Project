"""Kirim-chiqim: per-line photos, line weight (kg), product photos, files on disk

Revision ID: 20261202_02
Revises: 20261202_01
Create Date: 2026-12-01

Additive only: new nullable columns, one new table. `ombor_attachments.data`
becomes nullable — new files (incl. video) are stored on disk under UPLOAD_DIR.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261202_02"
down_revision: Union[str, None] = "20261202_01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("ombor_receipt_lines", sa.Column("weight_kg", sa.Numeric(14, 3), nullable=True))
    op.add_column("ombor_attachments", sa.Column("line_id", sa.UUID(), nullable=True))
    op.add_column("ombor_attachments", sa.Column("storage_key", sa.String(255), nullable=True))
    op.alter_column("ombor_attachments", "data", existing_type=sa.LargeBinary(), nullable=True)
    op.create_index("ix_ombor_attachments_line_id", "ombor_attachments", ["line_id"])
    op.create_table(
        "ombor_product_photos",
        sa.Column("product_id", sa.UUID(), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("storage_key", sa.String(255), nullable=False),
        sa.Column("uploaded_by_id", sa.UUID(), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["product_id"], ["taminot_products.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["uploaded_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("product_id"),
    )


def downgrade() -> None:
    op.drop_table("ombor_product_photos")
    op.drop_index("ix_ombor_attachments_line_id", table_name="ombor_attachments")
    op.execute("DELETE FROM ombor_attachments WHERE data IS NULL")
    op.alter_column("ombor_attachments", "data", existing_type=sa.LargeBinary(), nullable=False)
    op.drop_column("ombor_attachments", "storage_key")
    op.drop_column("ombor_attachments", "line_id")
    op.drop_column("ombor_receipt_lines", "weight_kg")
