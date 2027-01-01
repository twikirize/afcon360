"""Regression coverage for deterministic, idempotent startup seeding."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier


def test_testing_app_does_not_start_deferred_seed_workers(app, monkeypatch):
    import app as app_module

    started_targets = []

    class RecordingThread:
        def __init__(self, *args, **kwargs):
            self.target = kwargs.get("target")

        def start(self):
            started_targets.append(getattr(self.target, "__name__", None))

    monkeypatch.setattr(app_module.threading, "Thread", RecordingThread)
    monkeypatch.setitem(app.config, "STARTUP_DONE", False)

    startup = next(
        callback
        for callback in app.before_request_funcs.get(None, [])
        if callback.__name__ == "_run_deferred_startup"
    )

    with app.test_request_context("/health"):
        startup()

    assert app.config["TESTING"] is True
    assert "_auto_seed_organisation_catalogues" not in started_targets
    assert "_auto_seed_post_install" not in started_targets


def test_payment_method_defaults_are_safe_for_concurrent_initialization(app):
    from app.wallet.models.payment_method import PaymentMethodConfig

    expected = {
        "wallet",
        "cash",
        "mobile_money_mtn_ug",
        "mobile_money_airtel_ug",
        "mobile_money_mpesa_ke",
        "mobile_money_mtn_ng",
        "mobile_money_airtel_ng",
        "mock_gateway",
    }
    barrier = Barrier(2)

    def initialize_defaults():
        with app.app_context():
            barrier.wait(timeout=10)
            PaymentMethodConfig.initialize_defaults()

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(initialize_defaults),
            executor.submit(initialize_defaults),
        ]
        for future in futures:
            future.result(timeout=60)

    with app.app_context():
        rows = PaymentMethodConfig.query.filter(
            PaymentMethodConfig.method_id.in_(expected)
        ).all()
        method_ids = [row.method_id for row in rows]

    assert set(method_ids) == expected
    assert len(method_ids) == len(expected)
