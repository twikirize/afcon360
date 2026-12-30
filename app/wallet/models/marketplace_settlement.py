"""Wallet-owned beneficiary settlement records for marketplace obligations."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Numeric,
    String, UniqueConstraint, text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.extensions import db


class MarketplaceSettlement(db.Model):
    """Immutable calculation snapshot and lifecycle for one paid marketplace invoice.

    Collection and beneficiary distribution are separate financial events.
    The invoice/attempt/allocation remain the evidence of collection; this
    record snapshots the commission and beneficiary obligations.
    """

    __tablename__ = "wallet_marketplace_settlements"
    __table_args__ = (
        UniqueConstraint("invoice_id", name="uq_marketplace_settlement_invoice"),
        CheckConstraint("gross_amount > 0", name="ck_marketplace_settlement_gross_positive"),
        CheckConstraint("commission_rate >= 0 AND commission_rate <= 100",
                        name="ck_marketplace_settlement_commission_rate"),
        CheckConstraint("commission_amount >= 0 AND provider_net_amount >= 0",
                        name="ck_marketplace_settlement_amounts_nonnegative"),
        CheckConstraint(
            "status IN ('pending', 'partially_released', 'released', "
            "'cash_commission_due', 'cash_owner_share_due', 'cash_recorded', 'review_required')",
            name="ck_marketplace_settlement_status",
        ),
        Index("ix_marketplace_settlement_service_created", "service_code", "created_at"),
        Index("ix_marketplace_settlement_status", "status"),
    )

    id = db.Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    invoice_id = db.Column(
        UUID(as_uuid=True),
        ForeignKey("wallet_marketplace_invoices.id", ondelete="RESTRICT"),
        nullable=False,
    )
    service_code = db.Column(String(40), nullable=False)
    service_reference = db.Column(String(160), nullable=False)
    collection_method = db.Column(String(50), nullable=False)
    currency = db.Column(String(10), nullable=False)
    gross_amount = db.Column(Numeric(18, 6), nullable=False)
    commission_rate = db.Column(Numeric(7, 4), nullable=False)
    commission_amount = db.Column(Numeric(18, 6), nullable=False)
    provider_net_amount = db.Column(Numeric(18, 6), nullable=False)
    payout_schedule = db.Column(String(24), nullable=False, default="weekly")
    policy_snapshot = db.Column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    status = db.Column(String(32), nullable=False, default="pending", server_default="pending")
    created_at = db.Column(
        DateTime(timezone=True), nullable=False,
        default=lambda: datetime.now(timezone.utc), server_default=text("now()"),
    )
    updated_at = db.Column(
        DateTime(timezone=True), nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc), server_default=text("now()"),
    )
    completed_at = db.Column(DateTime(timezone=True), nullable=True)

    invoice = db.relationship(
        "MarketplaceInvoice",
        backref=db.backref("beneficiary_settlement", uselist=False),
    )
    lines = db.relationship(
        "MarketplaceSettlementLine",
        back_populates="settlement",
        cascade="all, delete-orphan",
        order_by="MarketplaceSettlementLine.created_at",
    )


class MarketplaceSettlementLine(db.Model):
    """One beneficiary or cash receivable component of a settlement."""

    __tablename__ = "wallet_marketplace_settlement_lines"
    __table_args__ = (
        UniqueConstraint("settlement_id", "line_key",
                         name="uq_marketplace_settlement_line_key"),
        CheckConstraint("amount > 0", name="ck_marketplace_settlement_line_positive"),
        CheckConstraint(
            "status IN ('pending', 'paid', 'partially_paid', 'cash_collected', "
            "'receivable', 'cash_due_from_driver', 'cash_handover_pending', 'review_required')",
            name="ck_marketplace_settlement_line_status",
        ),
        Index("ix_marketplace_settlement_line_due", "status", "release_at"),
        Index("ix_marketplace_settlement_line_beneficiary",
              "beneficiary_user_id", "status"),
        Index("ix_marketplace_settlement_line_debtor",
              "debtor_user_id", "status"),
    )

    id = db.Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    settlement_id = db.Column(
        UUID(as_uuid=True),
        ForeignKey("wallet_marketplace_settlements.id", ondelete="RESTRICT"),
        nullable=False,
    )
    line_key = db.Column(String(100), nullable=False)
    line_type = db.Column(String(40), nullable=False)
    beneficiary_user_id = db.Column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    debtor_user_id = db.Column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    amount = db.Column(Numeric(18, 6), nullable=False)
    currency = db.Column(String(10), nullable=False)
    status = db.Column(String(32), nullable=False, default="pending", server_default="pending")
    release_at = db.Column(DateTime(timezone=True), nullable=True)
    wallet_transaction_id = db.Column(
        UUID(as_uuid=True),
        ForeignKey("transactions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    metadata_json = db.Column(
        "line_metadata", JSONB, nullable=False, default=dict,
        server_default=text("'{}'::jsonb"),
    )
    created_at = db.Column(
        DateTime(timezone=True), nullable=False,
        default=lambda: datetime.now(timezone.utc), server_default=text("now()"),
    )
    paid_at = db.Column(DateTime(timezone=True), nullable=True)

    settlement = db.relationship("MarketplaceSettlement", back_populates="lines")
