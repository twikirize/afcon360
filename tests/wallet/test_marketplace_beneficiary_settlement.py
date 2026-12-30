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



def _seed_cash_owner_wallet_accounts(app, seeded):
    import uuid
    from app.extensions import db
    from app.identity.models.user import User
    from app.wallet.models.ledger import AccountModel

    with app.app_context():
        driver = db.session.get(User, int(seeded["driver_user_id"]))
        driver.set_transaction_pin("4826", session=db.session)
        owner = User(
            username=f"transport_owner_{uuid.uuid4().hex[:10]}",
            email=f"transport_owner_{uuid.uuid4().hex[:10]}@example.test",
            is_verified=True,
            is_active=True,
        )
        owner.set_password("TestPass123!")
        db.session.add(owner)
        db.session.flush()

        driver_wallet = AccountModel(
            user_id=driver.id,
            owner_type="user",
            platform_account=False,
            account_type="user_wallet",
            account_name=f"Driver Wallet {driver.id}",
            status="active",
            currency="UGX",
            is_frozen=False,
            extra_data={},
        )
        owner_wallet = AccountModel(
            user_id=owner.id,
            owner_type="user",
            platform_account=False,
            account_type="user_wallet",
            account_name=f"Vehicle Owner Wallet {owner.id}",
            status="active",
            currency="UGX",
            is_frozen=False,
            extra_data={},
        )
        escrow = AccountModel(
            id=seeded["escrow"].id,
            user_id=int(seeded["platform_user_id"]),
            owner_type="platform",
            platform_account=True,
            account_type="escrow",
            account_name="Transport settlement escrow",
            status="active",
            currency="UGX",
            is_frozen=False,
            extra_data={"service_type": "transport"},
        )
        db.session.add_all([driver_wallet, owner_wallet, escrow])
        db.session.commit()
        return {
            "driver_user_id": int(driver.id),
            "owner_user_id": int(owner.id),
            "driver_wallet_id": driver_wallet.id,
            "owner_wallet_id": owner_wallet.id,
            "escrow_id": escrow.id,
        }


def _transport_owner_share_policy(seeded, owner_user_id, *, auto_debit=False):
    policy = {
        "driver_profile_id": int(seeded["driver_profile_id"]),
        "driver_user_id": int(seeded["driver_user_id"]),
        "vehicle_id": None,
        "commission_rate": "15.00",
        "payout_schedule": "weekly",
        "payout_delay_days": None,
        "vehicle_contract": {
            "contract_id": 91,
            "contract_type": "revenue_split",
            "status": "active",
            "owner_user_id": int(owner_user_id),
            "driver_revenue_share_pct": "70.00",
        },
        "captured_at": "2026-12-30T09:00:00+03:00",
    }
    if auto_debit:
        policy.update({
            "wallet_owner_share_auto_debit_authorized": True,
            "wallet_owner_share_auto_debit_accepted_at": "2026-12-30T09:00:00+03:00",
            "wallet_owner_share_auto_debit_policy_version": "transport-owner-share-wallet-debit-v1",
        })
    return policy


def _seed_cash_owner_share_settlement(app, seeded, owner_user_id, *, auto_debit=False):
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService
    from app.wallet.services.marketplace_settlement_service import (
        MarketplaceSettlementService,
    )

    policy = _transport_owner_share_policy(
        seeded, owner_user_id, auto_debit=auto_debit
    )
    MarketplaceSettlementService.settle_transport_invoice(
        invoice_id=seeded["invoice_id"],
        driver_profile_id=seeded["driver_profile_id"],
        policy_snapshot=policy,
    )
    return policy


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
    from app.wallet.models.ledger import AccountModel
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

        # Once a digital invoice reserves the old cash debts, a manual Wallet
        # payment must fail closed instead of double-settling the owner share.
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


def test_cash_vehicle_owner_share_is_funded_into_transport_escrow_then_paid_to_owner_wallet(
    app, test_user, monkeypatch
):
    import uuid
    from app.extensions import db
    from app.wallet.models.ledger import AccountModel
    from app.wallet.models.marketplace_settlement import (
        MarketplaceSettlement,
        MarketplaceSettlementLine,
    )
    from app.wallet.models.transaction import TransactionModel
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService
    from app.wallet.services.marketplace_settlement_service import (
        MarketplaceSettlementService,
    )
    from app.wallet.services.wallet_service import WalletService

    seeded = _seed_settlement_invoice(app, test_user, method="cash", status="cash_received")
    wallets = _seed_cash_owner_wallet_accounts(app, seeded)
    calls = []

    def fake_transfer(self, **kwargs):
        request_id = kwargs["client_request_id"]
        existing = TransactionModel.query.filter_by(client_request_id=request_id).first()
        if existing is not None:
            return {"status": "success", "transaction_id": str(existing.id)}
        source = db.session.get(
            AccountModel,
            uuid.UUID(str(kwargs["from_account_id"])),
        )
        target = db.session.get(
            AccountModel,
            uuid.UUID(str(kwargs["to_account_id"])),
        )
        assert source is not None and target is not None
        transaction = TransactionModel(
            client_request_id=request_id,
            tx_type="transfer",
            status="completed",
            amount=Decimal(str(kwargs["amount"])),
            currency=str(kwargs["currency"]).upper(),
            user_id=int(source.user_id),
            recipient_user_id=int(target.user_id),
            tx_metadata=dict(kwargs.get("metadata") or {}),
        )
        db.session.add(transaction)
        db.session.commit()
        calls.append({
            "from": str(source.id),
            "to": str(target.id),
            "amount": Decimal(str(kwargs["amount"])),
            "metadata": dict(kwargs.get("metadata") or {}),
            "pin": kwargs.get("pin"),
            "authorized_user_id": kwargs.get("authorized_user_id"),
            "system_initiated": bool(kwargs.get("system_initiated")),
            "internal_settlement": bool(kwargs.get("internal_settlement")),
            "transaction_id": str(transaction.id),
        })
        return {"status": "success", "transaction_id": str(transaction.id)}

    monkeypatch.setattr(WalletService, "transfer", fake_transfer)
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "_get_service_escrow_account",
        staticmethod(lambda service_code, currency: db.session.get(
            AccountModel,
            wallets["escrow_id"],
        )),
    )

    with app.app_context():
        _seed_cash_owner_share_settlement(
            app, seeded, wallets["owner_user_id"], auto_debit=False
        )
        settlement = MarketplaceSettlement.query.filter_by(
            invoice_id=seeded["invoice_id"]
        ).one()
        owner_line = MarketplaceSettlementLine.query.filter_by(
            settlement_id=settlement.id,
            line_type="vehicle_owner_earnings",
        ).one()
        assert owner_line.amount == Decimal("25500.00")
        assert owner_line.status == "cash_due_from_driver"

        result = MarketplaceSettlementService.pay_cash_vehicle_owner_share(
            invoice_id=seeded["invoice_id"],
            driver_user_id=seeded["driver_user_id"],
            pin="4826",
        )
        db.session.refresh(owner_line)
        assert result["status"] == "paid"
        assert owner_line.status == "paid"
        assert owner_line.wallet_transaction_id == uuid.UUID(calls[1]["transaction_id"])
        assert len(calls) == 2

        # First movement is driver Wallet -> Transport escrow (PIN protected).
        assert calls[0]["from"] == str(wallets["driver_wallet_id"])
        assert calls[0]["to"] == str(wallets["escrow_id"])
        assert calls[0]["amount"] == Decimal("25500.00")
        assert calls[0]["pin"] == "4826"
        assert calls[0]["authorized_user_id"] == seeded["driver_user_id"]
        assert calls[0]["internal_settlement"] is False
        assert calls[0]["metadata"]["settlement_purpose"] == (
            "marketplace_cash_owner_share_funding"
        )

        # Second movement is Pamoja Transport escrow -> vehicle-owner Wallet.
        assert calls[1]["from"] == str(wallets["escrow_id"])
        assert calls[1]["to"] == str(wallets["owner_wallet_id"])
        assert calls[1]["amount"] == Decimal("25500.00")
        assert calls[1]["system_initiated"] is True
        assert calls[1]["internal_settlement"] is True
        assert calls[1]["metadata"]["settlement_purpose"] == (
            "marketplace_cash_owner_share_release"
        )

        # No direct driver-Wallet -> owner-Wallet payment is permitted.
        assert not any(
            call["from"] == str(wallets["driver_wallet_id"])
            and call["to"] == str(wallets["owner_wallet_id"])
            for call in calls
        )
        replay = MarketplaceSettlementService.pay_cash_vehicle_owner_share(
            invoice_id=seeded["invoice_id"],
            driver_user_id=seeded["driver_user_id"],
            pin="4826",
        )
        assert replay["already_processed"] is True
        assert replay["status"] == "paid"
        assert len(calls) == 2

        driver_summary = MarketplaceSettlementService.get_user_summary(
            seeded["driver_user_id"], service_code="transport"
        )
        assert driver_summary["cash_vehicle_owner_due"] == {}
        assert driver_summary["cash_vehicle_owner_funded_items"][0]["status"] == "paid"
        assert driver_summary["cash_vehicle_owner_funded_items"][0][
            "owner_wallet_transaction_id"
        ] == str(calls[1]["transaction_id"])


def test_funded_owner_share_retries_owner_wallet_credit_without_second_driver_debit(
    app, test_user, monkeypatch
):
    import uuid
    from app.extensions import db
    from app.wallet.models.ledger import AccountModel
    from app.wallet.models.marketplace_settlement import (
        MarketplaceSettlement,
        MarketplaceSettlementLine,
    )
    from app.wallet.models.transaction import TransactionModel
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService
    from app.wallet.services.marketplace_settlement_service import (
        MarketplaceSettlementService,
    )
    from app.wallet.services.wallet_service import WalletService

    seeded = _seed_settlement_invoice(
        app, test_user, method="cash", status="cash_received"
    )
    wallets = _seed_cash_owner_wallet_accounts(app, seeded)
    owner_release_available = False
    calls = []

    def fake_transfer(self, **kwargs):
        metadata = dict(kwargs.get("metadata") or {})
        purpose = metadata.get("settlement_purpose")
        request_id = kwargs["client_request_id"]
        existing = TransactionModel.query.filter_by(
            client_request_id=request_id
        ).first()
        if existing is not None:
            return {"status": "success", "transaction_id": str(existing.id)}
        calls.append({
            "purpose": purpose,
            "request_id": request_id,
            "from_account_id": str(kwargs["from_account_id"]),
            "to_account_id": str(kwargs["to_account_id"]),
        })
        if (
            purpose == "marketplace_cash_owner_share_release"
            and not owner_release_available
        ):
            raise RuntimeError("Vehicle owner Wallet is temporarily unavailable.")

        source = db.session.get(
            AccountModel,
            uuid.UUID(str(kwargs["from_account_id"])),
        )
        target = db.session.get(
            AccountModel,
            uuid.UUID(str(kwargs["to_account_id"])),
        )
        transaction = TransactionModel(
            client_request_id=request_id,
            tx_type="transfer",
            status="completed",
            amount=Decimal(str(kwargs["amount"])),
            currency=str(kwargs["currency"]).upper(),
            user_id=int(source.user_id),
            recipient_user_id=int(target.user_id),
            tx_metadata=metadata,
        )
        db.session.add(transaction)
        db.session.commit()
        return {"status": "success", "transaction_id": str(transaction.id)}

    monkeypatch.setattr(WalletService, "transfer", fake_transfer)
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "_get_service_escrow_account",
        staticmethod(lambda service_code, currency: db.session.get(
            AccountModel,
            wallets["escrow_id"],
        )),
    )

    with app.app_context():
        _seed_cash_owner_share_settlement(
            app, seeded, wallets["owner_user_id"], auto_debit=False
        )
        first = MarketplaceSettlementService.pay_cash_vehicle_owner_share(
            invoice_id=seeded["invoice_id"],
            driver_user_id=seeded["driver_user_id"],
            pin="4826",
        )
        settlement = MarketplaceSettlement.query.filter_by(
            invoice_id=seeded["invoice_id"]
        ).one()
        line = MarketplaceSettlementLine.query.filter_by(
            settlement_id=settlement.id,
            line_type="vehicle_owner_earnings",
        ).one()
        assert first["status"] == "pending"
        assert line.status == "pending"
        assert line.metadata_json.get("cash_owner_share_funding_transaction_id")
        assert not line.wallet_transaction_id

        # The driver retries from the dashboard after the owner Wallet becomes
        # available. The existing driver funding transaction is reused.
        owner_release_available = True
        second = MarketplaceSettlementService.pay_cash_vehicle_owner_share(
            invoice_id=seeded["invoice_id"],
            driver_user_id=seeded["driver_user_id"],
            pin="4826",
        )
        db.session.refresh(line)
        assert second["already_processed"] is True
        assert second["status"] == "paid"
        assert line.status == "paid"
        assert line.wallet_transaction_id is not None
        funding_calls = [
            call for call in calls
            if call["purpose"] == "marketplace_cash_owner_share_funding"
        ]
        owner_release_calls = [
            call for call in calls
            if call["purpose"] == "marketplace_cash_owner_share_release"
        ]
        assert len(funding_calls) == 1
        assert len(owner_release_calls) == 2
        assert funding_calls[0]["from_account_id"] == str(wallets["driver_wallet_id"])
        assert funding_calls[0]["to_account_id"] == str(wallets["escrow_id"])
        assert owner_release_calls[-1]["from_account_id"] == str(wallets["escrow_id"])
        assert owner_release_calls[-1]["to_account_id"] == str(wallets["owner_wallet_id"])


def test_automatic_cash_owner_share_recovery_requires_trip_start_mandate(
    app, test_user, monkeypatch
):
    import uuid
    from app.extensions import db
    from app.wallet.models.ledger import AccountModel
    from app.wallet.models.marketplace_settlement import (
        MarketplaceSettlement,
        MarketplaceSettlementLine,
    )
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService
    from app.wallet.services.marketplace_settlement_service import (
        MarketplaceSettlementService,
    )
    from app.wallet.services.wallet_service import WalletService

    seeded = _seed_settlement_invoice(app, test_user, method="cash", status="cash_received")
    wallets = _seed_cash_owner_wallet_accounts(app, seeded)
    calls = []

    def fake_transfer(self, **kwargs):
        from app.wallet.models.transaction import TransactionModel

        request_id = kwargs["client_request_id"]
        existing = TransactionModel.query.filter_by(client_request_id=request_id).first()
        if existing is not None:
            return {"status": "success", "transaction_id": str(existing.id)}
        source = db.session.get(AccountModel, uuid.UUID(str(kwargs["from_account_id"])))
        target = db.session.get(AccountModel, uuid.UUID(str(kwargs["to_account_id"])))
        transaction = TransactionModel(
            client_request_id=request_id,
            tx_type="transfer",
            status="completed",
            amount=Decimal(str(kwargs["amount"])),
            currency=str(kwargs["currency"]).upper(),
            user_id=int(source.user_id),
            recipient_user_id=int(target.user_id),
            tx_metadata=dict(kwargs.get("metadata") or {}),
        )
        db.session.add(transaction)
        db.session.commit()
        calls.append({
            "from": str(source.id),
            "to": str(target.id),
            "amount": Decimal(str(kwargs["amount"])),
            "metadata": dict(kwargs.get("metadata") or {}),
            "pin": kwargs.get("pin"),
            "system_initiated": bool(kwargs.get("system_initiated")),
            "internal_settlement": bool(kwargs.get("internal_settlement")),
        })
        return {"status": "success", "transaction_id": str(transaction.id)}

    monkeypatch.setattr(WalletService, "transfer", fake_transfer)
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "_get_service_escrow_account",
        staticmethod(lambda service_code, currency: db.session.get(
            AccountModel,
            wallets["escrow_id"],
        )),
    )

    with app.app_context():
        _seed_cash_owner_share_settlement(
            app, seeded, wallets["owner_user_id"], auto_debit=True
        )
        owner_line = MarketplaceSettlementLine.query.join(
            MarketplaceSettlement
        ).filter(
            MarketplaceSettlement.invoice_id
            == seeded["invoice_id"],
            MarketplaceSettlementLine.line_type == "vehicle_owner_earnings",
        ).one()
        assert owner_line.status == "paid"
        assert len(calls) == 2
        assert calls[0]["from"] == str(wallets["driver_wallet_id"])
        assert calls[0]["to"] == str(wallets["escrow_id"])
        assert calls[0]["system_initiated"] is True
        assert calls[0]["internal_settlement"] is False
        assert calls[0]["pin"] is None
        assert calls[0]["metadata"]["wallet_auto_debit"] is True
        assert calls[1]["from"] == str(wallets["escrow_id"])
        assert calls[1]["to"] == str(wallets["owner_wallet_id"])
        assert calls[1]["metadata"]["settlement_purpose"] == (
            "marketplace_cash_owner_share_release"
        )


def test_cash_owner_auto_debit_without_funds_leaves_receivable_and_clears_lock(
    app, test_user, monkeypatch
):
    from app.extensions import db
    from app.wallet.models.ledger import AccountModel
    from app.wallet.models.marketplace_settlement import (
        MarketplaceSettlement,
        MarketplaceSettlementLine,
    )
    from app.wallet.exceptions import InsufficientBalanceError
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService
    from app.wallet.services.marketplace_settlement_service import (
        MarketplaceSettlementService,
    )
    from app.wallet.services.wallet_service import WalletService

    seeded = _seed_settlement_invoice(app, test_user, method="cash", status="cash_received")
    wallets = _seed_cash_owner_wallet_accounts(app, seeded)

    def insufficient_transfer(self, **kwargs):
        raise InsufficientBalanceError(
            currency=str(kwargs["currency"]),
            required=float(kwargs["amount"]),
            available=0.0,
        )

    monkeypatch.setattr(WalletService, "transfer", insufficient_transfer)
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "_get_service_escrow_account",
        staticmethod(lambda service_code, currency: db.session.get(
            AccountModel,
            wallets["escrow_id"],
        )),
    )
    with app.app_context():
        _seed_cash_owner_share_settlement(
            app, seeded, wallets["owner_user_id"], auto_debit=True
        )
        settlement = MarketplaceSettlement.query.filter_by(
            invoice_id=seeded["invoice_id"]
        ).one()
        line = MarketplaceSettlementLine.query.filter_by(
            settlement_id=settlement.id,
            line_type="vehicle_owner_earnings",
        ).one()
        assert line.status == "cash_due_from_driver"
        assert "cash_owner_share_funding_in_progress" not in line.metadata_json
        assert not line.metadata_json.get("cash_owner_share_funding_transaction_id")
        summary = MarketplaceSettlementService.get_user_summary(
            seeded["driver_user_id"], service_code="transport"
        )
        assert summary["cash_vehicle_owner_due"]["UGX"] == "25500.00"


def test_wallet_rejects_cash_owner_payout_without_driver_wallet_funding(
    app, test_user, monkeypatch
):
    from datetime import datetime, timezone
    from app.extensions import db
    from app.wallet.models.ledger import AccountModel
    from app.wallet.models.marketplace_settlement import (
        MarketplaceSettlement,
        MarketplaceSettlementLine,
    )
    from app.wallet.models.transaction import TransactionModel
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService
    from app.wallet.services.wallet_service import WalletService

    seeded = _seed_settlement_invoice(app, test_user, method="cash", status="cash_received")
    wallets = _seed_cash_owner_wallet_accounts(app, seeded)
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "_get_service_escrow_account",
        staticmethod(lambda service_code, currency: db.session.get(
            AccountModel,
            wallets["escrow_id"],
        )),
    )

    with app.app_context():
        _seed_cash_owner_share_settlement(
            app, seeded, wallets["owner_user_id"], auto_debit=False
        )
        line = MarketplaceSettlementLine.query.join(
            MarketplaceSettlement
        ).filter(
            MarketplaceSettlement.invoice_id == seeded["invoice_id"],
            MarketplaceSettlementLine.line_type == "vehicle_owner_earnings",
        ).one()
        line.status = "pending"
        line.release_at = datetime.now(timezone.utc)
        db.session.add(line)
        db.session.commit()

        request_id = f"MKT-BENEFICIARY-{line.id}"
        metadata = {
            "marketplace_settlement_id": str(line.settlement_id),
            "marketplace_invoice_id": str(seeded["invoice_id"]),
            "service_code": "transport",
            "service_reference": line.settlement.service_reference,
            "settlement_line_id": str(line.id),
            "settlement_line_type": "vehicle_owner_earnings",
            "settlement_purpose": "marketplace_cash_owner_share_release",
            "beneficiary_user_id": wallets["owner_user_id"],
        }
        with pytest.raises(
            PermissionError,
            match="driver funding record is missing",
        ):
            WalletService().transfer(
                from_account_id=str(wallets["escrow_id"]),
                to_account_id=str(wallets["owner_wallet_id"]),
                amount=Decimal("25500.00"),
                currency="UGX",
                client_request_id=request_id,
                metadata=metadata,
                system_initiated=True,
                internal_settlement=True,
            )
        assert TransactionModel.query.filter_by(
            client_request_id=request_id
        ).count() == 0


def test_wallet_rejects_automatic_cash_owner_debit_without_trip_start_mandate(
    app, test_user, monkeypatch
):
    from app.extensions import db
    from app.wallet.models.ledger import AccountModel
    from app.wallet.models.marketplace_settlement import (
        MarketplaceSettlement,
        MarketplaceSettlementLine,
    )
    from app.wallet.models.transaction import TransactionModel
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService
    from app.wallet.services.wallet_service import WalletService

    seeded = _seed_settlement_invoice(app, test_user, method="cash", status="cash_received")
    wallets = _seed_cash_owner_wallet_accounts(app, seeded)
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "_get_service_escrow_account",
        staticmethod(lambda service_code, currency: db.session.get(
            AccountModel,
            wallets["escrow_id"],
        )),
    )

    with app.app_context():
        _seed_cash_owner_share_settlement(
            app, seeded, wallets["owner_user_id"], auto_debit=False
        )
        line = MarketplaceSettlementLine.query.join(
            MarketplaceSettlement
        ).filter(
            MarketplaceSettlement.invoice_id == seeded["invoice_id"],
            MarketplaceSettlementLine.line_type == "vehicle_owner_earnings",
        ).one()
        request_id = f"MKT-CASH-OWNER-SHARE-FUND-{line.id}"
        line_metadata = dict(line.metadata_json or {})
        line_metadata["cash_owner_share_funding_in_progress"] = True
        line_metadata["cash_owner_share_funding_request_id"] = request_id
        line.metadata_json = line_metadata
        db.session.add(line)
        db.session.commit()

        metadata = {
            "marketplace_settlement_id": str(line.settlement_id),
            "marketplace_invoice_id": str(seeded["invoice_id"]),
            "service_code": "transport",
            "service_reference": line.settlement.service_reference,
            "settlement_line_id": str(line.id),
            "settlement_line_type": "vehicle_owner_earnings",
            "settlement_purpose": "marketplace_cash_owner_share_funding",
            "beneficiary_user_id": wallets["owner_user_id"],
            "wallet_auto_debit": True,
        }
        with pytest.raises(
            PermissionError,
            match="trip-start mandate or cash receivable does not match",
        ):
            WalletService().transfer(
                from_account_id=str(wallets["driver_wallet_id"]),
                to_account_id=str(wallets["escrow_id"]),
                amount=Decimal("25500.00"),
                currency="UGX",
                client_request_id=request_id,
                metadata=metadata,
                system_initiated=True,
                internal_settlement=False,
            )
        assert TransactionModel.query.filter_by(
            client_request_id=request_id
        ).count() == 0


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


def test_transport_no_longer_exposes_driver_to_owner_cash_handover_routes(app):
    with app.app_context():
        endpoint_names = {rule.endpoint for rule in app.url_map.iter_rules()}
        assert not any("cash_vehicle_owner_handover" in name for name in endpoint_names)
        assert not hasattr(
            MarketplaceSettlementService,
            "declare_cash_vehicle_owner_handover",
        )
        assert not hasattr(
            MarketplaceSettlementService,
            "confirm_cash_vehicle_owner_handover",
        )
        assert not hasattr(
            MarketplaceSettlementService,
            "reject_cash_vehicle_owner_handover",
        )
