"""
Durable background jobs stored in the existing transactional outbox.

Celery needs Redis. When Redis (or the worker) is unavailable, notification
fan-outs must still be durable and must not spawn an unbounded number of daemon
threads on a 1 GB web process. This module reuses the existing
``outbox_events`` table as a small job queue, without a schema change:

* ``enqueue_job`` writes one outbox row for an importable ``app.*`` callable.
* ``DurableJobPoller`` claims due job rows with ``FOR UPDATE SKIP LOCKED`` and
  executes them one at a time in the caller's app context.
* Rows use the reserved ``job.`` event-type namespace, so the normal event-bus
  relay never publishes them.
* Failures use the same bounded retry/back-off/dead-letter semantics as the
  event outbox.

The poller is a single daemon thread per process. It queries a small batch on a
fixed interval; it never creates a thread per job.
"""

from __future__ import annotations

import importlib
import logging
import os
import socket
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from sqlalchemy import or_
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db

logger = logging.getLogger(__name__)

JOB_EVENT_PREFIX = "job."
NOTIFICATION_JOB_TYPE = "job.notification"
BACKOFF_SCHEDULE = [10, 30, 120, 600, 3600]
STALE_LOCK_SECONDS = 300

_poller_lock = threading.Lock()
_poller_started = False


def _worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _backoff_for(attempt: int) -> int:
    index = min(max(attempt - 1, 0), len(BACKOFF_SCHEDULE) - 1)
    return BACKOFF_SCHEDULE[index]


def callable_path(fn: Callable) -> str:
    """Return a safe, importable ``module:qualname`` path for *fn*."""
    module = getattr(fn, "__module__", None) or ""
    qualname = getattr(fn, "__qualname__", None) or getattr(fn, "__name__", "")
    if not module.startswith("app.") or not qualname or "<locals>" in qualname:
        raise ValueError(f"Background job callable is not importable: {module}:{qualname}")
    return f"{module}:{qualname}"


def resolve_callable(path: str) -> Callable:
    """Resolve an ``app.*`` callable path, rejecting arbitrary imports."""
    if not isinstance(path, str) or not path.startswith("app.") or ":" not in path:
        raise ValueError("Background job callable path is not allowed")
    module_name, _, attr_path = path.partition(":")
    module = importlib.import_module(module_name)
    target: Any = module
    for part in attr_path.split("."):
        target = getattr(target, part)
    if not callable(target):
        raise TypeError(f"Background job target is not callable: {path}")
    return target


def enqueue_job(
    callable_or_path: Callable | str,
    kwargs: dict | None = None,
    *,
    event_type: str = NOTIFICATION_JOB_TYPE,
    max_attempts: int = 8,
    available_at: datetime | None = None,
) -> str:
    """
    Persist a durable background job in the existing outbox table.

    The caller's session is committed immediately so the job survives a process
    crash after the domain transaction has already committed. Callers must not
    rely on this to also commit unrelated pending changes.
    """
    from app.notifications.events.models import OutboxEvent, OutboxStatus

    path = (
        callable_or_path
        if isinstance(callable_or_path, str)
        else callable_path(callable_or_path)
    )
    resolve_callable(path)  # fail before writing an unexecutable row

    event_id = uuid.uuid4().hex
    row = OutboxEvent(
        event_id=event_id,
        event_type=event_type,
        event_version=1,
        envelope={
            "event_id": event_id,
            "event_type": event_type,
            "event_version": 1,
            "callable": path,
            "kwargs": kwargs or {},
        },
        status=OutboxStatus.PENDING.value,
        attempts=0,
        max_attempts=max_attempts,
        available_at=available_at or _utcnow(),
    )
    db.session.add(row)
    db.session.commit()
    logger.info("Durable job %s enqueued for %s", event_id, path)
    return event_id


class DurableJobPoller:
    """Claim and execute durable ``job.*`` outbox rows."""

    def __init__(self, batch_size: int = 10):
        self.batch_size = max(1, min(int(batch_size), 50))

    def claim(self, limit: int | None = None):
        from app.notifications.events.models import OutboxEvent, OutboxStatus

        limit = limit or self.batch_size
        now = _utcnow()
        stale_before = now - timedelta(seconds=STALE_LOCK_SECONDS)
        query = (
            OutboxEvent.query.filter(
                OutboxEvent.event_type.like(f"{JOB_EVENT_PREFIX}%"),
                OutboxEvent.status.in_(
                    [
                        OutboxStatus.PENDING.value,
                        OutboxStatus.FAILED.value,
                        # A worker that died after claiming a row leaves it in
                        # PUBLISHING; the locked_at guard below only re-claims
                        # it after the stale-lock window.
                        OutboxStatus.PUBLISHING.value,
                    ]
                ),
                OutboxEvent.available_at <= now,
                or_(
                    OutboxEvent.locked_at.is_(None),
                    OutboxEvent.locked_at < stale_before,
                ),
            )
            .order_by(OutboxEvent.available_at.asc(), OutboxEvent.id.asc())
            .limit(limit)
        )
        try:
            rows = query.with_for_update(skip_locked=True).all()
        except Exception:
            db.session.rollback()
            rows = query.all()

        worker = _worker_id()
        for row in rows:
            row.status = OutboxStatus.PUBLISHING.value
            row.locked_at = now
            row.locked_by = worker
        if rows:
            db.session.commit()
        return rows

    def process_row(self, row) -> bool:
        from app.notifications.events.models import OutboxStatus

        envelope = row.envelope or {}
        try:
            target = resolve_callable(envelope.get("callable"))
            kwargs = envelope.get("kwargs") or {}
            if not isinstance(kwargs, dict):
                raise ValueError("Job kwargs must be an object")
            target(**kwargs)
        except Exception as exc:
            self._fail(row, exc)
            return False

        row.status = OutboxStatus.PUBLISHED.value
        row.published_at = _utcnow()
        row.locked_at = None
        row.locked_by = None
        row.last_error = None
        db.session.commit()
        return True

    def _fail(self, row, exc: Exception) -> None:
        from app.notifications.events.models import OutboxStatus

        row.attempts = (row.attempts or 0) + 1
        row.last_error = str(exc)[:2000]
        row.locked_at = None
        row.locked_by = None

        if row.attempts >= (row.max_attempts or 8):
            row.status = OutboxStatus.DEAD_LETTER.value
            logger.error(
                "Durable job %s dead-lettered after %s attempts: %s",
                row.event_id,
                row.attempts,
                exc,
            )
        else:
            delay = _backoff_for(row.attempts)
            row.status = OutboxStatus.FAILED.value
            row.available_at = _utcnow() + timedelta(seconds=delay)
            logger.warning(
                "Durable job %s failed (attempt %s/%s), retrying in %ss: %s",
                row.event_id,
                row.attempts,
                row.max_attempts,
                delay,
                exc,
            )
        db.session.commit()

    def run_once(self, limit: int | None = None) -> dict:
        counts = {"claimed": 0, "delivered": 0, "failed": 0}
        try:
            rows = self.claim(limit)
            counts["claimed"] = len(rows)
            for row in rows:
                if self.process_row(row):
                    counts["delivered"] += 1
                else:
                    counts["failed"] += 1
        except SQLAlchemyError as exc:
            db.session.rollback()
            logger.error("Durable job poller database error: %s", exc, exc_info=True)
            counts["error"] = type(exc).__name__
        return counts

    def dead_letters(self, limit: int = 100):
        from app.notifications.events.models import OutboxEvent, OutboxStatus

        return (
            OutboxEvent.query.filter(
                OutboxEvent.event_type.like(f"{JOB_EVENT_PREFIX}%"),
                OutboxEvent.status == OutboxStatus.DEAD_LETTER.value,
            )
            .order_by(OutboxEvent.updated_at.desc())
            .limit(limit)
            .all()
        )


def _poller_loop(app) -> None:
    interval = max(2.0, float(app.config.get("DURABLE_JOB_POLL_INTERVAL", 10)))
    while True:
        try:
            with app.app_context():
                counts = DurableJobPoller().run_once()
                if counts.get("claimed"):
                    logger.info(
                        "Durable job poller: claimed=%s delivered=%s failed=%s",
                        counts["claimed"],
                        counts["delivered"],
                        counts["failed"],
                    )
        except Exception:
            logger.error("Durable job poller iteration failed", exc_info=True)
        finally:
            try:
                db.session.remove()
            except Exception:
                pass
        time.sleep(interval)


def start_durable_job_poller(app) -> bool:
    """Start one bounded poller thread for this process, if enabled."""
    global _poller_started

    if app.testing or not app.config.get("DURABLE_JOB_POLL_ENABLED", True):
        return False
    with _poller_lock:
        if _poller_started:
            return False
        _poller_started = True

    thread = threading.Thread(
        target=_poller_loop,
        args=(app,),
        name="durable-job-poller",
        daemon=True,
    )
    thread.start()
    logger.info(
        "Durable job poller started (interval=%ss)",
        app.config.get("DURABLE_JOB_POLL_INTERVAL", 10),
    )
    return True
