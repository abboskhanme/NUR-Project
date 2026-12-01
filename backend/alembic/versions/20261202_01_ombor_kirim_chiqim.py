"""Kirim-chiqim (ombor nazorati): ombor_* tables, opening balance, go-live stamp

Revision ID: 20261202_01
Revises: 20261201_01
Create Date: 2026-12-01

NEW tables only (see docs/SPEC.md). No existing table or row is changed or dropped.
Data written:
  - one `opening` movement per Ta'minot product (archived ones too) with a POSITIVE Ta'minot qoldiq
    (purchase − consume + adjust, archived transactions excluded), so the ombor
    qoldiq continues from today's figure;
  - system_settings OMBOR_STARTED_AT = now(): Ta'minot purchases after this moment
    become "pending loads" that the omborchi must count and confirm.
No role gets the new `ombor` permission automatically (separation of duties:
the ta'minotchi must not confirm his own loads) — super-admin assigns it.
Autogenerate also proposed unrelated DROP/ALTERs on other tables — removed.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261202_01"
down_revision: Union[str, None] = "20261201_01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('ombor_attachments',
    sa.Column('owner_type', sa.String(length=12), nullable=False),
    sa.Column('owner_id', sa.UUID(), nullable=False),
    sa.Column('filename', sa.String(length=255), nullable=False),
    sa.Column('content_type', sa.String(length=100), nullable=False),
    sa.Column('size_bytes', sa.Integer(), nullable=False),
    sa.Column('data', sa.LargeBinary(), nullable=False),
    sa.Column('uploaded_by_id', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['uploaded_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_ombor_attachments_owner_id'), 'ombor_attachments', ['owner_id'], unique=False)
    op.create_table('ombor_counts',
    sa.Column('number', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('count_date', sa.Date(), nullable=False),
    sa.Column('scope', sa.String(length=10), nullable=True),
    sa.Column('responsible_employee_id', sa.UUID(), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('status', sa.String(length=12), server_default='draft', nullable=False),
    sa.Column('confirmed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('confirmed_by_id', sa.UUID(), nullable=True),
    sa.Column('created_by_id', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('cancelled_by_id', sa.UUID(), nullable=True),
    sa.Column('cancel_reason', sa.Text(), nullable=True),
    sa.ForeignKeyConstraint(['cancelled_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['confirmed_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['responsible_employee_id'], ['employees.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('number')
    )
    op.create_index(op.f('ix_ombor_counts_count_date'), 'ombor_counts', ['count_date'], unique=False)
    op.create_index(op.f('ix_ombor_counts_responsible_employee_id'), 'ombor_counts', ['responsible_employee_id'], unique=False)
    op.create_index(op.f('ix_ombor_counts_status'), 'ombor_counts', ['status'], unique=False)
    op.create_table('ombor_movements',
    sa.Column('product_id', sa.UUID(), nullable=False),
    sa.Column('qty', sa.Numeric(precision=14, scale=3), nullable=False),
    sa.Column('kind', sa.String(length=12), nullable=False),
    sa.Column('doc_type', sa.String(length=12), nullable=False),
    sa.Column('doc_id', sa.UUID(), nullable=True),
    sa.Column('line_id', sa.UUID(), nullable=True),
    sa.Column('occurred_on', sa.Date(), nullable=False),
    sa.Column('unit_price', sa.Numeric(precision=16, scale=2), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('employee_id', sa.UUID(), nullable=True),
    sa.Column('created_by_id', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['product_id'], ['taminot_products.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_ombor_movements_created_at'), 'ombor_movements', ['created_at'], unique=False)
    op.create_index(op.f('ix_ombor_movements_doc_id'), 'ombor_movements', ['doc_id'], unique=False)
    op.create_index(op.f('ix_ombor_movements_employee_id'), 'ombor_movements', ['employee_id'], unique=False)
    op.create_index(op.f('ix_ombor_movements_kind'), 'ombor_movements', ['kind'], unique=False)
    op.create_index(op.f('ix_ombor_movements_occurred_on'), 'ombor_movements', ['occurred_on'], unique=False)
    op.create_index(op.f('ix_ombor_movements_product_id'), 'ombor_movements', ['product_id'], unique=False)
    op.create_table('ombor_norm_links',
    sa.Column('material_id', sa.UUID(), nullable=False),
    sa.Column('product_id', sa.UUID(), nullable=False),
    sa.Column('factor', sa.Numeric(precision=14, scale=4), server_default='1', nullable=False),
    sa.Column('created_by_id', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('factor > 0', name='ck_ombor_norm_links_factor'),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['material_id'], ['costing_materials.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['product_id'], ['taminot_products.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('material_id')
    )
    op.create_index(op.f('ix_ombor_norm_links_product_id'), 'ombor_norm_links', ['product_id'], unique=False)
    op.create_table('ombor_receipts',
    sa.Column('number', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('doc_date', sa.Date(), nullable=False),
    sa.Column('source', sa.String(length=20), nullable=False),
    sa.Column('supplier_id', sa.UUID(), nullable=True),
    sa.Column('employee_id', sa.UUID(), nullable=True),
    sa.Column('delivered_by', sa.String(length=255), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('status', sa.String(length=12), server_default='confirmed', nullable=False),
    sa.Column('created_by_id', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('cancelled_by_id', sa.UUID(), nullable=True),
    sa.Column('cancel_reason', sa.Text(), nullable=True),
    sa.ForeignKeyConstraint(['cancelled_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['supplier_id'], ['taminot_suppliers.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('number')
    )
    op.create_index(op.f('ix_ombor_receipts_doc_date'), 'ombor_receipts', ['doc_date'], unique=False)
    op.create_index(op.f('ix_ombor_receipts_employee_id'), 'ombor_receipts', ['employee_id'], unique=False)
    op.create_index(op.f('ix_ombor_receipts_source'), 'ombor_receipts', ['source'], unique=False)
    op.create_index(op.f('ix_ombor_receipts_status'), 'ombor_receipts', ['status'], unique=False)
    op.create_index(op.f('ix_ombor_receipts_supplier_id'), 'ombor_receipts', ['supplier_id'], unique=False)
    op.create_table('ombor_count_lines',
    sa.Column('count_id', sa.UUID(), nullable=False),
    sa.Column('product_id', sa.UUID(), nullable=False),
    sa.Column('system_qty', sa.Numeric(precision=14, scale=3), nullable=False),
    sa.Column('counted_qty', sa.Numeric(precision=14, scale=3), nullable=True),
    sa.Column('diff', sa.Numeric(precision=14, scale=3), nullable=False),
    sa.Column('unit_price', sa.Numeric(precision=16, scale=2), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('sort_order', sa.Integer(), server_default='0', nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('counted_qty IS NULL OR counted_qty >= 0', name='ck_ombor_count_lines_counted'),
    sa.ForeignKeyConstraint(['count_id'], ['ombor_counts.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['product_id'], ['taminot_products.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_ombor_count_lines_count_id'), 'ombor_count_lines', ['count_id'], unique=False)
    op.create_index(op.f('ix_ombor_count_lines_product_id'), 'ombor_count_lines', ['product_id'], unique=False)
    op.create_table('ombor_issues',
    sa.Column('number', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('doc_date', sa.Date(), nullable=False),
    sa.Column('employee_id', sa.UUID(), nullable=False),
    sa.Column('purpose', sa.String(length=20), nullable=False),
    sa.Column('service_ticket_id', sa.UUID(), nullable=True),
    sa.Column('order_id', sa.UUID(), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('status', sa.String(length=12), server_default='confirmed', nullable=False),
    sa.Column('created_by_id', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('cancelled_by_id', sa.UUID(), nullable=True),
    sa.Column('cancel_reason', sa.Text(), nullable=True),
    sa.ForeignKeyConstraint(['cancelled_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['order_id'], ['orders.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['service_ticket_id'], ['service_tickets.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('number')
    )
    op.create_index(op.f('ix_ombor_issues_doc_date'), 'ombor_issues', ['doc_date'], unique=False)
    op.create_index(op.f('ix_ombor_issues_employee_id'), 'ombor_issues', ['employee_id'], unique=False)
    op.create_index(op.f('ix_ombor_issues_order_id'), 'ombor_issues', ['order_id'], unique=False)
    op.create_index(op.f('ix_ombor_issues_purpose'), 'ombor_issues', ['purpose'], unique=False)
    op.create_index(op.f('ix_ombor_issues_service_ticket_id'), 'ombor_issues', ['service_ticket_id'], unique=False)
    op.create_index(op.f('ix_ombor_issues_status'), 'ombor_issues', ['status'], unique=False)
    op.create_table('ombor_receipt_lines',
    sa.Column('receipt_id', sa.UUID(), nullable=False),
    sa.Column('product_id', sa.UUID(), nullable=False),
    sa.Column('expected_qty', sa.Numeric(precision=14, scale=3), nullable=True),
    sa.Column('qty', sa.Numeric(precision=14, scale=3), nullable=False),
    sa.Column('unit_price', sa.Numeric(precision=16, scale=2), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('taminot_tx_id', sa.UUID(), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('sort_order', sa.Integer(), server_default='0', nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('qty >= 0', name='ck_ombor_receipt_lines_qty'),
    sa.ForeignKeyConstraint(['product_id'], ['taminot_products.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['receipt_id'], ['ombor_receipts.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['taminot_tx_id'], ['taminot_transactions.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_ombor_receipt_lines_taminot_tx_id', 'ombor_receipt_lines', ['taminot_tx_id'], unique=False)
    op.create_index(op.f('ix_ombor_receipt_lines_product_id'), 'ombor_receipt_lines', ['product_id'], unique=False)
    op.create_index(op.f('ix_ombor_receipt_lines_receipt_id'), 'ombor_receipt_lines', ['receipt_id'], unique=False)
    op.create_table('ombor_issue_lines',
    sa.Column('issue_id', sa.UUID(), nullable=False),
    sa.Column('product_id', sa.UUID(), nullable=False),
    sa.Column('qty', sa.Numeric(precision=14, scale=3), nullable=False),
    sa.Column('unit_price', sa.Numeric(precision=16, scale=2), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('sort_order', sa.Integer(), server_default='0', nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('qty > 0', name='ck_ombor_issue_lines_qty'),
    sa.ForeignKeyConstraint(['issue_id'], ['ombor_issues.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['product_id'], ['taminot_products.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_ombor_issue_lines_issue_id'), 'ombor_issue_lines', ['issue_id'], unique=False)
    op.create_index(op.f('ix_ombor_issue_lines_product_id'), 'ombor_issue_lines', ['product_id'], unique=False)

    # Opening balance = current Ta'minot qoldiq of every live product
    op.execute("""
        INSERT INTO ombor_movements
            (id, product_id, qty, kind, doc_type, occurred_on, unit_price, currency, created_at)
        SELECT gen_random_uuid(), p.id, s.qty, 'opening', 'opening',
               (now() AT TIME ZONE 'Asia/Tashkent')::date, p.unit_price, p.currency, now()
        FROM taminot_products p
        JOIN (
            SELECT product_id,
                   SUM(CASE kind WHEN 'purchase' THEN qty WHEN 'consume' THEN -qty
                                 WHEN 'adjust' THEN qty ELSE 0 END) AS qty
            FROM taminot_transactions
            WHERE deleted_at IS NULL AND product_id IS NOT NULL
            GROUP BY product_id
        ) s ON s.product_id = p.id
        WHERE s.qty > 0   -- archived products keep their stock; negative Ta'minot stock is not carried
    """)
    op.execute("""
        INSERT INTO system_settings (key, value, created_at, updated_at)
        VALUES ('OMBOR_STARTED_AT', to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"+00:00"'), now(), now())
        ON CONFLICT (key) DO NOTHING
    """)


def downgrade() -> None:
    op.execute("DELETE FROM system_settings WHERE key = 'OMBOR_STARTED_AT'")
    op.drop_table("ombor_issue_lines")
    op.drop_table("ombor_receipt_lines")
    op.drop_table("ombor_issues")
    op.drop_table("ombor_count_lines")
    op.drop_table("ombor_receipts")
    op.drop_table("ombor_norm_links")
    op.drop_table("ombor_movements")
    op.drop_table("ombor_counts")
    op.drop_table("ombor_attachments")
