"""
app/wallet/models/payment_method.py

Payment Method Configuration - Single Source of Truth
All payment methods are defined and managed here.
Consumed by accommodation, events, and admin modules.
"""

from datetime import datetime, timezone
import sqlalchemy as sa
from sqlalchemy import Column, BigInteger, String, Boolean, DateTime, Text, JSON, ForeignKey, Numeric
from sqlalchemy.orm import relationship
from app.extensions import db
from app.models.base import BaseModel


class PaymentMethodConfig(BaseModel):
    """
    Configuration for available payment methods in the system.
    Admin can enable/disable payment methods globally.
    """
    __tablename__ = 'payment_method_configs'

    # Payment method identification
    method_id = Column(String(50), nullable=False, unique=True, index=True)
    display_name = Column(String(100), nullable=False)
    method_type = Column(String(50), nullable=False)

    # Provider details
    provider_name = Column(String(50), nullable=False)
    country_code = Column(String(2), nullable=False)

    # Configuration
    is_enabled = Column(Boolean, default=True, nullable=False)
    is_active = Column(Boolean, default=False, nullable=False)
    requires_phone = Column(Boolean, default=False, nullable=False)

    # API Configuration
    api_key = Column(String(255), nullable=True)
    api_secret = Column(String(255), nullable=True)
    sandbox_url = Column(String(255), nullable=True)
    production_url = Column(String(255), nullable=True)
    use_sandbox = Column(Boolean, default=True, nullable=False)

    # Supported currencies
    supported_currencies = Column(JSON, default=list)
    # Per-method capabilities; policy services must not infer these from
    # method_type because providers can support different timing rules.
    allowed_timings = Column(
        JSON,
        default=list,
        server_default="[]",
        nullable=False,
    )
    # Administrative capability switch. Wallet also requires a registered
    # MarketplaceCollectionIntegrationRegistry adapter with availability,
    # collection and verification behavior before any external method surfaces.
    # This flag alone never proves that a provider integration is implemented.
    marketplace_collection_implemented = Column(
        Boolean,
        default=False,
        server_default=sa.text('false'),
        nullable=False,
    )

    # Limits and fees
    min_amount = Column(Numeric(10, 2), default=0.00)
    max_amount = Column(Numeric(10, 2), default=1000000.00)
    transaction_fee = Column(Numeric(5, 4), default=0.0000)

    # Additional configuration
    config_json = Column(JSON, default=dict)

    # Status and audit
    last_tested_at = Column(DateTime(timezone=True), nullable=True)
    last_test_result = Column(String(20), nullable=True)
    last_error_message = Column(Text, nullable=True)

    # Metadata
    updated_by = Column(BigInteger, nullable=True)

    def __init__(self, method_id, display_name, method_type, provider_name, country_code, **kwargs):
        self.method_id = method_id
        self.display_name = display_name
        self.method_type = method_type
        self.provider_name = provider_name
        self.country_code = country_code
        for key, value in kwargs.items():
            if hasattr(self, key):
                setattr(self, key, value)

    @property
    def is_available(self):
        return self.is_enabled and self.is_active

    @property
    def api_url(self):
        return self.sandbox_url if self.use_sandbox else self.production_url

    def supports_currency(self, currency):
        return currency.upper() in [c.upper() for c in self.supported_currencies or []]

    def calculate_fee(self, amount):
        return float(amount) * float(self.transaction_fee or 0)

    def to_audit_dict(self) -> dict:
        """Return allowlisted fields for audit logging."""
        # AUDIT_FIELDS - explicit allowlist for audit snapshots
        audit_fields = (
            'provider_name', 'method_type', 'country_code',
            'is_enabled', 'is_active', 'requires_phone',
            'supported_currencies', 'allowed_timings',
            'min_amount', 'max_amount', 'transaction_fee',
            'use_sandbox', 'marketplace_collection_implemented',
        )
        snapshot = {f: getattr(self, f) for f in audit_fields}
        # Credential presence indicators only - never the actual values
        snapshot['api_key_configured'] = bool(self.api_key)
        snapshot['api_secret_configured'] = bool(self.api_secret)
        snapshot['webhook_configured'] = bool(self.config_json.get('webhook_url') if isinstance(self.config_json, dict) else False)
        snapshot['sandbox_configured'] = bool(self.sandbox_url)
        snapshot['production_configured'] = bool(self.production_url)
        # config_json is sanitized by the audit service as SENSITIVE_MARKER_KEYS
        snapshot['config_json_present'] = bool(self.config_json)
        return snapshot

    @classmethod
    def get_available_methods(cls, currency=None):
        query = cls.query.filter(cls.is_enabled == True, cls.is_active == True)
        if currency:
            methods = query.all()
            return [m for m in methods if m.supports_currency(currency)]
        return query.all()

    @classmethod
    def get_by_id(cls, method_id):
        return cls.query.filter_by(method_id=method_id).first()

    @classmethod
    def initialize_defaults(cls):
        defaults = [
            {
                'method_id': 'wallet',
                'display_name': 'AFCON360 Wallet',
                'method_type': 'wallet',
                'provider_name': 'afcon360',
                'country_code': 'UG',
                'is_enabled': True,
                'is_active': True,
                'requires_phone': False,
                'supported_currencies': ['UGX', 'KES', 'NGN', 'USD', 'EUR', 'GBP'],
                'allowed_timings': ['pay_now', 'deposit', 'pay_on_completion'],
                'min_amount': 0.00,
                'max_amount': 10000000.00,
                'transaction_fee': 0.0000,
                'marketplace_collection_implemented': True
            },
            {
                'method_id': 'cash',
                'display_name': 'Cash',
                'method_type': 'cash',
                'provider_name': 'afcon360',
                'country_code': 'UG',
                'is_enabled': True,
                'is_active': True,
                'requires_phone': False,
                'supported_currencies': ['UGX', 'KES', 'NGN', 'USD', 'EUR', 'GBP'],
                'allowed_timings': ['pay_on_arrival', 'pay_on_completion'],
                'min_amount': 0.00,
                'max_amount': 10000000.00,
                'transaction_fee': 0.0000,
                'marketplace_collection_implemented': True
            },
            {
                'method_id': 'mobile_money_mtn_ug',
                'display_name': 'MTN Mobile Money Uganda',
                'method_type': 'mobile_money',
                'provider_name': 'mtn',
                'country_code': 'UG',
                'is_enabled': False,
                'is_active': False,
                'requires_phone': True,
                'supported_currencies': ['UGX'],
                'allowed_timings': [],
                'min_amount': 500.00,
                'max_amount': 5000000.00,
                'transaction_fee': 0.0100,
                'sandbox_url': 'https://sandbox.mtn.co.ug/momo/api/v1',
                'production_url': 'https://api.mtn.co.ug/momo/api/v1'
            },
            {
                'method_id': 'mobile_money_airtel_ug',
                'display_name': 'Airtel Money Uganda',
                'method_type': 'mobile_money',
                'provider_name': 'airtel',
                'country_code': 'UG',
                'is_enabled': False,
                'is_active': False,
                'requires_phone': True,
                'supported_currencies': ['UGX'],
                'allowed_timings': [],
                'min_amount': 500.00,
                'max_amount': 5000000.00,
                'transaction_fee': 0.0100,
                'sandbox_url': 'https://sandbox.airtel.com/airtel-money/api/v1',
                'production_url': 'https://api.airtel.com/airtel-money/api/v1'
            },
            {
                'method_id': 'mobile_money_mpesa_ke',
                'display_name': 'M-PESA Kenya',
                'method_type': 'mobile_money',
                'provider_name': 'safaricom',
                'country_code': 'KE',
                'is_enabled': False,
                'is_active': False,
                'requires_phone': True,
                'supported_currencies': ['KES'],
                'allowed_timings': [],
                'min_amount': 10.00,
                'max_amount': 700000.00,
                'transaction_fee': 0.0100,
                'sandbox_url': 'https://sandbox.safaricom.co.ke/mpesa/api/v1',
                'production_url': 'https://api.safaricom.co.ke/mpesa/api/v1'
            },
            {
                'method_id': 'mobile_money_mtn_ng',
                'display_name': 'MTN Mobile Money Nigeria',
                'method_type': 'mobile_money',
                'provider_name': 'mtn',
                'country_code': 'NG',
                'is_enabled': False,
                'is_active': False,
                'requires_phone': True,
                'supported_currencies': ['NGN'],
                'allowed_timings': [],
                'min_amount': 100.00,
                'max_amount': 10000000.00,
                'transaction_fee': 0.0100,
                'sandbox_url': 'https://sandbox.mtn.com.ng/momo/api/v1',
                'production_url': 'https://api.mtn.com.ng/momo/api/v1'
            },
            {
                'method_id': 'mobile_money_airtel_ng',
                'display_name': 'Airtel Money Nigeria',
                'method_type': 'mobile_money',
                'provider_name': 'airtel',
                'country_code': 'NG',
                'is_enabled': False,
                'is_active': False,
                'requires_phone': True,
                'supported_currencies': ['NGN'],
                'allowed_timings': [],
                'min_amount': 100.00,
                'max_amount': 10000000.00,
                'transaction_fee': 0.0100,
                'sandbox_url': 'https://sandbox.airtel.com.ng/airtel-money/api/v1',
                'production_url': 'https://api.airtel.com.ng/airtel-money/api/v1'
            },
            {
                'method_id': 'mock_gateway',
                'display_name': 'Test Gateway (Sandbox)',
                'method_type': 'test',
                'provider_name': 'afcon360_mock',
                'country_code': 'UG',
                'is_enabled': False,
                'is_active': False,
                'requires_phone': False,
                'supported_currencies': ['UGX', 'USD'],
                'allowed_timings': [],
                'min_amount': 0.00,
                'max_amount': 10000000.00,
                'transaction_fee': 0.0000,
                'config_json': {'test_mode': True},
            }
        ]

        try:
            # Defaults can be initialized by multiple workers at once (for
            # example, a deployment command overlapping first-request setup).
            # A SELECT-then-INSERT sequence races on the unique method_id
            # constraint. Use the database's atomic conflict handling so one
            # worker creates each method and the others leave it untouched.
            dialect_name = db.session.get_bind().dialect.name
            if dialect_name == "postgresql":
                from sqlalchemy.dialects.postgresql import insert as dialect_insert
            elif dialect_name == "sqlite":
                from sqlalchemy.dialects.sqlite import insert as dialect_insert
            else:
                dialect_insert = None

            if dialect_insert is not None:
                for default_config in defaults:
                    values = dict(default_config)
                    values.setdefault("is_deleted", False)
                    values.setdefault("deleted_at", None)
                    statement = (
                        dialect_insert(cls.__table__)
                        .values(**values)
                        .on_conflict_do_nothing(
                            index_elements=[cls.__table__.c.method_id]
                        )
                    )
                    db.session.execute(statement)
            else:
                # Retain compatibility with other supported SQL dialects.
                # These adapters do not expose a common portable upsert API.
                for default_config in defaults:
                    existing = cls.query.filter_by(
                        method_id=default_config["method_id"]
                    ).first()
                    if not existing:
                        db.session.add(cls(**default_config))

            db.session.commit()
        except Exception:
            db.session.rollback()
            raise


class EventPaymentPreference(BaseModel):
    """
    Event owner's payment preferences for their events.
    Allows event owners to specify which payment methods they accept.
    """
    __tablename__ = 'event_payment_preferences'

    # Event identification
    event_id = Column(BigInteger, ForeignKey('events.id', ondelete='CASCADE'), nullable=False)
    user_id = Column(BigInteger, ForeignKey('users.id', ondelete='CASCADE'), nullable=False)

    # Payment method preferences
    accepted_methods = Column(JSON, default=list)
    preferred_currency = Column(String(3), nullable=False, default='UGX')

    # Wallet preferences
    auto_convert_wallet = Column(Boolean, default=True, nullable=False)
    wallet_conversion_rate = Column(Numeric(10, 6), default=1.000000, nullable=False)

    # Additional settings
    payment_settings = Column(JSON, default=dict)

    # Relationships
    event = relationship("Event", backref="payment_preferences")
    user = relationship("User", foreign_keys=[user_id])

    def __init__(self, event_id, user_id, preferred_currency='UGX'):
        self.event_id = event_id
        self.user_id = user_id
        self.preferred_currency = preferred_currency

    def accepts_method(self, method_id):
        return method_id in self.accepted_methods

    def set_accepted_methods(self, method_ids):
        self.accepted_methods = method_ids

    def get_available_methods(self):
        available_methods = PaymentMethodConfig.get_available_methods(self.preferred_currency)
        return [m for m in available_methods if m.method_id in self.accepted_methods]

    @classmethod
    def get_or_create(cls, event_id, user_id, preferred_currency='UGX'):
        preference = cls.query.filter_by(event_id=event_id).first()
        if not preference:
            preference = cls(event_id=event_id, user_id=user_id, preferred_currency=preferred_currency)
            available_methods = PaymentMethodConfig.get_available_methods(preferred_currency)
            preference.set_accepted_methods([m.method_id for m in available_methods])
            db.session.add(preference)
            db.session.commit()
        return preference