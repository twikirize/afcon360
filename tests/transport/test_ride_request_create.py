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


def test_request_to_driver_completion_settles_the_originating_wallet_invoice_once(
    app, client, _seed_current_matchable_supply, monkeypatch
):
    """One ride request remains one consented Wallet invoice through settlement."""
    from app.extensions import db
    from app.identity.models.user import User
    from app.transport.models import (
        Booking,
        BookingPayment,
        DriverProfile,
        DriverVehicleHistory,
        RideRequest,
        Vehicle,
    )
    from app.transport.services.matching_service import MatchingService
    from app.transport.services.ride_request_dispatch_service import (
        RideRequestDispatchService,
    )
    from app.transport.api.driver_routes import _execute_driver_trip_action
    from app.wallet.models.marketplace_invoice import (
        MarketplaceAllocation,
        MarketplaceInvoice,
        MarketplaceInvoiceAuthorization,
        MarketplacePaymentAttempt,
    )
    from app.wallet.models.transaction import (
        TransactionModel,
        TransactionType,
        TransactionStatus,
    )
    from app.wallet.models.marketplace_settlement import (
        MarketplaceSettlement,
        MarketplaceSettlementLine,
    )
    from app.wallet.models.ledger import LedgerEntryModel, EntryType
    from app.wallet.repositories.ledger_repository import LedgerRepository
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService
    from app.wallet.services.wallet_service import WalletService
    from app.transport.services.payment_service import PaymentService

    rider_id = _seed_rider(app, "request_to_wallet_settlement")
    _promote_to_tier2(app, rider_id)
    _login_as(app, client, rider_id)

    payload = _payload(
        app,
        booking_mode="instant",
        payment_method="wallet",
    )

    # Wallet's real marketplace catalogue requires both an active payer
    # account and an active service-specific escrow for the quoted currency.
    # Seed those prerequisites rather than bypassing Wallet discovery.
    from app.wallet.models.ledger import (
        AccountModel,
        AccountOwnerType,
        AccountStatus,
        AccountType,
    )
    escrow_owner_id = _seed_rider(app, "request_wallet_escrow_owner")
    currency = str(payload.get("currency") or "USD").strip().upper()
    with app.app_context():
        payer_wallet = AccountModel.query.filter_by(
            user_id=rider_id,
            owner_type=AccountOwnerType.USER.value,
            currency=currency,
            status=AccountStatus.ACTIVE.value,
            is_frozen=False,
        ).first()
        if payer_wallet is None:
            db.session.add(AccountModel(
                user_id=rider_id,
                owner_type=AccountOwnerType.USER.value,
                account_type=AccountType.USER_WALLET.value,
                account_name="Request lifecycle test payer wallet",
                currency=currency,
                status=AccountStatus.ACTIVE.value,
                is_frozen=False,
            ))

        transport_escrow = AccountModel.query.filter(
            AccountModel.platform_account.is_(True),
            AccountModel.owner_type == AccountOwnerType.PLATFORM.value,
            AccountModel.account_type == AccountType.ESCROW.value,
            AccountModel.currency == currency,
            AccountModel.status == AccountStatus.ACTIVE.value,
            AccountModel.is_frozen.is_(False),
            AccountModel.extra_data.contains({"service_type": "transport"}),
        ).first()
        if transport_escrow is None:
            db.session.add(AccountModel(
                user_id=escrow_owner_id,
                owner_type=AccountOwnerType.PLATFORM.value,
                platform_account=True,
                account_type=AccountType.ESCROW.value,
                account_name="Request lifecycle test Transport escrow",
                account_description="Test-only Wallet marketplace escrow",
                currency=currency,
                status=AccountStatus.ACTIVE.value,
                is_frozen=False,
                extra_data={
                    "service_type": "transport",
                    "service_display_name": "Transport",
                    "created_by": rider_id,
                },
            ))
        db.session.commit()

    response = client.post(URL, json=payload)
    assert response.status_code == 201, response.get_data(as_text=True)
    request_data = response.get_json()["data"]
    request_public_id = request_data["request_id"]
    invoice_id = uuid.UUID(request_data["payment"]["wallet_invoice_id"])
    quoted_amount = Decimal(str(request_data["fare_estimate"]["amount"])).quantize(
        Decimal("0.01")
    )
    currency_code = str(request_data["fare_estimate"]["currency"]).upper()

    with app.app_context():
        request_row = RideRequest.query.filter_by(
            public_id=request_public_id,
            user_id=rider_id,
            is_deleted=False,
        ).one()
        invoice = MarketplaceInvoiceService.get_invoice(invoice_id)
        assert invoice.service_code == "transport"
        assert invoice.service_reference == request_public_id
        assert invoice.payer_user_id == rider_id
        assert invoice.quoted_amount == quoted_amount
        assert invoice.amount == quoted_amount
        assert invoice.status == "pending"

        payer = db.session.get(User, rider_id)
        payer.set_transaction_pin("4826", session=db.session)
        db.session.commit()
        authorization = MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=rider_id,
            maximum_amount=(quoted_amount * Decimal("1.20")).quantize(Decimal("0.01")),
            currency=currency_code,
            idempotency_key="request-to-completion-auth:" + str(invoice.id),
            transaction_pin="4826",
        )

        driver_profile_id = int(_seed_current_matchable_supply)
        driver_profile = db.session.get(DriverProfile, driver_profile_id)
        active_vehicle_assignment = DriverVehicleHistory.query.filter_by(
            driver_id=driver_profile_id,
            ended_at=None,
            is_deleted=False,
        ).one()
        vehicle = db.session.get(Vehicle, active_vehicle_assignment.vehicle_id)
        assert driver_profile is not None
        assert vehicle is not None
        assert vehicle.is_available is True

        # Only the candidate selection is deterministic test setup. Offer
        # creation, acceptance, Booking conversion, assignment and payment
        # linkage execute through the real request-first dispatch service.
        ranked_candidate = {
            "driver_id": driver_profile_id,
            "vehicle_id": vehicle.id,
            "match_score": 100,
            "estimated_arrival_time": 1,
            "rank": 1,
        }
        monkeypatch.setattr(
            MatchingService,
            "_ranked_candidates",
            staticmethod(lambda _request: ([ranked_candidate], [ranked_candidate])),
        )
        search = RideRequestDispatchService.start_search(request_public_id)
        assert search["status"] == "offered"
        accepted = RideRequestDispatchService.accept_offer(
            request_public_id,
            driver_profile_id,
            vehicle.id,
            actor=db.session.get(User, driver_profile.user_id),
        )
        assert accepted

        booking = Booking.query.filter_by(
            ride_request_id=request_row.id,
            is_deleted=False,
        ).one()
        payment_record = BookingPayment.query.filter_by(
            booking_id=booking.id
        ).one()
        assert booking.booking_metadata["wallet_invoice_id"] == str(invoice.id)
        assert booking.booking_metadata["ride_request_public_id"] == request_public_id
        assert booking.ride_request_id == request_row.id
        assert payment_record.wallet_invoice_id == invoice.id
        assert payment_record.payment_status.value == "pending"
        assert MarketplaceInvoice.query.filter_by(
            service_code="transport",
            service_reference=request_public_id,
        ).count() == 1

        # Keep Wallet's account and escrow resolution real. Only the actual
        # ledger transfer is deterministic: the fake persists a canonical
        # TransactionModel using the exact payer and service-escrow identities
        # selected by Wallet, plus the complete metadata supplied by Wallet.
        from app.wallet.models.ledger import AccountModel, AccountOwnerType
        wallet_account = AccountModel.query.filter_by(
            user_id=rider_id,
            owner_type=AccountOwnerType.USER.value,
            currency=currency_code,
        ).one()
        escrow = MarketplaceInvoiceService._get_service_escrow_account(
            "transport", currency_code
        )
        assert escrow is not None

        # Fund the rider account through the ledger so the subsequent internal
        # escrow -> revenue / beneficiary transfers can use the real Wallet
        # transfer implementation and its balance checks.
        funding_transaction = TransactionModel(
            id=uuid.uuid4(),
            client_request_id=f"request-lifecycle-funding:{uuid.uuid4()}",
            tx_type=TransactionType.DEPOSIT.value,
            status=TransactionStatus.COMPLETED.value,
            amount=(quoted_amount * Decimal("2")).quantize(Decimal("0.01")),
            currency=currency_code,
            user_id=rider_id,
        )
        db.session.add(funding_transaction)
        db.session.flush()
        db.session.add(LedgerEntryModel(
            transaction_id=funding_transaction.id,
            account_id=wallet_account.id,
            entry_type=EntryType.CREDIT.value,
            amount=funding_transaction.amount,
            currency=currency_code,
        ))
        driver_profile.driver_metadata = {
            **(
                driver_profile.driver_metadata
                if isinstance(driver_profile.driver_metadata, dict)
                else {}
            ),
            "payout_schedule": "instant",
        }
        db.session.commit()

        transfers = []
        original_wallet_transfer = WalletService.transfer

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
            assert system_initiated is True
            transfers.append({
                "from_account_id": from_account_id,
                "to_account_id": to_account_id,
                "amount": amount,
                "currency": currency,
                "client_request_id": client_request_id,
                "system_initiated": system_initiated,
                "internal_settlement": internal_settlement,
                "metadata": metadata,
            })

            if internal_settlement:
                # Use Wallet's real escrow/revenue and escrow/beneficiary guards
                # for the downstream settlement transfers.
                return original_wallet_transfer(
                    self,
                    from_account_id=from_account_id,
                    to_account_id=to_account_id,
                    amount=amount,
                    currency=currency,
                    client_request_id=client_request_id,
                    note=note,
                    metadata=metadata,
                    system_initiated=system_initiated,
                    internal_settlement=internal_settlement,
                )

            assert str(from_account_id) == str(wallet_account.id)
            assert str(to_account_id) == str(escrow.id)
            transfer_transaction_id = uuid.uuid4()
            transfer_transaction = TransactionModel(
                id=transfer_transaction_id,
                client_request_id=client_request_id,
                tx_type=TransactionType.TRANSFER.value,
                status=TransactionStatus.COMPLETED.value,
                amount=Decimal(str(amount)),
                currency=currency,
                user_id=rider_id,
                recipient_user_id=escrow.user_id,
                tx_metadata=metadata,
            )
            db.session.add(transfer_transaction)
            db.session.flush()
            transfers[-1]["transaction_id"] = str(transfer_transaction_id)
            db.session.add_all([
                LedgerEntryModel(
                    transaction_id=transfer_transaction_id,
                    account_id=uuid.UUID(str(from_account_id)),
                    entry_type=EntryType.DEBIT.value,
                    amount=Decimal(str(amount)),
                    currency=currency,
                ),
                LedgerEntryModel(
                    transaction_id=transfer_transaction_id,
                    account_id=uuid.UUID(str(to_account_id)),
                    entry_type=EntryType.CREDIT.value,
                    amount=Decimal(str(amount)),
                    currency=currency,
                ),
            ])
            db.session.commit()
            return {
                "status": "success",
                "transaction_id": str(transfer_transaction_id),
                "amount": str(amount),
                "currency": currency,
            }

        monkeypatch.setattr(WalletService, "transfer", fake_wallet_transfer)

        # Run the actual driver transition sequence. Fare authorization is
        # required at start; Wallet collection is deferred until completion.
        actor = db.session.get(User, driver_profile.user_id)
        profile = db.session.get(DriverProfile, driver_profile_id)
        for action in ("en_route", "arrive", "start", "complete"):
            db.session.expire_all()
            current_booking = Booking.query.filter_by(
                id=booking.id,
                is_deleted=False,
            ).one()
            result, status = _execute_driver_trip_action(
                current_booking,
                profile=profile,
                action=action,
                actor=actor,
            )
            assert status == 200, (action, result)
            assert result["success"] is True

        collection_transfers = [
            transfer for transfer in transfers
            if not transfer["internal_settlement"]
        ]
        assert len(collection_transfers) == 1
        collection_transfer = collection_transfers[0]
        transaction_id = uuid.UUID(collection_transfer["transaction_id"])

        db.session.expire_all()
        final_booking = db.session.get(Booking, booking.id)
        final_invoice = MarketplaceInvoiceService.get_invoice(invoice.id)
        final_payment = BookingPayment.query.filter_by(
            booking_id=booking.id
        ).one()
        final_authorization = db.session.get(
            MarketplaceInvoiceAuthorization,
            authorization.id,
        )

        assert str(getattr(final_booking.status, "value", final_booking.status)) == "completed"
        assert final_booking.payment_status.value == "captured"
        assert final_booking.wallet_transaction_id == str(transaction_id)
        assert final_payment.wallet_invoice_id == invoice.id
        assert final_payment.payment_status.value == "captured"
        assert final_payment.wallet_txn_id == str(transaction_id)
        assert final_invoice.service_reference == request_public_id
        assert final_invoice.quoted_amount == quoted_amount
        assert final_invoice.amount == quoted_amount
        assert final_invoice.status == "paid"
        assert final_invoice.transaction_id == transaction_id
        assert final_authorization.status == "consumed"
        assert final_authorization.consumed_at is not None
        assert MarketplaceInvoice.query.filter_by(
            service_code="transport",
            service_reference=request_public_id,
        ).count() == 1
        assert MarketplacePaymentAttempt.query.filter_by(
            invoice_id=invoice.id
        ).count() == 1
        assert MarketplaceAllocation.query.filter_by(
            invoice_id=invoice.id
        ).count() == 1
        internal_transfers = [
            transfer for transfer in transfers
            if transfer["internal_settlement"]
        ]
        assert TransactionModel.query.filter_by(
            client_request_id=collection_transfer["client_request_id"]
        ).count() == 1
        assert collection_transfer["system_initiated"] is True
        assert collection_transfer["client_request_id"].startswith(
            "MARKETPLACE-ATTEMPT-"
        )
        assert collection_transfer["from_account_id"] == str(wallet_account.id)
        assert collection_transfer["to_account_id"] == str(escrow.id)

        # The completion hook must create the beneficiary settlement and Wallet
        # must move the platform commission plus immediately releasable driver
        # earnings through its real internal-settlement validation path.
        settlement = MarketplaceSettlement.query.filter_by(
            invoice_id=invoice.id
        ).one()
        assert settlement.collection_method == "wallet"
        assert settlement.status == "released"
        settlement_lines = {
            line.line_type: line
            for line in MarketplaceSettlementLine.query.filter_by(
                settlement_id=settlement.id
            ).all()
        }
        assert settlement_lines["platform_commission"].status == "paid"
        assert settlement_lines["driver_earnings"].status == "paid"
        assert settlement_lines["platform_commission"].wallet_transaction_id is not None
        assert settlement_lines["driver_earnings"].wallet_transaction_id is not None

        driver_wallet = AccountModel.query.filter_by(
            user_id=driver_profile.user_id,
            owner_type=AccountOwnerType.USER.value,
            currency=currency_code,
            account_type=AccountType.USER_WALLET.value,
            status=AccountStatus.ACTIVE.value,
            is_frozen=False,
        ).one()
        assert LedgerRepository().get_balance(
            driver_wallet.id, currency_code
        ) == Decimal(str(settlement_lines["driver_earnings"].amount)).quantize(
            Decimal("0.01")
        )
        assert len(internal_transfers) >= 2
        assert all(transfer["system_initiated"] is True for transfer in internal_transfers)

