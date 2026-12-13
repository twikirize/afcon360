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
