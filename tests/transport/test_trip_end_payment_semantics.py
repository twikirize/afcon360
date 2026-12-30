"""Transport settlement is separate from the ride lifecycle."""
from datetime import datetime, timezone
from decimal import Decimal
import uuid

import pytest

from app.extensions import db
from app.transport.models import Booking, BookingPayment, BookingStatus, Currency, PaymentStatus, ProviderType, ServiceType
from app.transport.services.payment_service import PaymentService
from app.utils.exceptions import ValidationError

pytestmark = pytest.mark.usefixtures("db_session")


def _booking(user_id, status, method="cash"):
    from app.wallet.models.payment_method import PaymentMethodConfig
    PaymentMethodConfig.initialize_defaults()
    booking = Booking(
        user_id=user_id,
        provider_type=ProviderType.INDIVIDUAL_DRIVER,
        service_type=ServiceType.ON_DEMAND,
        pickup_location={"address": "Pickup"},
        dropoff_location={"address": "Destination"},
        pickup_time=datetime.now(timezone.utc),
        passenger_count=1,
        base_price=25,
        subtotal=25,
        total_amount=25,
        final_price=25,
        payment_method=method,
        payment_status=PaymentStatus.PENDING,
        status=status,
    )
    db.session.add(booking)
    db.session.flush()
    booking_id = booking.id
    # This fixture represents a booking that has already created its
    # canonical pending payment ledger row, as production booking creation does.
    db.session.add(BookingPayment(
        booking_id=booking_id,
        payment_reference="PAYTEST" + uuid.uuid4().hex[:10].upper(),
        amount=25,
        currency=Currency.USD,
        payment_method=method,
        payment_status=PaymentStatus.PENDING,
    ))
    db.session.commit()
    return booking_id


def _payment_payload(method="cash"):
    return {"amount": "25.00", "currency": "USD", "payment_method": method}


def test_settlement_rejected_before_trip_completion(app, test_user, monkeypatch):
    with app.app_context():
        user_id = db.session.merge(test_user).id
        booking_id = _booking(user_id, BookingStatus.IN_PROGRESS)
        monkeypatch.setattr(
            PaymentService, "_validate_payment_method", staticmethod(lambda booking, method: None)
        )

        with pytest.raises(ValidationError, match="only after the trip is completed"):
            PaymentService.process_payment(booking_id, _payment_payload())

        db.session.expire_all()
        booking = db.session.get(Booking, booking_id)
        assert booking.status == BookingStatus.IN_PROGRESS.value
        assert booking.payment_status == PaymentStatus.PENDING.value
        assert booking.payment_captured_at is None
        payment_row = BookingPayment.query.filter_by(booking_id=booking_id).one()
        assert payment_row.payment_status == PaymentStatus.PENDING
        assert payment_row.payment_method == "cash"
        assert payment_row.payment_reference


def test_cash_stays_pending_after_trip_completion_until_receipt_confirmed(
    app, test_user, monkeypatch
):
    with app.app_context():
        user_id = db.session.merge(test_user).id
        booking_id = _booking(user_id, BookingStatus.COMPLETED, "cash")
        monkeypatch.setattr(
            PaymentService, "_validate_payment_method", staticmethod(lambda booking, method: None)
        )

        result = PaymentService.process_payment(booking_id, _payment_payload("cash"))
        db.session.expire_all()
        booking = db.session.get(Booking, booking_id)

        assert result["success"] is True
        assert result["data"]["payment_status"] == "pending"
        assert result["data"]["requires_cash_receipt_confirmation"] is True
        assert booking.status == BookingStatus.COMPLETED.value
        assert booking.payment_status == PaymentStatus.PENDING.value
        assert booking.payment_captured_at is None
        assert booking.payment_gateway_reference is None


def test_transport_choices_use_only_wallet_marketplace_methods(monkeypatch):
    from app.transport.services import payment_methods
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    seen = []

    def wallet_methods(**kwargs):
        seen.append(kwargs)
        return [
            {"code": "cash", "label": "Cash", "category": "offline", "default": True},
            {"code": "wallet", "label": "Pamoja Wallet", "category": "digital"},
        ]

    monkeypatch.setattr(
        MarketplaceInvoiceService, "list_available_methods", staticmethod(wallet_methods)
    )

    methods = payment_methods.get_available_transport_payment_methods(
        123, currency_code="USD", amount=25, payment_timing="pay_on_completion"
    )

    assert [method["code"] for method in methods] == ["cash", "wallet"]
    assert all(method["status"] == "ready" for method in methods)
    assert seen == [{
        "payer_user_id": 123,
        "currency": "USD",
        "amount": Decimal("25"),
        "settlement_timing": "pay_on_completion",
        "service_country_code": None,
        "payer_country_code": None,
        "service_code": "transport",
    }]


def test_transport_passes_currency_timing_and_market_context_to_wallet(monkeypatch):
    from app.transport.services import payment_methods
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    seen = []

    def wallet_methods(**kwargs):
        seen.append(kwargs)
        return [{"code": "cash", "label": "Cash", "category": "offline"}]

    monkeypatch.setattr(
        MarketplaceInvoiceService, "list_available_methods", staticmethod(wallet_methods)
    )

    methods = payment_methods.get_available_transport_payment_methods(
        123,
        currency_code="ugx",
        amount="25000.00",
        payment_timing="pay_on_completion",
        service_country_code="ug",
        payer_country_code="ke",
    )

    assert [method["code"] for method in methods] == ["cash"]
    assert seen == [{
        "payer_user_id": 123,
        "currency": "UGX",
        "amount": Decimal("25000.00"),
        "settlement_timing": "pay_on_completion",
        "service_country_code": "UG",
        "payer_country_code": "KE",
        "service_code": "transport",
    }]


def test_anonymous_transport_options_are_requested_from_wallet(monkeypatch):
    from app.transport.services import payment_methods
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    seen = {}

    def wallet_methods(**kwargs):
        seen.update(kwargs)
        return [{"code": "cash", "label": "Cash", "category": "offline"}]

    monkeypatch.setattr(
        MarketplaceInvoiceService, "list_available_methods", staticmethod(wallet_methods)
    )

    methods = payment_methods.get_available_transport_payment_methods(
        None, currency_code="USD", amount=25
    )

    assert seen["payer_user_id"] is None
    assert seen["service_code"] == "transport"
    assert [method["code"] for method in methods] == ["cash"]


def test_payment_validation_accepts_canonical_ugx_for_east_africa():
    from app.utils.validators import validate_payment

    valid, errors = validate_payment({
        "amount": "25000.00",
        "currency": "UGX",
        "payment_method": "WALLET",
    })
    assert valid, errors


def test_owner_can_retry_wallet_payment_for_completed_unpaid_trip(
    app, authenticated_client, test_user, monkeypatch
):
    with app.app_context():
        rider = db.session.merge(test_user)
        user_id = rider.id
        booking_id = _booking(user_id, BookingStatus.COMPLETED, "wallet")
        booking = db.session.get(Booking, booking_id)
        booking.booking_reference = "WALLET-RETRY-TEST"
        booking.final_price = 25
        booking.total_amount = 25
        booking.currency = Currency.USD
        booking.payment_status = PaymentStatus.PENDING
        db.session.commit()

    called = {}

    def fake_process(booking_id, payment_data, request_id=None):
        called["booking_id"] = booking_id
        called["payment_data"] = payment_data
        called["request_id"] = request_id
        return {
            "success": True,
            "data": {
                "payment_status": "captured",
                "payment_reference": "TRP-WALLET-RETRY-TEST",
                "amount": 25.0,
            },
        }

    monkeypatch.setattr(
        PaymentService, "process_payment", staticmethod(fake_process)
    )
    response = authenticated_client.post(
        "/api/transport/rides/WALLET-RETRY-TEST/payment/settle-wallet",
        json={},
    )
    assert response.status_code == 200, response.get_data(as_text=True)
    body = response.get_json()
    assert body["success"] is True
    assert body["data"]["payment_status"] == "captured"
    assert called["booking_id"] == booking_id
    assert called["payment_data"] == {
        "amount": "25.00",
        "currency": "USD",
        "payment_method": "wallet",
    }
    assert called["request_id"] == "trip-complete:WALLET-RETRY-TEST"


def test_rider_wallet_retry_does_not_allow_another_users_booking(
    app, authenticated_client, test_user
):
    from app.identity.models.user import User

    with app.app_context():
        other = User(
            username="wallet_retry_other_" + str(datetime.now(timezone.utc).timestamp()).replace(".", ""),
            email="wallet_retry_other_" + str(datetime.now(timezone.utc).timestamp()).replace(".", "") + "@test.example.com",
            is_active=True,
            is_verified=True,
        )
        other.set_password("TestPassword123!")
        db.session.add(other)
        db.session.commit()
        other_id = other.id
        booking_id = _booking(
            other_id, BookingStatus.COMPLETED, "wallet"
        )
        booking = db.session.get(Booking, booking_id)
        booking.booking_reference = "WALLET-RETRY-FOREIGN"
        db.session.commit()

    response = authenticated_client.post(
        "/api/transport/rides/WALLET-RETRY-FOREIGN/payment/settle-wallet",
        json={},
    )
    assert response.status_code == 404, response.get_data(as_text=True)


def test_payment_service_validation_delegates_to_wallet_catalogue(monkeypatch):
    from types import SimpleNamespace
    from app.transport.services.payment_service import PaymentService
    from app.utils.enums import Currency
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    seen = {}

    def wallet_methods(**kwargs):
        seen.update(kwargs)
        return [{"code": "wallet", "label": "Wallet"}] if kwargs["currency"] == "USD" else []

    monkeypatch.setattr(
        MarketplaceInvoiceService, "list_available_methods", staticmethod(wallet_methods)
    )
    booking = SimpleNamespace(
        user_id=123, currency=Currency.USD, final_price=25, total_amount=25
    )
    PaymentService._validate_payment_method(booking, "wallet")
    assert seen == {
        "payer_user_id": 123,
        "currency": "USD",
        "amount": 25,
        "settlement_timing": "pay_on_completion",
    }

    booking.currency = Currency.UGX
    with pytest.raises(ValidationError, match="not available for Wallet marketplace settlement"):
        PaymentService._validate_payment_method(booking, "wallet")

def test_only_owner_and_super_admin_can_manage_transport_payout_policy(
    app, client, test_user, monkeypatch
):
    """Wallet Admin and Transport operators can view, but only Owner/Super Admin can change policy."""
    from app.auth.seed_roles import seed_all
    from app.extensions import db
    from app.identity.models.roles_permission import Role
    from app.identity.models.user import User, UserRole
    from app.transport.models import DriverProfile

    module_flags = app.config.setdefault("MODULE_FLAGS", {})
    monkeypatch.setitem(module_flags, "transport", True)

    with app.app_context():
        seed_all(verbose=False)
        roles = {
            name: Role.query.filter_by(name=name, scope="global").one()
            for name in ("wallet_admin", "transport_admin", "admin", "super_admin", "owner")
        }

        wallet_admin_user = db.session.merge(test_user)
        db.session.add(UserRole(user_id=wallet_admin_user.id, role_id=roles["wallet_admin"].id))

        suffix = uuid.uuid4().hex[:10]
        role_users = {}
        for role_name in ("transport_admin", "admin", "super_admin", "owner"):
            user = User(
                username=f"payout_{role_name}_{suffix}",
                email=f"payout_{role_name}_{suffix}@example.test",
                is_verified=True,
                is_active=True,
            )
            user.set_password("TestPass123!")
            db.session.add(user)
            role_users[role_name] = user
        driver_user = User(
            username=f"payout_policy_driver_{suffix}",
            email=f"payout_policy_driver_{suffix}@example.test",
            is_verified=True,
            is_active=True,
        )
        driver_user.set_password("TestPass123!")
        db.session.add(driver_user)
        db.session.flush()

        for role_name, user in role_users.items():
            db.session.add(UserRole(user_id=user.id, role_id=roles[role_name].id))

        driver = DriverProfile(
            user_id=driver_user.id,
            driver_code=f"PP-{suffix[:8]}",
            driver_metadata={"payout_schedule": "weekly"},
        )
        db.session.add(driver)
        db.session.commit()

        user_ids = {
            "wallet_admin": wallet_admin_user.id,
            **{name: user.id for name, user in role_users.items()},
        }
        driver_code = driver.driver_code
        driver_profile_id = driver.id

    detail_url = f"/transport/admin/drivers/{driver_code}/detail"
    policy_url = f"/transport/admin/drivers/{driver_code}/payout-policy"

    def authenticate(user_id):
        with client.session_transaction() as session:
            session.clear()
            session["_user_id"] = str(user_id)
            session["_fresh"] = True

    # Both top-level authorities can change the policy.
    authenticate(user_ids["super_admin"])
    super_admin_update = client.post(
        policy_url,
        data={"payout_schedule": "daily", "reason": "Super Admin-approved release cadence"},
    )
    assert super_admin_update.status_code == 302
    with app.app_context():
        driver = db.session.get(DriverProfile, driver_profile_id)
        assert driver.driver_metadata["payout_schedule"] == "daily"
        assert driver.driver_metadata["payout_policy_updated_by"] == user_ids["super_admin"]

    authenticate(user_ids["owner"])
    owner_update = client.post(
        policy_url,
        data={"payout_schedule": "weekly", "reason": "Owner-approved release cadence"},
    )
    assert owner_update.status_code == 302
    with app.app_context():
        driver = db.session.get(DriverProfile, driver_profile_id)
        assert driver.driver_metadata["payout_schedule"] == "weekly"
        assert driver.driver_metadata["payout_policy_updated_by"] == user_ids["owner"]

    # Wallet Admin, general Admin, and Transport Admin can inspect the policy,
    # but none may edit it or change the stored value.
    for role_name in ("wallet_admin", "admin", "transport_admin"):
        authenticate(user_ids[role_name])
        view = client.get(detail_url)
        assert view.status_code == 200
        html = view.get_data(as_text=True)
        assert "Driver Payout Policy" in html
        assert "Current schedule" in html
        assert "Weekly" in html
        assert "Save payout policy" not in html
        assert "only the Super Admin or application owner may change it" in html

        denied = client.post(
            policy_url,
            data={
                "payout_schedule": "instant",
                "reason": f"{role_name} must not set Transport payout timing",
            },
        )
        assert denied.status_code == 403

        with app.app_context():
            driver = db.session.get(DriverProfile, driver_profile_id)
            assert driver.driver_metadata["payout_schedule"] == "weekly"
            assert driver.driver_metadata["payout_policy_updated_by"] == user_ids["owner"]
