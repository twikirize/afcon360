from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlalchemy import or_


def _authenticated_mobile_user(monkeypatch, user):
    from app.auth import mobile_api

    monkeypatch.setattr(
        mobile_api,
        "require_mobile_context",
        lambda expected_client=None: ({"user": user}, None),
    )


def _feed_row(source, reference, created_at, *, domain, kind, phase, status):
    return {
        "source": source,
        "ref": reference,
        "created_at": created_at,
        "item": {
            "reference": reference,
            "domain": domain,
            "kind": kind,
            "phase": phase,
            "status": status,
            "title": reference,
            "created_at": created_at.isoformat(),
            "schedule_at": None,
        },
    }


def test_native_dashboard_feed_requires_user_bearer(client):
    response = client.get("/api/mobile/v1/feed")
    assert response.status_code == 401
    assert response.get_json()["code"] == "mobile_auth_required"


def test_native_dashboard_feed_rejects_bad_scope_and_limit(client, monkeypatch):
    user = SimpleNamespace(id=1801, public_id="dashboard-user-1801")
    _authenticated_mobile_user(monkeypatch, user)

    invalid_scope = client.get(
        "/api/mobile/v1/feed?scope=drivers",
        headers={"Authorization": "Bearer native-test-token"},
    )
    invalid_limit = client.get(
        "/api/mobile/v1/feed?limit=51",
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert invalid_scope.status_code == 400
    assert invalid_scope.get_json()["code"] == "feed_scope_invalid"
    assert invalid_limit.status_code == 400
    assert invalid_limit.get_json()["code"] == "pagination_invalid"


def test_native_dashboard_feed_merges_sources_and_returns_owner_bound_cursor(
    app, client, monkeypatch
):
    from app.auth import mobile_dashboard_api

    user = SimpleNamespace(id=1802, public_id="dashboard-user-1802")
    _authenticated_mobile_user(monkeypatch, user)
    now = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)
    rows = [
        _feed_row(
            "transport_booking", "TR-1802-A", now,
            domain="transport", kind="ride", phase="ongoing", status="in_progress",
        ),
        _feed_row(
            "event", "ER-1802-B", datetime(2026, 12, 29, 11, 0, tzinfo=timezone.utc),
            domain="events", kind="event", phase="upcoming", status="confirmed",
        ),
        _feed_row(
            "accommodation", "AC-1802-C", datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc),
            domain="accommodation", kind="stay", phase="past", status="checked_out",
        ),
    ]
    captured = {}

    def fake_collect(owner, cursor, limit=20, scope="all", include_wallet=True):
        captured.update(owner=owner, cursor=cursor, limit=limit, scope=scope, include_wallet=include_wallet)
        return rows, False

    monkeypatch.setattr(mobile_dashboard_api, "_collect_source_rows", fake_collect)

    first = client.get(
        "/api/mobile/v1/feed?scope=all&limit=2",
        headers={"Authorization": "Bearer native-test-token"},
    )
    assert first.status_code == 200
    data = first.get_json()["data"]
    assert [item["reference"] for item in data["items"]] == ["TR-1802-A", "ER-1802-B"]
    assert data["pagination"]["limit"] == 2
    assert data["pagination"]["has_more"] is True
    assert data["pagination"]["next_cursor"]
    assert data["source_status"]["tourism"] == "unavailable"
    assert captured["owner"] is user
    assert captured["include_wallet"] is True

    cross_scope = client.get(
        "/api/mobile/v1/feed?scope=upcoming&limit=2&cursor=" + data["pagination"]["next_cursor"],
        headers={"Authorization": "Bearer native-test-token"},
    )
    assert cross_scope.status_code == 400
    assert cross_scope.get_json()["code"] == "pagination_cursor_invalid"

    _authenticated_mobile_user(monkeypatch, SimpleNamespace(id=1803, public_id="dashboard-user-1803"))
    foreign = client.get(
        "/api/mobile/v1/feed?scope=all&limit=2&cursor=" + data["pagination"]["next_cursor"],
        headers={"Authorization": "Bearer native-test-token"},
    )
    assert foreign.status_code == 400
    assert foreign.get_json()["code"] == "pagination_cursor_invalid"


def test_native_dashboard_feed_scope_excludes_nonmatching_items(client, monkeypatch):
    from app.auth import mobile_dashboard_api

    user = SimpleNamespace(id=1804, public_id="dashboard-user-1804")
    _authenticated_mobile_user(monkeypatch, user)
    rows = [
        _feed_row(
            "transport_booking", "TR-1804-A", datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc),
            domain="transport", kind="ride", phase="past", status="completed",
        ),
        _feed_row(
            "event", "ER-1804-B", datetime(2026, 12, 29, 11, 0, tzinfo=timezone.utc),
            domain="events", kind="event", phase="upcoming", status="confirmed",
        ),
    ]
    monkeypatch.setattr(
        mobile_dashboard_api,
        "_collect_source_rows",
        lambda *args, **kwargs: (rows, False),
    )

    response = client.get(
        "/api/mobile/v1/feed?scope=upcoming&limit=20",
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 200
    assert [item["reference"] for item in response.get_json()["data"]["items"]] == ["ER-1804-B"]


def test_native_dashboard_next_up_prefers_ongoing_and_never_selects_wallet(
    client, monkeypatch
):
    from app.auth import mobile_dashboard_api

    user = SimpleNamespace(id=1805, public_id="dashboard-user-1805")
    _authenticated_mobile_user(monkeypatch, user)
    now = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)
    rows = [
        _feed_row(
            "event", "ER-1805-FUTURE", now,
            domain="events", kind="event", phase="upcoming", status="confirmed",
        ),
        _feed_row(
            "transport_booking", "TR-1805-ACTIVE", datetime(2026, 12, 28, 8, 0, tzinfo=timezone.utc),
            domain="transport", kind="ride", phase="ongoing", status="driver_en_route",
        ),
        _feed_row(
            "wallet", "W-1805-PENDING", now,
            domain="wallet", kind="wallet_transaction", phase="ongoing", status="pending",
        ),
    ]
    captured = {}

    def fake_collect(owner):
        captured["owner"] = owner
        return rows

    monkeypatch.setattr(mobile_dashboard_api, "_collect_next_up_rows", fake_collect)

    response = client.get(
        "/api/mobile/v1/dashboard/next-up",
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 200
    data = response.get_json()["data"]
    assert data["status"] == "selected"
    assert data["item"]["reference"] == "TR-1805-ACTIVE"
    assert data["item"]["domain"] == "transport"
    assert captured["owner"] is user
    assert mobile_dashboard_api._eligible_for_next_up(rows[2]) is False


def test_native_dashboard_next_up_returns_empty_without_active_commitments(
    client, monkeypatch
):
    from app.auth import mobile_dashboard_api

    _authenticated_mobile_user(
        monkeypatch,
        SimpleNamespace(id=1806, public_id="dashboard-user-1806"),
    )
    monkeypatch.setattr(
        mobile_dashboard_api,
        "_collect_next_up_rows",
        lambda _owner: [],
    )

    response = client.get(
        "/api/mobile/v1/dashboard/next-up",
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 200
    assert response.get_json()["data"] == {
        "status": "empty",
        "item": None,
        "source_status": mobile_dashboard_api._SOURCE_STATUS,
    }


def test_native_dashboard_next_up_excludes_arrived_and_unpaid_events():
    from app.auth.mobile_dashboard_api import _eligible_for_next_up

    arrived = {
        "item": {
            "domain": "transport",
            "phase": "ongoing",
            "status": "pickup_arrived",
        }
    }
    unpaid_event = {
        "item": {
            "domain": "events",
            "phase": "upcoming",
            "status": "confirmed",
            "payment_status": "pending",
        }
    }

    assert _eligible_for_next_up(arrived) is False
    assert _eligible_for_next_up(unpaid_event) is False

def test_native_dashboard_active_search_cycle_requires_live_cycle_status():
    from sqlalchemy.dialects import postgresql
    from app.transport.models import RideRequest, SearchCycle
    from app.auth.mobile_dashboard_api import _has_active_search_cycle

    sql = str(
        _has_active_search_cycle(RideRequest, SearchCycle).compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    ).lower()

    assert "transport_search_cycles.ride_request_id = transport_ride_requests.id" in sql
    assert "transport_search_cycles.is_deleted is false" in sql
    assert "transport_search_cycles.status in ('searching', 'converting')" in sql


def test_next_up_scheduled_transport_uses_future_authoritative_pickup_time():
    from app.auth.mobile_dashboard_api import _eligible_for_next_up

    now = datetime.now(timezone.utc)
    future_pickup = (now + timedelta(hours=1)).isoformat()
    stale_pickup = (now - timedelta(hours=1)).isoformat()
    future = {
        "item": {
            "domain": "transport",
            "phase": "upcoming",
            "status": "confirmed",
            "pickup_mode": "scheduled",
            "schedule_at": future_pickup,
        }
    }
    stale = {
        "item": {
            "domain": "transport",
            "phase": "upcoming",
            "status": "confirmed",
            "pickup_mode": "scheduled",
            "schedule_at": stale_pickup,
        }
    }
    unreleased = {
        "item": {
            "domain": "transport",
            "phase": "upcoming",
            "status": "confirmed",
            "pickup_mode": "scheduled",
            "schedule_at": None,
        }
    }

    assert _eligible_for_next_up(future) is True
    assert _eligible_for_next_up(unreleased) is True
    assert _eligible_for_next_up(stale) is False


def test_next_up_instant_transport_uses_two_minute_freshness_window():
    from app.auth.mobile_dashboard_api import _eligible_for_next_up

    recent_pickup = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    stale_pickup = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    recent = {
        "item": {
            "domain": "transport",
            "phase": "upcoming",
            "status": "confirmed",
            "pickup_mode": "instant",
            "schedule_at": recent_pickup,
        }
    }
    stale = {
        "item": {
            "domain": "transport",
            "phase": "upcoming",
            "status": "confirmed",
            "pickup_mode": "instant",
            "schedule_at": stale_pickup,
        }
    }

    assert _eligible_for_next_up(recent) is True
    assert _eligible_for_next_up(stale) is False


def test_transport_booking_projection_uses_pickup_time_not_estimate(monkeypatch):
    from app.transport.services import booking_service
    from app.auth.mobile_dashboard_api import _transport_booking_item

    pickup_time = datetime(2026, 12, 31, 10, 0, tzinfo=timezone.utc)
    estimated_time = datetime(2026, 12, 31, 11, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(
        booking_service,
        "rider_trip_row",
        lambda _booking: {
            "pickup_location": "Kampala",
            "dropoff_location": "Entebbe",
        },
    )
    booking = SimpleNamespace(
        booking_reference="TR-BOOKING-SCHEDULED-1",
        status="confirmed",
        pickup_time=pickup_time,
        pickup_estimated_time=estimated_time,
        pickup_mode="scheduled",
        pickup_address="Kampala",
        dropoff_address="Entebbe",
        created_at=datetime(2026, 12, 30, 8, 0, tzinfo=timezone.utc),
        final_price="45000.00",
        total_amount="45000.00",
        currency="UGX",
    )

    item = _transport_booking_item(booking)

    assert item["schedule_at"] == pickup_time.isoformat()
    assert item["pickup_time"] == pickup_time.isoformat()
    assert item["pickup_mode"] == "scheduled"

def test_native_dashboard_feed_is_private_and_does_not_cache_cursor_pages(client, monkeypatch):
    from app.auth import mobile_dashboard_api

    _authenticated_mobile_user(
        monkeypatch,
        SimpleNamespace(id=1807, public_id="dashboard-user-1807"),
    )
    monkeypatch.setattr(
        mobile_dashboard_api,
        "_collect_source_rows",
        lambda *args, **kwargs: ([], False),
    )

    response = client.get(
        "/api/mobile/v1/feed?limit=20",
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 200
    assert "no-store" in response.headers["Cache-Control"]
    assert "authorization" in {
        value.strip().lower()
        for value in response.headers.get("Vary", "").split(",")
    }


def test_native_dashboard_next_up_is_private_and_does_not_cache_commitments(
    client, monkeypatch
):
    from app.auth import mobile_dashboard_api

    _authenticated_mobile_user(
        monkeypatch,
        SimpleNamespace(id=1808, public_id="dashboard-user-1808"),
    )
    monkeypatch.setattr(
        mobile_dashboard_api,
        "_collect_next_up_rows",
        lambda _owner: [],
    )

    response = client.get(
        "/api/mobile/v1/dashboard/next-up",
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 200
    assert "no-store" in response.headers["Cache-Control"]
    assert "authorization" in {
        value.strip().lower()
        for value in response.headers.get("Vary", "").split(",")
    }


def test_native_dashboard_next_up_chooses_nearest_future_commitment(
    client, monkeypatch
):
    from app.auth import mobile_dashboard_api

    user = SimpleNamespace(id=1809, public_id="dashboard-user-1809")
    _authenticated_mobile_user(monkeypatch, user)
    now = datetime.now(timezone.utc)
    rows = [
        _feed_row(
            "event", "ER-1809-LATER", now,
            domain="events", kind="event", phase="upcoming", status="confirmed",
        ),
        _feed_row(
            "accommodation", "AC-1809-SOONER", now - timedelta(hours=1),
            domain="accommodation", kind="stay", phase="upcoming", status="confirmed",
        ),
    ]
    rows[0]["item"]["schedule_at"] = (now + timedelta(days=5)).isoformat()
    rows[1]["item"]["schedule_at"] = (now + timedelta(days=2)).isoformat()

    monkeypatch.setattr(
        mobile_dashboard_api,
        "_collect_next_up_rows",
        lambda _owner: rows,
    )
    response = client.get(
        "/api/mobile/v1/dashboard/next-up",
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 200
    assert response.get_json()["data"]["item"]["reference"] == "AC-1809-SOONER"

def test_next_up_legacy_scheduled_transport_uses_canonical_metadata_mode():
    from app.auth.mobile_dashboard_api import _eligible_for_next_up

    row = {
        "item": {
            "domain": "transport",
            "phase": "upcoming",
            "status": "confirmed",
            "pickup_mode": "scheduled",
            "schedule_at": None,
        }
    }

    assert _eligible_for_next_up(row) is True


def test_transport_next_up_query_includes_metadata_only_scheduled_bookings():
    from sqlalchemy.dialects import postgresql
    from app.transport.models import Booking

    scheduled = Booking.booking_metadata["booking_mode"].astext == "scheduled"
    sql = str(
        scheduled.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    ).lower()

    normalized_sql = sql.replace("(", "").replace(")", "")
    assert "booking_metadata ->> 'booking_mode' = 'scheduled'" in normalized_sql
    assert "pickup_mode = 'scheduled'" not in sql

def test_ride_request_activity_preserves_expired_search_cycle_as_past_history(monkeypatch):
    from app.transport.services import ride_request_service
    from app.auth.mobile_dashboard_api import _transport_request_item

    monkeypatch.setattr(
        ride_request_service,
        "serialize_request",
        lambda _request, _cycle: {"fare_estimate": {"amount": "12000", "currency": "UGX"}},
    )
    request = SimpleNamespace(
        public_id="ride-request-terminal-cycle-1",
        status="searching",
        pickup_location={"address": "Kampala"},
        dropoff_location={"address": "Entebbe"},
        requested_pickup_time=None,
        created_at=datetime(2026, 12, 29, 9, 0, tzinfo=timezone.utc),
    )
    cycle = SimpleNamespace(status="expired", terminal_reason="no_supply")

    item = _transport_request_item(request, cycle)

    assert item["phase"] == "past"
    assert item["title"] == "Ride request"
    assert item["search_cycle_status"] == "expired"
    assert item["terminal_reason"] == "no_supply"


def test_ride_request_activity_marks_an_active_search_cycle_ongoing(monkeypatch):
    from app.transport.services import ride_request_service
    from app.auth.mobile_dashboard_api import _transport_request_item

    monkeypatch.setattr(
        ride_request_service,
        "serialize_request",
        lambda _request, _cycle: {"fare_estimate": {"amount": "12000", "currency": "UGX"}},
    )
    request = SimpleNamespace(
        public_id="ride-request-active-cycle-1",
        status="searching",
        pickup_location={"address": "Kampala"},
        dropoff_location={"address": "Entebbe"},
        requested_pickup_time=None,
        created_at=datetime(2026, 12, 29, 9, 0, tzinfo=timezone.utc),
    )
    cycle = SimpleNamespace(status="searching", terminal_reason=None)

    item = _transport_request_item(request, cycle)

    assert item["phase"] == "ongoing"
    assert item["title"] == "Finding a driver"
    assert item["search_cycle_status"] == "searching"

def test_accommodation_next_up_excludes_stay_after_property_local_checkout_date():
    from datetime import date
    from app.auth.mobile_dashboard_api import _accommodation_phase

    booking = SimpleNamespace(
        status="checked_in",
        is_checked_in=True,
        is_checked_out=False,
        check_in=date(2026, 12, 20),
        check_out=date(2026, 12, 29),
    )
    property_row = SimpleNamespace(local_today=lambda: date(2026, 12, 30))

    assert _accommodation_phase(booking, property_row) == "past"

def test_postgres_feed_keeps_expired_request_history_but_next_up_requires_active_cycle(app):
    import uuid

    from app.extensions import db
    from app.identity.models.user import User
    from app.transport.models import RideRequest, SearchCycle, ServiceType
    from app.auth.mobile_dashboard_api import (
        _collect_next_up_rows,
        _collect_source_rows,
    )

    suffix = uuid.uuid4().hex[:10]
    with app.app_context():
        user = User(
            username=f"dashboard_feed_{suffix}",
            email=f"dashboard_feed_{suffix}@test.example.com",
            is_active=True,
            is_verified=True,
        )
        user.set_password("TestPassword123!")
        db.session.add(user)
        db.session.flush()

        expired_request = RideRequest(
            user_id=user.id,
            idempotency_key=f"dashboard-expired-{suffix}",
            pickup_location={"address": "Kampala"},
            dropoff_location={"address": "Entebbe"},
            service_type=ServiceType.ON_DEMAND,
            vehicle_class="comfort",
            passenger_count=1,
            status="searching",
            is_deleted=False,
        )
        active_request = RideRequest(
            user_id=user.id,
            idempotency_key=f"dashboard-active-{suffix}",
            pickup_location={"address": "Kampala"},
            dropoff_location={"address": "Entebbe"},
            service_type=ServiceType.ON_DEMAND,
            vehicle_class="comfort",
            passenger_count=1,
            status="searching",
            is_deleted=False,
        )
        db.session.add_all([expired_request, active_request])
        db.session.flush()

        db.session.add_all([
            SearchCycle(
                ride_request_id=expired_request.id,
                cycle_number=1,
                cycle_key=f"expired-{suffix}",
                status="expired",
                terminal_reason="no_supply",
            ),
            SearchCycle(
                ride_request_id=active_request.id,
                cycle_number=1,
                cycle_key=f"active-{suffix}",
                status="searching",
            ),
        ])
        db.session.commit()

        try:
            feed_rows, _has_more = _collect_source_rows(
                user, None, limit=20, scope="all", include_wallet=True
            )
            request_items = {
                row["ref"]: row["item"]
                for row in feed_rows
                if row["source"] == "transport_request"
            }
            next_up_rows = _collect_next_up_rows(user)
            next_up_refs = {
                row["ref"]
                for row in next_up_rows
                if row["source"] == "transport_request"
            }

            assert str(expired_request.public_id) in request_items
            assert request_items[str(expired_request.public_id)]["phase"] == "past"
            assert request_items[str(expired_request.public_id)]["search_cycle_status"] == "expired"
            assert str(active_request.public_id) in request_items
            assert request_items[str(active_request.public_id)]["phase"] == "ongoing"
            assert str(active_request.public_id) in next_up_refs
            assert str(expired_request.public_id) not in next_up_refs
        finally:
            db.session.delete(expired_request)
            db.session.delete(active_request)
            if db.engine.dialect.name == "postgresql":
                from app.auth.deletion_guard import authorize_deletion
                authorize_deletion(
                    db.session, actor=f"test_cleanup:user:{user.id}"
                )
            db.session.delete(user)
            db.session.commit()

def test_native_dashboard_feed_fails_closed_when_cursor_signing_is_unavailable(
    app, client, monkeypatch
):
    from app.auth import mobile_dashboard_api

    _authenticated_mobile_user(
        monkeypatch,
        SimpleNamespace(id=1810, public_id="dashboard-user-1810"),
    )
    now = datetime.now(timezone.utc)
    rows = [
        _feed_row(
            "transport_booking", "TR-1810-A", now,
            domain="transport", kind="ride", phase="ongoing", status="in_progress",
        ),
        _feed_row(
            "event", "ER-1810-B", now - timedelta(minutes=1),
            domain="events", kind="event", phase="past", status="confirmed",
        ),
    ]
    monkeypatch.setattr(
        mobile_dashboard_api,
        "_collect_source_rows",
        lambda *args, **kwargs: (rows, True),
    )
    original_secret = app.secret_key
    app.secret_key = None
    try:
        response = client.get(
            "/api/mobile/v1/feed?limit=1",
            headers={"Authorization": "Bearer native-test-token"},
        )
    finally:
        app.secret_key = original_secret

    assert response.status_code == 503
    assert response.get_json()["code"] == "feed_unavailable"

def test_accommodation_stay_remains_ongoing_on_checkout_day_until_checkout_is_recorded():
    from datetime import date
    from app.auth.mobile_dashboard_api import _accommodation_phase

    booking = SimpleNamespace(
        status="checked_in",
        is_checked_in=True,
        is_checked_out=False,
        check_in=date(2026, 12, 20),
        check_out=date(2026, 12, 30),
    )
    property_row = SimpleNamespace(local_today=lambda: date(2026, 12, 30))

    assert _accommodation_phase(booking, property_row) == "ongoing"


def test_checked_in_event_is_next_up_only_while_event_is_ongoing():
    from app.auth.mobile_dashboard_api import _eligible_for_next_up

    ongoing = {
        "item": {
            "domain": "events",
            "phase": "ongoing",
            "status": "checked_in",
            "payment_status": "paid",
        }
    }
    upcoming = {
        "item": {
            "domain": "events",
            "phase": "upcoming",
            "status": "checked_in",
            "payment_status": "paid",
        }
    }
    past = {
        "item": {
            "domain": "events",
            "phase": "past",
            "status": "checked_in",
            "payment_status": "paid",
        }
    }

    assert _eligible_for_next_up(ongoing) is True
    assert _eligible_for_next_up(upcoming) is False
    assert _eligible_for_next_up(past) is False


def test_event_projection_keeps_checked_in_registration_ongoing_during_event(
    monkeypatch,
):
    from datetime import date
    from app.events.native_event_service import NativeEventService
    from app.auth.mobile_dashboard_api import _event_item

    monkeypatch.setattr(
        NativeEventService,
        "_event_phase",
        staticmethod(lambda _event: "in_progress"),
    )
    monkeypatch.setattr(
        NativeEventService,
        "_event_summary",
        staticmethod(lambda _event: {"image_url": None}),
    )
    event = SimpleNamespace(
        is_deleted=False,
        status="published",
        public_id="event-public-checked-in",
        name="Current event",
        venue="Kampala",
        city="Kampala",
        country="Uganda",
        start_date=date(2026, 12, 30),
        end_date=date(2026, 12, 30),
    )
    registration = SimpleNamespace(
        event=event,
        status="checked_in",
        payment_status="paid",
        registration_ref="ER-CHECKED-IN-1",
        created_at=datetime.now(timezone.utc),
    )

    item = _event_item(registration)

    assert item["phase"] == "ongoing"
    assert item["status"] == "checked_in"

