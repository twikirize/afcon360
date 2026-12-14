import hashlib
from types import SimpleNamespace

import pytest

from app.notifications import delivery
from app.notifications.email_transport import normalize_message_id
from app.notifications.services import NotificationService


def test_kyc_delivery_uses_stable_idempotency_key(monkeypatch):
    captured = {}

    def fake_notify(**kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(
        NotificationService, "notify_kyc_submitted", staticmethod(fake_notify)
    )

    delivery.deliver_kyc_submitted(user_id=7, kyc_record_id=42)

    assert captured["idempotency_key"] == "kyc-submitted:42"


def test_kyc_delivery_prefers_explicit_idempotency_key(monkeypatch):
    captured = {}

    def fake_notify(**kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(
        NotificationService, "notify_kyc_approved", staticmethod(fake_notify)
    )

    delivery.deliver_kyc_approved(
        user_id=7, kyc_record_id=42, idempotency_key="job-event-1"
    )

    assert captured["idempotency_key"] == "job-event-1"


def test_email_handler_sets_stable_message_id(monkeypatch):
    from app.notifications.channel_handlers.email import EmailHandler
    from app.notifications import email_transport

    captured = {}

    def fake_send(**kwargs):
        captured.update(kwargs)
        return "smtp"

    monkeypatch.setattr(email_transport, "send_smtp_email", fake_send)

    notification = SimpleNamespace(
        id=9,
        external_id="kyc-approved:42",
        subject="Subject",
        body="Body",
        context={},
        link=None,
        user_id=7,
        type="system_alert",
    )

    result = EmailHandler().deliver(notification, {"email": "user@example.com"})

    assert result["success"] is True
    expected = hashlib.sha256(
        b"kyc-approved:42\x00user@example.com"
    ).hexdigest()
    assert captured["message_id"] == f"<{expected}@pamoja.space>"


def test_message_id_strips_header_injection_and_wraps_once():
    assert normalize_message_id("abc\r\nBcc: evil@example.com") == (
        "<abcBcc:evil@example.com>"
    )
    assert normalize_message_id("<already@wrapped>") == "<already@wrapped>"
    assert normalize_message_id("  ") is None


def test_notification_model_has_unique_nullable_idempotency_index():
    from app.notifications.models import Notification

    index = next(
        item for item in Notification.__table__.indexes
        if item.name == "uq_notifications_idempotency_key"
    )
    assert index.unique is True
    assert [column.name for column in index.columns] == ["idempotency_key"]


def test_idempotency_digest_is_scoped_to_recipient():
    from app.notifications.services import _notification_idempotency_digest

    first = _notification_idempotency_digest(
        "same-event", user_id=101, email="one@example.com"
    )
    retry = _notification_idempotency_digest(
        "same-event", user_id=101, email="one@example.com"
    )
    other_recipient = _notification_idempotency_digest(
        "same-event", user_id=202, email="two@example.com"
    )

    assert first == retry
    assert first != other_recipient
    assert len(first) == 64


def test_notification_retry_reuses_row_and_only_retries_failed_channels(
    app, db_session, monkeypatch
):
    import uuid

    from app.identity.models.user import User
    from app.notifications.models import (
        Notification,
        NotificationChannel,
        NotificationModule,
        NotificationStatus,
        NotificationType,
    )
    from app.notifications.preferences import PreferenceService

    user = User(
        public_id=str(uuid.uuid4()),
        username=f"idem-{uuid.uuid4().hex[:10]}",
        email=f"idem-{uuid.uuid4().hex[:10]}@example.com",
        password_hash="test-hash",
        is_verified=True,
        is_active=True,
    )
    db_session.add(user)
    db_session.flush()

    class SuccessfulInAppHandler:
        def __init__(self):
            self.calls = 0

        def validate_recipient(self, recipient):
            return bool(recipient.get("user_id"))

        def deliver(self, notification, recipient):
            self.calls += 1
            return {"success": True, "response_code": 200}

    class RetryEmailHandler:
        def __init__(self):
            self.calls = 0

        def validate_recipient(self, recipient):
            return bool(recipient.get("email"))

        def deliver(self, notification, recipient):
            self.calls += 1
            if self.calls == 1:
                return {"success": False, "error_code": "temporary", "response_code": 503}
            return {"success": True, "external_id": "smtp-accepted", "response_code": 250}

    in_app = SuccessfulInAppHandler()
    email = RetryEmailHandler()

    monkeypatch.setattr(
        NotificationService,
        "_resolve_delivery_zone",
        lambda *args, **kwargs: ["in_app", "email"],
    )
    monkeypatch.setattr(
        PreferenceService,
        "is_allowed",
        staticmethod(lambda *args, **kwargs: True),
    )
    monkeypatch.setitem(NotificationService.HANDLERS, "in_app", in_app)
    monkeypatch.setitem(NotificationService.HANDLERS, "email", email)

    send_args = {
        "user_id": user.id,
        "notification_type": NotificationType.SYSTEM_ALERT,
        "title": "Idempotency test",
        "message": "One logical notification, retried safely.",
        "channels": ["in_app", "email"],
        "module": NotificationModule.SYSTEM,
        "idempotency_key": "test-event:retry-1",
    }

    first = NotificationService.send(**send_args)
    assert first is not None
    assert first.status == NotificationStatus.SENT
    assert in_app.calls == 1
    assert email.calls == 1

    # Reading the in-app item must not suppress a still-pending external retry.
    first.mark_read()
    db_session.commit()

    second = NotificationService.send(**send_args)
    assert second is not None
    assert second.id == first.id
    assert second.status == NotificationStatus.READ
    assert in_app.calls == 1  # already-successful channel was not sent twice
    assert email.calls == 2  # only the previously failed channel was retried
    assert Notification.query.filter_by(user_id=user.id).count() == 1

    third = NotificationService.send(**send_args)
    assert third is not None
    assert third.id == first.id
    assert third.status == NotificationStatus.READ
    assert in_app.calls == 1
    assert email.calls == 2  # completed retries are read-only replays


def test_idempotency_retry_adopts_preexisting_228_external_id_row(
    app, db_session, monkeypatch
):
    import uuid

    from app.identity.models.user import User
    from app.notifications.models import (
        Notification,
        NotificationChannel,
        NotificationModule,
        NotificationStatus,
        NotificationType,
    )
    from app.notifications.preferences import PreferenceService

    user = User(
        public_id=str(uuid.uuid4()),
        username=f"legacy-idem-{uuid.uuid4().hex[:10]}",
        email=f"legacy-idem-{uuid.uuid4().hex[:10]}@example.com",
        password_hash="test-hash",
        is_verified=True,
        is_active=True,
    )
    db_session.add(user)
    db_session.flush()

    legacy = Notification(
        user_id=user.id,
        email=user.email,
        type=NotificationType.SYSTEM_ALERT,
        module=NotificationModule.SYSTEM,
        channel=NotificationChannel.IN_APP,
        subject="Legacy idempotent notification",
        body="Created before the dedicated idempotency column.",
        status=NotificationStatus.DELIVERED,
        external_id="legacy-event-228",
    )
    db_session.add(legacy)
    db_session.commit()
    original_id = legacy.id

    monkeypatch.setattr(
        NotificationService,
        "_resolve_delivery_zone",
        lambda *args, **kwargs: ["in_app"],
    )
    monkeypatch.setattr(
        PreferenceService,
        "is_allowed",
        staticmethod(lambda *args, **kwargs: True),
    )

    result = NotificationService.send(
        user_id=user.id,
        notification_type=NotificationType.SYSTEM_ALERT,
        title="Legacy idempotent notification",
        message="Created before the dedicated idempotency column.",
        channels=["in_app"],
        module=NotificationModule.SYSTEM,
        idempotency_key="legacy-event-228",
    )

    assert result is not None
    assert result.id == original_id
    assert result.idempotency_key is not None
    assert Notification.query.filter_by(user_id=user.id).count() == 1
