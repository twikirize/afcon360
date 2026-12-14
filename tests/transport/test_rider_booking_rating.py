"""Rider "tap the driver and rate him" contract.

One shared write path serves both surfaces: the website ride page
(/transport/rides/<reference>) and the User app post to the same canonical
endpoint (/api/transport/rides/<reference>/rating, delegated by
/api/mobile/v1/transport/rides/<reference>/rating).

Rules proven here are the ones the rider experience depends on:
- only the trip owner may rate, and an unknown or foreign reference answers 404;
- a trip is rating-eligible only once completed with a driver assigned (409 otherwise);
- exactly one rating per trip, never a silent overwrite (409);
- the safety answer is required and the score is bounded (400);
- driver aggregates are recomputed from stored ratings, not read-modify-write;
- the rider-visible projection carries no internal foreign keys (dual-ID law).
"""

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from tests.test_geo_rider_tracking import (
    _rider_client,
    _seed_driver,
    _seed_owner,
)

pytestmark = pytest.mark.usefixtures("db_session")


def _seed_completed_trip(app, rider_id, driver_id=None, *, ref=None,
                        status="completed", payment_method="cash"):
    from app.extensions import db
    from app.transport.models import (
        Booking, PaymentStatusEnum, ProviderType, ServiceType,
    )

    with app.app_context():
        now = datetime.now(timezone.utc)
        booking = Booking(
            booking_reference=ref or f"RATE-{uuid.uuid4().hex[:8].upper()}",
            user_id=rider_id,
            provider_type=ProviderType.INDIVIDUAL_DRIVER,
            service_type=ServiceType.ON_DEMAND,
            pickup_location={"latitude": 0.3136, "longitude": 32.5811},
            dropoff_location={"address": "20 Kampala Road, Kampala"},
            pickup_time=now - timedelta(hours=1),
            passenger_count=1,
            luggage_count=0,
            base_price=Decimal("36.72"),
            subtotal=Decimal("36.72"),
            total_amount=Decimal("36.72"),
            final_price=Decimal("36.72"),
            status=status,
            payment_status=PaymentStatusEnum.PENDING,
            payment_method=payment_method,
            request_received_at=now - timedelta(hours=1),
            confirmed_at=now - timedelta(minutes=58),
            driver_assigned_at=now - timedelta(minutes=57),
            driver_en_route_at=now - timedelta(minutes=55),
            driver_arrived_at=now - timedelta(minutes=50),
            pickup_actual_time=now - timedelta(minutes=49),
            completed_at=now - timedelta(minutes=20) if status == "completed" else None,
            assigned_driver_id=driver_id,
            # ck_pickup_time_sane requires pickup_time > created_at - 5 minutes,
            # so a historic trip must also carry a historic creation stamp; the
            # column default would otherwise be "now" and reject the row.
            created_at=now - timedelta(hours=2),
            updated_at=now - timedelta(minutes=20),
        )
        db.session.add(booking)
        db.session.commit()
        return booking.id, booking.booking_reference


def _post(client, ref, payload):
    return client.post(f"/api/transport/rides/{ref}/rating", json=payload)


def _rating_payload(**overrides):
    payload = {
        "overall_rating": 4,
        "felt_safe": True,
        "review_text": "Smooth pickup, safe driving.",
    }
    payload.update(overrides)
    return payload


class TestRiderBookingRating:
    def test_owner_rates_completed_trip_and_driver_aggregates_update(
            self, app, client):
        from app.extensions import db
        from app.transport.models import DriverProfile, Rating

        rider = _seed_owner(app, "rate_ok")
        driver_id, _code = _seed_driver(app, prefix="RTR")
        _, ref = _seed_completed_trip(app, rider, driver_id)
        _rider_client(app, client, rider)

        resp = _post(client, ref, _rating_payload())

        assert resp.status_code == 201, resp.get_data(as_text=True)
        body = resp.get_json()
        assert body["success"] is True
        assert body["data"]["booking_reference"] == ref
        assert body["data"]["rating"]["overall_rating"] == 4
        assert body["data"]["rating"]["felt_safe"] is True
        assert body["data"]["safety_review_required"] is False

        with app.app_context():
            stored = (
                db.session.query(Rating)
                .filter_by(provider_type="driver", provider_id=driver_id)
                .first()
            )
            assert stored is not None
            assert stored.overall_rating == 4
            assert stored.felt_safe is True
            assert stored.review_text == "Smooth pickup, safe driving."
            assert stored.is_verified_booking is True
            profile = db.session.get(DriverProfile, driver_id)
            db.session.refresh(profile)
            assert profile.total_ratings == 1
            assert Decimal(str(profile.average_rating)) == Decimal("4.00")
            assert profile.rating_distribution["4"] == 1

    def test_second_rating_is_rejected_without_overwriting(self, app, client):
        from app.extensions import db
        from app.transport.models import Rating

        rider = _seed_owner(app, "rate_twice")
        driver_id, _code = _seed_driver(app, prefix="RT2")
        _, ref = _seed_completed_trip(app, rider, driver_id)
        _rider_client(app, client, rider)

        first = _post(client, ref, _rating_payload(overall_rating=5))
        assert first.status_code == 201, first.get_data(as_text=True)

        second = _post(client, ref, _rating_payload(
            overall_rating=1, felt_safe=False, review_text="Rewritten"))

        assert second.status_code == 409, second.get_data(as_text=True)
        assert second.get_json()["code"] == "rating_already_submitted"
        with app.app_context():
            rows = db.session.query(Rating).filter_by(
                provider_id=driver_id, provider_type="driver").all()
            assert len(rows) == 1
            assert rows[0].overall_rating == 5
            assert rows[0].review_text == "Smooth pickup, safe driving."

    def test_incomplete_trip_cannot_be_rated(self, app, client):
        rider = _seed_owner(app, "rate_open")
        driver_id, _code = _seed_driver(app, prefix="RT3")
        _, ref = _seed_completed_trip(app, rider, driver_id,
                                      status="driver_en_route")
        _rider_client(app, client, rider)

        resp = _post(client, ref, _rating_payload())

        assert resp.status_code == 409, resp.get_data(as_text=True)
        assert resp.get_json()["code"] == "trip_not_completed"

    def test_completed_trip_without_driver_is_not_rateable(self, app, client):
        rider = _seed_owner(app, "rate_nodriver")
        _, ref = _seed_completed_trip(app, rider, None)
        _rider_client(app, client, rider)

        resp = _post(client, ref, _rating_payload())

        assert resp.status_code == 409, resp.get_data(as_text=True)
        assert resp.get_json()["code"] == "driver_not_assigned"

    def test_safety_answer_is_required(self, app, client):
        rider = _seed_owner(app, "rate_safety")
        driver_id, _code = _seed_driver(app, prefix="RT4")
        _, ref = _seed_completed_trip(app, rider, driver_id)
        _rider_client(app, client, rider)

        resp = _post(client, ref, {
            "overall_rating": 3,
            "review_text": "Fine.",
        })

        assert resp.status_code == 400, resp.get_data(as_text=True)
        assert resp.get_json()["code"] == "felt_safe_required"

    def test_score_is_bounded(self, app, client):
        rider = _seed_owner(app, "rate_bound")
        driver_id, _code = _seed_driver(app, prefix="RT5")
        booking_id, ref = _seed_completed_trip(app, rider, driver_id)
        _rider_client(app, client, rider)

        # Out-of-range and non-numeric scores are rejected as a range/type
        # problem; an absent score is a different failure (the field is
        # required), so it answers rating_required rather than invalid_rating.
        for score, expected_code in (
            (0, "invalid_rating"),
            (6, "invalid_rating"),
            ("four", "invalid_rating"),
            ("4.5", "invalid_rating"),
            (True, "invalid_rating"),
            (4.5, "invalid_rating"),
            (None, "rating_required"),
        ):
            resp = _post(client, ref, _rating_payload(overall_rating=score))
            assert resp.status_code == 400, f"{score!r} -> {resp.status_code}"
            assert resp.get_json()["code"] == expected_code, (
                f"{score!r} -> {resp.get_json().get('code')}")

        from app.extensions import db
        from app.transport.models import Rating
        with app.app_context():
            assert Rating.query.filter_by(booking_id=booking_id).count() == 0

    def test_stranger_and_unknown_reference_answer_404(self, app, client):
        from app.extensions import db
        from app.transport.models import Rating

        owner = _seed_owner(app, "rate_priv")
        stranger = _seed_owner(app, "rate_stranger")
        driver_id, _code = _seed_driver(app, prefix="RT6")
        _, ref = _seed_completed_trip(app, owner, driver_id)
        _rider_client(app, client, stranger)

        own = _post(client, ref, _rating_payload())
        unknown = _post(client, "NO-SUCH-REFERENCE", _rating_payload())

        assert own.status_code == 404, own.get_data(as_text=True)
        assert unknown.status_code == 404, unknown.get_data(as_text=True)
        with app.app_context():
            assert db.session.query(Rating).filter_by(
                provider_id=driver_id, provider_type="driver").count() == 0

    def test_safety_concern_persists_and_flags_review(self, app, client):
        from app.extensions import db
        from app.transport.models import Rating

        rider = _seed_owner(app, "rate_concern")
        driver_id, _code = _seed_driver(app, prefix="RT7")
        _, ref = _seed_completed_trip(app, rider, driver_id)
        _rider_client(app, client, rider)

        resp = _post(client, ref, _rating_payload(
            overall_rating=2,
            felt_safe=False,
            safety_concern_reported=True,
            safety_concern_details="Driver used a phone at speed.",
        ))

        assert resp.status_code == 201, resp.get_data(as_text=True)
        assert resp.get_json()["data"]["safety_review_required"] is True
        with app.app_context():
            stored = db.session.query(Rating).filter_by(
                provider_id=driver_id, provider_type="driver").first()
            assert stored.safety_concern_reported is True
            assert stored.safety_concern_details == "Driver used a phone at speed."
            assert stored.requires_safety_review is True

    def test_booking_detail_rating_projection_is_rider_safe(self, app, client):
        rider = _seed_owner(app, "rate_read")
        driver_id, _code = _seed_driver(app, prefix="RT8")
        _, ref = _seed_completed_trip(app, rider, driver_id)
        _rider_client(app, client, rider)

        created = _post(client, ref, _rating_payload())
        assert created.status_code == 201, created.get_data(as_text=True)

        resp = client.get(f"/api/transport/bookings/{ref}")

        assert resp.status_code == 200, resp.get_data(as_text=True)
        payload = resp.get_json()["data"]
        rating = payload["rating"]
        assert rating["overall_rating"] == 4
        assert rating["felt_safe"] is True
        for key in ("id", "booking_id", "user_id", "provider_id",
                    "responded_by", "is_flagged_for_review", "moderation_status"):
            assert key not in rating, f"internal rating {key} leaked to rider"
        assert payload["booking"]["booking_reference"] == ref


class TestWebRidePageRatingControl:
    """The website offers the same control, and only when the server agrees."""

    def _html(self, resp):
        return resp.data.decode("utf-8")

    def test_completed_trip_offers_tap_to_rate(self, app, client):
        rider = _seed_owner(app, "rate_page")
        driver_id, _code = _seed_driver(app, prefix="RTP")
        _, ref = _seed_completed_trip(app, rider, driver_id)
        _rider_client(app, client, rider)

        resp = client.get(f"/transport/rides/{ref}")

        assert resp.status_code == 200, resp.status_code
        html = self._html(resp)
        assert 'id="driverRateTarget"' in html
        assert "Tap to rate your driver" in html
        assert 'id="ratingModal"' in html
        assert f"/api/transport/rides/{ref}/rating" in html
        # The words the rider must never see stay out of the page.
        for forbidden in ("no_match_reason", "offer_attempts", "audit_log"):
            assert forbidden not in html

    def test_open_trip_does_not_offer_rating(self, app, client):
        rider = _seed_owner(app, "rate_page_open")
        driver_id, _code = _seed_driver(app, prefix="RTQ")
        _, ref = _seed_completed_trip(app, rider, driver_id,
                                      status="driver_en_route")
        _rider_client(app, client, rider)

        resp = client.get(f"/transport/rides/{ref}")

        assert resp.status_code == 200, resp.status_code
        html = self._html(resp)
        assert 'id="driverRateTarget"' not in html
        assert 'id="ratingModal"' not in html

    def test_existing_rating_renders_read_only_summary(self, app, client):
        rider = _seed_owner(app, "rate_page_done")
        driver_id, _code = _seed_driver(app, prefix="RTS")
        _, ref = _seed_completed_trip(app, rider, driver_id)
        _rider_client(app, client, rider)
        created = _post(client, ref, _rating_payload())
        assert created.status_code == 201, created.get_data(as_text=True)

        resp = client.get(f"/transport/rides/{ref}")

        assert resp.status_code == 200, resp.status_code
        html = self._html(resp)
        assert "You rated 4/5" in html
        assert 'id="ratingSubmit"' not in html



def test_concurrent_ratings_serialize_driver_aggregate_refresh(app):
    """Two independent transactions rating one driver must both be reflected."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from app.extensions import db
    from app.transport.models import Booking, DriverProfile
    from app.transport.services.rating_service import RatingService

    first_owner = _seed_owner(app, "rating_concurrent_a")
    second_owner = _seed_owner(app, "rating_concurrent_b")
    driver_id, _code = _seed_driver(app, prefix="RTC")
    first_booking_id, _ = _seed_completed_trip(app, first_owner, driver_id)
    second_booking_id, _ = _seed_completed_trip(app, second_owner, driver_id)
    gate = Barrier(2)

    def submit(booking_id, owner_id, score):
        with app.app_context():
            booking = db.session.get(Booking, booking_id)
            assert booking is not None
            gate.wait(timeout=15)
            RatingService().submit_booking_rating(
                booking,
                user_id=owner_id,
                payload={"overall_rating": score, "felt_safe": True},
            )
            return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(submit, first_booking_id, first_owner, 5),
            pool.submit(submit, second_booking_id, second_owner, 3),
        ]
        assert [future.result(timeout=45) for future in futures] == [True, True]

    with app.app_context():
        profile = db.session.get(DriverProfile, driver_id)
        db.session.refresh(profile)
        assert profile.total_ratings == 2
        assert Decimal(str(profile.average_rating)) == Decimal("4.00")
        assert profile.rating_distribution == {
            "1": 0, "2": 0, "3": 1, "4": 0, "5": 1
        }


def test_rating_with_optional_null_safety_aspect_does_not_raise(app):
    from app.transport.models import Rating

    rating = Rating(
        overall_rating=5,
        felt_safe=True,
        safety_concern_reported=False,
        safety_rating=None,
    )
    assert rating.requires_safety_review is False
