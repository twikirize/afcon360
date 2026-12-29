from contextlib import nullcontext
from types import SimpleNamespace

import hashlib


class _FakePushQuery:
    def __init__(self, existing=None, rows=None):
        self.existing = existing
        self.rows = list(rows or [])
        self.filters = {}
        self.update_values = None

    def filter_by(self, **kwargs):
        self.filters.update(kwargs)
        return self

    def with_for_update(self):
        return self

    def first(self):
        if "token_hash" in self.filters:
            if self.existing and self.existing.token_hash == self.filters["token_hash"]:
                return self.existing
            return None
        return self.existing

    def all(self):
        return [
            row for row in self.rows
            if all(getattr(row, key, None) == value for key, value in self.filters.items())
        ]

    def update(self, values, synchronize_session=False):
        self.update_values = dict(values)
        return len(self.all())


class _FakeSession:
    def __init__(self):
        self.added = []
        self.commits = 0
        self.rollbacks = 0
        self.flushes = 0

    def begin_nested(self):
        return nullcontext()

    def add(self, row):
        self.added.append(row)

    def flush(self):
        self.flushes += 1

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def _authenticated_push_user(monkeypatch, *, user_id=903, device_id="user-device-native-123"):
    from app.auth import mobile_api

    user = SimpleNamespace(id=user_id, public_id=f"user-public-{user_id}")
    context = {
        "user": user,
        "record": {
            "client": "user",
            "session_id": "user-session-push",
            "device_id": device_id,
        },
    }
    monkeypatch.setattr(mobile_api, "require_mobile_context", lambda expected_client=None: (context, None))
    return user, device_id


def _register_payload(token, device_id):
    return {
        "token": token,
        "platform": "android",
        "provider": "fcm",
        "device_id": device_id,
        "device_name": "Pamoja Pixel",
        "app_version": "1.0.3",
    }


def test_register_device_requires_matching_authenticated_installation(app, client, monkeypatch):
    from app.auth import mobile_api

    _authenticated_push_user(monkeypatch)
    response = client.post(
        "/api/mobile/v1/notifications/devices/register",
        json=_register_payload("fcm-token-" + "x" * 80, "another-installation-123"),
        headers={"Authorization": "Bearer native-user-token"},
    )
    assert response.status_code == 403
    assert response.get_json()["code"] == "push_device_session_mismatch"


def test_register_android_fcm_token_hashes_and_encrypts_token(app, client, monkeypatch):
    from app.auth import mobile_api
    from app.notifications.models import NotificationPushDevice

    user, device_id = _authenticated_push_user(monkeypatch)
    token = "fcm-token-" + "a" * 100
    query = _FakePushQuery()
    session = _FakeSession()
    with app.app_context():
        monkeypatch.setattr(NotificationPushDevice, "query", query)
        monkeypatch.setattr(mobile_api.db, "session", session)
        monkeypatch.setattr("app.utils.security.encrypt_field", lambda value: "fernet:" + value)

    response = client.post(
        "/api/mobile/v1/notifications/devices/register",
        json=_register_payload(token, device_id),
        headers={"Authorization": "Bearer native-user-token"},
    )

    assert response.status_code == 200
    payload = response.get_json()["data"]
    assert payload == {"registered": True, "platform": "android", "provider": "fcm"}
    assert "token" not in payload
    assert len(session.added) == 1
    device = session.added[0]
    assert device.user_id == user.id
    assert device.device_id == device_id
    assert device.token_hash == hashlib.sha256(token.encode("utf-8")).hexdigest()
    assert device.token_encrypted == "fernet:" + token
    assert device.token_encrypted != token
    assert device.is_active is True
    assert session.commits == 1
    assert token not in response.get_data(as_text=True)


def test_register_device_fails_closed_when_token_encryption_returns_plaintext(app, client, monkeypatch):
    from app.auth import mobile_api
    from app.notifications.models import NotificationPushDevice

    _, device_id = _authenticated_push_user(monkeypatch)
    token = "fcm-token-" + "b" * 100
    session = _FakeSession()
    with app.app_context():
        monkeypatch.setattr(NotificationPushDevice, "query", _FakePushQuery())
        monkeypatch.setattr(mobile_api.db, "session", session)
        monkeypatch.setattr("app.utils.security.encrypt_field", lambda value: value)

    response = client.post(
        "/api/mobile/v1/notifications/devices/register",
        json=_register_payload(token, device_id),
        headers={"Authorization": "Bearer native-user-token"},
    )
    assert response.status_code == 503
    assert response.get_json()["code"] == "push_token_storage_unavailable"
    assert session.added == []
    assert session.commits == 0


def test_register_token_still_active_on_another_account_is_rejected(app, client, monkeypatch):
    from app.auth import mobile_api
    from app.notifications.models import NotificationPushDevice

    _, device_id = _authenticated_push_user(monkeypatch, user_id=904)
    token = "fcm-token-" + "c" * 100
    existing = SimpleNamespace(token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(), user_id=903, is_active=True)
    query = _FakePushQuery(existing=existing)
    session = _FakeSession()
    with app.app_context():
        monkeypatch.setattr(NotificationPushDevice, "query", query)
        monkeypatch.setattr(mobile_api.db, "session", session)
        monkeypatch.setattr("app.utils.security.encrypt_field", lambda value: "fernet:" + value)

    response = client.post(
        "/api/mobile/v1/notifications/devices/register",
        json=_register_payload(token, device_id),
        headers={"Authorization": "Bearer native-user-token"},
    )
    assert response.status_code == 409
    assert response.get_json()["code"] == "push_token_already_claimed"
    assert session.added == []
    assert session.commits == 0


def test_logout_deactivation_is_scoped_to_the_exact_user_installation(app, monkeypatch):
    from app.auth import mobile_api
    from app.notifications.models import NotificationPushDevice

    query = _FakePushQuery(rows=[])
    session = _FakeSession()
    with app.app_context():
        monkeypatch.setattr(NotificationPushDevice, "query", query)
        monkeypatch.setattr(mobile_api.db, "session", session)
        changed = mobile_api._deactivate_user_push_devices(905, "user-device-native-123")

    assert changed == 0
    assert query.filters == {
        "user_id": 905,
        "provider": "fcm",
        "platform": "android",
        "is_active": True,
        "is_deleted": False,
        "device_id": "user-device-native-123",
    }
    assert query.update_values["is_active"] is False
    assert session.commits == 1
