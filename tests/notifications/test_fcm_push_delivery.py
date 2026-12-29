from datetime import datetime, timezone
from types import SimpleNamespace


class _FakeSession:
    def __init__(self):
        self.added = []
        self.flushes = 0

    def add(self, value):
        self.added.append(value)

    def flush(self):
        self.flushes += 1


class _DeviceQuery:
    def __init__(self, devices):
        self.devices = list(devices)
        self.filters = {}

    def filter_by(self, **kwargs):
        self.filters.update(kwargs)
        return self

    def all(self):
        return [
            device
            for device in self.devices
            if all(getattr(device, key, None) == value for key, value in self.filters.items())
        ]


class _DeliveryQuery:
    def __init__(self, session):
        self.session = session
        self.filters = {}

    def filter_by(self, **kwargs):
        self.filters.update(kwargs)
        return self

    def order_by(self, *args):
        return self

    def with_for_update(self):
        return self

    def first(self):
        matches = [
            row
            for row in self.session.added
            if all(getattr(row, key, None) == value for key, value in self.filters.items())
        ]
        return matches[-1] if matches else None


def _device(token_hash="a" * 64):
    device = SimpleNamespace(
        id=71,
        user_id=900,
        device_id="user-device-native-123",
        platform="android",
        provider="fcm",
        token_hash=token_hash,
        token_encrypted="fernet:encrypted-token",
        is_active=True,
        is_deleted=False,
        last_registered_at=datetime.now(timezone.utc),
        last_seen_at=None,
        disabled_at=None,
    )

    def deactivate():
        device.is_active = False
        device.disabled_at = datetime.now(timezone.utc)

    device.deactivate = deactivate
    return device


def _notification():
    return SimpleNamespace(
        id=501,
        user_id=900,
        type="transaction_completed",
        module="wallet",
        subject="Wallet update",
        body="Your wallet transaction is complete.",
        priority="normal",
        link="/wallet/transactions",
    )


def test_fcm_http_v1_uses_oauth_bearer_and_returns_provider_message_id(monkeypatch):
    from app.notifications import fcm

    captured = {}

    class _Response:
        status_code = 200

        @staticmethod
        def json():
            return {"name": "projects/pamoja/messages/abc123"}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return _Response()

    monkeypatch.setattr(fcm.requests, "post", fake_post)
    outcome = fcm._send_to_fcm(
        "pamoja-production",
        "oauth-access-token",
        "android-registration-token",
        {"message": {"token": "android-registration-token"}},
    )

    assert outcome["success"] is True
    assert outcome["message_id"] == "projects/pamoja/messages/abc123"
    assert outcome["response_code"] == 200
    assert captured["url"] == (
        "https://fcm.googleapis.com/v1/projects/pamoja-production/messages:send"
    )
    assert captured["headers"]["Authorization"] == "Bearer oauth-access-token"
    assert captured["timeout"] == (3.05, 10)
    assert captured["json"]["message"]["token"] == "android-registration-token"


def test_fcm_http_v1_marks_unregistered_tokens_for_deactivation(monkeypatch):
    from app.notifications import fcm

    class _Response:
        status_code = 404

        @staticmethod
        def json():
            return {"error": {"status": "UNREGISTERED", "message": "token expired"}}

    monkeypatch.setattr(fcm.requests, "post", lambda *args, **kwargs: _Response())
    result = fcm._send_to_fcm("pamoja-project", "oauth-token", "expired-token", {"message": {}})

    assert result["success"] is False
    assert result["unregistered"] is True
    assert result["error_code"] == "fcm_unregistered"
    assert result["response_code"] == 404


def test_push_delivery_records_fcm_acceptance_without_claiming_handset_delivery(
    app, monkeypatch
):
    from app.extensions import db
    from app.notifications import fcm
    from app.notifications.models import (
        DeliveryStatus,
        NotificationDelivery,
        NotificationPushDevice,
    )

    device = _device()
    session = _FakeSession()
    delivery_query = _DeliveryQuery(session)
    with app.app_context():
        monkeypatch.setattr(NotificationPushDevice, "query", _DeviceQuery([device]))
        monkeypatch.setattr(NotificationDelivery, "query", delivery_query)
        monkeypatch.setattr(fcm.db, "session", session)
        monkeypatch.setattr(fcm, "_load_credentials_and_project", lambda: (object(), "pamoja-project"))
        monkeypatch.setattr(fcm, "_get_access_token", lambda credentials: "oauth-token")
        monkeypatch.setattr(fcm, "_notification_payload", lambda notification, user_id: {"message": {}})
        monkeypatch.setattr(fcm, "decrypt_field", lambda encrypted: "raw-device-token")
        monkeypatch.setattr(
            fcm,
            "_send_to_fcm",
            lambda *args, **kwargs: {
                "success": True,
                "message_id": "projects/pamoja/messages/message-1",
                "response_code": 200,
            },
        )

        result = fcm.send_user_push_notification(_notification(), 900)

    delivery = session.added[0]
    assert result["success"] is True
    assert result["provider_status"] == "accepted"
    assert result["accepted_count"] == 1
    assert delivery.status == DeliveryStatus.ACCEPTED.value
    assert delivery.provider == "fcm"
    assert delivery.provider_message_id == "projects/pamoja/messages/message-1"
    assert delivery.response_code == 200
    assert delivery.recipient == device.token_hash
    assert delivery.status != DeliveryStatus.DELIVERED.value


def test_fcm_retry_does_not_send_again_to_a_device_already_accepted(app, monkeypatch):
    from app.notifications import fcm
    from app.notifications.models import DeliveryStatus, NotificationDelivery, NotificationPushDevice

    device = _device()
    session = _FakeSession()
    calls = []
    with app.app_context():
        monkeypatch.setattr(NotificationPushDevice, "query", _DeviceQuery([device]))
        monkeypatch.setattr(NotificationDelivery, "query", _DeliveryQuery(session))
        monkeypatch.setattr(fcm.db, "session", session)
        monkeypatch.setattr(fcm, "_load_credentials_and_project", lambda: (object(), "pamoja-project"))
        monkeypatch.setattr(fcm, "_get_access_token", lambda credentials: "oauth-token")
        monkeypatch.setattr(fcm, "_notification_payload", lambda notification, user_id: {"message": {}})
        monkeypatch.setattr(fcm, "decrypt_field", lambda encrypted: "raw-device-token")
        monkeypatch.setattr(
            fcm,
            "_send_to_fcm",
            lambda *args, **kwargs: calls.append("send") or {
                "success": True,
                "message_id": "projects/pamoja/messages/message-2",
                "response_code": 200,
            },
        )

        first = fcm.send_user_push_notification(_notification(), 900)
        second = fcm.send_user_push_notification(_notification(), 900)

    assert first["success"] is True
    assert second["success"] is True
    assert calls == ["send"]
    assert session.added[0].status == DeliveryStatus.ACCEPTED.value


def test_fcm_unregistered_response_deactivates_only_the_invalid_device(app, monkeypatch):
    from app.notifications import fcm
    from app.notifications.models import DeliveryStatus, NotificationDelivery, NotificationPushDevice

    device = _device()
    session = _FakeSession()
    with app.app_context():
        monkeypatch.setattr(NotificationPushDevice, "query", _DeviceQuery([device]))
        monkeypatch.setattr(NotificationDelivery, "query", _DeliveryQuery(session))
        monkeypatch.setattr(fcm.db, "session", session)
        monkeypatch.setattr(fcm, "_load_credentials_and_project", lambda: (object(), "pamoja-project"))
        monkeypatch.setattr(fcm, "_get_access_token", lambda credentials: "oauth-token")
        monkeypatch.setattr(fcm, "_notification_payload", lambda notification, user_id: {"message": {}})
        monkeypatch.setattr(fcm, "decrypt_field", lambda encrypted: "raw-device-token")
        monkeypatch.setattr(
            fcm,
            "_send_to_fcm",
            lambda *args, **kwargs: {
                "success": False,
                "error_code": "fcm_unregistered",
                "response_code": 404,
                "unregistered": True,
            },
        )

        result = fcm.send_user_push_notification(_notification(), 900)

    assert result["success"] is False
    assert device.is_active is False
    assert device.disabled_at is not None
    assert session.added[0].status == DeliveryStatus.FAILED.value
    assert session.added[0].error == "fcm_unregistered"


def test_missing_device_is_a_real_push_failure_not_a_success(app, monkeypatch):
    from app.notifications import fcm
    from app.notifications.models import NotificationPushDevice

    with app.app_context():
        monkeypatch.setattr(NotificationPushDevice, "query", _DeviceQuery([]))
        monkeypatch.setattr(
            fcm,
            "_load_credentials_and_project",
            lambda: (_ for _ in ()).throw(AssertionError("credentials must not be loaded without devices")),
        )
        result = fcm.send_user_push_notification(_notification(), 900)

    assert result["success"] is False
    assert result["error_code"] == "no_active_fcm_devices"


def test_legacy_fcm_server_key_alone_is_not_accepted_as_real_configuration(app, monkeypatch):
    from app.notifications import fcm
    from app.notifications.integrations import _dispatch_push

    aggregator = SimpleNamespace(
        provider_type="fcm",
        channels=["push"],
        credentials={"server_key": "legacy-server-key", "api_key": "legacy-api-key"},
    )
    with app.app_context():
        monkeypatch.setattr(fcm, "fcm_configuration_available", lambda: False)
        result = _dispatch_push(aggregator, None, test=True)

    assert result["ok"] is False
    assert result["detail"] == "fcm_http_v1_service_account_not_configured"
