from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from types import SimpleNamespace
import uuid

import redis

from app.auth import mobile_tokens, mobile_web_handoff


def _redis_client():
    url = os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:6379/15")
    client = redis.Redis.from_url(url, decode_responses=False)
    client.ping()
    return client


def _native_context():
    suffix = uuid.uuid4().hex
    user = SimpleNamespace(
        id=101,
        public_id="web-handoff-redis-user-" + suffix,
        is_active=True,
        is_deleted=False,
    )
    return user, {
        "user": user,
        "record": {
            "user_public_id": user.public_id,
            "client": "user",
            "session_id": "web-handoff-redis-device-" + suffix,
            "server_session_id": "web-handoff-redis-server-" + suffix,
            "device_id": "web-handoff-redis-device-id-" + suffix,
        },
    }


def _resolved(user):
    return {
        "user": user,
        "server_session": SimpleNamespace(user_id=user.public_id),
    }


def test_web_handoff_redis_wrong_origin_preserves_code_and_valid_redemption_consumes_once(monkeypatch):
    client = _redis_client()
    user, context = _native_context()
    monkeypatch.setattr(mobile_web_handoff, "_redis", lambda: client)
    monkeypatch.setattr(
        mobile_tokens,
        "_resolve_record",
        lambda _record: _resolved(user),
    )
    code = mobile_web_handoff.issue_mobile_web_handoff(
        context,
        "/account/settings#password",
        "https://www.pamoja.space",
    )
    key = mobile_web_handoff._handoff_key(code)

    try:
        raw = client.get(key)
        assert raw is not None
        payload = json.loads(raw)
        assert payload["user_public_id"] == user.public_id
        assert payload["origin"] == "https://www.pamoja.space"
        assert payload["next_path"] == "/account/settings#password"
        assert code not in raw.decode("utf-8")
        assert 0 < client.ttl(key) <= mobile_web_handoff.HANDOFF_TTL_SECONDS

        # An origin mismatch must not burn the valid capability.
        assert mobile_web_handoff.consume_mobile_web_handoff(
            code,
            "https://attacker.example",
        ) is None
        assert client.exists(key) == 1

        grant = mobile_web_handoff.consume_mobile_web_handoff(
            code,
            "https://www.pamoja.space",
        )
        assert grant["user"] is user
        assert grant["next_path"] == "/account/settings#password"
        assert client.exists(key) == 0
        assert mobile_web_handoff.consume_mobile_web_handoff(
            code,
            "https://www.pamoja.space",
        ) is None
    finally:
        client.delete(key)
        client.close()


def test_web_handoff_redis_concurrent_redemption_has_exactly_one_winner(monkeypatch):
    client = _redis_client()
    user, context = _native_context()
    monkeypatch.setattr(mobile_web_handoff, "_redis", lambda: client)
    monkeypatch.setattr(
        mobile_tokens,
        "_resolve_record",
        lambda _record: _resolved(user),
    )
    code = mobile_web_handoff.issue_mobile_web_handoff(
        context,
        "/tourism",
        "https://www.pamoja.space",
    )
    key = mobile_web_handoff._handoff_key(code)

    try:
        def redeem(_index):
            return mobile_web_handoff.consume_mobile_web_handoff(
                code,
                "https://www.pamoja.space",
            )

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(redeem, range(8)))

        winners = [result for result in results if result is not None]
        assert len(winners) == 1
        assert winners[0]["user"] is user
        assert winners[0]["next_path"] == "/tourism"
        assert client.exists(key) == 0
    finally:
        client.delete(key)
        client.close()
