"""
app/tasks/transport_expiry.py

Scheduled sweep for driver and vehicle document expiry notifications.

- ``transport.document_expiry_sweep`` - daily scan of driver licences and
  vehicle insurance/roadworthiness certificates. Emits DRIVER_LICENSE_EXPIRING,
  DRIVER_LICENSE_EXPIRED, or VEHICLE_DOCUMENT_EXPIRING notifications via
  ``app.transport.services.driver_notify``. Throttles per document per
  threshold bucket so a row is notified once per period, not daily.

Scheduled in ``app/celery_app.py`` beat_schedule as a daily task.
"""
import logging
from datetime import datetime, timedelta, timezone
from functools import wraps

from app.celery_app import celery_app
from app.extensions import db

logger = logging.getLogger(__name__)


def _with_app_context(fn):
    """Run *fn* inside a Flask app context.

    Same semantics as ``app/tasks/transport_recovery.py:_with_app_context``:
    reuse ``current_app`` when already inside one, otherwise create the app
    defensively.
    """
    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            from flask import current_app
            has_context = bool(current_app)
        except Exception:
            has_context = False

        if has_context:
            # Already inside an app context: call directly and let any
            # exception propagate. Guarding the call itself and falling
            # through would replay the whole sweep in a fresh context and
            # emit duplicate notifications for rows already processed.
            return fn(*args, **kwargs)

        from app import create_app
        app = create_app()
        with app.app_context():
            return fn(*args, **kwargs)

    return wrapper


def _get_alert_days() -> int:
    """Read the license_expiry_alert_days setting (default 30)."""
    try:
        from app.transport.models import get_setting
        return int(get_setting("license_expiry_alert_days", 30))
    except Exception:
        return 30


def _should_notify(metadata: dict, key: str, bucket: str) -> bool:
    """Return True if this document has not been notified for this bucket.

    ``metadata["expiry_notices"][key]`` stores the last bucket notified.
    A row is notified once per bucket, never daily.
    """
    notices = metadata.get("expiry_notices") or {}
    return notices.get(key) != bucket


def _mark_notified(metadata: dict, key: str, bucket: str) -> dict:
    """Record that this document was notified for this bucket.

    Returns the updated metadata dict. The caller must reassign it to the
    profile's ``driver_metadata`` column (JSON mutation trap).
    """
    notices = dict(metadata.get("expiry_notices") or {})
    notices[key] = bucket
    metadata = dict(metadata)
    metadata["expiry_notices"] = notices
    return metadata


@celery_app.task(name="transport.document_expiry_sweep", bind=True)
@_with_app_context
def document_expiry_sweep(self) -> dict:
    """Scan driver licences and vehicle documents for expiry.

    Emits notifications via ``driver_notify.notify_document_expiring`` and
    throttles per document per threshold bucket. Returns a summary dict
    with counts of drivers/vehicles scanned and notifications emitted.
    """
    from app.transport.models import DriverProfile, Vehicle, DriverVehicleHistory
    from app.transport.services import driver_notify

    now = datetime.now(timezone.utc)
    alert_days = _get_alert_days()
    threshold_date = now + timedelta(days=alert_days)

    result = {
        "drivers_scanned": 0,
        "vehicles_scanned": 0,
        "license_expiring": 0,
        "license_expired": 0,
        "vehicle_document_expiring": 0,
        "errors": 0,
    }

    # --- Driver licences ---------------------------------------------------
    drivers = (
        DriverProfile.query
        .filter(DriverProfile.is_deleted == False)
        .filter(DriverProfile.license_expiry.isnot(None))
        .all()
    )
    result["drivers_scanned"] = len(drivers)

    for driver in drivers:
        try:
            expiry = driver.license_expiry
            if expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=timezone.utc)

            key = f"license:{driver.id}"
            if expiry < now:
                bucket = "expired"
            elif expiry < threshold_date:
                bucket = f"expiring:{expiry.strftime('%Y-%m')}"
            else:
                continue  # Not yet in the alert window

            metadata = dict(driver.driver_metadata or {})
            if not _should_notify(metadata, key, bucket):
                continue

            driver_notify.notify_document_expiring(
                driver,
                document_kind="license",
                expiry_date=expiry,
                user_id=driver.user_id,
                driver_profile_id=driver.id,
                expired=(bucket == "expired"),
            )
            # Reassign metadata so SQLAlchemy sees the change.
            driver.driver_metadata = _mark_notified(metadata, key, bucket)

            if bucket == "expired":
                result["license_expired"] += 1
            else:
                result["license_expiring"] += 1
        except Exception as exc:
            logger.warning("Expiry sweep failed for driver %s: %s",
                           driver.id, exc, exc_info=True)
            result["errors"] += 1

    db.session.commit()

    # --- Vehicle documents (insurance, roadworthiness) ---------------------
    # Only vehicles with a linked driver are scanned; an unassigned vehicle
    # has no one to notify.
    links = (
        DriverVehicleHistory.query
        .filter_by(ended_at=None, is_deleted=False)
        .all()
    )
    vehicle_ids = {link.vehicle_id for link in links}
    if not vehicle_ids:
        return result

    vehicles = (
        Vehicle.query
        .filter(Vehicle.id.in_(vehicle_ids))
        .filter(Vehicle.is_deleted == False)
        .all()
    )
    result["vehicles_scanned"] = len(vehicles)

    # Map vehicle_id -> driver_profile for notification routing.
    vehicle_to_driver = {link.vehicle_id: link.driver for link in links}

    for vehicle in vehicles:
        driver = vehicle_to_driver.get(vehicle.id)
        if driver is None:
            continue
        user_id = getattr(driver, "user_id", None)
        if not user_id:
            continue

        metadata = dict(driver.driver_metadata or {})
        metadata_changed = False

        for doc_kind, expiry_col in [
            ("insurance", getattr(vehicle, "insurance_expiry", None)),
            ("roadworthiness", getattr(vehicle, "roadworthiness_expiry", None)),
        ]:
            if expiry_col is None:
                continue
            try:
                expiry = expiry_col
                if expiry.tzinfo is None:
                    expiry = expiry.replace(tzinfo=timezone.utc)

                if expiry >= threshold_date:
                    continue  # Not yet in the alert window

                key = f"vehicle:{vehicle.id}:{doc_kind}"
                bucket = f"expiring:{expiry.strftime('%Y-%m')}"
                if not _should_notify(metadata, key, bucket):
                    continue

                driver_notify.notify_document_expiring(
                    vehicle,
                    document_kind=doc_kind,
                    expiry_date=expiry,
                    user_id=user_id,
                    driver_profile_id=driver.id,
                )
                metadata = _mark_notified(metadata, key, bucket)
                metadata_changed = True
                result["vehicle_document_expiring"] += 1
            except Exception as exc:
                logger.warning("Expiry sweep failed for vehicle %s %s: %s",
                               vehicle.id, doc_kind, exc, exc_info=True)
                result["errors"] += 1

        if metadata_changed:
            # Reassign metadata so SQLAlchemy sees the change.
            driver.driver_metadata = metadata

    db.session.commit()
    return result
