from types import SimpleNamespace
import uuid

from app.extensions import db


def _mobile_user(monkeypatch, user_id):
    from app.auth import mobile_api

    calls = {}

    def require_context(expected_client=None):
        calls["expected_client"] = expected_client
        return {"user": SimpleNamespace(id=user_id, public_id=f"user-{user_id}")}, None

    monkeypatch.setattr(mobile_api, "require_mobile_context", require_context)
    return calls


def _create_notification(user_id, *, module="wallet", subject="Wallet update",
                         is_read=False, is_deleted=False, link="/wallet"):
    from app.notifications.models import Notification

    row = Notification(
        user_id=user_id,
        type="system_alert",
        module=module,
        channel="in_app",
        subject=subject,
        body="Your Pamoja account has an update.",
        priority="normal",
        status="delivered",
        is_read=is_read,
        is_important=False,
        link=link,
        is_deleted=is_deleted,
    )
    db.session.add(row)
    db.session.commit()
    return row.id


def _create_user_id():
    from app.identity.models.user import User

    suffix = uuid.uuid4().hex[:12]
    user = User(
        email=f"mobile-notif-{suffix}@example.test",
        username=f"mobile_notif_{suffix}",
        password_hash="not-a-real-login-hash",
        is_active=True,
        is_verified=True,
    )
    db.session.add(user)
    db.session.commit()
    return user.id


def test_mobile_user_notifications_requires_user_bearer(client):
    response = client.get("/api/mobile/v1/user/notifications")

    assert response.status_code == 401
    assert response.get_json()["code"] == "mobile_auth_required"


def test_mobile_user_notifications_are_scoped_redacted_and_report_module_counts(
    app, client, monkeypatch
):
    with app.app_context():
        user_id = _create_user_id()
        other_user_id = _create_user_id()
        wallet_id = _create_notification(
            user_id, module="wallet", subject="Wallet deposit", link="/wallet"
        )
        _create_notification(
            user_id, module="transport", subject="Ride update", is_read=True
        )
        _create_notification(
            user_id, module="events", subject="Another rider's event", is_read=True
        )
        _create_notification(
            user_id, module="wallet", subject="Hidden deleted item", is_deleted=True
        )
        _create_notification(
            other_user_id, module="wallet", subject="Private other-user item"
        )

    calls = _mobile_user(monkeypatch, user_id)
    response = client.get(
        "/api/mobile/v1/user/notifications?limit=10&offset=0",
        headers={"Authorization": "Bearer native-user-notification-token"},
    )

    assert response.status_code == 200, response.get_data(as_text=True)
    assert calls["expected_client"] == "user"
    body = response.get_json()
    data = body["data"]
    assert data["total"] == 3
    assert data["count"] == 3
    assert data["unread_count"] == 1
    assert data["unread_by_module"] == {"wallet": 1}
    assert "Private other-user item" not in response.get_data(as_text=True)
    assert "Hidden deleted item" not in response.get_data(as_text=True)

    item = next(item for item in data["items"] if item["subject"] == "Wallet deposit")
    assert item["module"] == "wallet"
    assert item["module_label"]
    assert item["module_color"]
    assert item["link"] == "/wallet"
    assert item["notification_ref"]
    assert item["notification_ref"] != str(wallet_id)
    serialized = response.get_data(as_text=True).lower()
    assert '"user_id"' not in serialized
    assert '"id"' not in serialized


def test_mobile_user_notifications_validate_filters_and_pagination(
    app, client, monkeypatch
):
    with app.app_context():
        user_id = _create_user_id()
        _create_notification(user_id, module="wallet")
        _create_notification(user_id, module="transport", is_read=True)

    _mobile_user(monkeypatch, user_id)
    headers = {"Authorization": "Bearer native-user-notification-token"}

    wallet = client.get(
        "/api/mobile/v1/user/notifications?module=wallet&unread_only=true",
        headers=headers,
    )
    assert wallet.status_code == 200
    assert wallet.get_json()["data"]["total"] == 1
    assert all(item["module"] == "wallet" for item in wallet.get_json()["data"]["items"])

    invalid_module = client.get(
        "/api/mobile/v1/user/notifications?module=not-a-module",
        headers=headers,
    )
    assert invalid_module.status_code == 400
    assert invalid_module.get_json()["code"] == "notification_module_invalid"

    invalid_limit = client.get(
        "/api/mobile/v1/user/notifications?limit=51",
        headers=headers,
    )
    assert invalid_limit.status_code == 400
    assert invalid_limit.get_json()["code"] == "notification_pagination_invalid"

    invalid_offset = client.get(
        "/api/mobile/v1/user/notifications?offset=-1",
        headers=headers,
    )
    assert invalid_offset.status_code == 400
    assert invalid_offset.get_json()["code"] == "notification_pagination_invalid"


def test_mobile_user_notification_read_uses_user_bound_opaque_reference(
    app, client, monkeypatch
):
    with app.app_context():
        user_id = _create_user_id()
        notification_id = _create_notification(user_id, subject="Read this")
        other_user_id = _create_user_id()

    _mobile_user(monkeypatch, user_id)
    listing = client.get(
        "/api/mobile/v1/user/notifications",
        headers={"Authorization": "Bearer native-user-notification-token"},
    )
    reference = listing.get_json()["data"]["items"][0]["notification_ref"]

    read = client.post(
        f"/api/mobile/v1/user/notifications/{reference}/read",
        headers={"Authorization": "Bearer native-user-notification-token"},
    )
    assert read.status_code == 200
    assert read.get_json()["data"]["unread_count"] == 0

    from app.notifications.models import Notification
    with app.app_context():
        row = db.session.get(Notification, notification_id)
        assert row.is_read is True
        assert row.read_at is not None

    # A reference minted for one User cannot be replayed by another User.
    _mobile_user(monkeypatch, other_user_id)
    cross_user = client.post(
        f"/api/mobile/v1/user/notifications/{reference}/read",
        headers={"Authorization": "Bearer other-native-user-token"},
    )
    assert cross_user.status_code == 404


def test_mobile_user_notification_read_all_only_updates_active_owned_rows(
    app, client, monkeypatch
):
    with app.app_context():
        user_id = _create_user_id()
        other_user_id = _create_user_id()
        first_id = _create_notification(user_id, subject="First")
        deleted_id = _create_notification(
            user_id, subject="Deleted", is_deleted=True
        )
        other_id = _create_notification(other_user_id, subject="Other user")

    _mobile_user(monkeypatch, user_id)
    response = client.post(
        "/api/mobile/v1/user/notifications/read-all",
        headers={"Authorization": "Bearer native-user-notification-token"},
    )

    assert response.status_code == 200
    assert response.get_json()["data"]["marked"] == 1
    assert response.get_json()["data"]["unread_count"] == 0

    from app.notifications.models import Notification
    with app.app_context():
        assert db.session.get(Notification, first_id).is_read is True
        assert db.session.get(Notification, deleted_id).is_read is False
        assert db.session.get(Notification, other_id).is_read is False


def test_mobile_user_notification_unread_count_route_is_private_and_registered(
    app, client, monkeypatch
):
    with app.app_context():
        user_id = _create_user_id()
        _create_notification(user_id, module="wallet")
        _create_notification(user_id, module="transport")

    _mobile_user(monkeypatch, user_id)
    response = client.get(
        "/api/mobile/v1/user/notifications/unread-count",
        headers={"Authorization": "Bearer native-user-notification-token"},
    )

    assert response.status_code == 200
    assert response.get_json()["data"] == {
        "unread_count": 2,
        "unread_by_module": {"transport": 1, "wallet": 1},
    }
    assert response.headers["Cache-Control"] == "private, no-store, max-age=0"
    assert "authorization" in {
        value.strip().lower() for value in response.headers["Vary"].split(",")
    }

    expected = {
        ("/api/mobile/v1/user/notifications", "GET"),
        ("/api/mobile/v1/user/notifications/unread-count", "GET"),
        ("/api/mobile/v1/user/notifications/read-all", "POST"),
        ("/api/mobile/v1/user/notifications/<string:notification_ref>/read", "POST"),
    }
    registered = {
        (rule.rule, method)
        for rule in app.url_map.iter_rules()
        for method in rule.methods
    }
    assert expected <= registered
