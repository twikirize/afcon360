"""Create Wallet marketplace beneficiary settlement and receivable ledgers.

Revision ID: 20261230120000
Revises: 20261228120000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261230120000"
down_revision = "20261228120000"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "wallet_marketplace_settlements",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("service_code", sa.String(40), nullable=False),
        sa.Column("service_reference", sa.String(160), nullable=False),
        sa.Column("collection_method", sa.String(50), nullable=False),
        sa.Column("currency", sa.String(10), nullable=False),
        sa.Column("gross_amount", sa.Numeric(18, 6), nullable=False),
        sa.Column("commission_rate", sa.Numeric(7, 4), nullable=False),
        sa.Column("commission_amount", sa.Numeric(18, 6), nullable=False),
        sa.Column("provider_net_amount", sa.Numeric(18, 6), nullable=False),
        sa.Column("payout_schedule", sa.String(24), nullable=False, server_default="weekly"),
        sa.Column("policy_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["invoice_id"], ["wallet_marketplace_invoices.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_wallet_marketplace_settlements"),
        sa.UniqueConstraint("invoice_id", name="uq_marketplace_settlement_invoice"),
        sa.CheckConstraint("gross_amount > 0", name="ck_marketplace_settlement_gross_positive"),
        sa.CheckConstraint("commission_rate >= 0 AND commission_rate <= 100", name="ck_marketplace_settlement_commission_rate"),
        sa.CheckConstraint("commission_amount >= 0 AND provider_net_amount >= 0", name="ck_marketplace_settlement_amounts_nonnegative"),
        sa.CheckConstraint("status IN ('pending', 'partially_released', 'released', 'cash_commission_due', 'cash_owner_share_due', 'cash_recorded', 'review_required')", name="ck_marketplace_settlement_status"),
    )
    op.create_index("ix_marketplace_settlement_service_created", "wallet_marketplace_settlements", ["service_code", "created_at"])
    op.create_index("ix_marketplace_settlement_status", "wallet_marketplace_settlements", ["status"])

    op.create_table(
        "wallet_marketplace_settlement_lines",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("settlement_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("line_key", sa.String(100), nullable=False),
        sa.Column("line_type", sa.String(40), nullable=False),
        sa.Column("beneficiary_user_id", sa.BigInteger(), nullable=True),
        sa.Column("debtor_user_id", sa.BigInteger(), nullable=True),
        sa.Column("amount", sa.Numeric(18, 6), nullable=False),
        sa.Column("currency", sa.String(10), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("release_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("wallet_transaction_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("line_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["settlement_id"], ["wallet_marketplace_settlements.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["beneficiary_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["debtor_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["wallet_transaction_id"], ["transactions.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_wallet_marketplace_settlement_lines"),
        sa.UniqueConstraint("settlement_id", "line_key", name="uq_marketplace_settlement_line_key"),
        sa.CheckConstraint("amount > 0", name="ck_marketplace_settlement_line_positive"),
        sa.CheckConstraint("status IN ('pending', 'paid', 'partially_paid', 'cash_collected', 'receivable', 'cash_due_from_driver', 'cash_handover_pending', 'review_required')", name="ck_marketplace_settlement_line_status"),
    )
    op.create_index("ix_marketplace_settlement_line_due", "wallet_marketplace_settlement_lines", ["status", "release_at"])
    op.create_index("ix_marketplace_settlement_line_beneficiary", "wallet_marketplace_settlement_lines", ["beneficiary_user_id", "status"])
    op.create_index("ix_marketplace_settlement_line_debtor", "wallet_marketplace_settlement_lines", ["debtor_user_id", "status"])


def downgrade():
    op.drop_index("ix_marketplace_settlement_line_debtor", table_name="wallet_marketplace_settlement_lines")
    op.drop_index("ix_marketplace_settlement_line_beneficiary", table_name="wallet_marketplace_settlement_lines")
    op.drop_index("ix_marketplace_settlement_line_due", table_name="wallet_marketplace_settlement_lines")
    op.drop_table("wallet_marketplace_settlement_lines")
    op.drop_index("ix_marketplace_settlement_status", table_name="wallet_marketplace_settlements")
    op.drop_index("ix_marketplace_settlement_service_created", table_name="wallet_marketplace_settlements")
    op.drop_table("wallet_marketplace_settlements")
