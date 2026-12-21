import hashlib
import json
import re
from types import SimpleNamespace

import pytest


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.ttls = {}

    def set(self, key, value, *, ex, nx):
        if nx and key in self.values:
            return False
        self.values[key] = value
        self.ttls[key] = ex
        return True

    def eval(self, script, number_of_keys, key, expected_origin):
        assert number_of_keys == 1
        assert script.index("if payload.origin") < script.rindex("redis.call('DEL', KEYS[1])")
        value = self.values.get(key)
        if value is None:
            return None
        if json.loads(value).get("origin") != expected_origin:
            return None
        self.values.pop(key, None)
        self.ttls.pop(key, None)
        return value


def _native_context(client="user"):
    user = SimpleNamespace(
        id=101,
        public_id="native-user-a",
        is_active=True,
        is_deleted=False,
    )
    return user, {
        "user": user,
        "record": {
            "user_public_id": user.public_id,
            "client": client,
            "session_id": "native-device-session-a",
            "server_session_id": "native-server-session-a",
            "device_id": "native-device-a",
        },
    }


def test_handoff_path_rejects_external_and_ambiguous_destinations():
    from app.auth.mobile_web_handoff import validate_handoff_path

    for value in (
        "https://attacker.example/",
        "//attacker.example/",
        "/\\attacker.example/",
        "/tourism?next=https://attacker.example",
        "/tourism/../wallet",
        "/%2f%2fattacker.example",
    ):
        with pytest.raises(ValueError):
            validate_handoff_path(value)

    assert validate_handoff_path("/tourism") == "/tourism"
    assert validate_handoff_path("/account/settings#password") == "/account/settings#password"
    with pytest.raises(ValueError):
        validate_handoff_path("/account/settings#bad%anchor")


def test_trusted_handoff_origin_rejects_forged_host_in_deployed_environment(app):
    from app.auth.mobile_web_handoff import trusted_request_origin

    app.config["TESTING"] = False
    app.config["PUBLIC_BASE_URL"] = "https://www.pamoja.space"
    with app.test_request_context("/", base_url="https://attacker.example"):
        with pytest.raises(ValueError):
            trusted_request_origin()


def test_trusted_handoff_origin_fails_closed_when_public_origin_is_missing(app):
    from app.auth.mobile_web_handoff import trusted_request_origin

    app.config["TESTING"] = False
    app.config["APP_ENV"] = "prod"
    app.config["PUBLIC_BASE_URL"] = ""
    with app.test_request_context("/", base_url="https://www.pamoja.space"):
        with pytest.raises(RuntimeError):
            trusted_request_origin()


def test_issue_stores_only_hashed_code_and_never_native_credentials(monkeypatch):
    from app.auth import mobile_web_handoff

    user, context = _native_context()
    redis = FakeRedis()
    monkeypatch.setattr(mobile_web_handoff, "_redis", lambda: redis)
    monkeypatch.setattr(
        mobile_web_handoff.secrets,
        "token_urlsafe",
        lambda _length: "A" * 48,
    )

    code = mobile_web_handoff.issue_mobile_web_handoff(
        context,
        "/tourism",
        "https://www.pamoja.space/",
    )

    expected_key = mobile_web_handoff._HANDOFF_KEY_PREFIX + hashlib.sha256(
        code.encode("utf-8")
    ).hexdigest()
    assert code == "A" * 48
    assert list(redis.values) == [expected_key]
    assert redis.ttls[expected_key] == 60
    payload = json.loads(redis.values[expected_key])
    assert payload["user_public_id"] == user.public_id
    assert payload["client"] == "user"
    assert payload["next_path"] == "/tourism"
    assert payload["origin"] == "https://www.pamoja.space"
    assert "access_token" not in payload
    assert "refresh_token" not in payload
    assert code not in redis.values[expected_key]
    assert re.fullmatch(r"[A-Za-z0-9_-]{40,128}", code)


def test_issue_rejects_driver_context_and_invalid_destination(monkeypatch):
    from app.auth import mobile_web_handoff

    _user, context = _native_context()
    redis = FakeRedis()
    monkeypatch.setattr(mobile_web_handoff, "_redis", lambda: redis)

    context["record"]["client"] = "driver"
    with pytest.raises(ValueError):
        mobile_web_handoff.issue_mobile_web_handoff(
            context, "/tourism", "https://www.pamoja.space/"
        )

    context["record"]["client"] = "user"
    with pytest.raises(ValueError):
        mobile_web_handoff.issue_mobile_web_handoff(
            context, "https://attacker.example/", "https://www.pamoja.space/"
        )
    assert redis.values == {}


def test_wrong_origin_does_not_consume_code_and_matching_origin_is_single_use(monkeypatch):
    from app.auth import mobile_tokens, mobile_web_handoff

    user, context = _native_context()
    redis = FakeRedis()
    monkeypatch.setattr(mobile_web_handoff, "_redis", lambda: redis)
    monkeypatch.setattr(
        mobile_web_handoff.secrets,
        "token_urlsafe",
        lambda _length: "B" * 48,
    )
    code = mobile_web_handoff.issue_mobile_web_handoff(
        context, "/tourism", "https://www.pamoja.space/"
    )
    monkeypatch.setattr(
        mobile_tokens,
        "_resolve_record",
        lambda record: {
            "user": user,
            "record": record,
            "device_session": SimpleNamespace(user_id=user.id),
            "server_session": SimpleNamespace(user_id=user.public_id),
        },
    )

    assert mobile_web_handoff.consume_mobile_web_handoff(
        code, "https://evil.example/"
    ) is None
    grant = mobile_web_handoff.consume_mobile_web_handoff(
        code, "https://www.pamoja.space/"
    )
    assert grant["user"] is user
    assert mobile_web_handoff.consume_mobile_web_handoff(
        code, "https://www.pamoja.space/"
    ) is None


def test_consume_revalidates_native_session_and_returns_safe_destination(monkeypatch):
    from app.auth import mobile_tokens, mobile_web_handoff

    user, context = _native_context()
    redis = FakeRedis()
    monkeypatch.setattr(mobile_web_handoff, "_redis", lambda: redis)
    monkeypatch.setattr(
        mobile_web_handoff.secrets,
        "token_urlsafe",
        lambda _length: "C" * 48,
    )
    code = mobile_web_handoff.issue_mobile_web_handoff(
        context, "/tourism", "https://www.pamoja.space/"
    )
    resolved_record = {}

    def resolve(record):
        resolved_record.update(record)
        return {
            "user": user,
            "device_session": SimpleNamespace(user_id=user.id),
            "server_session": SimpleNamespace(user_id=user.public_id),
        }

    monkeypatch.setattr(mobile_tokens, "_resolve_record", resolve)
    grant = mobile_web_handoff.consume_mobile_web_handoff(
        code, "https://www.pamoja.space/"
    )

    assert grant["user"] is user
    assert grant["next_path"] == "/tourism"
    assert grant["native_session_fingerprint"] == hashlib.sha256(
        b"native-device-session-a"
    ).hexdigest()[:16]
    assert resolved_record == {
        "user_public_id": user.public_id,
        "session_id": "native-device-session-a",
        "server_session_id": "native-server-session-a",
        "client": "user",
        "device_id": "native-device-a",
    }


def test_revoked_native_session_cannot_redeem_handoff(monkeypatch):
    from app.auth import mobile_tokens, mobile_web_handoff

    _user, context = _native_context()
    redis = FakeRedis()
    monkeypatch.setattr(mobile_web_handoff, "_redis", lambda: redis)
    monkeypatch.setattr(
        mobile_web_handoff.secrets,
        "token_urlsafe",
        lambda _length: "D" * 48,
    )
    code = mobile_web_handoff.issue_mobile_web_handoff(
        context, "/tourism", "https://www.pamoja.space/"
    )
    monkeypatch.setattr(mobile_tokens, "_resolve_record", lambda _record: None)

    assert mobile_web_handoff.consume_mobile_web_handoff(
        code, "https://www.pamoja.space/"
    ) is None


def test_native_user_handoff_issues_code_from_bearer_user_context(client, monkeypatch):
    from app.auth import mobile_api, mobile_web_handoff

    user, context = _native_context()
    captured = {}

    def require_context(expected_client=None):
        captured["expected_client"] = expected_client
        return context, None

    def issue(context_arg, path_arg, origin_arg):
        captured.update(context=context_arg, path=path_arg, origin=origin_arg)
        return "H" * 48

    monkeypatch.setattr(mobile_api, "require_mobile_context", require_context)
    monkeypatch.setattr(
        mobile_web_handoff,
        "trusted_request_origin",
        lambda: "https://www.pamoja.space",
    )
    monkeypatch.setattr(mobile_web_handoff, "issue_mobile_web_handoff", issue)

    response = client.post(
        "/api/mobile/v1/auth/web-handoff",
        json={"next_path": "/tourism"},
        headers={"Authorization": "Bearer native-access-token"},
    )

    assert response.status_code == 200
    body = response.get_json()
    assert body["data"] == {"handoff_code": "H" * 48, "expires_in": 60}
    assert "access_token" not in response.get_data(as_text=True)
    assert "refresh_token" not in response.get_data(as_text=True)
    assert captured == {
        "expected_client": "user",
        "context": context,
        "path": "/tourism",
        "origin": "https://www.pamoja.space",
    }
    assert user is context["user"]
    assert response.headers["Cache-Control"] == "no-store"


def test_native_user_handoff_rejects_browser_cookie_without_bearer(client):
    response = client.post(
        "/api/mobile/v1/auth/web-handoff",
        json={"next_path": "/tourism"},
        headers={"Cookie": "session=browser-session"},
    )
    assert response.status_code == 401
    assert response.get_json()["code"] == "mobile_auth_required"


def _csrf_token(client):
    response = client.get("/auth/mobile-handoff")
    assert response.status_code == 200
    match = re.search(
        r'<meta name="csrf-token" content="([^"]+)"',
        response.get_data(as_text=True),
    )
    assert match
    return match.group(1)


def test_bad_handoff_does_not_change_existing_browser_session(client, monkeypatch):
    from app.auth import mobile_web_handoff

    csrf = _csrf_token(client)
    with client.session_transaction() as browser_session:
        browser_session["_user_id"] = "browser-user-b"
        browser_session["_fresh"] = True
        browser_session["current_context"] = "organisation-b"
        browser_session["current_org_id"] = "org-b"

    monkeypatch.setattr(
        mobile_web_handoff,
        "trusted_request_origin",
        lambda: "https://www.pamoja.space",
    )
    monkeypatch.setattr(
        mobile_web_handoff,
        "consume_mobile_web_handoff",
        lambda _code, _origin: None,
    )
    response = client.post(
        "/auth/mobile-handoff/exchange",
        json={"handoff_code": "E" * 48},
        headers={"X-CSRFToken": csrf},
    )

    assert response.status_code == 401
    with client.session_transaction() as browser_session:
        assert browser_session["_user_id"] == "browser-user-b"
        assert browser_session["current_context"] == "organisation-b"
        assert browser_session["current_org_id"] == "org-b"


def test_successful_handoff_rotates_session_and_establishes_nonfresh_user_login(
    app, client, monkeypatch
):
    from app.auth import mobile_web_handoff, routes
    from app.audit.comprehensive_audit import AuditService

    csrf = _csrf_token(client)
    with client.session_transaction() as browser_session:
        browser_session["_user_id"] = "browser-user-b"
        browser_session["_fresh"] = True
        browser_session["current_context"] = "organisation-b"
        browser_session["current_org_id"] = "org-b"
        browser_session["user_specific_state"] = "belongs-to-b"

    user_a = SimpleNamespace(
        id=101,
        public_id="native-user-a",
        is_active=True,
        is_authenticated=True,
        get_id=lambda: "native-user-a",
    )
    monkeypatch.setattr(
        mobile_web_handoff,
        "trusted_request_origin",
        lambda: "https://www.pamoja.space",
    )
    monkeypatch.setattr(
        mobile_web_handoff,
        "consume_mobile_web_handoff",
        lambda _code, _origin: {
            "user": user_a,
            "next_path": "/tourism",
            "native_session_fingerprint": "ab12cd34ef56ab78",
        },
    )
    monkeypatch.setattr(
        routes,
        "current_user",
        SimpleNamespace(is_authenticated=True, public_id="browser-user-b"),
    )
    monkeypatch.setattr(AuditService, "security", lambda **_kwargs: None)
    rotation = {}

    def fake_regenerate(_session_object):
        rotation["called"] = True

    monkeypatch.setattr(
        app.session_interface,
        "regenerate",
        fake_regenerate,
        raising=False,
    )
    response = client.post(
        "/auth/mobile-handoff/exchange",
        json={"handoff_code": "F" * 48},
        headers={"X-CSRFToken": csrf},
    )

    assert response.status_code == 200, response.get_data(as_text=True)
    assert response.get_json()["data"]["next_path"] == "/tourism"
    assert rotation.get("called") is True
    assert response.headers["Cache-Control"] == "no-store"

    with client.session_transaction() as browser_session:
        assert browser_session["_user_id"] == "native-user-a"
        assert browser_session["_fresh"] is False
        assert "current_context" not in browser_session
        assert "current_org_id" not in browser_session
        assert "user_specific_state" not in browser_session


def test_rotation_failure_restores_the_preexisting_browser_session(
    app, client, monkeypatch
):
    from app.auth import mobile_web_handoff

    csrf = _csrf_token(client)
    with client.session_transaction() as browser_session:
        browser_session["_user_id"] = "browser-user-b"
        browser_session["_fresh"] = True
        browser_session["current_context"] = "organisation-b"

    monkeypatch.setattr(
        mobile_web_handoff,
        "trusted_request_origin",
        lambda: "https://www.pamoja.space",
    )
    monkeypatch.setattr(
        mobile_web_handoff,
        "consume_mobile_web_handoff",
        lambda _code, _origin: {
            "user": SimpleNamespace(id=101, public_id="native-user-a", is_active=True),
            "next_path": "/tourism",
        },
    )
    original_sid = {}

    def broken_regenerate(session_object):
        original_sid["value"] = getattr(session_object, "sid", None)
        if hasattr(session_object, "sid"):
            session_object.sid = "partially-rotated-sid"
        session_object["partial_rotation"] = True
        raise RuntimeError("simulated SID rotation failure")

    monkeypatch.setattr(
        app.session_interface,
        "regenerate",
        broken_regenerate,
        raising=False,
    )
    response = client.post(
        "/auth/mobile-handoff/exchange",
        json={"handoff_code": "G" * 48},
        headers={"X-CSRFToken": csrf},
    )

    assert response.status_code == 503
    with client.session_transaction() as browser_session:
        assert browser_session["_user_id"] == "browser-user-b"
        # Flask-Login session protection can mark a request non-fresh before
        # the view runs; the handoff failure must preserve identity and context.
        assert browser_session["current_context"] == "organisation-b"
        assert "partial_rotation" not in browser_session
        if original_sid["value"] is not None:
            assert browser_session.sid == original_sid["value"]


def test_web_handoff_exchange_routes_are_registered(app):
    rules = {rule.rule for rule in app.url_map.iter_rules()}
    assert "/auth/mobile-handoff" in rules
    assert "/auth/mobile-handoff/exchange" in rules
    assert "/api/mobile/v1/auth/web-handoff" in rules
