"""BOOKING-LIFECYCLE-REQUEST-CREATE (Stage 3B, Phase 2A).

Creation + idempotency + no-premature-Booking proofs for POST
/api/transport/ride-requests. Self-contained helpers (no cross-module
test imports); shared fixtures (app/client/db_session) untouched.
"""
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.extensions import db

pytestmark = pytest.mark.usefixtures("db_session")

URL = "/api/transport/ride-requests"

PICKUP = {"latitude": 0.3136, "longitude": 32.5811, "address": "Kampala Centre"}
DROPOFF = {"latitude": 0.3476, "longitude": 32.5825, "address": "Stadium Gate"}


def _payload(app, **overrides):
    """A real signed server quote for direct service/API contract tests."""
    body = {
        "idempotency_key": "req-%s" % uuid.uuid4().hex,
        "pickup": dict(PICKUP),
        "dropoff": dict(DROPOFF),
        "pickup_time": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
        "service_type": "on_demand",
        "vehicle_class": "comfort",
        "passenger_count": 1,
        "payment_method": "cash",
        "currency": "USD",
    }
    body.update(overrides)
    with app.app_context():
        # Transport now delegates selectable methods to Wallet's canonical
        # catalogue. Seed its standard config for this isolated test database.
        from app.wallet.models.payment_method import PaymentMethodConfig
        PaymentMethodConfig.initialize_defaults()
        from tests.transport_road_quote_helpers import add_test_ride_request_quote
        add_test_ride_request_quote(body)
    return body


def _seed_rider(app, label="rrc"):
    from app.identity.models.user import User

    with app.app_context():
        uid = uuid.uuid4().hex[:8]
        user = User(username="%s_%s" % (label, uid),
                    email="%s_%s@test.example.com" % (label, uid),
                    is_active=True, is_verified=True)
        user.set_password("TestPassword123!")
        db.session.add(user)
        db.session.commit()
        return user.id


@pytest.fixture(autouse=True)
def _seed_current_matchable_supply(app, db_session):
    """Positive request journeys must have real current supply behind them."""
    from app.transport.models import (
        ComplianceStatus,
        DriverProfile,
        DriverVehicleHistory,
        Vehicle,
        VerificationTier,
    )
    from app.transport.services.tracking_service import TrackingService
    driver_user_id = _seed_rider(app, "dispatch_supply")
    with app.app_context():
        profile = DriverProfile(
            user_id=driver_user_id,
            driver_code=f"REQ-{uuid.uuid4().hex[:8].upper()}",
            verification_tier=VerificationTier.PLATFORM_VERIFIED,
            compliance_status=ComplianceStatus.APPROVED,
            is_active=True,
            is_online=True,
            is_available=True,
            max_passenger_capacity=4,
            vehicle_classes=["comfort"],
            service_types=["on_demand"],
        )
        db.session.add(profile)
        db.session.flush()
        TrackingService.update_location(
            "driver", profile.id,
            {"latitude": PICKUP["latitude"], "longitude": PICKUP["longitude"]},
        )
        vehicle = Vehicle(
            owner_type="driver",
            owner_id=profile.id,
            license_plate=f"UG-REQ-{uuid.uuid4().hex[:6].upper()}",
            make="Toyota",
            model="Corolla",
            year=2022,
            vehicle_type="sedan",
            vehicle_class="comfort",
            passenger_capacity=4,
            luggage_capacity=2,
            status="active",
            is_available=True,
            is_reserved=False,
        )
        db.session.add(vehicle)
        db.session.flush()
        db.session.add(DriverVehicleHistory(
            driver_id=profile.id,
            vehicle_id=vehicle.id,
            assignment_reason="test_request_matchable_supply",
            started_at=datetime.now(timezone.utc),
            ended_at=None,
        ))
        db.session.commit()
        return profile.id


def _promote_to_tier2(app, user_id):
    """Canonical tier-2 state through the real KYC authority (no mocks)."""
    from app.identity.individuals.individual_verification import (
        IndividualVerification,
    )
    from app.identity.models.user import User

    with app.app_context():
        real = db.session.get(User, user_id)
        real.phone_verified = True
        real.phone_verified_at = datetime.now(timezone.utc)
        if not real.phone:
            real.phone = "+2567%s" % uuid.uuid4().hex[:7]
        db.session.add(IndividualVerification(
            user_id=user_id, status="verified",
            scope={"identity": True, "address": True,
                   "national_id": True, "biometric": True}))
        db.session.commit()
    from app.auth.kyc_compliance import calculate_kyc_tier
    with app.app_context():
        info = calculate_kyc_tier(user_id)
        assert info["tier"] >= 2, "rider did not reach tier 2: %s" % info


def _login_as(app, client, user_id):
    """Session login following tests/conftest.py::_login_client exactly.

    The public id is read while the instance is attached and committed
    state is rolled back BEFORE opening session_transaction: reading
    expired ORM attributes afterwards trips the app's request-teardown
    session lifecycle (DetachedInstanceError).
    """
    from app.identity.models.user import User

    with app.app_context():
        merged = db.session.merge(db.session.get(User, user_id))
        uid = str(merged.public_id)
        db.session.rollback()
    with client.session_transaction() as sess:
        sess["_user_id"] = uid
        sess["_fresh"] = True
    return client


def _counts(app, user_id):
    from app.transport.models import Booking, RideRequest, SearchCycle

    with app.app_context():
        return (
            RideRequest.query.filter_by(user_id=user_id, is_deleted=False).count(),
            SearchCycle.query.join(
                RideRequest,
                SearchCycle.ride_request_id == RideRequest.id).filter(
                    RideRequest.user_id == user_id).count(),
            Booking.query.filter_by(user_id=user_id, is_deleted=False).count(),
        )


class TestRequestCreate:
    def test_valid_request_creates_one_request_and_one_cycle(self, app, client):
        rider_id = _seed_rider(app)
        _promote_to_tier2(app, rider_id)
        _login_as(app, client, rider_id)

        body = _payload(app, booking_mode="instant")
        resp = client.post(URL, json=body)
        assert resp.status_code == 201, resp.get_data(as_text=True)
        data = resp.get_json()["data"]
        assert data["request_id"] and len(data["request_id"]) >= 16
        assert data["status"] == "searching"
        assert data["cycle"]["number"] == 1
        assert data["cycle"]["status"] == "searching"
        assert data["cycle"]["deadline"]
        assert data["fare_estimate"]["amount"] > 0
        from app.transport.models import RideRequest
        with app.app_context():
            request_row = RideRequest.query.filter_by(
                user_id=rider_id, idempotency_key=body["idempotency_key"],
                is_deleted=False,
            ).first()
            # The route quote is authoritative; the durable request retains
            # exactly its measured road distance, duration and provider.
            assert request_row is not None
            route_meta = request_row.request_metadata
            assert route_meta["distance_basis"] == "road_network"
            assert route_meta["distance_km"] == pytest.approx(8.75)
            assert route_meta["route_duration_s"] == pytest.approx(1260.0)
            assert route_meta["estimated_duration_minutes"] == 21
            assert route_meta["route_provider"] == "test-routing-provider"
            assert route_meta["route_geometry_polyline"]
            assert len(route_meta["route_identity"]) == 64
            from app.transport.services.fare_quote_service import _decode_route_geometry
            assert len(_decode_route_geometry(route_meta["route_geometry_polyline"])) == 3
        from app.wallet.models.marketplace_invoice import MarketplaceInvoice
        with app.app_context():
            invoice = MarketplaceInvoice.query.filter_by(
                service_code="transport",
                service_reference=data["request_id"],
            ).one()
            assert invoice.payer_user_id == rider_id
            assert invoice.status == "pending"
            assert invoice.transaction_id is None
            invoice_id = str(invoice.id)
        # Safe serialization: opaque public id and nullable pickup schedule.
        # Instant rides explicitly carry no future pickup schedule.
        assert data["pickup_schedule"] is None
        assert set(data) <= {"request_id", "status", "cycle", "service_type",
                             "vehicle_class", "passenger_count", "pickup_time", "pickup_schedule",
                             "fare_estimate", "payment", "payment_method", "created_at"}

        # Payment is a deliberately public, rider-safe contract. It exposes
        # the Wallet invoice and client authorization routes, not payer IDs,
        # provider references, or internal collection state.
        payment = data["payment"]
        assert set(payment) == {
            "method", "timing", "wallet_invoice_id",
            "requires_fare_authorization", "authorization_endpoints",
        }
        assert payment["method"] == body["payment_method"]
        assert payment["timing"] == "pay_on_completion"
        assert payment["wallet_invoice_id"] == invoice_id
        assert payment["requires_fare_authorization"] is True
        endpoints = payment["authorization_endpoints"]
        assert set(endpoints) == {
            "web", "web_status", "native_user", "native_user_status",
        }
        assert endpoints == {
            "web": f"/api/wallet/marketplace/invoices/{invoice_id}/authorize-fare",
            "web_status": f"/api/wallet/marketplace/invoices/{invoice_id}/fare-authorization",
            "native_user": f"/api/mobile/v1/wallet/marketplace/invoices/{invoice_id}/authorize-fare",
            "native_user_status": f"/api/mobile/v1/wallet/marketplace/invoices/{invoice_id}/fare-authorization",
        }

        # The rider's tracking page must actually render the maximum-fare
        # consent panel from the payment contract returned above.
        tracking_page = client.get(f"/transport/rides/{data['request_id']}")
        assert tracking_page.status_code == 200, tracking_page.get_data(as_text=True)
        tracking_html = tracking_page.get_data(as_text=True)
        assert 'id="fareAuthorizationPanel"' in tracking_html
        assert f"/api/wallet/marketplace/invoices/{invoice_id}/authorize-fare" in tracking_html
        assert f"/api/wallet/marketplace/invoices/{invoice_id}/fare-authorization" in tracking_html
        assert set(data["cycle"]) <= {"number", "status", "started_at", "deadline"}
        blob = resp.get_data(as_text=True).lower()
        assert "booking_reference" not in blob
        assert "assigned_driver" not in blob
        assert "user_id" not in blob.replace("request_id", "")

        requests, cycles, bookings = _counts(app, rider_id)
        assert (requests, cycles, bookings) == (1, 1, 0)

    def test_supply_disappearing_before_confirmation_creates_nothing(
            self, app, client, _seed_current_matchable_supply):
        from app.transport.models import DriverProfile, RideRequest, SearchCycle, Booking
        from app.wallet.models.marketplace_invoice import MarketplaceInvoice

        driver_id = _seed_current_matchable_supply
        rider_id = _seed_rider(app, "no_supply_confirm")
        _promote_to_tier2(app, rider_id)
        _login_as(app, client, rider_id)
        body = _payload(app, booking_mode="instant")

        # The quote is already signed; the selected class goes unavailable
        # before the Rider confirms it.
        with app.app_context():
            driver = db.session.get(DriverProfile, driver_id)
            driver.is_online = False
            db.session.commit()

        response = client.post(URL, json=body)
        assert response.status_code == 409, response.get_data(as_text=True)
        assert response.get_json()["code"] == "NO_SUPPLY"
        with app.app_context():
            assert RideRequest.query.filter_by(
                user_id=rider_id, is_deleted=False
            ).count() == 0
            assert SearchCycle.query.count() == 0
            assert Booking.query.filter_by(
                user_id=rider_id, is_deleted=False
            ).count() == 0
            assert MarketplaceInvoice.query.filter_by(
                service_code="transport"
            ).count() == 0

    def test_zero_booking_rows_and_no_reference(self, app, client):
        from app.transport.models import Booking

        rider_id = _seed_rider(app)
        _promote_to_tier2(app, rider_id)
        with app.app_context():
            before = Booking.query.count()
        _login_as(app, client, rider_id)
        body = _payload(app, )
        assert client.post(URL, json=body).status_code == 201
        assert client.post(URL, json=body).status_code == 200  # replay
        with app.app_context():
            assert Booking.query.count() == before
            assert Booking.query.filter_by(user_id=rider_id).count() == 0

    def test_identical_replay_resolves_to_same_request_and_cycle(self, app, client):
        rider_id = _seed_rider(app)
        _promote_to_tier2(app, rider_id)
        _login_as(app, client, rider_id)

        body = _payload(app, )
        first = client.post(URL, json=body).get_json()
        second = client.post(URL, json=body)
        assert second.status_code == 200, second.get_data(as_text=True)
        assert second.get_json()["replayed"] is True
        assert second.get_json()["data"]["request_id"] == first["data"]["request_id"]
        assert second.get_json()["data"]["cycle"] == first["data"]["cycle"]

        # The same logical ride must retain one Wallet invoice through an
        # idempotent request replay. Creating the request/invoice is an
        # obligation only: no collection attempt or ledger transaction exists.
        first_payment = first["data"]["payment"]
        replay_payment = second.get_json()["data"]["payment"]
        invoice_id = first_payment["wallet_invoice_id"]
        assert replay_payment["wallet_invoice_id"] == invoice_id
        from app.wallet.models.marketplace_invoice import (
            MarketplaceInvoice,
            MarketplacePaymentAttempt,
        )
        from app.wallet.models.transaction import TransactionModel
        with app.app_context():
            invoices = MarketplaceInvoice.query.filter_by(
                service_code="transport",
                service_reference=first["data"]["request_id"],
            ).all()
            assert len(invoices) == 1
            invoice = invoices[0]
            assert str(invoice.id) == invoice_id
            assert invoice.payer_user_id == rider_id
            assert invoice.status == "pending"
            assert invoice.transaction_id is None
            assert MarketplacePaymentAttempt.query.filter_by(
                invoice_id=invoice.id
            ).count() == 0
            assert TransactionModel.query.filter_by(
                client_request_id="MARKETPLACE-INVOICE-" + str(invoice.id)
            ).one_or_none() is None

        requests, cycles, bookings = _counts(app, rider_id)
        assert (requests, cycles, bookings) == (1, 1, 0)

    def test_key_reuse_with_different_trip_is_conflict_without_mutation(self, app, client):
        from app.transport.models import RideRequest

        rider_id = _seed_rider(app)
        _promote_to_tier2(app, rider_id)
        _login_as(app, client, rider_id)

        key = "req-%s" % uuid.uuid4().hex
        assert client.post(URL, json=_payload(app, idempotency_key=key)).status_code == 201
        conflict = client.post(URL, json=_payload(app, 
            idempotency_key=key,
            dropoff={"latitude": 0.4000, "longitude": 32.6500}))
        assert conflict.status_code == 409, conflict.get_data(as_text=True)
        assert conflict.get_json()["code"] == "idempotency_conflict"

        # Original untouched: same snapshot, still one request + one cycle.
        with app.app_context():
            stored = RideRequest.query.filter_by(
                user_id=rider_id, idempotency_key=key, is_deleted=False).one()
            assert stored.dropoff_location["latitude"] == DROPOFF["latitude"]
        requests, cycles, bookings = _counts(app, rider_id)
        assert (requests, cycles, bookings) == (1, 1, 0)


class TestRollbackAfterPartialFlush:
    def test_cycle_failure_rolls_back_flushed_request(self, app, client):
        """Fault-injection rollback proof: the RideRequest flush succeeds,
        then the SearchCycle insert fails; the real service error path must
        roll back so neither partial row survives and no Booking appears.
        """
        from sqlalchemy import event
        from sqlalchemy.exc import SQLAlchemyError

        from app.transport.models import Booking, RideRequest, SearchCycle

        rider_id = _seed_rider(app)
        _promote_to_tier2(app, rider_id)
        _login_as(app, client, rider_id)

        key = "req-%s" % uuid.uuid4().hex
        body = _payload(app, idempotency_key=key)
        expected_cycle_key = "%s:1" % key
        seen = {"fired": False, "ride_request_id": None}

        def _fail_cycle(mapper, connection, target):
            # Strict key gate: fires only for this test's SearchCycle insert.
            if target.cycle_key != expected_cycle_key:
                return
            # ride_request.id assigned here proves the L391 flush ran first.
            seen["fired"] = True
            seen["ride_request_id"] = target.ride_request_id
            raise SQLAlchemyError(
                "injected SearchCycle failure (rollback proof)")

        with app.app_context():
            bookings_before = Booking.query.count()
        requests_before, cycles_before, _ = _counts(app, rider_id)

        event.listen(SearchCycle, "before_insert", _fail_cycle)
        try:
            resp = client.post(URL, json=body)
        finally:
            event.remove(SearchCycle, "before_insert", _fail_cycle)

        # Service hit its SQLAlchemyError path: generic 500, no 201/200/409.
        assert resp.status_code == 500, resp.get_data(as_text=True)
        # The fault fired after the RideRequest flush (id already assigned).
        assert seen["fired"] is True
        assert seen["ride_request_id"] is not None

        # Fresh-session evidence: neither partial row survived the rollback.
        with app.app_context():
            assert RideRequest.query.filter_by(
                user_id=rider_id, idempotency_key=key,
                is_deleted=False).one_or_none() is None
            assert SearchCycle.query.filter_by(
                cycle_key=expected_cycle_key).one_or_none() is None
            assert Booking.query.count() == bookings_before
        assert _counts(app, rider_id) == (requests_before, cycles_before, 0)
        # Pre-existing rows intact: rider still present.
        with app.app_context():
            from app.identity.models.user import User
            assert db.session.get(User, rider_id) is not None
        # Listener reliably removed even when an assertion above fails.
        assert not event.contains(SearchCycle, "before_insert", _fail_cycle)


    def test_instant_request_ignores_stale_client_pickup_time(self, app, client):
        rider_id = _seed_rider(app, "instantclock")
        _promote_to_tier2(app, rider_id)
        _login_as(app, client, rider_id)
        body = _payload(app, 
            booking_mode="instant",
            pickup_time=(datetime.now(timezone.utc) + timedelta(hours=8)).isoformat(),
        )

        before = datetime.now(timezone.utc)
        resp = client.post(URL, json=body)
        after = datetime.now(timezone.utc)
        assert resp.status_code == 201, resp.get_data(as_text=True)
        parsed = datetime.fromisoformat(resp.get_json()["data"]["pickup_time"])
        assert before - timedelta(seconds=2) <= parsed <= after + timedelta(seconds=2), parsed

    def test_expired_matching_window_closes_without_issuing_an_offer(self, app):
        from app.transport.models import OfferAttempt, RideRequest, SearchCycle
        from app.transport.services.ride_request_service import RideRequestService
        from app.transport.services.ride_request_dispatch_service import (
            RideRequestDispatchService,
        )

        rider_id = _seed_rider(app, "expiredwindow")
        with app.app_context():
            created = RideRequestService.create_request(
                rider_id, _payload(app, booking_mode="instant")
            )
            reference = created["request"].public_id
            cycle = SearchCycle.query.filter_by(
                ride_request_id=created["request"].id, cycle_number=1
            ).one()
            cycle.deadline = datetime.now(timezone.utc) - timedelta(seconds=1)
            db.session.commit()

            outcome = RideRequestDispatchService.start_search(reference)
            db.session.expire_all()
            request_row = RideRequest.query.filter_by(public_id=reference).one()
            cycle = SearchCycle.query.filter_by(
                ride_request_id=request_row.id, cycle_number=1
            ).one()

            assert outcome["status"] == "expired"
            assert request_row.status == "searching"
            assert cycle.status == "expired"
            assert cycle.terminal_reason == "no_supply"
            assert OfferAttempt.query.filter_by(cycle_id=cycle.id).count() == 0

    def test_confirmed_fare_must_match_signed_quote(self, app, client):
        rider_id = _seed_rider(app, "fareamounttamper")
        _promote_to_tier2(app, rider_id)
        _login_as(app, client, rider_id)
        body = _payload(app)
        body["confirmed_fare_amount"] = format(
            Decimal(body["confirmed_fare_amount"]) + Decimal("1.00"), ".2f"
        )

        response = client.post(URL, json=body)
        assert response.status_code == 400, response.get_data(as_text=True)
        assert "fare" in response.get_json()["error"].lower()
        assert _counts(app, rider_id) == (0, 0, 0)

    def test_tampered_fare_quote_token_is_rejected_without_request(self, app, client):
        rider_id = _seed_rider(app, "farequotetamper")
        _promote_to_tier2(app, rider_id)
        _login_as(app, client, rider_id)
        body = _payload(app)
        token = body["fare_quote_token"]
        body["fare_quote_token"] = ("a" if token[0] != "a" else "b") + token[1:]

        response = client.post(URL, json=body)
        assert response.status_code == 400, response.get_data(as_text=True)
        assert _counts(app, rider_id) == (0, 0, 0)

    def test_payment_method_must_be_wallet_ready_for_exact_fare(
            self, app, client, monkeypatch):
        from app.transport.services import payment_methods

        rider_id = _seed_rider(app, "walletnotready")
        _promote_to_tier2(app, rider_id)
        _login_as(app, client, rider_id)
        monkeypatch.setattr(
            payment_methods, "get_available_transport_payment_methods",
            lambda *args, **kwargs: [
                {"code": "cash", "status": "ready"},
                {"code": "wallet", "status": "low_balance"},
            ],
        )

        response = client.post(URL, json=_payload(
            app, payment_method="wallet"
        ))
        assert response.status_code == 400, response.get_data(as_text=True)
        assert "payment_method" in response.get_json().get("error", "").lower()
        assert _counts(app, rider_id) == (0, 0, 0)

    def test_payment_method_is_required(self, app, client):
        rider_id = _seed_rider(app, "paymentrequired")
        _promote_to_tier2(app, rider_id)
        _login_as(app, client, rider_id)
        body = _payload(app, )
        body.pop("payment_method")

        response = client.post(URL, json=body)
        assert response.status_code == 400, response.get_data(as_text=True)
        assert _counts(app, rider_id) == (0, 0, 0)

    def test_cancelled_search_closes_cycle_without_booking(self, app, client):
        from app.transport.models import Booking, RideRequest, SearchCycle
        from app.transport.services.ride_request_service import RideRequestService
        from app.transport.services.ride_request_dispatch_service import (
            RideRequestDispatchService,
        )

        rider_id = _seed_rider(app, "cancelrequest")
        with app.app_context():
            created = RideRequestService.create_request(rider_id, _payload(app, ))
            reference = created["request"].public_id
            outcome = RideRequestDispatchService.cancel_request(reference, rider_id)
            assert outcome["status"] == "cancelled"

            request_row = RideRequest.query.filter_by(public_id=reference).one()
            cycle = SearchCycle.query.filter_by(
                ride_request_id=request_row.id, cycle_number=1
            ).one()
            assert request_row.status == "cancelled"
            assert request_row.cancelled_at is not None
            assert cycle.status == "cancelled"
            assert cycle.terminal_reason == "rider_cancelled"
            assert Booking.query.filter_by(booking_reference=reference).one_or_none() is None


class TestCommitmentGates:
    def test_anonymous_cannot_create(self, app, client):
        rider_id = _seed_rider(app)
        resp = client.post(URL, json=_payload(app, ))
        assert resp.status_code == 401, resp.get_data(as_text=True)
        assert _counts(app, rider_id) == (0, 0, 0)

    def test_ineligible_rider_redirected_and_creates_nothing(self, app, client):
        from app.auth.kyc_compliance import calculate_kyc_tier

        rider_id = _seed_rider(app)
        with app.app_context():
            assert calculate_kyc_tier(rider_id)["tier"] < 2
        _login_as(app, client, rider_id)
        resp = client.post(URL, json=_payload(app, ), follow_redirects=False)
        assert resp.status_code in (301, 302), resp.get_data(as_text=True)
        assert "kyc" in (resp.headers.get("Location") or "").lower()
        assert _counts(app, rider_id) == (0, 0, 0)


class TestCanonicalValidation:
    @pytest.mark.parametrize("mutate", [
        lambda b: b.pop("dropoff"),
        lambda b: b.update({"pickup": {"address": "typed text only"}}),
        lambda b: b.update({"pickup": {"latitude": "far", "longitude": "away"}}),
        lambda b: b.update({"pickup": {"latitude": 0.31}}),
        lambda b: b.update({"service_type": "teleport"}),
        lambda b: b.pop("idempotency_key"),
    ])
    def test_invalid_payloads_rejected_with_zero_rows(self, app, client, mutate):
        rider_id = _seed_rider(app)
        _promote_to_tier2(app, rider_id)
        _login_as(app, client, rider_id)
        body = _payload(app, )
        mutate(body)
        resp = client.post(URL, json=body)
        assert resp.status_code == 400, resp.get_data(as_text=True)
        assert resp.get_json()["success"] is False
        assert _counts(app, rider_id) == (0, 0, 0)


class TestLegacyPathsUnchanged:
    def test_anonymous_discovery_still_open(self, client):
        # Registered on the transport web blueprint
        # (app/transport/routes.py::api_availability), NOT /api/transport/*.
        resp = client.get("/transport/api/availability")
        assert resp.status_code == 200, resp.get_data(as_text=True)
        assert resp.get_json()["success"] is True

    def test_canonical_fare_estimate_still_served(self, authenticated_client):
        resp = authenticated_client.post("/api/transport/fare/estimate", json={
            "service_type": "on_demand", "vehicle_class": "comfort",
            "distance_km": 5})
        assert resp.status_code == 200, resp.get_data(as_text=True)
        assert resp.get_json()["success"] is True
