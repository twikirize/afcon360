"""One-time native User -> Pamoja browser session handoff grants.

Native access and refresh credentials never leave the native API client. The
browser receives only a random, single-use capability; Redis stores its digest
as the lookup key and the capability expires after one minute.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
from datetime import datetime, timezone
from urllib.parse import urlsplit

from flask import current_app, request

HANDOFF_TTL_SECONDS = 60
_HANDOFF_KEY_PREFIX = "afcon360:auth:web-handoff:"


def _redis():
    from app.auth.mobile_tokens import _redis as mobile_redis

    return mobile_redis()


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _handoff_key(code: str) -> str:
    return _HANDOFF_KEY_PREFIX + _digest(code)


def validate_handoff_path(value: object) -> str:
    """Accept a normalized same-origin path and an optional safe in-page anchor."""
    if not isinstance(value, str) or not value or len(value) > 1024:
        raise ValueError("A valid Pamoja website path is required.")
    if (
        not value.startswith("/")
        or value.startswith("//")
        or "\\" in value
        or "%" in value
        or "?" in value
        or any(ord(char) < 0x20 or ord(char) == 0x7F for char in value)
    ):
        raise ValueError("Only a local Pamoja website path is allowed.")

    parsed = urlsplit(value)
    if (
        parsed.scheme
        or parsed.netloc
        or parsed.query
        or parsed.path.startswith("//")
        or parsed.path != value.split("#", 1)[0]
        or any(segment in {".", ".."} for segment in parsed.path.split("/"))
        or (parsed.fragment and not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", parsed.fragment))
    ):
        raise ValueError("Only a normalized local Pamoja website path is allowed.")
    return value

def normalize_handoff_origin(value: object) -> str:
    """Normalize a scheme + authority, rejecting credentials and URL suffixes."""
    if not isinstance(value, str) or not value or len(value) > 512:
        raise ValueError("A valid Pamoja website origin is required.")
    parsed = urlsplit(value)
    if (
        parsed.scheme.lower() not in {"https", "http"}
        or not parsed.netloc
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("A valid Pamoja website origin is required.")
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def trusted_request_origin() -> str:
    """Return the configured public origin and reject an untrusted Host header.

    PUBLIC_BASE_URL is the authority for deployed environments. Falling back
    to request.host_url in production would allow a forged Host header to bind
    a grant to an attacker-controlled origin. Tests may use their isolated
    request host; local developers can set PUBLIC_BASE_URL to their preview
    origin to exercise the complete browser flow.
    """
    configured = str(current_app.config.get("PUBLIC_BASE_URL") or "").strip()
    request_origin = normalize_handoff_origin(request.host_url)
    if configured:
        configured_origin = normalize_handoff_origin(configured)
        if request_origin != configured_origin:
            raise ValueError("The request host is not the configured Pamoja website origin.")
        return configured_origin

    if current_app.testing:
        return request_origin

    raise RuntimeError(
        "PUBLIC_BASE_URL must be configured before native website handoff is enabled."
    )


def issue_mobile_web_handoff(context: dict, next_path: object, origin: object) -> str:
    """Issue a one-time grant for a currently authenticated native User session."""
    path = validate_handoff_path(next_path)
    expected_origin = normalize_handoff_origin(origin)
    if not isinstance(context, dict):
        raise ValueError("A valid native User session is required.")

    user = context.get("user")
    record = context.get("record")
    if not isinstance(record, dict):
        raise ValueError("A valid native User session is required.")
    if (
        user is None
        or not getattr(user, "public_id", None)
        or not getattr(user, "is_active", True)
        or getattr(user, "is_deleted", False)
        or record.get("client") != "user"
    ):
        raise ValueError("A valid native User session is required.")

    session_id = str(record.get("session_id") or "")
    server_session_id = str(record.get("server_session_id") or "")
    device_id = str(record.get("device_id") or "")
    if not all((session_id, server_session_id, device_id)):
        raise ValueError("A valid native User session is required.")

    payload = {
        "user_public_id": str(user.public_id),
        "client": "user",
        "session_id": session_id,
        "server_session_id": server_session_id,
        "device_id": device_id,
        "next_path": path,
        "origin": expected_origin,
        "issued_at": int(datetime.now(timezone.utc).timestamp()),
    }
    serialized = json.dumps(payload, separators=(",", ":"))
    redis = _redis()

    # A random collision must never replace another live capability.
    for _ in range(3):
        code = secrets.token_urlsafe(32)
        if redis.set(_handoff_key(code), serialized, ex=HANDOFF_TTL_SECONDS, nx=True):
            return code
    raise RuntimeError("Could not allocate a unique website handoff capability.")


def consume_mobile_web_handoff(code: object, origin: object) -> dict | None:
    """Atomically consume an origin-bound code and revalidate its native session."""
    if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{40,128}", code):
        return None
    try:
        expected_origin = normalize_handoff_origin(origin)
    except ValueError:
        return None

    # Origin validation and GET+DEL are one Redis operation. A wrong-origin
    # attempt cannot burn a valid grant; concurrent valid redemptions remain
    # single-use. Redis unavailability raises and fails closed at the route.
    consume_script = """
    local value = redis.call('GET', KEYS[1])
    if not value then return nil end
    local ok, payload = pcall(cjson.decode, value)
    if not ok or type(payload) ~= 'table' then
      redis.call('DEL', KEYS[1])
      return nil
    end
    if payload.origin ~= ARGV[1] then return nil end
    redis.call('DEL', KEYS[1])
    return value
    """
    raw = _redis().eval(consume_script, 1, _handoff_key(code), expected_origin)
    if raw is None:
        return None
    if isinstance(raw, bytes):
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError:
            return None
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(payload, dict) or payload.get("client") != "user":
        return None

    try:
        next_path = validate_handoff_path(payload.get("next_path"))
    except ValueError:
        return None

    issued_at = payload.get("issued_at")
    if isinstance(issued_at, bool) or not isinstance(issued_at, int):
        return None
    age = int(datetime.now(timezone.utc).timestamp()) - issued_at
    if age < 0 or age > HANDOFF_TTL_SECONDS:
        return None

    user_public_id = str(payload.get("user_public_id") or "")
    session_id = str(payload.get("session_id") or "")
    server_session_id = str(payload.get("server_session_id") or "")
    device_id = str(payload.get("device_id") or "")
    if not all((user_public_id, session_id, server_session_id, device_id)):
        return None

    # Reuse the canonical native token resolver: it checks the Redis
    # revocation marker, Identity device session, Auth server session and user.
    from app.auth.mobile_tokens import _resolve_record

    resolved = _resolve_record({
        "user_public_id": user_public_id,
        "session_id": session_id,
        "server_session_id": server_session_id,
        "client": "user",
        "device_id": device_id,
    })
    if not isinstance(resolved, dict):
        return None

    user = resolved.get("user")
    server_session = resolved.get("server_session")
    if (
        user is None
        or str(getattr(user, "public_id", "")) != user_public_id
        or not getattr(user, "is_active", True)
        or getattr(user, "is_deleted", False)
        or server_session is None
        or str(getattr(server_session, "user_id", "")) != user_public_id
    ):
        return None

    return {
        "user": user,
        "next_path": next_path,
        "native_session_fingerprint": _digest(session_id)[:16],
    }
