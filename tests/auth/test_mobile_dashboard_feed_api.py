from datetime import datetime, timezone
from types import SimpleNamespace

from app.auth.mobile_api import mobile_api_bp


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

    def fake_collect(owner, cursor, batch_size=120, include_wallet=True):
        captured.update(owner=owner, cursor=cursor, batch_size=batch_size, include_wallet=include_wallet)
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


def test_native_dashboard_next_up_prefers_ongoing_and_never_uses_wallet(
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

    def fake_collect(owner, cursor, batch_size=120, include_wallet=True):
        captured.update(owner=owner, include_wallet=include_wallet)
        return rows, False

    monkeypatch.setattr(mobile_dashboard_api, "_collect_source_rows", fake_collect)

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
    assert captured["include_wallet"] is False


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
        "_collect_source_rows",
        lambda *args, **kwargs: ([], False),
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
