from datetime import datetime, timezone
from types import SimpleNamespace


def test_confirm_password_reset_clears_failed_login_lockout(monkeypatch):
    """A successful password reset must restore login access to the account."""
    from app.auth import services

    public_id = "password-reset-lockout-user"
    user = SimpleNamespace(
        public_id=public_id,
        password_reset_at=None,
        failed_logins=5,
        locked_until=datetime(2026, 12, 11, tzinfo=timezone.utc),
    )
    changed = {}
    user.set_password = lambda password: changed.update(password=password)

    class _Query:
        def filter_by(self, **filters):
            assert filters == {"public_id": public_id}
            return SimpleNamespace(first=lambda: user)

    monkeypatch.setattr(
        services, "User", SimpleNamespace(query=_Query())
    )
    monkeypatch.setattr(
        services, "verify_reset_token",
        lambda token, max_age: {"uid": public_id, "iat": 1},
    )
    monkeypatch.setattr(
        services, "revoke_all_sessions_for_user",
        lambda uid: changed.update(revoked_for=uid),
    )
    monkeypatch.setattr(
        services, "_emit",
        lambda event, payload: changed.update(event=event),
    )
    monkeypatch.setattr(
        services, "db",
        SimpleNamespace(session=SimpleNamespace(commit=lambda: changed.update(committed=True))),
    )

    assert services.confirm_password_reset("valid-reset-token", "NewStrong#2026") is True
    assert changed["password"] == "NewStrong#2026"
    assert changed["revoked_for"] == public_id
    assert changed["committed"] is True
    assert user.failed_logins == 0
    assert user.locked_until is None
    assert isinstance(user.password_reset_at, datetime)
