from decimal import Decimal

import pytest

from app.wallet.services.marketplace_settlement_service import (
    MarketplaceSettlementError,
    MarketplaceSettlementService,
    calculate_transport_distribution,
)


def test_transport_distribution_keeps_platform_commission_out_of_provider_split():
    split = calculate_transport_distribution("100000", "15", None)
    assert split["commission_amount"] == Decimal("15000.00")
    assert split["provider_net_amount"] == Decimal("85000.00")
    assert split["driver_amount"] == Decimal("85000.00")
    assert split["owner_amount"] == Decimal("0.00")
    assert (
        split["commission_amount"] + split["driver_amount"] + split["owner_amount"]
        == split["gross_amount"]
    )


def test_transport_distribution_splits_provider_net_using_vehicle_contract():
    split = calculate_transport_distribution("100000", "15", "70")
    assert split["commission_amount"] == Decimal("15000.00")
    assert split["driver_amount"] == Decimal("59500.00")
    assert split["owner_amount"] == Decimal("25500.00")
    assert (
        split["commission_amount"] + split["driver_amount"] + split["owner_amount"]
        == split["gross_amount"]
    )


@pytest.mark.parametrize("rate", ["-0.01", "100.01"])
def test_transport_distribution_rejects_invalid_commission_rates(rate):
    with pytest.raises(MarketplaceSettlementError):
        calculate_transport_distribution("100", rate)


@pytest.mark.parametrize("share", ["-1", "101"])
def test_transport_distribution_rejects_invalid_vehicle_shares(share):
    with pytest.raises(MarketplaceSettlementError):
        calculate_transport_distribution("100", "15", share)


def test_manual_marketplace_release_requires_wallet_admin_permission(
    app, test_user
):
    import uuid
    from app.auth.seed_roles import seed_all
    from app.extensions import db
    from app.identity.models.roles_permission import Role
    from app.identity.models.user import User, UserRole
    from app.wallet.services.marketplace_settlement_service import (
        MarketplaceSettlementError,
        MarketplaceSettlementService,
    )

    with app.app_context():
        seed_all(verbose=False)
        transport_admin = db.session.merge(test_user)
        transport_role = Role.query.filter_by(
            name="transport_admin", scope="global"
        ).one()
        db.session.add(
            UserRole(user_id=transport_admin.id, role_id=transport_role.id)
        )
        db.session.commit()

        with pytest.raises(
            MarketplaceSettlementError,
            match="Wallet Admin authorization is required",
        ):
            MarketplaceSettlementService.release_manual_settlement(
                line_id=uuid.uuid4(),
                actor_user_id=transport_admin.id,
            )

        wallet_admin_role = Role.query.filter_by(
            name="wallet_admin", scope="global"
        ).one()
        suffix = uuid.uuid4().hex[:10]
        wallet_admin_user = User(
            username=f"wallet_admin_{suffix}",
            email=f"wallet_admin_{suffix}@example.test",
            is_verified=True,
            is_active=True,
        )
        wallet_admin_user.set_password("TestPass123!")
        db.session.add(wallet_admin_user)
        db.session.flush()
        db.session.add(UserRole(user_id=wallet_admin_user.id, role_id=wallet_admin_role.id))
        db.session.commit()

        # Wallet Admin authority passes the actor gate before the missing resource
        # is rejected, proving the service enforces the dedicated permission.
        with pytest.raises(
            MarketplaceSettlementError,
            match="Settlement line not found",
        ):
            MarketplaceSettlementService.release_manual_settlement(
                line_id=uuid.uuid4(),
                actor_user_id=wallet_admin_user.id,
            )


def test_wallet_admin_role_can_read_marketplace_payment_certificate(
    app, test_user, monkeypatch
):
    import uuid
    from app.auth.seed_roles import seed_all
    from app.extensions import db
    from app.identity.models.roles_permission import Role
    from app.identity.models.user import User, UserRole
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    with app.app_context():
        seed_all(verbose=False)
        wallet_admin_role = Role.query.filter_by(
            name="wallet_admin", scope="global"
        ).one()
        suffix = uuid.uuid4().hex[:10]
        wallet_admin_user = User(
            username=f"wallet_cert_admin_{suffix}",
            email=f"wallet_cert_admin_{suffix}@example.test",
            is_verified=True,
            is_active=True,
        )
        wallet_admin_user.set_password("TestPass123!")
        db.session.add(wallet_admin_user)
        db.session.flush()
        db.session.add(UserRole(user_id=wallet_admin_user.id, role_id=wallet_admin_role.id))
        db.session.commit()
        wallet_admin_user_id = wallet_admin_user.id

    seeded = _seed_settlement_invoice(app, test_user, method="wallet", status="paid")
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "_get_service_escrow_account",
        staticmethod(lambda service_code, currency: seeded["escrow"]),
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "_method_details",
        staticmethod(lambda invoice: {"method": invoice.payment_method}),
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "_ledger_trail",
        staticmethod(lambda invoice: {"entries": []}),
    )
    with app.app_context(), app.test_request_context():
        certificate = MarketplaceInvoiceService.get_payment_certificate(
            seeded["invoice_id"],
            requesting_user_id=wallet_admin_user_id,
        )
        assert certificate["success"] is True
        assert (
            certificate["data"]["parties"]["platform"]["settlement_channel"]
            == "service_escrow"
        )


def test_payout_schedule_is_snapshotted_and_bounded():
    from datetime import datetime, timezone, timedelta

    now = datetime(2026, 12, 30, tzinfo=timezone.utc)
    assert MarketplaceSettlementService._release_at("instant", now) == now
    assert MarketplaceSettlementService._release_at("daily", now) == now + timedelta(days=1)
    assert MarketplaceSettlementService._release_at("weekly", now) == now + timedelta(days=7)
    assert MarketplaceSettlementService._release_at("biweekly", now) == now + timedelta(days=14)
    assert MarketplaceSettlementService._release_at("manual", now) is None
    assert MarketplaceSettlementService._release_at("deferred", now, 10) == now + timedelta(days=10)
    with pytest.raises(MarketplaceSettlementError):
        MarketplaceSettlementService._release_at("deferred", now, 0)


def _seed_settlement_invoice(
    app, payer, *, method, status,
    existing_driver_user_id=None,
    existing_driver_profile_id=None,
    amount="100000.00",
):
    import uuid
    from decimal import Decimal
    from types import SimpleNamespace
    from app.extensions import db
    from app.identity.models.user import User
    from app.transport.models import DriverProfile
    from app.wallet.models.marketplace_invoice import (
        MarketplaceAllocation,
        MarketplaceInvoice,
        MarketplacePaymentAttempt,
    )
    from app.wallet.models.transaction import TransactionModel

    with app.app_context():
        payer = db.session.merge(payer)
        suffix = uuid.uuid4().hex[:10]
        if existing_driver_user_id is None:
            driver_user = User(
                username=f"settlement_driver_{suffix}",
                email=f"settlement_driver_{suffix}@example.test",
                is_verified=True,
                is_active=True,
            )
            driver_user.set_password("TestPass123!")
            db.session.add(driver_user)
            db.session.flush()
            driver = DriverProfile(
                user_id=driver_user.id,
                driver_code=f"ST-{suffix[:8]}",
            )
            db.session.add(driver)
            db.session.flush()
        else:
            driver_user = db.session.get(User, int(existing_driver_user_id))
            driver = db.session.get(DriverProfile, int(existing_driver_profile_id))
            assert driver_user is not None and driver is not None

        platform_user = User(
            username=f"settlement_platform_{suffix}",
            email=f"settlement_platform_{suffix}@example.test",
            is_verified=True,
            is_active=True,
        )
        platform_user.set_password("TestPass123!")
        db.session.add(platform_user)
        db.session.flush()

        escrow_id = uuid.uuid4()
        invoice = MarketplaceInvoice(
            id=uuid.uuid4(),
            idempotency_key=f"test-settlement-invoice:{suffix}",
            service_code="transport",
            service_reference=f"RIDE-{suffix}",
            payer_user_id=payer.id,
            quoted_amount=Decimal(str(amount)),
            amount=Decimal(str(amount)),
            currency="UGX",
            payment_method=method,
            settlement_timing="pay_on_completion",
            status=status,
            invoice_metadata={"booking_reference": f"RIDE-{suffix}"},
            receipt_metadata=(
                {
                    "driver_user_id": driver_user.id,
                    "driver_profile_id": driver.id,
                    "collection_channel": "direct_cash_to_driver",
                }
                if method == "cash" and status == "cash_received" else {}
            ),
            cash_received_by_user_id=(
                driver_user.id
                if method == "cash" and status == "cash_received" else None
            ),
        )
        db.session.add(invoice)
        db.session.flush()

        transaction = None
        if status == "paid":
            transaction = TransactionModel(
                client_request_id=f"test-marketplace-settlement-{suffix}",
                tx_type="transfer",
                status="completed",
                amount=Decimal(str(amount)),
                currency="UGX",
                user_id=payer.id,
                recipient_user_id=platform_user.id,
                tx_metadata={
                    "marketplace_invoice_id": str(invoice.id),
                    "service_code": "transport",
                    "service_reference": invoice.service_reference,
                    "settlement_timing": "pay_on_completion",
                    "escrow_account_id": str(escrow_id),
                    "escrow_service_type": "transport",
                },
            )
            db.session.add(transaction)
            db.session.flush()
            invoice.transaction_id = transaction.id
            attempt = MarketplacePaymentAttempt(
                invoice_id=invoice.id,
                attempt_number=1,
                amount=Decimal(str(amount)),
                currency="UGX",
                payment_method=method,
                provider_name="afcon360",
                idempotency_key=f"test-settlement-attempt:{suffix}",
                status="succeeded",
                attempt_metadata={
                    "canonical_transaction_id": str(transaction.id),
                    "service_code": "transport",
                    "service_reference": invoice.service_reference,
                },
            )
            db.session.add(attempt)
            db.session.flush()
            transaction_metadata = dict(transaction.tx_metadata or {})
            transaction_metadata["payment_attempt_id"] = str(attempt.id)
            transaction.tx_metadata = transaction_metadata
            db.session.add(MarketplaceAllocation(
                transaction_id=transaction.id,
                invoice_id=invoice.id,
                amount=Decimal(str(amount)),
                currency="UGX",
                allocation_metadata={
                    "type": "payment",
                    "payment_attempt_id": str(attempt.id),
                    "payment_method": method,
                },
            ))
        db.session.commit()
        return {
            "driver_user_id": driver_user.id,
            "platform_user_id": platform_user.id,
            "driver_profile_id": driver.id,
            "invoice_id": invoice.id,
            "invoice_reference": invoice.service_reference,
            "escrow": SimpleNamespace(id=escrow_id, user_id=platform_user.id),
        }


def test_digital_transport_invoice_creates_platform_and_driver_settlement_lines(
    app, test_user, monkeypatch
):
    from app.extensions import db
    from app.wallet.models.marketplace_settlement import (
        MarketplaceSettlement,
        MarketplaceSettlementLine,
    )
    from app.wallet.services.marketplace_settlement_service import (
        MarketplaceSettlementService,
    )

    seeded = _seed_settlement_invoice(app, test_user, method="wallet", status="paid")
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "_get_service_escrow_account",
        staticmethod(lambda service_code, currency: seeded["escrow"]),
    )
    monkeypatch.setattr(
        MarketplaceSettlementService,
        "_post_platform_commission",
        classmethod(lambda cls, settlement: None),
    )

    with app.app_context():
        result = MarketplaceSettlementService.settle_transport_invoice(
            invoice_id=seeded["invoice_id"],
            driver_profile_id=seeded["driver_profile_id"],
            payout_schedule="weekly",
        )
        settlement = MarketplaceSettlement.query.filter_by(
            invoice_id=seeded["invoice_id"]
        ).one()
        lines = {
            line.line_type: line
            for line in MarketplaceSettlementLine.query.filter_by(
                settlement_id=settlement.id
            ).all()
        }
        assert result["gross_amount"] == "100000.00"
        assert result["commission_amount"] == "15000.00"
        assert result["provider_net_amount"] == "85000.00"
        assert lines["platform_commission"].amount == Decimal("15000.00")
        assert lines["platform_commission"].status == "pending"
        assert lines["driver_earnings"].amount == Decimal("85000.00")
        assert lines["driver_earnings"].status == "pending"
        assert lines["driver_earnings"].release_at is not None
        summary = MarketplaceSettlementService.get_user_summary(
            seeded["driver_user_id"], service_code="transport"
        )
        assert summary["pending_settlement"]["UGX"] == "85000.00"

        # Replaying the same invoice must not create a second settlement or
        # second set of financial lines.
        MarketplaceSettlementService.settle_transport_invoice(
            invoice_id=seeded["invoice_id"],
            driver_profile_id=seeded["driver_profile_id"],
            payout_schedule="instant",
        )
        assert MarketplaceSettlement.query.filter_by(
            invoice_id=seeded["invoice_id"]
        ).count() == 1
        assert MarketplaceSettlementLine.query.filter_by(
            settlement_id=settlement.id
        ).count() == 2


def test_cash_transport_invoice_records_commission_receivable_without_escrow_credit(
    app, test_user
):
    from app.extensions import db
    from app.wallet.models.marketplace_settlement import (
        MarketplaceSettlement,
        MarketplaceSettlementLine,
    )
    from app.wallet.services.marketplace_settlement_service import (
        MarketplaceSettlementService,
    )

    seeded = _seed_settlement_invoice(
        app, test_user, method="cash", status="cash_received"
    )
    with app.app_context():
        result = MarketplaceSettlementService.settle_transport_invoice(
            invoice_id=seeded["invoice_id"],
            driver_profile_id=seeded["driver_profile_id"],
        )
        settlement = MarketplaceSettlement.query.filter_by(
            invoice_id=seeded["invoice_id"]
        ).one()
        lines = {
            line.line_type: line
            for line in MarketplaceSettlementLine.query.filter_by(
                settlement_id=settlement.id
            ).all()
        }
        assert result["status"] == "cash_commission_due"
        assert lines["platform_commission"].amount == Decimal("15000.00")
        assert lines["platform_commission"].status == "receivable"
        assert lines["platform_commission"].debtor_user_id == seeded["driver_user_id"]
        assert lines["driver_earnings"].amount == Decimal("85000.00")
        assert lines["driver_earnings"].status == "cash_collected"
        assert lines["platform_commission"].wallet_transaction_id is None
        assert lines["driver_earnings"].wallet_transaction_id is None
        summary = MarketplaceSettlementService.get_user_summary(seeded["driver_user_id"])
        assert summary["cash_collected_by_driver"]["UGX"] == "100000.00"
        assert summary["cash_net_earnings_by_driver"]["UGX"] == "85000.00"
        assert summary["cash_commission_due"]["UGX"] == "15000.00"


def test_driver_settlement_summary_does_not_trigger_a_money_movement(app, test_user, monkeypatch):
    from app.wallet.services.marketplace_settlement_service import (
        MarketplaceSettlementService,
    )

    def unexpected_release(*args, **kwargs):
        pytest.fail("Earnings GET must not trigger payout or ledger movement")

    monkeypatch.setattr(
        MarketplaceSettlementService,
        "release_due_settlements",
        unexpected_release,
    )
    from sqlalchemy import inspect as sa_inspect
    user_id = sa_inspect(test_user).identity[0]
    with app.app_context():
        summary = MarketplaceSettlementService.get_user_summary(user_id)
        assert summary["pending_settlement"] == {}
        assert summary["released_to_wallet"] == {}
        assert summary["cash_commission_due"] == {}
        assert summary["cash_vehicle_owner_due"] == {}


def test_wallet_account_lookup_uses_requested_currency(app, test_user):
    from decimal import Decimal
    from app.extensions import db
    from app.wallet.models.ledger import AccountModel
    from app.wallet.routes import get_account

    with app.app_context():
        user = db.session.merge(test_user)
        ugx = AccountModel(
            user_id=user.id,
            owner_type="user",
            platform_account=False,
            account_type="user_wallet",
            account_name=f"UGX wallet {user.id}",
            status="active",
            currency="UGX",
            is_frozen=False,
            daily_volume=Decimal("0"),
            monthly_volume=Decimal("0"),
            verified=True,
        )
        usd = AccountModel(
            user_id=user.id,
            owner_type="user",
            platform_account=False,
            account_type="user_wallet",
            account_name=f"USD wallet {user.id}",
            status="active",
            currency="USD",
            is_frozen=False,
            daily_volume=Decimal("0"),
            monthly_volume=Decimal("0"),
            verified=True,
        )
        db.session.add_all([ugx, usd])
        db.session.commit()
        assert get_account(user.id, "UGX").id == ugx.id
        assert get_account(user.id, "USD").id == usd.id
        assert get_account(user.id).id == ugx.id


def test_next_digital_ride_recovers_outstanding_cash_commission_before_driver_payout(
    app, test_user, monkeypatch
):
    from app.extensions import db
    from app.wallet.models.marketplace_settlement import (
        MarketplaceSettlement,
        MarketplaceSettlementLine,
    )
    from app.wallet.services.marketplace_settlement_service import (
        MarketplaceSettlementService,
    )
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    cash = _seed_settlement_invoice(
        app, test_user, method="cash", status="cash_received"
    )
    with app.app_context():
        MarketplaceSettlementService.settle_transport_invoice(
            invoice_id=cash["invoice_id"],
            driver_profile_id=cash["driver_profile_id"],
        )
    digital = _seed_settlement_invoice(
        app,
        test_user,
        method="wallet",
        status="paid",
        existing_driver_user_id=cash["driver_user_id"],
        existing_driver_profile_id=cash["driver_profile_id"],
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "_get_service_escrow_account",
        staticmethod(lambda service_code, currency: digital["escrow"]),
    )
    monkeypatch.setattr(
        MarketplaceSettlementService,
        "_post_platform_commission",
        classmethod(lambda cls, settlement: None),
    )

    with app.app_context():
        MarketplaceSettlementService.settle_transport_invoice(
            invoice_id=digital["invoice_id"],
            driver_profile_id=digital["driver_profile_id"],
        )
        settlement = MarketplaceSettlement.query.filter_by(
            invoice_id=digital["invoice_id"]
        ).one()
        lines = {
            line.line_type: line
            for line in MarketplaceSettlementLine.query.filter_by(
                settlement_id=settlement.id
            ).all()
        }
        assert lines["platform_commission"].amount == Decimal("15000.00")
        assert lines["cash_commission_recovery"].amount == Decimal("15000.00")
        assert lines["driver_earnings"].amount == Decimal("70000.00")
        old_commission = MarketplaceSettlementLine.query.filter_by(
            settlement_id=MarketplaceSettlement.query.filter_by(
                invoice_id=cash["invoice_id"]
            ).one().id,
            line_type="platform_commission",
        ).one()
        assert old_commission.status == "receivable"
        assert old_commission.amount == Decimal("15000.00")
        summary = MarketplaceSettlementService.get_user_summary(
            digital["driver_user_id"], service_code="transport"
        )
        assert summary["pending_settlement"]["UGX"] == "70000.00"
        assert summary["cash_commission_due"]["UGX"] == "15000.00"


def test_next_digital_ride_recovers_cash_commission_then_owner_share_from_driver_share(
    app, test_user, monkeypatch
):
    import uuid
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from app.extensions import db
    from app.identity.models.user import User
    from app.wallet.models.marketplace_invoice import MarketplaceInvoice
    from app.wallet.models.marketplace_settlement import (
        MarketplaceSettlement,
        MarketplaceSettlementLine,
    )
    from app.wallet.models.transaction import TransactionModel
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService
    from app.wallet.services.marketplace_settlement_service import (
        MarketplaceSettlementError,
        MarketplaceSettlementService,
    )
    from app.wallet.services.wallet_service import WalletService

    cash = _seed_settlement_invoice(
        app,
        test_user,
        method="cash",
        status="cash_received",
        amount="250000.00",
    )
    with app.app_context():
        owner = User(
            username=f"cash_recovery_owner_{uuid.uuid4().hex[:10]}",
            email=f"cash_recovery_owner_{uuid.uuid4().hex[:10]}@example.test",
            is_verified=True,
            is_active=True,
        )
        owner.set_password("TestPass123!")
        db.session.add(owner)
        db.session.commit()
        owner_user_id = owner.id

    policy_snapshot = {
        "driver_profile_id": cash["driver_profile_id"],
        "driver_user_id": cash["driver_user_id"],
        "vehicle_id": None,
        "commission_rate": "15.00",
        "payout_schedule": "weekly",
        "payout_delay_days": None,
        "vehicle_contract": {
            "contract_id": 91,
            "contract_type": "revenue_split",
            "status": "active",
            "owner_user_id": owner_user_id,
            "driver_revenue_share_pct": "70.00",
        },
        "captured_at": "2026-12-30T09:00:00+03:00",
    }
    with app.app_context():
        MarketplaceSettlementService.settle_transport_invoice(
            invoice_id=cash["invoice_id"],
            driver_profile_id=cash["driver_profile_id"],
            policy_snapshot=policy_snapshot,
        )
        cash_settlement = MarketplaceSettlement.query.filter_by(
            invoice_id=cash["invoice_id"]
        ).one()
        cash_lines = MarketplaceSettlementLine.query.filter_by(
            settlement_id=cash_settlement.id
        ).all()
        cash_commission = next(x for x in cash_lines if x.line_type == "platform_commission")
        cash_owner_share = next(x for x in cash_lines if x.line_type == "vehicle_owner_earnings")
        assert cash_commission.amount == Decimal("37500.00")
        assert cash_owner_share.amount == Decimal("63750.00")
        assert cash_commission.status == "receivable"
        assert cash_owner_share.status == "cash_due_from_driver"
        assert cash_owner_share.wallet_transaction_id is None
        cash_commission_id = cash_commission.id
        cash_owner_share_id = cash_owner_share.id

    digital = _seed_settlement_invoice(
        app,
        test_user,
        method="wallet",
        status="paid",
        existing_driver_user_id=cash["driver_user_id"],
        existing_driver_profile_id=cash["driver_profile_id"],
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "_get_service_escrow_account",
        staticmethod(lambda service_code, currency: digital["escrow"]),
    )
    monkeypatch.setattr(
        MarketplaceSettlementService,
        "_post_platform_commission",
        classmethod(lambda cls, settlement: None),
    )

    with app.app_context():
        result = MarketplaceSettlementService.settle_transport_invoice(
            invoice_id=digital["invoice_id"],
            driver_profile_id=digital["driver_profile_id"],
            policy_snapshot=policy_snapshot,
        )
        digital_settlement = MarketplaceSettlement.query.filter_by(
            invoice_id=digital["invoice_id"]
        ).one()
        digital_lines = MarketplaceSettlementLine.query.filter_by(
            settlement_id=digital_settlement.id
        ).all()
        current_commission = next(
            x for x in digital_lines
            if x.line_type == "platform_commission"
        )
        cash_commission_recovery = next(
            x for x in digital_lines
            if x.line_type == "cash_commission_recovery"
        )
        current_owner_share = next(
            x for x in digital_lines
            if x.line_type == "vehicle_owner_earnings"
            and not (x.metadata_json or {}).get("cash_owner_share_recovery")
        )
        owner_share_recovery = next(
            x for x in digital_lines
            if x.line_type == "vehicle_owner_earnings"
            and (x.metadata_json or {}).get("cash_owner_share_recovery")
        )
        driver_lines = [
            x for x in digital_lines if x.line_type == "driver_earnings"
        ]

        # Cash: 250,000 - 15% commission = 212,500 provider net.
        # Owner gets 30% of provider net = 63,750; driver gets 148,750.
        # Next digital ride: new 15,000 commission, new 25,500 owner share,
        # then the driver's 59,500 share recovers 37,500 old commission first
        # and 22,000 of old owner debt. Nothing is taken from the new owner share.
        assert current_commission.amount == Decimal("15000.00")
        assert cash_commission_recovery.amount == Decimal("37500.00")
        assert current_owner_share.amount == Decimal("25500.00")
        assert owner_share_recovery.amount == Decimal("22000.00")
        assert owner_share_recovery.beneficiary_user_id == owner_user_id
        assert owner_share_recovery.status == "pending"
        assert driver_lines == []
        assert result["commission_amount"] == "15000.00"
        assert result["provider_net_amount"] == "85000.00"

        cash_commission = db.session.get(MarketplaceSettlementLine, cash_commission_id)
        cash_owner_share = db.session.get(MarketplaceSettlementLine, cash_owner_share_id)
        assert cash_commission is not None
        assert cash_owner_share is not None
        assert cash_commission.status == "receivable"
        assert cash_owner_share.status == "cash_due_from_driver"
        assert cash_commission.metadata_json["cash_recovery_reserved_by_settlement_id"] == str(digital_settlement.id)
        assert cash_commission.metadata_json["cash_recovery_reserved_amount"] == "37500.00"
        assert cash_owner_share.metadata_json["cash_recovery_reserved_by_settlement_id"] == str(digital_settlement.id)
        assert cash_owner_share.metadata_json["cash_recovery_reserved_amount"] == "22000.00"

        summary = MarketplaceSettlementService.get_user_summary(
            cash["driver_user_id"], service_code="transport"
        )
        owner_items = summary["cash_vehicle_owner_items"]
        assert len(owner_items) == 1
        assert owner_items[0]["amount"] == "63750.00"
        assert owner_items[0]["recovery_reserved"] is True
        commission_items = summary["cash_commission_items"]
        assert len(commission_items) == 1
        assert commission_items[0]["amount"] == "37500.00"
        assert commission_items[0]["recovery_reserved"] is True

        # Once a digital invoice reserves the old cash debts, manual payment
        # and physical handover must fail closed instead of double-settling them.
        with pytest.raises(MarketplaceSettlementError, match="already reserved"):
            MarketplaceSettlementService.pay_cash_commission(
                invoice_id=cash["invoice_id"],
                driver_user_id=cash["driver_user_id"],
                pin="4826",
            )
        with pytest.raises(MarketplaceSettlementError, match="already reserved"):
            MarketplaceSettlementService.pay_cash_vehicle_owner_share(
                invoice_id=cash["invoice_id"],
                driver_user_id=cash["driver_user_id"],
                pin="4826",
            )
        with pytest.raises(MarketplaceSettlementError, match="already reserved"):
            MarketplaceSettlementService.declare_cash_vehicle_owner_handover(
                invoice_id=cash["invoice_id"],
                driver_user_id=cash["driver_user_id"],
            )

        owner_share_recovery.release_at = datetime.now(timezone.utc)
        db.session.add(owner_share_recovery)
        db.session.commit()

        # Commission must be posted before any beneficiary line, including a
        # recovered prior owner share, can move out of Hailing escrow.
        assert MarketplaceSettlementService._release_line(owner_share_recovery) is False
        assert owner_share_recovery.wallet_transaction_id is None

        # Focus this assertion on old-debt state transition and canonical Wallet
        # transaction binding. Real internal Wallet transfer guards are covered
        # by the request-to-completion and beneficiary payout integration tests.
        escrow = digital["escrow"]
        owner_wallet_id = uuid.uuid4()
        fake_transaction_id = uuid.uuid4()
        transfers = []

        monkeypatch.setattr(
            MarketplaceSettlementService,
            "_commission_lines_posted",
            classmethod(lambda cls, settlement_id: True),
        )
        monkeypatch.setattr(
            MarketplaceSettlementService,
            "_user_wallet",
            classmethod(
                lambda cls, user_id, currency: SimpleNamespace(
                    id=owner_wallet_id,
                    user_id=int(user_id),
                )
            ),
        )

        def fake_wallet_transfer(
            self,
            *,
            from_account_id,
            to_account_id,
            amount,
            currency,
            client_request_id,
            note,
            metadata,
            system_initiated,
            internal_settlement=False,
        ):
            assert from_account_id == str(escrow.id)
            assert to_account_id == str(owner_wallet_id)
            assert system_initiated is True
            assert internal_settlement is True
            transfers.append(metadata)
            db.session.add(TransactionModel(
                id=fake_transaction_id,
                client_request_id=client_request_id,
                tx_type="transfer",
                status="completed",
                amount=Decimal(str(amount)),
                currency=currency,
                user_id=escrow.user_id,
                recipient_user_id=owner_user_id,
                tx_metadata=metadata,
            ))
            db.session.flush()
            return {
                "status": "success",
                "transaction_id": str(fake_transaction_id),
            }

        monkeypatch.setattr(WalletService, "transfer", fake_wallet_transfer)
        assert MarketplaceSettlementService._release_line(owner_share_recovery) is True
        assert transfers[0]["recovered_from_cash_owner_share"][0]["line_id"] == str(cash_owner_share.id)

        db.session.expire_all()
        recovered_old_line = db.session.get(MarketplaceSettlementLine, cash_owner_share.id)
        assert recovered_old_line.status == "partially_paid"
        assert recovered_old_line.wallet_transaction_id == fake_transaction_id
        assert "cash_recovery_reserved_by_settlement_id" not in recovered_old_line.metadata_json
        assert "cash_recovery_reserved_amount" not in recovered_old_line.metadata_json
        remainder = MarketplaceSettlementLine.query.filter_by(
            settlement_id=cash_settlement.id,
            line_key=f"cash-owner-remainder:{owner_share_recovery.id}:{cash_owner_share.id}",
        ).one()
        assert remainder.amount == Decimal("41750.00")
        assert remainder.status == "cash_due_from_driver"
        owner_summary = MarketplaceSettlementService.get_user_summary(
            cash["driver_user_id"], service_code="transport"
        )
        assert owner_summary["cash_vehicle_owner_due"]["UGX"] == "41750.00"
        assert owner_summary["cash_vehicle_owner_items"][0]["recovery_reserved"] is False



def test_transport_settlement_uses_the_ride_start_commission_snapshot(app, test_user):
    from decimal import Decimal
    from app.wallet.models.marketplace_settlement import MarketplaceSettlement
    from app.wallet.services.marketplace_settlement_service import (
        MarketplaceSettlementService,
    )

    seeded = _seed_settlement_invoice(
        app, test_user, method="cash", status="cash_received"
    )
    snapshot = {
        "driver_profile_id": seeded["driver_profile_id"],
        "driver_user_id": seeded["driver_user_id"],
        "vehicle_id": None,
        "commission_rate": "10.00",
        "payout_schedule": "weekly",
        "payout_delay_days": None,
        "vehicle_contract": None,
        "captured_at": "2026-12-30T08:00:00+03:00",
    }
    with app.app_context():
        MarketplaceSettlementService.settle_transport_invoice(
            invoice_id=seeded["invoice_id"],
            driver_profile_id=seeded["driver_profile_id"],
            policy_snapshot=snapshot,
        )
        settlement = MarketplaceSettlement.query.filter_by(
            invoice_id=seeded["invoice_id"]
        ).one()
        assert settlement.commission_rate == Decimal("10.00")
        assert settlement.commission_amount == Decimal("10000.00")
        assert settlement.provider_net_amount == Decimal("90000.00")
        assert settlement.policy_snapshot["trip_start_snapshot"]["commission_rate"] == "10.00"


def test_internal_settlement_cannot_be_requested_without_wallet_system_authority(app):
    from decimal import Decimal
    from app.wallet.services.wallet_service import WalletService

    with app.app_context():
        with pytest.raises(PermissionError):
            WalletService().transfer(
                from_account_id="not-an-account",
                to_account_id="not-another-account",
                amount=Decimal("1.00"),
                currency="UGX",
                client_request_id="untrusted-internal-settlement",
                internal_settlement=True,
            )


def test_marketplace_payout_refuses_to_bypass_a_frozen_wallet(app, test_user):
    from app.extensions import db
    from app.wallet.models.ledger import AccountModel
    from app.wallet.services.marketplace_settlement_service import (
        MarketplaceSettlementError,
        MarketplaceSettlementService,
    )

    with app.app_context():
        user = db.session.merge(test_user)
        frozen = AccountModel(
            user_id=user.id,
            owner_type="user",
            platform_account=False,
            account_type="user_wallet",
            account_name=f"Frozen UGX wallet {user.id}",
            status="frozen",
            currency="UGX",
            is_frozen=True,
            daily_volume=Decimal("0"),
            monthly_volume=Decimal("0"),
            verified=True,
        )
        db.session.add(frozen)
        db.session.commit()

        with pytest.raises(MarketplaceSettlementError, match="frozen or unavailable"):
            MarketplaceSettlementService._user_wallet(user.id, "UGX")

        assert AccountModel.query.filter_by(
            user_id=user.id,
            owner_type="user",
            currency="UGX",
            account_type="user_wallet",
        ).count() == 1


def test_verified_digital_transport_collection_posts_commission_and_driver_and_owner_wallet_once(
    app, test_user, monkeypatch
):
    import uuid
    from app.extensions import db
    from app.identity.models.user import User
    from app.wallet.models.ledger import (
        AccountModel,
        EntryType,
        LedgerEntryModel,
    )
    from app.wallet.models.marketplace_invoice import MarketplaceInvoice
    from app.wallet.models.marketplace_settlement import (
        MarketplaceSettlement,
        MarketplaceSettlementLine,
    )
    from app.wallet.models.transaction import TransactionModel
    from app.wallet.repositories.ledger_repository import LedgerRepository

    from sqlalchemy import inspect as sa_inspect
    payer_user_id = sa_inspect(test_user).identity[0]
    seeded = _seed_settlement_invoice(
        app, test_user, method="wallet", status="paid"
    )
    with app.app_context():
        owner_suffix = uuid.uuid4().hex[:10]
        owner_user = User(
            username=f"settlement_owner_{owner_suffix}",
            email=f"settlement_owner_{owner_suffix}@example.test",
            is_verified=True,
            is_active=True,
        )
        owner_user.set_password("TestPass123!")
        db.session.add(owner_user)
        db.session.flush()
        owner_user_id = owner_user.id

        payer = db.session.get(User, payer_user_id)
        payer_wallet = AccountModel.query.filter_by(
            user_id=payer.id,
            owner_type="user",
            account_type="user_wallet",
            currency="UGX",
            status="active",
        ).first()
        if payer_wallet is None:
            payer_wallet = AccountModel(
                user_id=payer.id,
                owner_type="user",
                platform_account=False,
                account_type="user_wallet",
                account_name=f"Settlement test payer {payer.id}",
                currency="UGX",
                status="active",
                is_frozen=False,
                extra_data={"purpose": "test_payer"},
            )
            db.session.add(payer_wallet)
            db.session.flush()

        escrow = AccountModel(
            id=seeded["escrow"].id,
            user_id=seeded["platform_user_id"],
            owner_type="platform",
            platform_account=True,
            account_type="escrow",
            account_name="Transport settlement test escrow",
            currency="UGX",
            status="active",
            is_frozen=False,
            extra_data={
                "service_type": "transport",
                "service_display_name": "Transport",
            },
        )
        db.session.add(escrow)
        db.session.flush()

        funding_tx = TransactionModel(
            client_request_id=f"test-settlement-funding:{uuid.uuid4()}",
            tx_type="deposit",
            status="completed",
            amount=Decimal("100000.00"),
            currency="UGX",
            user_id=payer.id,
            tx_metadata={"fixture": "funding"},
        )
        db.session.add(funding_tx)
        db.session.flush()
        db.session.add(LedgerEntryModel(
            transaction_id=funding_tx.id,
            account_id=payer_wallet.id,
            entry_type=EntryType.CREDIT,
            amount=Decimal("100000.00"),
            currency="UGX",
        ))

        invoice = db.session.get(MarketplaceInvoice, seeded["invoice_id"])
        collection_tx = db.session.get(TransactionModel, invoice.transaction_id)
        db.session.add_all([
            LedgerEntryModel(
                transaction_id=collection_tx.id,
                account_id=payer_wallet.id,
                entry_type=EntryType.DEBIT,
                amount=Decimal("100000.00"),
                currency="UGX",
            ),
            LedgerEntryModel(
                transaction_id=collection_tx.id,
                account_id=escrow.id,
                entry_type=EntryType.CREDIT,
                amount=Decimal("100000.00"),
                currency="UGX",
            ),
        ])
        db.session.commit()

        # Snapshot a fleet revenue-share contract as it was at trip start:
        # platform commission is taken first, then provider net is split 70/30.
        policy_snapshot = {
            "driver_profile_id": seeded["driver_profile_id"],
            "driver_user_id": seeded["driver_user_id"],
            "vehicle_id": None,
            "commission_rate": "15.00",
            "payout_schedule": "instant",
            "payout_delay_days": None,
            "vehicle_contract": {
                "contract_id": 77,
                "contract_type": "revenue_split",
                "status": "active",
                "owner_user_id": owner_user_id,
                "driver_revenue_share_pct": "70.00",
            },
            "captured_at": "2026-12-30T09:00:00+03:00",
        }

        # Simulate a recoverable commission-posting outage. Wallet itself
        # must reject an otherwise-due beneficiary line until the platform
        # commission line has been posted successfully.
        original_post_commission = MarketplaceSettlementService._post_platform_commission
        monkeypatch.setattr(
            MarketplaceSettlementService,
            "_post_platform_commission",
            classmethod(lambda cls, _settlement: None),
        )
        result = MarketplaceSettlementService.settle_transport_invoice(
            invoice_id=seeded["invoice_id"],
            driver_profile_id=seeded["driver_profile_id"],
            payout_schedule="instant",
            policy_snapshot=policy_snapshot,
        )
        settlement = MarketplaceSettlement.query.filter_by(
            invoice_id=seeded["invoice_id"]
        ).one()
        blocked_lines = MarketplaceSettlementLine.query.filter_by(
            settlement_id=settlement.id
        ).all()
        blocked_commission = next(
            line for line in blocked_lines if line.line_type == "platform_commission"
        )
        blocked_driver = next(
            line for line in blocked_lines if line.line_type == "driver_earnings"
        )
        blocked_owner = next(
            line for line in blocked_lines if line.line_type == "vehicle_owner_earnings"
        )
        assert blocked_commission.status == "pending"
        assert blocked_driver.status == "pending"
        assert blocked_owner.status == "pending"
        assert blocked_driver.wallet_transaction_id is None
        assert blocked_owner.wallet_transaction_id is None
        assert TransactionModel.query.filter_by(
            client_request_id=f"MKT-BENEFICIARY-{blocked_driver.id}"
        ).count() == 0
        assert TransactionModel.query.filter_by(
            client_request_id=f"MKT-BENEFICIARY-{blocked_owner.id}"
        ).count() == 0
        assert LedgerRepository().get_balance(escrow.id, "UGX") == Decimal("100000.000000")
        revenue_before_commission = AccountModel.query.filter(
            AccountModel.owner_type == "platform",
            AccountModel.platform_account.is_(True),
            AccountModel.account_type == "revenue",
            AccountModel.currency == "UGX",
            AccountModel.extra_data.contains({
                "purpose": "marketplace_commission",
                "service_type": "transport",
            }),
        ).first()
        assert (
            revenue_before_commission is None
            or LedgerRepository().get_balance(revenue_before_commission.id, "UGX")
                == Decimal("0.000000")
        )

        # Restore the real Wallet commission path, then release the same due
        # driver line. The payout can proceed only after the commission line
        # has a verified canonical Wallet transfer.
        monkeypatch.undo()
        original_post_commission(settlement)
        MarketplaceSettlementService.release_due_settlements(
            limit=100, settlement_id=settlement.id
        )
        lines = MarketplaceSettlementLine.query.filter_by(
            settlement_id=settlement.id
        ).all()
        commission_line = next(line for line in lines if line.line_type == "platform_commission")
        driver_line = next(line for line in lines if line.line_type == "driver_earnings")
        owner_line = next(
            line for line in lines if line.line_type == "vehicle_owner_earnings"
        )

        revenue = AccountModel.query.filter(
            AccountModel.owner_type == "platform",
            AccountModel.platform_account.is_(True),
            AccountModel.account_type == "revenue",
            AccountModel.currency == "UGX",
            AccountModel.extra_data.contains({
                "purpose": "marketplace_commission",
                "service_type": "transport",
            }),
        ).one()
        driver_wallet = AccountModel.query.filter_by(
            user_id=seeded["driver_user_id"],
            owner_type="user",
            account_type="user_wallet",
            currency="UGX",
            status="active",
        ).first()
        owner_wallet = AccountModel.query.filter_by(
            user_id=owner_user_id,
            owner_type="user",
            account_type="user_wallet",
            currency="UGX",
            status="active",
        ).first()

        ledger = LedgerRepository()
        assert ledger.get_balance(escrow.id, "UGX") == Decimal("0.000000")
        assert ledger.get_balance(revenue.id, "UGX") == Decimal("15000.000000")
        assert driver_wallet is not None
        assert owner_wallet is not None
        assert ledger.get_balance(driver_wallet.id, "UGX") == Decimal("59500.000000")
        assert ledger.get_balance(owner_wallet.id, "UGX") == Decimal("25500.000000")
        assert commission_line.status == "paid"
        assert driver_line.status == "paid"
        assert owner_line.status == "paid"
        assert settlement.status == "released"
        assert result["commission_amount"] == "15000.00"
        assert result["provider_net_amount"] == "85000.00"
        assert settlement.policy_snapshot["contract"]["owner_user_id"] == owner_user_id
        assert settlement.policy_snapshot["contract"]["driver_revenue_share_pct"] == "70.00"

        commission_request_id = f"MKT-COMMISSION-{commission_line.id}"
        beneficiary_request_id = f"MKT-BENEFICIARY-{driver_line.id}"
        owner_request_id = f"MKT-BENEFICIARY-{owner_line.id}"
        assert TransactionModel.query.filter_by(
            client_request_id=commission_request_id
        ).count() == 1
        assert TransactionModel.query.filter_by(
            client_request_id=beneficiary_request_id
        ).count() == 1
        assert TransactionModel.query.filter_by(
            client_request_id=owner_request_id
        ).count() == 1

        # A settlement replay cannot move commission or either beneficiary twice.
        replay = MarketplaceSettlementService.settle_transport_invoice(
            invoice_id=seeded["invoice_id"],
            driver_profile_id=seeded["driver_profile_id"],
            payout_schedule="instant",
            policy_snapshot=policy_snapshot,
        )
        assert replay["settlement_id"] == str(settlement.id)
        assert ledger.get_balance(escrow.id, "UGX") == Decimal("0.000000")
        assert ledger.get_balance(revenue.id, "UGX") == Decimal("15000.000000")
        assert ledger.get_balance(driver_wallet.id, "UGX") == Decimal("59500.000000")
        assert ledger.get_balance(owner_wallet.id, "UGX") == Decimal("25500.000000")
        assert TransactionModel.query.filter_by(
            client_request_id=commission_request_id
        ).count() == 1
        assert TransactionModel.query.filter_by(
            client_request_id=beneficiary_request_id
        ).count() == 1
        assert TransactionModel.query.filter_by(
            client_request_id=owner_request_id
        ).count() == 1


def test_frozen_platform_commission_account_is_not_bypassed_by_new_account(
    app, test_user, monkeypatch
):
    from app.extensions import db
    from app.wallet.models.ledger import AccountModel
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    marker = {
        "purpose": "marketplace_commission",
        "service_type": "transport",
    }
    with app.app_context():
        user = db.session.merge(test_user)
        frozen_revenue = AccountModel(
            user_id=user.id,
            owner_type="platform",
            platform_account=True,
            account_type="revenue",
            account_name=f"Frozen Transport commission {user.id}",
            currency="UGX",
            status="active",
            is_frozen=True,
            verified=True,
            extra_data=marker,
        )
        db.session.add(frozen_revenue)
        db.session.commit()

        monkeypatch.setattr(
            MarketplaceInvoiceService,
            "_get_service_escrow_account",
            staticmethod(lambda service_code, currency: type(
                "EscrowStub", (), {"user_id": user.id}
            )()),
        )
        with pytest.raises(
            MarketplaceSettlementError,
            match="commission revenue account is frozen or unavailable",
        ):
            MarketplaceSettlementService._platform_revenue_account("UGX")

        assert AccountModel.query.filter(
            AccountModel.owner_type == "platform",
            AccountModel.platform_account.is_(True),
            AccountModel.account_type == "revenue",
            AccountModel.currency == "UGX",
            AccountModel.extra_data.contains(marker),
        ).count() == 1


def test_cash_vehicle_owner_handover_requires_owner_confirmation_without_wallet_credit(
    app, test_user
):
    import uuid
    from app.extensions import db
    from app.identity.models.user import User
    from app.wallet.models.audit import AuditLogModel
    from app.wallet.models.marketplace_invoice import MarketplaceInvoice
    from app.wallet.models.marketplace_settlement import (
        MarketplaceSettlement,
        MarketplaceSettlementLine,
    )
    from app.wallet.models.transaction import TransactionModel
    from app.wallet.services.marketplace_settlement_service import (
        MarketplaceSettlementError,
        MarketplaceSettlementService,
    )

    from sqlalchemy import inspect as sa_inspect
    test_user_id = sa_inspect(test_user).identity[0]
    seeded = _seed_settlement_invoice(
        app, test_user, method="cash", status="cash_received"
    )
    with app.app_context():
        suffix = uuid.uuid4().hex[:10]
        owner = User(
            username=f"cash_owner_{suffix}",
            email=f"cash_owner_{suffix}@example.test",
            is_verified=True,
            is_active=True,
        )
        owner.set_password("TestPass123!")
        db.session.add(owner)
        db.session.flush()

        invoice = db.session.get(MarketplaceInvoice, seeded["invoice_id"])
        settlement = MarketplaceSettlement(
            invoice_id=invoice.id,
            service_code="transport",
            service_reference=invoice.service_reference,
            collection_method="cash",
            currency="UGX",
            gross_amount=Decimal("100000.00"),
            commission_rate=Decimal("15.00"),
            commission_amount=Decimal("15000.00"),
            provider_net_amount=Decimal("85000.00"),
            payout_schedule="weekly",
            status="cash_owner_share_due",
            policy_snapshot={
                "driver_profile_id": seeded["driver_profile_id"],
                "driver_user_id": seeded["driver_user_id"],
                "contract": {
                    "owner_user_id": owner.id,
                    "contract_type": "revenue_split",
                },
            },
        )
        db.session.add(settlement)
        db.session.flush()
        line = MarketplaceSettlementLine(
            settlement_id=settlement.id,
            line_key=f"vehicle-owner:{owner.id}",
            line_type="vehicle_owner_earnings",
            beneficiary_user_id=owner.id,
            debtor_user_id=seeded["driver_user_id"],
            amount=Decimal("25500.00"),
            currency="UGX",
            status="cash_due_from_driver",
            metadata_json={"cash_collection_method": "physical_handover"},
        )
        db.session.add(line)
        db.session.commit()

        before_transactions = TransactionModel.query.count()
        declared = MarketplaceSettlementService.declare_cash_vehicle_owner_handover(
            invoice_id=invoice.id,
            driver_user_id=seeded["driver_user_id"],
        )
        assert declared["status"] == "cash_handover_pending"
        assert declared["already_processed"] is False

        replay_declaration = MarketplaceSettlementService.declare_cash_vehicle_owner_handover(
            invoice_id=invoice.id,
            driver_user_id=seeded["driver_user_id"],
        )
        assert replay_declaration["already_processed"] is True
        assert replay_declaration["handover_id"] == declared["handover_id"]

        with pytest.raises(
            MarketplaceSettlementError,
            match="not the vehicle-owner beneficiary",
        ):
            MarketplaceSettlementService.confirm_cash_vehicle_owner_handover(
                invoice_id=invoice.id,
                owner_user_id=int(test_user_id),
                handover_id=declared["handover_id"],
            )

        with pytest.raises(
            MarketplaceSettlementError,
            match="not the vehicle-owner beneficiary",
        ):
            MarketplaceSettlementService.reject_cash_vehicle_owner_handover(
                invoice_id=invoice.id,
                owner_user_id=int(test_user_id),
                handover_id=declared["handover_id"],
                reason="Not the owner",
            )

        with pytest.raises(
            MarketplaceSettlementError,
            match="reason of 1–300 characters",
        ):
            MarketplaceSettlementService.reject_cash_vehicle_owner_handover(
                invoice_id=invoice.id,
                owner_user_id=owner.id,
                handover_id=declared["handover_id"],
                reason=" ",
            )

        rejected = MarketplaceSettlementService.reject_cash_vehicle_owner_handover(
            invoice_id=invoice.id,
            owner_user_id=owner.id,
            handover_id=declared["handover_id"],
            reason="The declared cash was not physically received.",
        )
        assert rejected["status"] == "cash_due_from_driver"
        assert rejected["wallet_transaction_id"] is None
        assert rejected["already_processed"] is False

        db.session.expire(line)
        db.session.refresh(line)
        assert line.status == "cash_due_from_driver"
        assert line.wallet_transaction_id is None
        assert "cash_handover" not in line.metadata_json
        handover_history = line.metadata_json["cash_handover_history"]
        assert handover_history[-1]["state"] == "rejected"
        assert int(handover_history[-1]["rejected_by_user_id"]) == owner.id
        assert handover_history[-1]["rejection_reason"] == (
            "The declared cash was not physically received."
        )

        driver_summary = MarketplaceSettlementService.get_user_summary(
            seeded["driver_user_id"],
            service_code="transport",
        )
        assert driver_summary["cash_vehicle_owner_due"]["UGX"] == "25500.00"
        assert (
            driver_summary["cash_vehicle_owner_items"][0]["last_handover_rejection"]["reason"]
            == "The declared cash was not physically received."
        )

        owner_summary = MarketplaceSettlementService.get_user_summary(
            owner.id,
            service_code="transport",
        )
        assert len(owner_summary["cash_vehicle_owner_rejected_handovers"]) == 1
        assert (
            owner_summary["cash_vehicle_owner_rejected_handovers"][0]["handover_id"]
            == declared["handover_id"]
        )
        assert (
            owner_summary["cash_vehicle_owner_rejected_handovers"][0]["driver_user_id"]
            == seeded["driver_user_id"]
        )

        replay_rejection = MarketplaceSettlementService.reject_cash_vehicle_owner_handover(
            invoice_id=invoice.id,
            owner_user_id=owner.id,
            handover_id=declared["handover_id"],
            reason="The declared cash was not physically received.",
        )
        assert replay_rejection["already_processed"] is True
        assert replay_rejection["handover_id"] == declared["handover_id"]

        # A new physical handover is a new declaration, independent of the rejected one.
        redeclared = MarketplaceSettlementService.declare_cash_vehicle_owner_handover(
            invoice_id=invoice.id,
            driver_user_id=seeded["driver_user_id"],
        )
        assert redeclared["already_processed"] is False
        assert redeclared["handover_id"] != declared["handover_id"]

        confirmed = MarketplaceSettlementService.confirm_cash_vehicle_owner_handover(
            invoice_id=invoice.id,
            owner_user_id=owner.id,
            handover_id=redeclared["handover_id"],
        )
        assert confirmed["status"] == "cash_collected"
        assert confirmed["wallet_transaction_id"] is None
        assert confirmed["already_processed"] is False

        # Verify that the confirmation metadata survived a fresh ORM load;
        # the replay below must be backed by persisted owner confirmation.
        db.session.expire(line)
        db.session.refresh(line)
        persisted_handover = line.metadata_json["cash_handover"]
        assert persisted_handover["state"] == "owner_confirmed"
        assert int(persisted_handover["confirmed_by_user_id"]) == owner.id

        replay_confirmation = MarketplaceSettlementService.confirm_cash_vehicle_owner_handover(
            invoice_id=invoice.id,
            owner_user_id=owner.id,
            handover_id=redeclared["handover_id"],
        )
        assert replay_confirmation["already_processed"] is True
        assert replay_confirmation["handover_id"] == redeclared["handover_id"]

        db.session.refresh(line)
        assert line.status == "cash_collected"
        assert line.wallet_transaction_id is None
        assert TransactionModel.query.count() == before_transactions
        assert AuditLogModel.query.filter(
            AuditLogModel.action.in_([
                "marketplace_cash_owner_handover_declared",
                "marketplace_cash_owner_handover_rejected",
                "marketplace_cash_owner_handover_confirmed",
            ])
        ).count() == 4

        driver_summary = MarketplaceSettlementService.get_user_summary(
            seeded["driver_user_id"], service_code="transport"
        )
        assert driver_summary["cash_vehicle_owner_due"] == {}
        assert driver_summary["cash_vehicle_owner_items"] == []

        owner_summary = MarketplaceSettlementService.get_user_summary(
            owner.id, service_code="transport"
        )
        assert owner_summary["cash_vehicle_owner_received"]["UGX"] == "25500.00"
        assert owner_summary["cash_vehicle_owner_pending_owner_confirmations"] == []


def test_wallet_internal_settlement_rejects_metadata_without_a_real_settlement_line(
    app, test_user
):
    import uuid
    from decimal import Decimal
    from app.extensions import db
    from app.wallet.models.ledger import AccountModel
    from app.wallet.models.transaction import TransactionModel
    from app.wallet.services.wallet_service import WalletService

    with app.app_context():
        user = db.session.merge(test_user)
        escrow = AccountModel(
            user_id=user.id,
            owner_type="platform",
            platform_account=True,
            account_type="escrow",
            account_name=f"Transport test escrow {user.id}",
            currency="UGX",
            status="active",
            is_frozen=False,
            extra_data={"service_type": "transport"},
        )
        revenue = AccountModel(
            user_id=user.id,
            owner_type="platform",
            platform_account=True,
            account_type="revenue",
            account_name=f"Transport test revenue {user.id}",
            currency="UGX",
            status="active",
            is_frozen=False,
            extra_data={
                "purpose": "marketplace_commission",
                "service_type": "transport",
            },
        )
        db.session.add_all([escrow, revenue])
        db.session.commit()

        request_id = f"test-unbacked-internal-settlement:{uuid.uuid4()}"
        metadata = {
            "marketplace_settlement_id": str(uuid.uuid4()),
            "marketplace_invoice_id": str(uuid.uuid4()),
            "service_code": "transport",
            "service_reference": "UNBACKED-RIDE",
            "settlement_line_id": str(uuid.uuid4()),
            "settlement_line_type": "platform_commission",
            "settlement_purpose": "marketplace_commission",
        }
        with pytest.raises(
            PermissionError,
            match="matching pending settlement line and paid invoice",
        ):
            WalletService().transfer(
                from_account_id=str(escrow.id),
                to_account_id=str(revenue.id),
                amount=Decimal("15000.00"),
                currency="UGX",
                client_request_id=request_id,
                metadata=metadata,
                system_initiated=True,
                internal_settlement=True,
            )

        assert TransactionModel.query.filter_by(
            client_request_id=request_id
        ).count() == 0


def test_authenticated_transport_owner_can_open_cash_handover_inbox(
    app, authenticated_client
):
    from flask import url_for

    with app.test_request_context():
        path = url_for("transport.cash_vehicle_owner_handover_inbox")
    response = authenticated_client.get(path)
    assert response.status_code == 200
    assert b"Cash handover confirmations" in response.data
    assert b"Awaiting your confirmation" in response.data
