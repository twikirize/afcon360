"""A rejected native sign-in must say why, the way the website's flash does.

The mobile API used to answer every rejection with one sentence ("Invalid
username/email or password, or the account is temporarily unavailable."), so a
rider could not tell a typo from a lockout and kept retrying until the account
locked — visible as the 401 -> 401 -> 423 run in the 2026-12-01 sign-in logs.
These cases pin the native wording to app/auth/routes.py, which is what the
website already shows.
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from limits import parse

LOGIN = "/api/mobile/v1/auth/login"


@pytest.fixture
def results():
    # Imported lazily like every other mobile API test: app.auth.tokens refuses
    # to import until the app fixtures have applied the test environment.
    from app.auth.services import AuthResult

    return AuthResult


def _authenticate(monkeypatch, result, payload):
    """Stand in for the real credential check so no account is touched."""

    def fake_authenticate(**kwargs):
        return result, payload

    monkeypatch.setattr("app.auth.services.authenticate_user", fake_authenticate)


def _post(client):
    return client.post(
        LOGIN,
        json={
            "identifier": "rider@example.com",
            "password": "WrongPassword1!",
            "client": "user",
            "device_id": "test-device-6f1c2a9b",
        },
    )


def _user(failed_logins=0, locked_until=None):
    return SimpleNamespace(failed_logins=failed_logins, locked_until=locked_until, public_id="rider-public-id")


def test_wrong_password_reports_attempts_remaining(client, monkeypatch, results):
    _authenticate(monkeypatch, results.INVALID_CREDENTIALS, {"user": _user(failed_logins=2), "user_id": "u"})

    response = _post(client)

    assert response.status_code == 401
    body = response.get_json()
    assert body["success"] is False
    assert body["code"] == "invalid_credentials"
    assert body["message"] == "Invalid username or password. 3 attempt(s) remaining before lockout."


def test_last_allowed_attempt_announces_the_lockout(client, monkeypatch, results):
    _authenticate(monkeypatch, results.INVALID_CREDENTIALS, {"user": _user(failed_logins=5), "user_id": "u"})

    response = _post(client)

    assert response.status_code == 401
    assert response.get_json()["message"] == "Invalid username or password. Account will be locked."


def test_locked_account_is_told_how_long_to_wait(client, monkeypatch, results):
    locked_until = datetime.now(timezone.utc) + timedelta(minutes=10)
    _authenticate(monkeypatch, results.LOCKED, {"user": _user(locked_until=locked_until), "user_id": "u"})

    response = _post(client)

    assert response.status_code == 423
    body = response.get_json()
    assert body["code"] == "account_locked"
    assert body["message"] == "Account locked due to too many failed attempts. Try again in 10 minute(s)."


def test_locked_account_without_a_deadline_says_try_later(client, monkeypatch, results):
    _authenticate(monkeypatch, results.LOCKED, {"user": _user(locked_until=None), "user_id": "u"})

    response = _post(client)

    assert response.status_code == 423
    assert response.get_json()["message"] == "Account locked due to too many failed attempts. Try again later."


def test_naive_locked_until_is_read_as_utc(client, monkeypatch, results):
    # The column is naive in UTC; a naive comparison would raise instead of answering.
    locked_until = (datetime.now(timezone.utc) + timedelta(minutes=10)).replace(tzinfo=None)
    _authenticate(monkeypatch, results.LOCKED, {"user": _user(locked_until=locked_until), "user_id": "u"})

    response = _post(client)

    assert response.status_code == 423
    assert "Try again in 10 minute(s)." in response.get_json()["message"]


def test_unknown_identifier_gets_the_plain_sentence(client, monkeypatch, results):
    _authenticate(monkeypatch, results.NOT_FOUND, None)

    response = _post(client)

    assert response.status_code == 401
    assert response.get_json()["message"] == "Invalid username or password."


def test_deactivated_account_is_told_to_contact_support(client, monkeypatch, results):
    _authenticate(monkeypatch, results.INACTIVE, None)

    response = _post(client)

    assert response.status_code == 403
    body = response.get_json()
    assert body["code"] == "account_inactive"
    assert body["message"] == "This account has been deactivated. Please contact support."


def test_success_without_a_user_payload_is_reported_as_unavailable(client, monkeypatch, results):
    _authenticate(monkeypatch, results.SUCCESS, None)

    response = _post(client)

    assert response.status_code == 503
    assert response.get_json()["message"] == "Sign-in is temporarily unavailable. Try again."


def test_rate_limit_breach_carries_a_message_the_app_can_show(client, monkeypatch):
    """The app-wide 429 handler has no message; this blueprint's must have one."""
    from flask_limiter.errors import RateLimitExceeded

    def raise_limit(**kwargs):
        # Shaped like flask_limiter's RuntimeLimit: the exception reads
        # .error_message and .limit, and the handler reads .limit.get_expiry().
        raise RateLimitExceeded(SimpleNamespace(limit=parse("5 per minute"), error_message=None))

    monkeypatch.setattr("app.auth.services.authenticate_user", raise_limit)

    response = _post(client)

    assert response.status_code == 429
    body = response.get_json()
    assert body["code"] == "rate_limited"
    assert body["message"].startswith("Too many attempts right now. Try again in ")
    assert response.headers["Retry-After"] == "60"
