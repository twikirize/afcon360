"""Add bounded marketplace fare authorization and invoice revisions.

Revision ID: 20261228120000
Revises: 20261214010000
Create Date: 2026-12-28
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "20261228120000"
down_revision = "20261214010000"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "wallet_marketplace_invoices",
        sa.Column("quoted_amount", sa.Numeric(18, 6), nullable=True),
    )
    op.execute(
        "UPDATE wallet_marketplace_invoices "
        "SET quoted_amount = amount WHERE quoted_amount IS NULL"
    )
    op.alter_column(
        "wallet_marketplace_invoices",
        "quoted_amount",
        existing_type=sa.Numeric(18, 6),
        nullable=False,
    )

    # The original rider quote is a contractual fact, not a mutable pricing
    # field. Authorized changes update amount and append a revision row only.
    op.execute("""
        CREATE FUNCTION wallet_enforce_marketplace_quoted_amount_immutable()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $function$
        BEGIN
            IF NEW.quoted_amount IS DISTINCT FROM OLD.quoted_amount THEN
                RAISE EXCEPTION
                    'wallet marketplace invoice quoted_amount is immutable'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_wallet_marketplace_quoted_amount_immutable
        BEFORE UPDATE OF quoted_amount ON wallet_marketplace_invoices
        FOR EACH ROW
        EXECUTE FUNCTION wallet_enforce_marketplace_quoted_amount_immutable();
    """)

    op.create_table(
        "wallet_marketplace_invoice_authorizations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("payer_user_id", sa.BigInteger(), nullable=False),
        sa.Column("max_amount", sa.Numeric(18, 6), nullable=False),
        sa.Column("currency", sa.String(length=10), nullable=False),
        sa.Column("authorization_method", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False),
        sa.Column("pricing_policy_version", sa.String(length=64), nullable=True),
        sa.Column("pricing_policy_digest", sa.String(length=64), nullable=True),
        sa.Column(
            "authorization_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("authorized_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("max_amount > 0", name="ck_marketplace_authorization_max_positive"),
        sa.CheckConstraint(
            "status IN ('active', 'revoked', 'consumed', 'expired')",
            name="ck_marketplace_authorization_status_valid",
        ),
        sa.CheckConstraint(
            "authorization_method IN ('transaction_pin', 'explicit_consent')",
            name="ck_marketplace_authorization_method_valid",
        ),
        sa.ForeignKeyConstraint(
            ["invoice_id"], ["wallet_marketplace_invoices.id"],
            name="fk_marketplace_authorization_invoice", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["payer_user_id"], ["users.id"],
            name="fk_marketplace_authorization_payer", ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_wallet_marketplace_invoice_authorizations"),
        sa.UniqueConstraint(
            "invoice_id", "idempotency_key",
            name="uq_marketplace_authorization_invoice_idempotency",
        ),
    )
    op.create_index(
        "ix_marketplace_authorization_payer_status",
        "wallet_marketplace_invoice_authorizations",
        ["payer_user_id", "status"],
    )
    op.create_index(
        "ix_marketplace_authorization_expiry",
        "wallet_marketplace_invoice_authorizations",
        ["status", "expires_at"],
    )
    op.create_index(
        "uq_marketplace_authorization_active_invoice",
        "wallet_marketplace_invoice_authorizations",
        ["invoice_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )

    op.create_table(
        "wallet_marketplace_invoice_revisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("authorization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("previous_amount", sa.Numeric(18, 6), nullable=False),
        sa.Column("revised_amount", sa.Numeric(18, 6), nullable=False),
        sa.Column("currency", sa.String(length=10), nullable=False),
        sa.Column("reason_code", sa.String(length=50), nullable=False),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False),
        sa.Column(
            "db_transaction_id",
            sa.BigInteger(),
            server_default=sa.text("txid_current()"),
            nullable=False,
        ),
        sa.Column(
            "revision_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("previous_amount >= 0", name="ck_marketplace_revision_previous_nonnegative"),
        sa.CheckConstraint("revised_amount > 0", name="ck_marketplace_revision_amount_positive"),
        sa.ForeignKeyConstraint(
            ["invoice_id"], ["wallet_marketplace_invoices.id"],
            name="fk_marketplace_revision_invoice", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["authorization_id"], ["wallet_marketplace_invoice_authorizations.id"],
            name="fk_marketplace_revision_authorization", ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_wallet_marketplace_invoice_revisions"),
        sa.UniqueConstraint(
            "invoice_id", "revision_number",
            name="uq_marketplace_revision_invoice_number",
        ),
        sa.UniqueConstraint(
            "invoice_id", "idempotency_key",
            name="uq_marketplace_revision_invoice_idempotency",
        ),
    )
    op.create_index(
        "ix_marketplace_revision_invoice_created",
        "wallet_marketplace_invoice_revisions",
        ["invoice_id", "created_at"],
    )

    # Every current-amount change must have a matching fare-revision
    # record inserted in the same transaction before the invoice is updated.
    op.execute("""
        CREATE FUNCTION wallet_require_marketplace_invoice_amount_revision()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $function$
        BEGIN
            IF NEW.amount IS DISTINCT FROM OLD.amount
               AND NOT EXISTS (
                    SELECT 1
                    FROM wallet_marketplace_invoice_revisions revision
                    WHERE revision.invoice_id = OLD.id
                      AND revision.previous_amount = OLD.amount
                      AND revision.revised_amount = NEW.amount
                      AND upper(revision.currency) = upper(NEW.currency)
                      AND revision.db_transaction_id = txid_current()
                      AND revision.revision_number = (
                          SELECT MAX(latest.revision_number)
                          FROM wallet_marketplace_invoice_revisions latest
                          WHERE latest.invoice_id = OLD.id
                      )
               ) THEN
                RAISE EXCEPTION
                    'wallet marketplace invoice amount changes require a matching fare revision'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_wallet_marketplace_amount_requires_revision
        BEFORE UPDATE OF amount ON wallet_marketplace_invoices
        FOR EACH ROW
        EXECUTE FUNCTION wallet_require_marketplace_invoice_amount_revision();
    """)

    # Fare revisions are an audit ledger. Prevent application-level UPDATE,
    # DELETE and TRUNCATE, not merely mutation by service convention.
    op.execute("""
        CREATE FUNCTION wallet_reject_marketplace_invoice_revision_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $function$
        BEGIN
            RAISE EXCEPTION
                'wallet marketplace invoice revisions are append-only'
                USING ERRCODE = 'check_violation';
            RETURN NULL;
        END;
        $function$;
    """)
    op.execute("""
        CREATE TRIGGER trg_wallet_marketplace_invoice_revisions_no_row_mutation
        BEFORE UPDATE OR DELETE ON wallet_marketplace_invoice_revisions
        FOR EACH ROW
        EXECUTE FUNCTION wallet_reject_marketplace_invoice_revision_mutation();
    """)
    op.execute("""
        CREATE TRIGGER trg_wallet_marketplace_invoice_revisions_no_truncate
        BEFORE TRUNCATE ON wallet_marketplace_invoice_revisions
        FOR EACH STATEMENT
        EXECUTE FUNCTION wallet_reject_marketplace_invoice_revision_mutation();
    """)


def downgrade():
    bind = op.get_bind()
    for table in (
        "wallet_marketplace_invoice_revisions",
        "wallet_marketplace_invoice_authorizations",
    ):
        if bind.execute(sa.text(f'SELECT EXISTS (SELECT 1 FROM "{table}" LIMIT 1)')).scalar():
            raise RuntimeError(
                f"Refusing to discard {table} records. Reconcile/export authorization "
                "and fare-revision audit data through a reviewed forward migration."
            )

    op.execute(
        "DROP TRIGGER IF EXISTS trg_wallet_marketplace_invoice_revisions_no_row_mutation "
        "ON wallet_marketplace_invoice_revisions"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_wallet_marketplace_invoice_revisions_no_truncate "
        "ON wallet_marketplace_invoice_revisions"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS wallet_reject_marketplace_invoice_revision_mutation()"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_wallet_marketplace_amount_requires_revision "
        "ON wallet_marketplace_invoices"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS wallet_require_marketplace_invoice_amount_revision()"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_wallet_marketplace_quoted_amount_immutable "
        "ON wallet_marketplace_invoices"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS wallet_enforce_marketplace_quoted_amount_immutable()"
    )

    op.drop_index(
        "ix_marketplace_revision_invoice_created",
        table_name="wallet_marketplace_invoice_revisions",
    )
    op.drop_table("wallet_marketplace_invoice_revisions")
    op.drop_index(
        "uq_marketplace_authorization_active_invoice",
        table_name="wallet_marketplace_invoice_authorizations",
    )
    op.drop_index(
        "ix_marketplace_authorization_expiry",
        table_name="wallet_marketplace_invoice_authorizations",
    )
    op.drop_index(
        "ix_marketplace_authorization_payer_status",
        table_name="wallet_marketplace_invoice_authorizations",
    )
    op.drop_table("wallet_marketplace_invoice_authorizations")
    op.drop_column("wallet_marketplace_invoices", "quoted_amount")
