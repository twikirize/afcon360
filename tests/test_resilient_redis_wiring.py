"""Unit contracts for Redis outage fallbacks and durable job callables."""

import logging
import time
from datetime import timedelta
from decimal import Decimal

from unittest.mock import MagicMock

import pytest
import redis
from flask import Flask
from flask_caching.backends.simplecache import SimpleCache
from flask_session.redis import RedisSessionInterface
from redis.exceptions import ResponseError

from app.utils.async_fallback import _fallback_slots, _run_in_thread
from app.utils.durable_jobs import callable_path, resolve_callable
from app.utils.resilient_cache import FallbackRedisCache
from app.utils.resilient_sessions import ResilientRedisSessionInterface
from app.utils.resilient_socketio import ResilientRedisManager

pytestmark = pytest.mark.no_database


class _BrokenRedis:
    default_timeout = 60

    def get(self, *args, **kwargs):
        raise RuntimeError("redis down")

    def set(self, *args, **kwargs):
        raise RuntimeError("redis down")

    def add(self, *args, **kwargs):
        raise RuntimeError("redis down")

    def delete(self, *args, **kwargs):
        raise RuntimeError("redis down")

    def has(self, *args, **kwargs):
        raise RuntimeError("redis down")

    def get_many(self, *args, **kwargs):
        raise RuntimeError("redis down")

    def set_many(self, *args, **kwargs):
        raise RuntimeError("redis down")

    def delete_many(self, *args, **kwargs):
        raise RuntimeError("redis down")

    def clear(self):
        raise RuntimeError("redis down")

    def inc(self, *args, **kwargs):
        raise RuntimeError("redis down")


def test_fallback_cache_serves_local_values_when_redis_fails():
    from flask_caching.backends.simplecache import SimpleCache

    cache = FallbackRedisCache(_BrokenRedis(), SimpleCache())

    assert cache.set("key", "value") is True
    assert cache.get("key") == "value"
    assert cache.has("key") is True

    cache.delete("key")
    assert cache.get("key") is None


def test_session_interface_uses_filesystem_when_redis_fails(monkeypatch, tmp_path):
    def fail(self, *args, **kwargs):
        raise RuntimeError("redis down")

    monkeypatch.setattr(RedisSessionInterface, "_upsert_session", fail)
    monkeypatch.setattr(RedisSessionInterface, "_retrieve_session_data", fail)

    app = Flask(__name__)
    app.secret_key = "test"
    app.config["SESSION_PERMANENT"] = True

    interface = ResilientRedisSessionInterface(
        app,
        client=redis.Redis(host="127.0.0.1", port=1, socket_connect_timeout=0.01),
        cache_dir=str(tmp_path),
    )
    session = interface.session_class({"user_id": 7}, sid="sid1")

    interface._upsert_session(timedelta(hours=1), session, "session:sid1")
    assert interface._retrieve_session_data("session:sid1") == {"user_id": 7}

    interface._delete_session("session:sid1")
    assert interface._retrieve_session_data("session:sid1") is None


def test_job_callable_path_must_be_importable_and_app_scoped():
    from app.notifications.delivery import deliver_kyc_submitted

    assert callable_path(deliver_kyc_submitted).startswith("app.")
    assert resolve_callable(callable_path(deliver_kyc_submitted)) is deliver_kyc_submitted

    with pytest.raises(ValueError):
        resolve_callable("os:system")

    def local_helper():
        return None

    with pytest.raises(ValueError):
        callable_path(local_helper)


def test_bounded_thread_fallback_rejects_saturation():
    class App:
        def app_context(self):
            return self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    acquired = [_fallback_slots.acquire(blocking=False) for _ in range(4)]
    try:
        assert all(acquired)
        assert _run_in_thread(lambda: None, App()) is False
    finally:
        for _ in range(4):
            _fallback_slots.release()


def test_socketio_manager_drops_broadcasts_fast_and_logs_once(caplog):
    manager = ResilientRedisManager("redis://127.0.0.1:1/0")

    started = time.monotonic()
    with caplog.at_level(logging.WARNING):
        for index in range(10):
            assert manager._publish({"index": index}) is None
    elapsed = time.monotonic() - started

    assert elapsed < 2.0
    assert manager._available() is False
    assert sum("Socket.IO Redis unavailable" in record.message for record in caplog.records) == 1


def test_fallback_cache_oom_write_keeps_reads_on_redis():
    primary = MagicMock()
    primary.default_timeout = 300
    primary.set.side_effect = ResponseError(
        "OOM command not allowed when used memory > 'maxmemory'."
    )
    primary.get.return_value = b"cached-from-redis"

    fallback = SimpleCache(threshold=100, default_timeout=300)
    cache = FallbackRedisCache(primary, fallback, circuit_seconds=15.0)

    assert cache.set("ride:123", b"local-value") is True
    assert fallback.get("ride:123") == b"local-value"

    assert cache._available() is True
    assert cache.get("existing:key") == b"cached-from-redis"
    primary.get.assert_called_once_with("existing:key")


def test_compose_web_starts_without_healthy_redis_dependency():
    import yaml
    from pathlib import Path

    compose_path = Path(__file__).resolve().parents[1] / "docker-compose.yml"
    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))

    web_dependencies = compose["services"]["web"]["depends_on"]
    assert web_dependencies == {"db": {"condition": "service_healthy"}}

    # Celery execution still uses the Redis broker and remains gated on it.
    for service_name in ("celery", "celery-beat"):
        assert compose["services"][service_name]["depends_on"]["redis"] == {
            "condition": "service_healthy"
        }

    # The deployed production override must not silently restore eviction of
    # session, rate-limit, or Celery state when the cache reaches maxmemory.
    production_path = (
        Path(__file__).resolve().parents[1]
        / ".codebuddy"
        / "docker-compose.prod.yml"
    )
    production = yaml.safe_load(production_path.read_text(encoding="utf-8-sig"))
    redis_command = production["services"]["redis"]["command"]
    assert "--maxmemory-policy noeviction" in redis_command
    assert "--maxmemory-policy allkeys-lru" not in redis_command


def test_auth_stores_use_the_short_timeout_redis_client(monkeypatch):
    from types import SimpleNamespace
    import app.extensions as extensions
    from app.auth import mobile_tokens, otp_store

    fast_client = object()
    monkeypatch.setattr(
        extensions,
        "redis_client",
        SimpleNamespace(optional_cache_client=fast_client),
    )

    assert otp_store._redis() is fast_client
    assert mobile_tokens._redis() is fast_client


def test_deployed_otp_storage_fails_closed_without_shared_redis(monkeypatch):
    from app.auth import otp_store

    app = Flask(__name__)
    app.config["REDIS_REQUIRED"] = True
    otp_store.reset_memory_store()
    monkeypatch.setattr(otp_store, "_redis", lambda: None)

    with app.app_context():
        assert otp_store.store_set("otp:unit:login", "hashed", ttl=60) is False
        assert otp_store.store_set_if_absent("otp:unit:login", "hashed", ttl=60) is False
        assert otp_store.store_get("otp:unit:login") is None
        assert otp_store.store_delete("otp:unit:login") is False
        assert otp_store.store_expire("otp:unit:login", 60) is False
        assert otp_store.store_compare_and_delete("otp:unit:login", "hashed") is False

        with pytest.raises(RuntimeError, match="Required Redis"):
            otp_store.store_incr("otp:unit:failures", ttl=60)
        with pytest.raises(RuntimeError, match="Required Redis"):
            otp_store.store_ttl("otp:unit:login")


def test_deployed_otp_helpers_fail_closed_when_connected_redis_errors(monkeypatch):
    from app.auth import otp_store

    class BrokenRedis:
        def set(self, *args, **kwargs):
            raise RuntimeError("connection refused")

        def get(self, *args, **kwargs):
            raise RuntimeError("connection refused")

        def delete(self, *args, **kwargs):
            raise RuntimeError("connection refused")

        def expire(self, *args, **kwargs):
            raise RuntimeError("connection refused")

        def ttl(self, *args, **kwargs):
            raise RuntimeError("connection refused")

        def eval(self, *args, **kwargs):
            raise RuntimeError("connection refused")

        def pipeline(self, *args, **kwargs):
            return self

        def incr(self, *args, **kwargs):
            raise RuntimeError("connection refused")

        def execute(self):
            raise RuntimeError("connection refused")

    app = Flask(__name__)
    app.config["REDIS_REQUIRED"] = True
    otp_store.reset_memory_store()
    monkeypatch.setattr(otp_store, "_redis", lambda: BrokenRedis())

    with app.app_context():
        assert otp_store.store_set("otp:unit:login", "hashed", ttl=60) is False
        assert otp_store.store_set_if_absent("otp:unit:login", "hashed", ttl=60) is False
        assert otp_store.store_get("otp:unit:login") is None
        assert otp_store.store_delete("otp:unit:login") is False
        assert otp_store.store_expire("otp:unit:login", 60) is False
        assert otp_store.store_compare_and_delete("otp:unit:login", "hashed") is False

        with pytest.raises(RuntimeError, match="Required Redis"):
            otp_store.store_incr("otp:unit:failures", ttl=60)
        with pytest.raises(RuntimeError, match="Required Redis"):
            otp_store.store_ttl("otp:unit:login")


def test_singleflight_computes_when_initial_redis_read_fails(monkeypatch):
    from app.utils import singleflight

    class BrokenRedis:
        def get(self, *args, **kwargs):
            raise RuntimeError("redis connection refused")

    calls = []
    monkeypatch.setattr(singleflight, "redis_client", BrokenRedis())

    result = singleflight.singleflight_json(
        "availability:nearby",
        lambda: calls.append("computed") or {"drivers": []},
        ttl=30,
    )

    assert result == {"drivers": []}
    assert calls == ["computed"]


def test_singleflight_computes_once_when_lock_or_cache_write_fails(monkeypatch):
    from app.utils import singleflight

    class BrokenLock:
        def acquire(self, *args, **kwargs):
            raise RuntimeError("redis connection refused")

    class RedisWithBrokenLock:
        def get(self, *args, **kwargs):
            return None

        def lock(self, *args, **kwargs):
            return BrokenLock()

    calls = []
    monkeypatch.setattr(singleflight, "redis_client", RedisWithBrokenLock())
    result = singleflight.singleflight_json(
        "availability:nearby",
        lambda: calls.append("computed") or {"drivers": [1]},
        ttl=30,
    )
    assert result == {"drivers": [1]}
    assert calls == ["computed"]

    class BrokenWriteLock:
        def acquire(self, *args, **kwargs):
            return True

        def release(self):
            return None

    class RedisWithBrokenWrite:
        def __init__(self):
            self.reads = 0

        def get(self, *args, **kwargs):
            self.reads += 1
            return None

        def lock(self, *args, **kwargs):
            return BrokenWriteLock()

        def setex(self, *args, **kwargs):
            raise RuntimeError("redis connection refused")

    calls.clear()
    monkeypatch.setattr(singleflight, "redis_client", RedisWithBrokenWrite())
    result = singleflight.singleflight_json(
        "availability:nearby",
        lambda: calls.append("computed") or {"drivers": [2]},
        ttl=30,
    )
    assert result == {"drivers": [2]}
    assert calls == ["computed"]


def test_event_sale_guard_fails_closed_on_redis_outage(monkeypatch):
    from app.events import sale_guard

    class BrokenRedis:
        def get(self, *args, **kwargs):
            raise RuntimeError("redis connection refused")

        def setex(self, *args, **kwargs):
            raise RuntimeError("redis connection refused")

        def delete(self, *args, **kwargs):
            raise RuntimeError("redis connection refused")

    app = Flask(__name__)
    monkeypatch.setattr(sale_guard, "redis_client", BrokenRedis())

    with app.app_context():
        assert sale_guard.global_sale_mode() == "closed"
        assert sale_guard.event_sale_mode(123) == "closed"
        with pytest.raises(RuntimeError, match="Redis is unavailable"):
            sale_guard.set_event_sale_mode(123, "open")


def test_wallet_intents_use_fast_redis_and_atomic_single_consumer(monkeypatch):
    from types import SimpleNamespace
    from app.wallet.services import deposit_intent, withdrawal_intent

    class FakeRedis:
        def __init__(self):
            self.values = {}
            self.eval_calls = 0

        def setex(self, key, ttl, value):
            self.values[key] = value
            return True

        def get(self, key):
            return self.values.get(key)

        def eval(self, script, numkeys, key):
            self.eval_calls += 1
            assert numkeys == 1
            assert "redis.call('DEL', KEYS[1])" in script
            return self.values.pop(key, None)

    fast_client = FakeRedis()
    redis_wrapper = SimpleNamespace(optional_cache_client=fast_client)
    monkeypatch.setattr(deposit_intent, "redis_client", redis_wrapper)
    monkeypatch.setattr(withdrawal_intent, "redis_client", redis_wrapper)

    deposit_intent.save_deposit_intent("DEP-atomic", {"user_id": 7})
    assert deposit_intent.get_deposit_intent("DEP-atomic") == {"user_id": 7}
    assert deposit_intent.consume_deposit_intent("DEP-atomic") == {"user_id": 7}
    assert deposit_intent.consume_deposit_intent("DEP-atomic") is None

    withdrawal_intent.save_withdrawal_intent("WDR-atomic", {"user_id": 7})
    assert withdrawal_intent.get_withdrawal_intent("WDR-atomic") == {"user_id": 7}
    assert withdrawal_intent.consume_withdrawal_intent("WDR-atomic") == {"user_id": 7}
    assert withdrawal_intent.consume_withdrawal_intent("WDR-atomic") is None
    assert fast_client.eval_calls == 4


def test_deposit_intent_can_be_resolved_by_provider_callback_reference(monkeypatch):
    from types import SimpleNamespace
    from app.wallet.services import deposit_intent

    class FakeRedis:
        def __init__(self):
            self.values = {}

        def setex(self, key, ttl, value):
            self.values[key] = value

        def get(self, key):
            return self.values.get(key)

    fast_client = FakeRedis()
    monkeypatch.setattr(
        deposit_intent,
        "redis_client",
        SimpleNamespace(optional_cache_client=fast_client),
    )

    intent = {
        "reference": "DEP-public-reference",
        "provider_reference": "MTN-provider-checkout",
        "user_id": 7,
        "status": "pending",
    }
    deposit_intent.save_deposit_intent("DEP-public-reference", intent)

    resolved = deposit_intent.get_deposit_intent_by_provider_reference(
        "MTN-provider-checkout"
    )
    assert resolved == intent


def test_wallet_intents_fail_closed_without_shared_redis(monkeypatch):
    from types import SimpleNamespace
    from app.wallet.services import deposit_intent, withdrawal_intent

    redis_wrapper = SimpleNamespace(optional_cache_client=None)
    monkeypatch.setattr(deposit_intent, "redis_client", redis_wrapper)
    monkeypatch.setattr(withdrawal_intent, "redis_client", redis_wrapper)

    with pytest.raises(RuntimeError, match="Shared Redis"):
        deposit_intent.save_deposit_intent("DEP-no-redis", {"user_id": 7})
    with pytest.raises(RuntimeError, match="Shared Redis"):
        withdrawal_intent.save_withdrawal_intent("WDR-no-redis", {"user_id": 7})


def test_mobile_money_persists_intent_before_provider_push(monkeypatch):
    from app.audit.comprehensive_audit import AuditService
    from app.wallet.payments.mobile_money import MobileMoneyService
    from app.wallet.services import deposit_intent

    app = Flask(__name__)
    sequence = []
    stored = {}

    class Wallet:
        def get_balance(self, user_id):
            return {"balance_home": "0"}

    service = MobileMoneyService("mtn", "UG")
    service.wallet_service = Wallet()

    def save_intent(reference, data, ttl=deposit_intent.INTENT_TTL_SECONDS):
        sequence.append("intent")
        stored.update(data)
        stored["reference"] = reference

    def provider_push(amount, phone_number, provider_reference):
        sequence.append("provider")
        assert stored["reference"] == provider_reference
        return {"success": True, "reference": "provider-transaction-1"}

    monkeypatch.setattr(deposit_intent, "save_deposit_intent", save_intent)
    monkeypatch.setattr(AuditService, "financial", staticmethod(lambda **kwargs: None))
    monkeypatch.setattr(service, "_mtn_uganda_deposit", provider_push)

    with app.test_request_context("/wallet/deposit"):
        result = service.initiate_deposit(
            user_id=7,
            account_id="account-7",
            amount=Decimal("1000"),
            currency="UGX",
            phone_number="+256700000001",
            idempotency_key="DEP-public-reference",
        )

    assert result["success"] is True
    assert sequence == ["intent", "provider", "intent"]
    assert result["reference"] == "DEP-public-reference"


def test_mobile_money_does_not_call_provider_when_intent_persistence_fails(monkeypatch):
    from app.audit.comprehensive_audit import AuditService
    from app.wallet.payments.mobile_money import MobileMoneyService
    from app.wallet.services import deposit_intent

    app = Flask(__name__)
    provider_called = []

    class Wallet:
        def get_balance(self, user_id):
            return {"balance_home": "0"}

    service = MobileMoneyService("mtn", "UG")
    service.wallet_service = Wallet()

    def fail_save(*args, **kwargs):
        raise RuntimeError("redis connection refused")

    monkeypatch.setattr(deposit_intent, "save_deposit_intent", fail_save)
    monkeypatch.setattr(AuditService, "financial", staticmethod(lambda **kwargs: None))
    monkeypatch.setattr(
        service,
        "_mtn_uganda_deposit",
        lambda *args, **kwargs: provider_called.append(True) or {"success": True},
    )

    with app.test_request_context("/wallet/deposit"):
        result = service.initiate_deposit(
            user_id=7,
            account_id="account-7",
            amount=Decimal("1000"),
            currency="UGX",
            phone_number="+256700000001",
            idempotency_key="DEP-no-redis",
        )

    assert result["success"] is False
    assert provider_called == []


def test_mobile_money_process_deposit_uses_idempotency_key_for_provider_and_ledger(
    monkeypatch,
):
    from app.audit.comprehensive_audit import AuditService
    from app.wallet.payments.mobile_money import MobileMoneyService

    app = Flask(__name__)
    provider_references = []
    ledger_requests = []

    class Wallet:
        def get_balance(self, user_id):
            return {"balance_home": "0"}

        def deposit(self, **kwargs):
            ledger_requests.append(kwargs)
            return {"status": "success", "transaction_id": "txn-idempotent"}

    monkeypatch.setattr(
        AuditService, "financial", staticmethod(lambda **kwargs: None)
    )

    def provider_push(amount, phone_number, reference):
        provider_references.append(reference)
        return {"success": True, "reference": "MTN-CHECKOUT-IDEMPOTENT"}

    with app.test_request_context("/wallet/deposit", method="POST"):
        service = MobileMoneyService("mtn", "UG")
        service.wallet_service = Wallet()
        monkeypatch.setattr(service, "_mtn_uganda_deposit", provider_push)
        result = service.process_deposit(
            user_id=7,
            amount=Decimal("50000"),
            currency="UGX",
            phone_number="+256700000007",
            idempotency_key="TKT-STABLE-PURCHASE-KEY",
        )

    assert result["success"] is True
    assert provider_references == ["TKT-STABLE-PURCHASE-KEY"]
    assert len(ledger_requests) == 1
    assert ledger_requests[0]["client_request_id"] == "TKT-STABLE-PURCHASE-KEY"
    assert ledger_requests[0]["external_reference"] == "MTN-CHECKOUT-IDEMPOTENT"
    assert ledger_requests[0]["payment_method"] == "mtn_mobile_money"
    assert ledger_requests[0]["payment_provider"] == "mtn_UG"


def test_mobile_money_webhook_keeps_completed_intent_for_safe_replay(monkeypatch):
    from app.audit.comprehensive_audit import AuditService
    from app.wallet.payments.mobile_money import MobileMoneyService
    from app.wallet.services import deposit_intent

    app = Flask(__name__)
    stored = {
        "reference": "DEP-webhook-replay",
        "provider_reference": "MTN-CHECKOUT-7",
        "account_id": "account-7",
        "user_id": 7,
        "amount": "1000",
        "currency": "UGX",
        "operator": "mtn",
        "country": "UG",
        "phone_number": "+256700000001",
        "audit_transaction_id": "AUDIT-7",
        "status": "pending",
    }

    class Wallet:
        def __init__(self):
            self.deposit_calls = 0

        def get_balance(self, user_id):
            return {"balance_home": "0"}

        def deposit(self, **kwargs):
            self.deposit_calls += 1
            return {"status": "success", "transaction_id": "txn-7"}

    wallet = Wallet()
    service = MobileMoneyService("mtn", "UG")
    service.wallet_service = wallet

    monkeypatch.setattr(
        deposit_intent,
        "get_deposit_intent",
        lambda reference: dict(stored) if reference == stored["reference"] else None,
    )
    monkeypatch.setattr(
        deposit_intent,
        "get_deposit_intent_by_provider_reference",
        lambda reference: (
            dict(stored)
            if reference == stored["provider_reference"]
            else None
        ),
    )

    def mark_status(reference, status):
        assert reference == stored["reference"]
        stored["status"] = status

    monkeypatch.setattr(deposit_intent, "mark_deposit_intent_status", mark_status)
    monkeypatch.setattr(AuditService, "financial", staticmethod(lambda **kwargs: None))

    with app.app_context():
        first = service.verify_webhook(
            {"status": "success", "CheckoutRequestID": "MTN-CHECKOUT-7"},
            {},
        )
        second = service.verify_webhook(
            {"status": "success", "CheckoutRequestID": "MTN-CHECKOUT-7"},
            {},
        )

    assert first["success"] is True
    assert second["success"] is True
    assert second["already_processed"] is True
    assert stored["status"] == "completed"
    assert wallet.deposit_calls == 1


def test_flutterwave_persists_intent_before_provider_and_survives_enrichment_failure(
    monkeypatch,
):
    import app.wallet.payments.flutterwave as flutterwave_module
    from app.audit.comprehensive_audit import AuditService
    from app.wallet.payments.flutterwave import FlutterwaveService
    from app.wallet.services import deposit_intent

    app = Flask(__name__)
    app.config["FLUTTERWAVE_BASE_URL"] = "https://provider.invalid"
    app.config["FLUTTERWAVE_SECRET_KEY"] = "test-only-secret"
    sequence = []
    save_count = {"value": 0}

    class Wallet:
        def get_balance(self, user_id):
            return {"balance_home": "0"}

    def save_intent(reference, data, ttl=deposit_intent.INTENT_TTL_SECONDS):
        save_count["value"] += 1
        sequence.append("intent")
        if save_count["value"] == 2:
            raise RuntimeError("redis connection refused after provider acceptance")
        assert data["reference"] == reference

    class ProviderResponse:
        status_code = 201

        def json(self):
            return {
                "status": "success",
                "data": {
                    "link": "https://checkout.flutterwave.com/hosted/accepted",
                    "reference": "provider-ref-1",
                },
            }

    def provider_post(*args, **kwargs):
        sequence.append("provider")
        assert sequence == ["intent", "provider"]
        assert kwargs["json"]["tx_ref"] == "FW-public-reference"
        return ProviderResponse()

    service = FlutterwaveService.__new__(FlutterwaveService)
    service.wallet_service = Wallet()

    monkeypatch.setattr(deposit_intent, "save_deposit_intent", save_intent)
    monkeypatch.setattr(AuditService, "financial", staticmethod(lambda **kwargs: None))
    monkeypatch.setattr(flutterwave_module.requests, "post", provider_post)

    with app.test_request_context("/wallet/deposit", method="POST"):
        result = service.initiate_deposit(
            user_id=7,
            account_id="account-7",
            amount=Decimal("1000"),
            currency="UGX",
            payment_method="mobilemoney",
            redirect_url="https://pamoja.space/callback",
            idempotency_key="FW-public-reference",
        )

    assert sequence == ["intent", "provider", "intent"]
    assert result["success"] is True
    assert result["status"] == "pending"
    assert result["authorization_url"] == "https://checkout.flutterwave.com/hosted/accepted"


def test_flutterwave_does_not_call_provider_when_initial_intent_write_fails(monkeypatch):
    import app.wallet.payments.flutterwave as flutterwave_module
    from app.audit.comprehensive_audit import AuditService
    from app.wallet.payments.flutterwave import FlutterwaveService
    from app.wallet.services import deposit_intent

    app = Flask(__name__)
    app.config["FLUTTERWAVE_BASE_URL"] = "https://provider.invalid"
    app.config["FLUTTERWAVE_SECRET_KEY"] = "test-only-secret"
    provider_calls = []

    class Wallet:
        def get_balance(self, user_id):
            return {"balance_home": "0"}

    service = FlutterwaveService.__new__(FlutterwaveService)
    service.wallet_service = Wallet()

    def fail_save(*args, **kwargs):
        raise RuntimeError("redis connection refused")

    monkeypatch.setattr(deposit_intent, "save_deposit_intent", fail_save)
    monkeypatch.setattr(AuditService, "financial", staticmethod(lambda **kwargs: None))
    monkeypatch.setattr(
        flutterwave_module.requests,
        "post",
        lambda *args, **kwargs: provider_calls.append(True),
    )

    with app.test_request_context("/wallet/deposit", method="POST"):
        result = service.initiate_deposit(
            user_id=7,
            account_id="account-7",
            amount=Decimal("1000"),
            currency="UGX",
            payment_method="mobilemoney",
            redirect_url="https://pamoja.space/callback",
            idempotency_key="FW-no-redis-reference",
        )

    assert result["success"] is False
    assert provider_calls == []


def test_best_effort_cache_lock_never_releases_another_workers_lock(monkeypatch):
    import app.extensions as extensions
    from app.utils import caching

    class NotAcquiredRedis:
        def __init__(self):
            self.eval_calls = 0

        def set(self, *args, **kwargs):
            return False

        def eval(self, *args, **kwargs):
            self.eval_calls += 1
            return 1

    fake = NotAcquiredRedis()
    monkeypatch.setattr(extensions, "redis_client", fake)
    calls = []

    @caching.with_cache_lock("provider-check")
    def work():
        calls.append("once")
        return "done"

    assert work() == "done"
    assert calls == ["once"]
    assert fake.eval_calls == 0


def test_best_effort_cache_lock_does_not_retry_business_exception(monkeypatch):
    import app.extensions as extensions
    from app.utils import caching

    class BrokenRedis:
        def set(self, *args, **kwargs):
            raise RuntimeError("redis connection refused")

        def eval(self, *args, **kwargs):
            pytest.fail("A lock not acquired must never be released")

    monkeypatch.setattr(extensions, "redis_client", BrokenRedis())
    calls = []

    @caching.with_cache_lock("single-execution")
    def work():
        calls.append("once")
        raise ValueError("business operation failed")

    with pytest.raises(ValueError, match="business operation failed"):
        work()
    assert calls == ["once"]


def test_mobile_money_webhook_keeps_intent_pending_until_ledger_succeeds(monkeypatch):
    from app.audit.comprehensive_audit import AuditService
    from app.wallet.payments.mobile_money import MobileMoneyService
    from app.wallet.services import deposit_intent

    app = Flask(__name__)
    stored = {
        "reference": "DEP-ledger-retry",
        "account_id": "account-7",
        "user_id": 7,
        "amount": "1000",
        "currency": "UGX",
        "operator": "mtn",
        "country": "UG",
        "phone_number": "+256700000001",
        "audit_transaction_id": "AUDIT-7",
        "status": "pending",
    }

    class Wallet:
        def __init__(self):
            self.calls = 0

        def get_balance(self, user_id):
            return {"balance_home": "0"}

        def deposit(self, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return {"status": "failed", "error": "temporary DB problem"}
            return {"status": "success", "transaction_id": "txn-7"}

    wallet = Wallet()
    service = MobileMoneyService("mtn", "UG")
    service.wallet_service = wallet
    monkeypatch.setattr(
        deposit_intent,
        "get_deposit_intent",
        lambda reference: dict(stored) if reference == stored["reference"] else None,
    )
    marked = []

    def mark_status(reference, status):
        marked.append((reference, status))
        stored["status"] = status

    monkeypatch.setattr(deposit_intent, "mark_deposit_intent_status", mark_status)
    monkeypatch.setattr(AuditService, "financial", staticmethod(lambda **kwargs: None))

    with app.app_context():
        first = service.verify_webhook(
            {"status": "success", "reference": "DEP-ledger-retry"},
            {},
        )
        assert first["success"] is False
        assert stored["status"] == "pending"
        assert marked == []

        second = service.verify_webhook(
            {"status": "success", "reference": "DEP-ledger-retry"},
            {},
        )

    assert second["success"] is True
    assert stored["status"] == "completed"
    assert marked == [("DEP-ledger-retry", "completed")]
    assert wallet.calls == 2


def test_worker_id_uses_process_pid():
    import os
    import socket

    from app.utils.durable_jobs import _worker_id

    host, pid = _worker_id().rsplit(":", 1)
    assert host == socket.gethostname()
    assert pid == str(os.getpid())
