from datetime import datetime, timezone
from types import SimpleNamespace


def _authenticated_user(monkeypatch, user):
    from app.auth import mobile_api

    context = {
        "user": user,
        "record": {"client": "user", "session_id": "user-session-notifications"},
    }
    captured = {}
    def provide_context(expected_client=None):
        captured["expected_client"] = expected_client
        return context, None
    monkeypatch.setattr(mobile_api, "require_mobile_context", provide_context)
    return captured


class _NotificationQuery:
    def __init__(self, rows):
        self.rows = list(rows)
        self.criteria = []
        self.offset_value = 0
        self.limit_value = None

    def filter(self, *criteria):
        self.criteria.extend(criteria)
        return self

    def count(self):
        return len(self.rows)

    def order_by(self, *criteria):
        return self

    def offset(self, value):
        self.offset_value = value
        return self

    def limit(self, value):
        self.limit_value = value
        return self

    def all(self):
        end = None if self.limit_value is None else self.offset_value + self.limit_value
        return self.rows[self.offset_value:end]

    def first(self):
        return self.rows[0] if self.rows else None


def _notification_row(notification_id=901, module="transport", is_read=False):
    row = SimpleNamespace(
        id=notification_id,
        type="booking_update",
        module=module,
        module_label="Transport",
        module_icon="bi-bus-front",
        module_color="#4a7fb5",
        subject="Your ride has been updated",
        body="Your driver is approaching the pickup point.",
        priority="normal",
        status="delivered",
        is_read=is_read,
        is_important=False,
        created_at=datetime(2026, 12, 17, 8, 30, tzinfo=timezone.utc),
        read_at=None,
        link="/transport/rides/AF360-TRIP-1",
    )

    def mark_read():
        row.is_read = True
        row.status = "read"
        row.read_at = datetime.now(timezone.utc)

    row.mark_read = mark_read
    return row


def test_user_notifications_require_user_bearer(client):
    response = client.get("/api/mobile/v1/notifications")
    assert response.status_code == 401
    assert response.get_json()["code"] == "mobile_auth_required"


def test_user_notification_list_returns_opaque_refs_and_shared_module_metadata(
    app, client, monkeypatch
):
    from app.auth import mobile_api
    from app.notifications.models import Notification

    user = SimpleNamespace(id=903, public_id="user-public-903")
    captured = _authenticated_user(monkeypatch, user)
    rows = [_notification_row(901), _notification_row(902, "wallet")]
    query = _NotificationQuery(rows)
    with app.app_context():
        monkeypatch.setattr(Notification, "query", query)
    monkeypatch.setattr(
        mobile_api,
        "_mobile_user_notification_unread_counts",
        lambda user_id: {"transport": 1, "wallet": 1},
    )

    response = client.get(
        "/api/mobile/v1/notifications?limit=1&offset=0",
        headers={"Authorization": "Bearer native-user-token"},
    )

    assert response.status_code == 200
    assert captured["expected_client"] == "user"
    payload = response.get_json()["data"]
    assert payload["total"] == 2
    assert payload["unread_count"] == 2
    assert payload["unread_by_module"] == {"transport": 1, "wallet": 1}
    assert payload["has_more"] is True
    item = payload["items"][0]
    assert item["subject"] == "Your ride has been updated"
    assert item["module"] == "transport"
    assert item["link"] == "/transport/rides/AF360-TRIP-1"
    assert "id" not in item
    assert item["notification_ref"] != "901"
    assert any(
        user.id in expression.compile().params.values()
        for expression in query.criteria
    )


def test_user_notification_references_are_bound_to_the_account(app):
    from app.auth import mobile_api

    with app.app_context():
        reference = mobile_api._user_notification_ref(1001, 77)
        assert mobile_api._resolve_user_notification_ref(reference, 1001) == 77
        assert mobile_api._resolve_user_notification_ref(reference, 1002) is None
        assert mobile_api._resolve_user_notification_ref("77", 1001) is None


def test_user_notification_read_is_idempotent_and_returns_fresh_counts(
    app, client, monkeypatch
):
    from app.auth import mobile_api
    from app.notifications.models import Notification

    user = SimpleNamespace(id=904, public_id="user-public-904")
    _authenticated_user(monkeypatch, user)
    row = _notification_row(902, is_read=False)
    query = _NotificationQuery([row])
    with app.app_context():
        monkeypatch.setattr(Notification, "query", query)
    monkeypatch.setattr(
        mobile_api,
        "_mobile_user_notification_unread_counts",
        lambda user_id: {},
    )
    with app.app_context():
        reference = mobile_api._user_notification_ref(user.id, row.id)

    response = client.post(
        f"/api/mobile/v1/notifications/{reference}/read",
        headers={"Authorization": "Bearer native-user-token"},
    )
    assert response.status_code == 200
    assert row.is_read is True
    assert response.get_json()["data"]["unread_count"] == 0


def test_user_notification_mark_all_read_only_touches_unread_rows(
    app, client, monkeypatch
):
    from app.auth import mobile_api
    from app.notifications.models import Notification

    user = SimpleNamespace(id=905, public_id="user-public-905")
    _authenticated_user(monkeypatch, user)
    unread = _notification_row(903, is_read=False)
    query = _NotificationQuery([unread])
    with app.app_context():
        monkeypatch.setattr(Notification, "query", query)
    monkeypatch.setattr(
        mobile_api,
        "_mobile_user_notification_unread_counts",
        lambda user_id: {},
    )

    response = client.post(
        "/api/mobile/v1/notifications/read-all",
        headers={"Authorization": "Bearer native-user-token"},
    )
    assert response.status_code == 200
    assert response.get_json()["data"]["marked"] == 1
    assert unread.is_read is True
    assert any("notifications.is_read IS false" in str(expression) for expression in query.criteria)


def test_native_notification_link_rejects_external_and_protocol_relative_urls():
    from app.auth.mobile_api import _safe_native_notification_link

    assert _safe_native_notification_link("/wallet/transactions/abc") == "/wallet/transactions/abc"
    assert _safe_native_notification_link("https://evil.example/path") is None
    assert _safe_native_notification_link("//evil.example/path") is None
    assert _safe_native_notification_link("/wallet\\evil.example/path") is None
    assert _safe_native_notification_link("javascript:alert(1)") is None
