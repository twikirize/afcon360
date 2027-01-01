"""Daily driver and active-vehicle document expiry notifications."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from functools import wraps
from typing import Any, Dict, Optional, Tuple

from sqlalchemy import text

from app.celery_app import celery_app
from app.extensions import db

logger = logging.getLogger(__name__)


def _with_app_context(fn):
    """Run the task in the current Flask context or create one for the worker."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            from flask import current_app
            if current_app:
                return fn(*args, **kwargs)
        except RuntimeError:
            pass

        from app import create_app
        app = create_app()
        with app.app_context():
            return fn(*args, **kwargs)

    return wrapper


def _utc(value: datetime) -> datetime:
    """Treat legacy naive expiry datetimes as UTC and normalize aware values."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _expiry_notice(
    expiry: datetime,
    now: datetime,
    alert_days: int,
    *,
    document_kind: str,
) -> Optional[Tuple[str, str, str]]:
    """Return (notification type, dedupe bucket, priority), or None.

    Driver licences have an explicit expired event. Vehicle documents currently
    emit an expiring-soon event only while still valid; an expired vehicle is
    handled by the go-live eligibility gate, not mislabelled as expiring soon.
    """
    expiry_utc = _utc(expiry)
    now_utc = _utc(now)
    expiry_date = expiry_utc.date().isoformat()

    if expiry_utc < now_utc:
        if document_kind == "license":
            return (
                "driver_license_expired",
                f"expired:{expiry_date}",
                "high",
            )
        return None

    if expiry_utc <= now_utc + timedelta(days=alert_days):
        notification_type = (
            "driver_license_expiring"
            if document_kind == "license"
            else "vehicle_document_expiring"
        )
        return (
            notification_type,
            f"expiring:{expiry_date}",
            "normal",
        )
    return None


def _updated_notice_metadata(metadata: Dict[str, Any], key: str, bucket: str) -> Dict[str, Any]:
    """Return a replacement JSON dict so SQLAlchemy detects the metadata write."""
    updated = dict(metadata or {})
    notices = dict(updated.get("expiry_notices") or {})
    notices[key] = bucket
    updated["expiry_notices"] = notices
    return updated


def _send_expiry_notification(
    *,
    user_id: int,
    driver_profile_id: int,
    document_kind: str,
    expiry: datetime,
    notification_type: str,
    priority: str,
    vehicle_id: Optional[int] = None,
):
    """Persist/deliver one transport expiry notification via the central service."""
    from app.notifications.models import NotificationModule, NotificationType
    from app.notifications.services import NotificationService

    expiry_text = _utc(expiry).strftime("%d %b %Y")
    labels = {
        "license": "driver licence",
        "insurance": "vehicle insurance",
        "roadworthiness": "vehicle roadworthiness certificate",
    }
    label = labels[document_kind]

    if notification_type == "driver_license_expired":
        title = "Your driver licence has expired"
        message = (
            f"Your driver licence expired on {expiry_text}. "
            "You cannot go online until a valid licence is on file."
        )
    else:
        title = f"Your {label} is expiring soon"
        message = f"Your {label} expires on {expiry_text}. Renew it before it lapses."

    data = {
        "driver_profile_id": int(driver_profile_id),
        "document_kind": document_kind,
        "expiry": expiry_text,
    }
    if vehicle_id is not None:
        data["vehicle_id"] = int(vehicle_id)

    link = (
        "/transport/driver/go-live-checklist#licence-update"
        if document_kind == "license"
        else "/transport/driver/go-live-checklist"
    )
    return NotificationService.send(
        user_id=int(user_id),
        notification_type=NotificationType(notification_type),
        title=title,
        message=message,
        data=data,
        channels=["in_app", "email"],
        priority=priority,
        force_external=True,
        module=NotificationModule.TRANSPORT,
        link=link,
    )


def _get_alert_days() -> int:
    """Read the transport licence-expiry window with a safe bounded fallback."""
    try:
        from app.transport.models import get_setting
        configured = int(get_setting("license_expiry_alert_days", 30))
    except Exception:
        configured = 30
    return max(1, min(configured, 365))


def _run_document_expiry_sweep_locked(*, now: Optional[datetime] = None) -> Dict[str, int]:
    """Run one bounded-by-current-records sweep; markers advance only on delivery.

    NotificationService returns None when delivery is suppressed or fails.
    In that case the marker is not written, allowing the next daily sweep to
    retry instead of silently suppressing future delivery.
    """
    from app.transport.models import DriverProfile, DriverVehicleHistory, Vehicle

    current_time = _utc(now or datetime.now(timezone.utc))
    alert_days = _get_alert_days()
    threshold = current_time + timedelta(days=alert_days)

    result = {
        "drivers_scanned": 0,
        "vehicles_scanned": 0,
        "license_expiring": 0,
        "license_expired": 0,
        "vehicle_document_expiring": 0,
        "errors": 0,
    }

    drivers = (
        DriverProfile.query
        .filter(
            DriverProfile.is_deleted.is_(False),
            DriverProfile.license_expiry.isnot(None),
            DriverProfile.license_expiry <= threshold,
        )
        .all()
    )
    result["drivers_scanned"] = len(drivers)

    for driver in drivers:
        try:
            expiry = _utc(driver.license_expiry)
            notice = _expiry_notice(
                expiry, current_time, alert_days, document_kind="license"
            )
            if notice is None:
                continue
            notification_type, bucket, priority = notice
            metadata = dict(driver.driver_metadata or {})
            key = f"license:{driver.id}"
            if (metadata.get("expiry_notices") or {}).get(key) == bucket:
                continue

            notification = _send_expiry_notification(
                user_id=driver.user_id,
                driver_profile_id=driver.id,
                document_kind="license",
                expiry=expiry,
                notification_type=notification_type,
                priority=priority,
            )
            if notification is None:
                result["errors"] += 1
                continue

            driver.driver_metadata = _updated_notice_metadata(metadata, key, bucket)
            if notification_type == "driver_license_expired":
                result["license_expired"] += 1
            else:
                result["license_expiring"] += 1
        except Exception:
            logger.exception("Driver licence expiry notification failed for profile %s", driver.id)
            result["errors"] += 1

    # Commit licence notice markers before scanning vehicles. NotificationService
    # owns its own delivery commit; the marker commit is an independent retry gate.
    db.session.commit()

    links = (
        DriverVehicleHistory.query
        .filter(
            DriverVehicleHistory.ended_at.is_(None),
            DriverVehicleHistory.is_deleted.is_(False),
        )
        .all()
    )
    vehicle_to_driver = {
        link.vehicle_id: link.driver
        for link in links
        if link.driver is not None
    }
    vehicle_ids = list(vehicle_to_driver)
    if not vehicle_ids:
        return result

    vehicles = (
        Vehicle.query
        .filter(
            Vehicle.id.in_(vehicle_ids),
            Vehicle.is_deleted.is_(False),
        )
        .all()
    )
    result["vehicles_scanned"] = len(vehicles)

    for vehicle in vehicles:
        driver = vehicle_to_driver.get(vehicle.id)
        if driver is None or not driver.user_id:
            continue

        metadata = dict(driver.driver_metadata or {})
        metadata_changed = False
        documents = (
            ("insurance", vehicle.insurance_expiry),
            ("roadworthiness", vehicle.roadworthiness_expiry),
        )
        for document_kind, raw_expiry in documents:
            if raw_expiry is None:
                continue
            try:
                expiry = _utc(raw_expiry)
                notice = _expiry_notice(
                    expiry,
                    current_time,
                    alert_days,
                    document_kind=document_kind,
                )
                if notice is None:
                    continue
                notification_type, bucket, priority = notice
                key = f"vehicle:{vehicle.id}:{document_kind}"
                if (metadata.get("expiry_notices") or {}).get(key) == bucket:
                    continue

                notification = _send_expiry_notification(
                    user_id=driver.user_id,
                    driver_profile_id=driver.id,
                    document_kind=document_kind,
                    expiry=expiry,
                    notification_type=notification_type,
                    priority=priority,
                    vehicle_id=vehicle.id,
                )
                if notification is None:
                    result["errors"] += 1
                    continue

                metadata = _updated_notice_metadata(metadata, key, bucket)
                metadata_changed = True
                result["vehicle_document_expiring"] += 1
            except Exception:
                logger.exception(
                    "Vehicle document expiry notification failed for vehicle %s (%s)",
                    vehicle.id,
                    document_kind,
                )
                result["errors"] += 1

        if metadata_changed:
            driver.driver_metadata = metadata

    db.session.commit()
    return result


def run_document_expiry_sweep(*, now: Optional[datetime] = None) -> Dict[str, int]:
    """Serialize daily sweeps across workers with a session-level PG lock.

    NotificationService commits internally while sending. A separate pinned
    connection keeps this advisory lock alive across those commits, ensuring
    two overlapping workers cannot both send before the dedupe marker commits.
    Non-PostgreSQL test/development engines run without the PG-specific lock.
    """
    lock_connection = db.engine.connect()
    lock_acquired = False
    lock_key = 470_606_634_328_075_6816
    try:
        if lock_connection.dialect.name == "postgresql":
            lock_acquired = bool(
                lock_connection.execute(
                    text("SELECT pg_try_advisory_lock(:lock_key)"),
                    {"lock_key": lock_key},
                ).scalar()
            )
            if not lock_acquired:
                return {
                    "drivers_scanned": 0,
                    "vehicles_scanned": 0,
                    "license_expiring": 0,
                    "license_expired": 0,
                    "vehicle_document_expiring": 0,
                    "errors": 0,
                    "skipped": 1,
                }
        return _run_document_expiry_sweep_locked(now=now)
    finally:
        if lock_acquired:
            try:
                lock_connection.execute(
                    text("SELECT pg_advisory_unlock(:lock_key)"),
                    {"lock_key": lock_key},
                )
            finally:
                lock_connection.close()
        else:
            lock_connection.close()


@celery_app.task(name="transport.document_expiry_sweep", bind=True)
@_with_app_context
def document_expiry_sweep(self) -> Dict[str, int]:
    """Celery entry point for the daily document-expiry notification sweep."""
    return run_document_expiry_sweep()

@celery_app.task(name="transport.admin_online_override_expiry_sweep", bind=True)
@_with_app_context
def admin_online_override_expiry_sweep(self) -> Dict[str, int]:
    """Expire due admin online overrides and send once-only warning notices."""
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
        OverrideFeatureDisabledError,
    )

    try:
        result = AdminOnlineOverrideService.run_expiry_sweep()
    except OverrideFeatureDisabledError:
        # Safe during the legacy inventory/transition window. Strict TTL
        # evaluation is activated only after the approved cutover gate.
        return {
            "scanned": 0,
            "expired": 0,
            "reminders": 0,
            "errors": 0,
            "skipped": 1,
            "reason": "ttl_rollout_gate_disabled",
        }
    logger.info(
        "Transport admin override sweep completed: scanned=%s expired=%s "
        "reminders=%s errors=%s skipped=%s",
        result.get("scanned", 0),
        result.get("expired", 0),
        result.get("reminders", 0),
        result.get("errors", 0),
        result.get("skipped", 0),
    )
    if result.get("errors"):
        logger.error(
            "Transport admin override expiry worker had %s record errors",
            result["errors"],
        )
    return result
