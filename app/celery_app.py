"""
app/celery_app.py

Celery application factory for AFCON360.
Works unmodified on Windows (dev), and Linux (Oracle Cloud / AWS / any prod host).

Pool selection is automatic based on platform, with an env-var override
for edge cases (WSL, Docker-on-Windows, CI runners, etc).

Dedicated worker pools (use on hosts with enough RAM):
    celery -A app.celery_app worker -Q critical -c 4 -P threads -n critical@%h
    celery -A app.celery_app worker -Q default  -c 4 -P threads -n default@%h
    celery -A app.celery_app worker -Q bulk     -c 4 -P threads -n bulk@%h

Constrained 1 GiB host (one execution slot; no hard queue isolation):
    celery -A app.celery_app worker -Q critical,default,bulk -c 1 -P prefork \
        -n shared@%h --prefetch-multiplier=1 --max-tasks-per-child=50

Start beat scheduler (runs periodic tasks):
    celery -A app.celery_app beat -l info

Start the stream consumer (long-poll, NOT on beat):
    python -m app.notifications.events.stream_consumer --group afcon360-consumers --consumer dev-1

Override pool/concurrency without touching code:
    set CELERY_WORKER_POOL=threads          (Windows)
    export CELERY_WORKER_POOL=prefork       (Linux/macOS)
    export CELERY_WORKER_CONCURRENCY=8
"""

import os
import sys

from celery import Celery


def _default_pool() -> str:
    """
    Windows can't fork worker processes, so Celery's default 'prefork'
    pool always fails there with PermissionError/OSError from billiard.
    Linux and macOS fork fine, so prefork is the right (fast) default there.

    This function picks the correct default per-platform automatically,
    so the SAME codebase works on your Windows dev machine and on
    Oracle/AWS Linux prod without any manual flags or code changes.
    """
    if os.environ.get("CELERY_WORKER_POOL"):
        return os.environ["CELERY_WORKER_POOL"]

    if sys.platform == "win32":
        # 'solo' is the most reliable on Windows. 'threads' gives you
        # actual concurrency for I/O-bound tasks (webhooks, media processing)
        # and is generally safe too - use it as the Windows default.
        return "threads"

    return "prefork"


def _default_concurrency(pool: str) -> int | None:
    if os.environ.get("CELERY_WORKER_CONCURRENCY"):
        return int(os.environ["CELERY_WORKER_CONCURRENCY"])
    if pool == "solo":
        return 1
    if pool == "threads":
        return 8  # I/O-bound tasks (webhooks, media) benefit from more threads
    return None  # let Celery/prefork pick os.cpu_count()


def make_celery(app=None):
    """
    Create and configure the Celery instance.
    Accepts an optional Flask app for context binding.
    """
    from app.config import Config

    celery = Celery(
        "afcon360",
        broker=Config.CELERY_BROKER_URL,
        backend=Config.CELERY_RESULT_BACKEND,
        include=[
            "app.tasks.webhook_processor",
            "app.tasks.cleanup",
            "app.tasks.accommodation_reminders",
            "app.media.tasks",
            "app.notifications.tasks",
            "app.notifications.events.tasks",
            "app.tasks.backup_tasks",
            "app.events.tasks",
            "app.tasks.transport_recovery",
            "app.tasks.transport_expiry",
            "app.tasks.transport_permission_purge",
            "app.tasks.account_closure",
            "app.tasks.marketplace_settlement_tasks",
            # add future task modules here
        ],
    )

    pool = _default_pool()
    concurrency = _default_concurrency(pool)

    # Beat schedule - periodic tasks
    celery.conf.beat_schedule = {
        "media-process-pending": {
            "task": "app.media.tasks.process_pending_media",
            "schedule": 120.0,
        },
        "media-cleanup-expired-upload-sessions": {
            "task": "app.media.tasks.cleanup_expired_upload_sessions",
            "schedule": 3600.0,
        },
        "process-webhook-events": {
            "task": "wallet.process_webhook_events",
            "schedule": 60.0,  # every 60 seconds
        },
        "wallet-release-marketplace-beneficiaries": {
            "task": "wallet.release_due_marketplace_settlements",
            "schedule": 60.0,
        },
        "wallet-reconcile-transport-settlements": {
            "task": "wallet.reconcile_unsettled_transport_invoices",
            "schedule": 60.0,
        },
        "wallet-recover-transport-cash-owner-shares": {
            "task": "wallet.recover_transport_cash_owner_shares",
            "schedule": 60.0,
        },
        "cleanup-expired-holds": {
            "task": "accommodation.cleanup_expired_holds",
            "schedule": 300.0,  # every 5 minutes
        },
        "accommodation-registration-reminders": {
            "task": "accommodation.send_registration_reminders",
            "schedule": 3600.0,  # every 1 hour
        },
        "accommodation-expire-unapproved-bookings": {
            "task": "accommodation.expire_unapproved_bookings",
            "schedule": 3600.0,  # every 1 hour
        },
        "accommodation-detect-no-shows": {
            "task": "accommodation.detect_no_shows",
            "schedule": 3600.0,  # every 1 hour
        },
        "accommodation-pre-arrival-request-reminders": {
            "task": "accommodation.send_pre_arrival_request_reminder",
            "schedule": 86400.0,  # once per day
        },
        "notifications-schedule-reminders": {
            "task": "notifications.schedule_reminders",
            "schedule": 60.0,  # every 60 seconds
        },
        "notifications-resend-failed": {
            "task": "notifications.resend_failed",
            "schedule": 300.0,  # every 5 minutes
        },
        "notifications-cleanup-old": {
            "task": "notifications.cleanup_old",
            "schedule": 86400.0,  # every 24 hours
        },

        # --- Platform event backbone (app/notifications/events) ---
        # Three decoupled loops so a slow consumer never blocks publication
        # and a dead partner endpoint never blocks user notifications.
        "events-relay-outbox": {
            "task": "events.relay_outbox",
            "schedule": 10.0,  # outbox -> Redis Streams (keep tight: user-facing latency)
        },
        # events.consume DELETED from beat: stream consumption is a
        # long-poll loop, not a scheduled sweep. It now runs as a
        # dedicated process: app/notifications/events/stream_consumer.py.
        # See that module's docstring for the reasoning. DO NOT RE-ADD.
        "events-dispatch-webhooks": {
            "task": "events.dispatch_webhooks",
            "schedule": 30.0,  # queued partner webhooks -> HTTPS endpoints
        },
        "events-retry-dead-letters": {
            "task": "events.retry_dead_letters",
            "schedule": 900.0,  # every 15 min: requeue transport-level DLQ rows
        },
        "events-health-snapshot": {
            "task": "events.health_snapshot",
            "schedule": 300.0,  # every 5 min: queue depth / DLQ / provider health
        },
        "events-cleanup-ledger": {
            "task": "events.cleanup_ledger",
            "schedule": 86400.0,  # daily retention pruning
        },

        # --- Transport permissions auto-revoke (daily) ---
        "transport-permission-purge-expired": {
            "task": "app.tasks.transport_permission_purge.purge_expired_transport_permissions",
            "schedule": 86400.0,  # once per day
        },

        # --- Transport driver / vehicle document expiry notices (daily) ---
        "transport-document-expiry-sweep": {
            "task": "transport.document_expiry_sweep",
            "schedule": 86400.0,
        },

        # Time-bounded admin driver overrides: expire and remind every minute.
        # The service-level rollout flag is OFF until the legacy transition is
        # separately approved; the task then becomes the one-minute enforcer.
        "transport-admin-online-override-expiry-sweep": {
            "task": "transport.admin_online_override_expiry_sweep",
            "schedule": 60.0,
        },

        # --- Account closure finalization (hourly) ---
        "account-finalize-due-closures": {
            "task": "account.finalize_due_closures",
            "schedule": 3600.0,  # every hour
        },

        # --- Events onsale: auto-release expired ticket holds ---
        "release-expired-ticket-holds": {
            "task": "events.release_expired_ticket_holds",
            "schedule": 60.0,  # every minute: tight enough to honour the 10-min TTL
        },
        # --- Wallet-backed Event invoice expiry (two-hour unpaid window) ---
        "expire-stale-wallet-event-purchases": {
            "task": "events.expire_stale_wallet_ticket_purchases",
            "schedule": 300.0,  # every 5 minutes; the task itself pages through batches
        },

        # --- Database backup & disaster recovery ---
        "backup-scheduled-run": {
            "task": "backup.scheduled_run",
            "schedule": 3600.0,  # hourly due-check; actual dump respects BACKUP_FREQUENCY
        },

        # --- Transport transient-offer index cleanup ---
        # Redis SCAN is processed a page at a time; continuations yield to the
        # worker between pages instead of issuing a server-blocking KEYS scan.
        "transport-offer-expiry-sweep": {
            "task": "transport.offer_expiry_sweep",
            "schedule": 60.0,  # every minute; Redis TTL remains the primary expiry
        },

        # --- Transport dispatch recovery (TH-3-D2) ---
        # Redis offer-index cleanup runs separately in bounded SCAN pages.
        "transport-dispatch-recovery": {
            "task": "transport.dispatch_recovery",
            "schedule": 60.0,  # every minute
        },
        # Terminal-timeout recovery: ASSIGNED with no driver en-route beyond
        # TRANSPORT_STALL_TIMEOUT_SECONDS -> CANCELLED via canonical release.
        "transport-stall-recovery": {
            "task": "transport.stall_recovery",
            "schedule": 120.0,  # every 2 minutes
        },
        # Trip timeout recovery: IN_PROGRESS/PICKUP_ARRIVED/DRIVER_EN_ROUTE
        # that exceed intelligent timeouts (estimated_duration * multiplier + buffer,
        # capped at hard max). Cancels via canonical release path.
        "transport-trip-timeout-recovery": {
            "task": "transport.trip_timeout_recovery",
            "schedule": 300.0,  # every 5 minutes
        },
        # Scheduled-route execution (TH-3-D3): resolve due ScheduledRoutes
        # (next_departure passed, departure not yet claimed) into the canonical
        # dispatch chain. A minute cadence is tight enough to honour scheduled
        # departures without racing the 60s dispatch-recovery sweep.
        "transport-scheduled-route-execution": {
            "task": "transport.scheduled_route_execution",
            "schedule": 60.0,  # every minute
        },
        # Scheduled-booking release (PICKUP-TIME-AUTHORITY-P1 Deploy 2):
        # confirm due cash scheduled rides and release them into matching
        # inside the pickup lead window. The matcher's central gate makes
        # repeated runs idempotent.
        "transport-scheduled-booking-dispatch": {
            "task": "transport.scheduled_booking_dispatch",
            "schedule": 60.0,  # every minute
        },
    }

    # Expire stale periodic invocations before the next scheduled tick.
    # This prevents an offline/busy single-worker host from accumulating
    # minutes or hours of obsolete sweep tasks in Redis. The next Beat tick
    # will publish a fresh invocation. This is a queue-backlog control, not
    # a runtime limit for a task that has already started.
    for _entry in celery.conf.beat_schedule.values():
        _interval = _entry.get("schedule")
        if isinstance(_interval, (int, float)) and _interval > 0:
            _options = dict(_entry.get("options") or {})
            _options.setdefault("expires", max(5, int(_interval * 0.9)))
            _entry["options"] = _options

    celery.conf.update(
        timezone="UTC",
        enable_utc=True,
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],

        # --- cross-platform worker pool (the actual fix) ---
        worker_pool=pool,
        worker_concurrency=concurrency,
        worker_prefetch_multiplier=1,

        # --- silences the CPendingDeprecationWarning you saw, and is
        # correct behavior for prod: retry connecting to the broker on
        # startup instead of failing immediately (e.g. Redis not up yet
        # when a container restarts) ---
        broker_connection_retry_on_startup=True,
        # Publishers must fail quickly; PostgreSQL keeps the job durable.
        broker_connection_timeout=0.75,
        broker_transport_options={
            "socket_connect_timeout": 0.75,
            # Longer than Redis BRPOP polling so the single worker stays stable.
            "socket_timeout": 3.0,
            "retry_on_timeout": False,
        },
        task_publish_retry=False,

        # --- sane prod defaults ---
        task_track_started=True,
        task_acks_late=True,
        task_time_limit=30 * 60,
        task_soft_time_limit=25 * 60,
        result_expires=3600,
        worker_max_tasks_per_child=50,  # recycle prefork children regularly on the 1 GiB worker

        # --- Queue routing ---------------------------------------------------
        # The queue classes remain separate at the broker. On the 1 GiB
        # production worker, one process subscribes to all three queues with
        # concurrency=1 and prefetch=1. This limits reservation/backlog
        # capture, but it is NOT hard isolation: an already-running bulk task
        # still occupies the only execution slot. Larger hosts can use the
        # three dedicated worker commands documented above.
        task_routes={
            # Critical work remains on its own broker queue. The constrained
            # Server 2 worker consumes all queues in one process, so this gives
            # queue-level organization, NOT hard execution isolation.
            "transport.*": {"queue": "critical"},
            "wallet.*":    {"queue": "critical"},
            # Event backbone periodic sweeps use the default queue; larger
            # deployments may assign them a dedicated worker pool.
            "events.*":    {"queue": "default"},
            # Background work remains separated at the broker; on a shared
            # 1 GiB worker it still shares the single execution slot.
            "notifications.*":  {"queue": "bulk"},
            "accommodation.*":  {"queue": "bulk"},
            "media.*":          {"queue": "bulk"},
            # Shared-task inferred names use the fully-qualified module path.
            "app.media.tasks.*": {"queue": "bulk"},
            "backup.*":         {"queue": "bulk"},
            # Catch-all so a new module is never silently on the wrong queue.
            "*":                {"queue": "default"},
        },
        task_default_queue="default",
    )

    # Bind every task to a Flask application context without constructing the
    # Flask app while app.celery_app is imported. Eager create_app() here would
    # risk an app<->Celery import cycle and adds startup memory on the 1 GiB
    # worker. The shared context helper creates one app lazily per process and
    # caches it for later tasks. A caller may still supply an already-created
    # app (e.g. an integration smoke test).
    if app is not None:
        broker_url = app.config.get("CELERY_BROKER_URL") or app.config.get("REDIS_URL")
        result_backend = (
            app.config.get("CELERY_RESULT_BACKEND") or app.config.get("REDIS_URL")
        )
        celery.conf.update(
            broker_url=broker_url,
            result_backend=result_backend,
        )

    class ContextTask(celery.Task):
        abstract = True

        def __call__(self, *args, **kwargs):
            from flask import has_app_context

            if has_app_context():
                return super().__call__(*args, **kwargs)

            task_app = app
            if task_app is None:
                from app.tasks.context import _get_task_flask_app
                task_app = _get_task_flask_app()

            with task_app.app_context():
                return super().__call__(*args, **kwargs)

    celery.Task = ContextTask

    return celery


# Module-level instance for CLI usage:
#   celery -A app.celery_app worker
try:
    from app import create_app as _create_app

    _flask_app = _create_app()
    celery_app = make_celery(_flask_app)
except Exception as _exc:  # noqa: BLE001 - CLI import must not hard-fail
    import logging as _logging

    _logging.getLogger(__name__).warning(
        "Could not initialize Celery with the Flask app: %s", _exc
    )
    celery_app = make_celery()