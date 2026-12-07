"""
app/tasks/transport_recovery.py

Scheduled recovery tasks for the transport dispatch system (TH-3-D2).

- ``transport.offer_expiry_sweep`` - incremental SCAN-based cleanup of stale
  Redis offer-index references; each invocation handles one bounded page.
- ``transport.dispatch_recovery`` - rediscovery of confirmed/unassigned
  bookings after transient offer loss or dispatch interruption.
- ``transport.stall_recovery`` - terminal-timeout recovery: a booking that
  stays ASSIGNED with no driver en-route beyond
  ``TRANSPORT_STALL_TIMEOUT_SECONDS`` (default 600) is cancelled through the
  canonical release path and the passenger is notified. Drivers/vehicles
  are NEVER auto-replaced; the booking is left for a human/next offer.

Scheduled-route execution (TH-3-D3):

- ``transport.scheduled_route_execution`` - a beat task that resolves due
  ``ScheduledRoute`` departures into the existing executable booking/dispatch
  lifecycle. A route is due when ``next_departure`` has passed and its
  departure has not yet been claimed (``last_departure IS NULL`` or
  ``last_departure < next_departure``). The departure is claimed atomically
  (guarded UPDATE setting ``last_departure = next_departure``; exactly one
  worker wins, so concurrent beats cannot double-dispatch), then the route's
  attached CONFIRMED+unassigned bookings (via ``Booking.assigned_route_id``)
  advance through the canonical ``MatchingService.discover_and_offer`` chain
  (offer -> AssignmentService.claim -> ASSIGNED -> DriverTrip).
  ``next_departure`` is NOT auto-advanced: no code parses ``schedule_pattern``
  and the interval must not be invented; operators re-arm a route's next slot
  through the route API.
"""

import logging
import os
from datetime import datetime, timedelta, timezone
from functools import wraps

from sqlalchemy import and_, or_

from app.celery_app import celery_app
from app.extensions import db
from app.transport.models import Booking, BookingStatus, ScheduledRoute

logger = logging.getLogger(__name__)

TRANSPORT_STALL_TIMEOUT_SECONDS = int(
    os.environ.get("TRANSPORT_STALL_TIMEOUT_SECONDS", "600")
)

# Trip timeout recovery configuration
# Base timeout multipliers for intelligent detection
TRIP_TIMEOUT_MULTIPLIER = float(os.environ.get("TRANSPORT_TRIP_TIMEOUT_MULTIPLIER", "3.0"))  # 3x estimated duration
TRIP_TIMEOUT_BUFFER_SECONDS = int(os.environ.get("TRANSPORT_TRIP_TIMEOUT_BUFFER_SECONDS", "1800"))  # 30 min buffer
# Hard maximum limits - no trip can exceed these regardless of estimates
TRIP_HARD_MAX_SECONDS = int(os.environ.get("TRANSPORT_TRIP_HARD_MAX_SECONDS", "14400"))  # 4 hours absolute max
TRIP_EN_ROUTE_MAX_SECONDS = int(os.environ.get("TRANSPORT_TRIP_EN_ROUTE_MAX_SECONDS", "3600"))  # 1 hour max en route
TRIP_ARRIVED_MAX_SECONDS = int(os.environ.get("TRANSPORT_TRIP_ARRIVED_MAX_SECONDS", "1800"))  # 30 min max at pickup
# Per-status minimum timeouts (fallback when no estimates available)
TRIP_IN_PROGRESS_MIN_SECONDS = int(os.environ.get("TRANSPORT_TRIP_IN_PROGRESS_MIN_SECONDS", "7200"))  # 2 hours
TRIP_PICKUP_ARRIVED_MIN_SECONDS = int(os.environ.get("TRANSPORT_TRIP_PICKUP_ARRIVED_MIN_SECONDS", "1800"))  # 30 min
TRIP_DRIVER_EN_ROUTE_MIN_SECONDS = int(os.environ.get("TRANSPORT_TRIP_DRIVER_EN_ROUTE_MIN_SECONDS", "3600"))  # 1 hour

# Enhanced timeout configuration
# Grace period for system outages (seconds) - trips won't be cancelled during this window after recovery
TRIP_GRACE_PERIOD_SECONDS = int(os.environ.get("TRANSPORT_TRIP_GRACE_PERIOD_SECONDS", "1800"))  # 30 min grace
# Maximum time for a trip to be considered "abandoned" even if parties are active (seconds)
TRIP_ABANDONED_MAX_SECONDS = int(os.environ.get("TRANSPORT_TRIP_ABANDONED_MAX_SECONDS", "86400"))  # 24 hours
# Minimum trip duration to apply "genuine long trip" logic (seconds) - below this, use stricter rules
TRIP_MIN_GENUINE_DURATION_SECONDS = int(os.environ.get("TRANSPORT_TRIP_MIN_GENUINE_DURATION_SECONDS", "600"))  # 10 min
# Driver/passenger activity TTL (seconds) - how long to consider a party "active" after last heartbeat
TRIP_ACTIVITY_TTL_SECONDS = int(os.environ.get("TRANSPORT_TRIP_ACTIVITY_TTL_SECONDS", "300"))  # 5 min
# Short trip threshold (seconds) - trips below this use stricter cancellation rules
TRIP_SHORT_THRESHOLD_SECONDS = int(os.environ.get("TRANSPORT_TRIP_SHORT_THRESHOLD_SECONDS", "1800"))  # 30 min
# Cancellation check interval for driver/passenger offline scenario (seconds)
TRIP_OFFLINE_CHECK_INTERVAL = int(os.environ.get("TRANSPORT_TRIP_OFFLINE_CHECK_INTERVAL", "3600"))  # 1 hour


def _with_app_context(fn):
    """Run *fn* inside a Flask app context.

    Same semantics as the established ``_with_app`` helper in
    app/notifications/events/tasks.py: reuse ``current_app`` when already
    inside one (tests, inline invocation), otherwise create the app
    defensively — these tasks execute under workers started without the
    ContextTask binding (``celery -A app.celery_app`` with no app passed to
    ``make_celery``), so DB access would otherwise raise
    "Working outside of application context". Decorator form (rather than
    the nested ``_run`` form) keeps the three task bodies untouched.
    """
    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            from flask import current_app
            if current_app:
                return fn(*args, **kwargs)
        except Exception:
            pass

        from app import create_app
        app = create_app()
        with app.app_context():
            return fn(*args, **kwargs)

    return wrapper


@celery_app.task(name="transport.offer_expiry_sweep", bind=True)
@_with_app_context
def offer_expiry_sweep(
    self,
    batch_size: int = 50,
    driver_cursor: int = 0,
    index_cursor: int = 0,
) -> dict:
    """Prune one small Redis SCAN page and yield before continuing."""
    from app.transport.services.offer_service import OfferService

    result = OfferService.sweep_expired_page(
        batch_size=batch_size,
        driver_cursor=driver_cursor,
        index_cursor=index_cursor,
    )
    if result.get("has_more"):
        try:
            self.apply_async(
                kwargs={
                    "batch_size": result["batch_size"],
                    "driver_cursor": result["driver_cursor"],
                    "index_cursor": result["index_cursor"],
                },
                countdown=5,
            )
            result["continuation_queued"] = True
        except Exception:
            logger.exception("Could not schedule next transport offer-expiry page")
            result["continuation_queued"] = False
    else:
        result["continuation_queued"] = False
    return result


@celery_app.task(name="transport.dispatch_recovery", bind=True)
@_with_app_context
def dispatch_recovery(
    self,
    batch: int = None,
    after_booking_id: int = 0,
) -> dict:
    """Rediscover a bounded page of CONFIRMED+unassigned bookings.

    Expired Redis offer-index cleanup is handled separately by
    transport.offer_expiry_sweep using incremental SCAN cursors. Redis is
    never authoritative — the booking stays CONFIRMED/unassigned until a
    driver's claim commits.
    """
    result = {}
    rediscovered = 0
    offers_created = 0
    # MATCH-01-owned safety net (review Condition 2): per booking,
    # check-then-rediscover. check_matching_outcome closes expired windows
    # (no_supply) and exhausted pools (all_rejected) idempotently; only
    # bookings still genuinely matching are re-offered. The rider page
    # render is the fast path; this beat catches riders who closed the tab.
    no_match_closed = []
    candidates = []
    batch_size = 10
    after_booking_id = max(0, int(after_booking_id))
    try:
        from flask import current_app

        from app.transport.services.matching_service import MatchingService

        configured_batch = (
            current_app.config.get("TRANSPORT_DISPATCH_RECOVERY_BATCH", 10)
            if batch is None else batch
        )
        batch_size = max(1, min(int(configured_batch), 25))
        window = int(current_app.config.get("TRANSPORT_MATCHING_WINDOW_SECONDS", 180))
        from app.transport.services.assignment_service import CLAIMABLE_STATUSES

        candidates = (
            Booking.query.filter(
                Booking.status.in_(CLAIMABLE_STATUSES),
                Booking.assigned_driver_id.is_(None),
                Booking.is_deleted.is_(False),
                Booking.id > after_booking_id,
            )
            .order_by(Booking.id.asc())
            .limit(batch_size)
            .all()
        )
        for booking in candidates:
            try:
                outcome = MatchingService.check_matching_outcome(booking.id)
            except Exception as e:
                logger.warning(
                    f"no_match sweep failed for booking {booking.id}: {e}")
                outcome = {}
            if outcome.get("terminal"):
                no_match_closed.append(
                    {"id": booking.id, "reason": outcome.get("reason")})
                continue
            offer_outcome = MatchingService.discover_and_offer(booking.id)
            rediscovered += 1
            offers_created += int(offer_outcome.get("offers_created", 0))

        result["rediscovered"] = rediscovered
        result["offers_created"] = offers_created
        result["no_match_closed"] = no_match_closed
        result["matching_window_seconds"] = window
        if no_match_closed:
            logger.info(
                f"Transport no_match sweep closed {len(no_match_closed)} "
                f"booking(s): {no_match_closed}")
    except Exception as e:
        logger.error(f"Transport dispatch recovery rediscovery failed: {e}", exc_info=True)
        result["rediscovery_error"] = str(e)
    finally:
        db.session.rollback()

    # Continue with the next keyset page as a separate task so the worker
    # returns to the broker between small slices. Failed items are still
    # passed over in this scan and are eligible again on the next Beat run.
    if candidates and len(candidates) >= batch_size:
        try:
            self.apply_async(
                kwargs={
                    "batch": batch_size,
                    "after_booking_id": candidates[-1].id,
                },
                countdown=5,
            )
            result["continuation_queued"] = True
        except Exception:
            logger.exception("Could not schedule next dispatch-recovery page")
            result["continuation_queued"] = False
    else:
        result["continuation_queued"] = False

    # Durable request-first offers have their own PostgreSQL lifecycle.
    # Expire unanswered attempts and resume requests that committed before
    # transient dispatch failure; this recovery path never creates a Booking.
    if after_booking_id == 0:
        try:
            from app.transport.services.ride_request_dispatch_service import (
                RideRequestDispatchService,
            )
            result["request_first_recovery"] = RideRequestDispatchService.recover_expired(
                batch=max(1, min(int(os.environ.get("TRANSPORT_REQUEST_RECOVERY_BATCH", "25")), 50))
            )
        except Exception:
            logger.error("Request-first dispatch recovery failed", exc_info=True)
            result["request_first_recovery"] = {"error": "recovery_failed"}

    if rediscovered:
        logger.info(
            f"Transport dispatch recovery rediscovered {rediscovered} booking(s), "
            f"created {offers_created} offer(s)"
        )
    return result


@celery_app.task(name="transport.stall_recovery", bind=True)
@_with_app_context
def stall_recovery(
    self,
    stall_seconds: int = None,
    dry_run: bool = False,
    batch: int = 25,
    after_booking_id: int = 0,
) -> dict:
    """Cancel bookings stuck ASSIGNED with no driver en-route.

    A booking satisfies the stall condition when:

        status == ASSIGNED
        AND driver_en_route_at IS NULL
        AND is_deleted IS FALSE
        AND driver_assigned_at is older than the stall timeout

    Recovered bookings transition through the canonical release path
    (AssignmentService.release, terminal status CANCELLED) so drivers and
    vehicles are freed only when no re-claimed active booking references
    them. No automatic driver replacement is attempted.

    Args:
        stall_seconds: Override for the stall timeout (default
            TRANSPORT_STALL_TIMEOUT_SECONDS env / 600).
        dry_run: When True, report candidates without mutating anything.

    Returns:
        dict: candidates found / recovered counts and booking ids.
    """
    try:
        if stall_seconds is None:
            from flask import current_app

            stall_seconds = int(
                current_app.config.get(
                    "TRANSPORT_STALL_TIMEOUT_SECONDS", TRANSPORT_STALL_TIMEOUT_SECONDS
                )
            )
        timeout = stall_seconds or TRANSPORT_STALL_TIMEOUT_SECONDS
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=timeout)

        batch = max(1, min(int(batch), 50))
        after_booking_id = max(0, int(after_booking_id))
        candidates = (
            Booking.query.filter(
                Booking.status == BookingStatus.ASSIGNED.value,
                Booking.driver_en_route_at.is_(None),
                Booking.is_deleted.is_(False),
                Booking.driver_assigned_at < cutoff,
                Booking.id > after_booking_id,
            )
            .order_by(Booking.id.asc())
            .limit(batch)
            .all()
        )

        recovered = []
        for booking in candidates:
            if dry_run:
                continue
            try:
                from app.transport.services.assignment_service import get_assignment_service

                get_assignment_service().release(
                    booking.id,
                    BookingStatus.CANCELLED,
                    actor=None,
                    reason="stall_timeout",
                    audit_extra={"stall_seconds": timeout},
                )
                recovered.append(booking.id)
                logger.info(
                    f"Stall recovery cancelled booking {booking.id} "
                    f"(ref {booking.booking_reference}) at timeout {timeout}s"
                )
                _notify_stall_cancelled(booking)
            except Exception as e:
                logger.warning(
                    f"Stall recovery failed to cancel booking {booking.id}: {e}",
                    exc_info=True,
                )

        if recovered:
            logger.info(
                f"Transport stall recovery handled {len(recovered)} "
                f"stalled booking(s): {recovered}"
            )
        continuation_queued = False
        if not dry_run and len(candidates) >= batch:
            try:
                self.apply_async(
                    kwargs={
                        "stall_seconds": timeout,
                        "dry_run": False,
                        "batch": batch,
                        "after_booking_id": candidates[-1].id,
                    },
                    countdown=5,
                )
                continuation_queued = True
            except Exception:
                logger.exception(
                    "Could not schedule the next stall-recovery batch; Beat will retry"
                )

        return {
            "candidates": [b.id for b in candidates],
            "recovered": recovered,
            "dry_run": dry_run,
            "timeout_seconds": timeout,
            "batch_size": batch,
            "continuation_queued": continuation_queued,
        }
    except Exception as e:
        logger.error(f"Transport stall recovery failed: {e}", exc_info=True)
        return {"candidates": [], "recovered": [], "error": str(e)}
    finally:
        db.session.rollback()


@celery_app.task(name="transport.trip_timeout_recovery", bind=True)
@_with_app_context
def trip_timeout_recovery(
    self,
    dry_run: bool = False,
    batch: int = 25,
    after_booking_id: int = 0,
) -> dict:
    """Cancel trips that have exceeded their expected duration.

    This task handles bookings stuck in active trip statuses:
    - IN_PROGRESS: trip started but never completed
    - PICKUP_ARRIVED: driver arrived but never started trip
    - DRIVER_EN_ROUTE: driver en route but never arrived

    Intelligent timeout calculation:
    1. If estimated_duration_minutes exists: timeout = estimated * MULTIPLIER + BUFFER
    2. Else if route_duration_s in booking_metadata: timeout = route_duration * MULTIPLIER + BUFFER
    3. Else use per-status minimums
    4. All timeouts capped at HARD_MAX_SECONDS (default 4 hours)
    5. Per-status hard caps also apply (EN_ROUTE=1hr, ARRIVED=30min)

    Recovered bookings transition through canonical release path
    (AssignmentService.release -> CANCELLED) freeing driver/vehicle.
    Passenger and driver are notified with recovery instructions.

    Args:
        dry_run: When True, report candidates without mutating.
        batch: Max bookings per task slice.
        after_booking_id: Keyset pagination cursor.

    Returns:
        dict: candidates found / recovered counts and booking ids.
    """
    try:
        from flask import current_app

        # Load configurable timeouts
        multiplier = float(
            current_app.config.get(
                "TRANSPORT_TRIP_TIMEOUT_MULTIPLIER", TRIP_TIMEOUT_MULTIPLIER
            )
        )
        buffer_seconds = int(
            current_app.config.get(
                "TRANSPORT_TRIP_TIMEOUT_BUFFER_SECONDS", TRIP_TIMEOUT_BUFFER_SECONDS
            )
        )
        hard_max = int(
            current_app.config.get(
                "TRANSPORT_TRIP_HARD_MAX_SECONDS", TRIP_HARD_MAX_SECONDS
            )
        )
        en_route_max = int(
            current_app.config.get(
                "TRANSPORT_TRIP_EN_ROUTE_MAX_SECONDS", TRIP_EN_ROUTE_MAX_SECONDS
            )
        )
        arrived_max = int(
            current_app.config.get(
                "TRANSPORT_TRIP_ARRIVED_MAX_SECONDS", TRIP_ARRIVED_MAX_SECONDS
            )
        )
        in_progress_min = int(
            current_app.config.get(
                "TRANSPORT_TRIP_IN_PROGRESS_MIN_SECONDS", TRIP_IN_PROGRESS_MIN_SECONDS
            )
        )
        arrived_min = int(
            current_app.config.get(
                "TRANSPORT_TRIP_PICKUP_ARRIVED_MIN_SECONDS", TRIP_PICKUP_ARRIVED_MIN_SECONDS
            )
        )
        en_route_min = int(
            current_app.config.get(
                "TRANSPORT_TRIP_DRIVER_EN_ROUTE_MIN_SECONDS", TRIP_DRIVER_EN_ROUTE_MIN_SECONDS
            )
        )

        batch = max(1, min(int(batch), 50))
        after_booking_id = max(0, int(after_booking_id))
        now = datetime.now(timezone.utc)

        # Statuses that indicate an active trip that could be stuck
        active_statuses = [
            BookingStatus.IN_PROGRESS.value,
            BookingStatus.PICKUP_ARRIVED.value,
            BookingStatus.DRIVER_EN_ROUTE.value,
        ]

        candidates = (
            Booking.query.filter(
                Booking.status.in_(active_statuses),
                Booking.is_deleted.is_(False),
                Booking.id > after_booking_id,
            )
            .order_by(Booking.id.asc())
            .limit(batch)
            .all()
        )

        recovered = []
        skipped = []
        for booking in candidates:
            try:
                # Calculate intelligent timeout for this booking
                timeout_seconds = _calculate_trip_timeout(
                    booking,
                    multiplier=multiplier,
                    buffer_seconds=buffer_seconds,
                    hard_max=hard_max,
                    en_route_max=en_route_max,
                    arrived_max=arrived_max,
                    in_progress_min=in_progress_min,
                    arrived_min=arrived_min,
                    en_route_min=en_route_min,
                )

                # Determine the reference timestamp based on status
                ref_time = _get_trip_reference_time(booking)
                if ref_time is None:
                    skipped.append({
                        "booking_id": booking.id,
                        "reason": "no_reference_timestamp",
                    })
                    continue

                elapsed = (now - ref_time).total_seconds()
                if elapsed < timeout_seconds:
                    skipped.append({
                        "booking_id": booking.id,
                        "reason": "not_overdue",
                        "elapsed_seconds": elapsed,
                        "timeout_seconds": timeout_seconds,
                    })
                    continue

                if dry_run:
                    skipped.append({
                        "booking_id": booking.id,
                        "reason": "dry_run_would_recover",
                        "elapsed_seconds": elapsed,
                        "timeout_seconds": timeout_seconds,
                    })
                    continue

                # Canonical release via AssignmentService
                from app.transport.services.assignment_service import get_assignment_service

                get_assignment_service().release(
                    booking.id,
                    BookingStatus.CANCELLED,
                    actor=None,
                    reason="trip_timeout",
                    audit_extra={
                        "timeout_seconds": timeout_seconds,
                        "elapsed_seconds": elapsed,
                        "status_when_cancelled": booking.status,
                        "reference_time": ref_time.isoformat(),
                    },
                )
                recovered.append(booking.id)
                logger.info(
                    f"Trip timeout recovery cancelled booking {booking.id} "
                    f"(ref {booking.booking_reference}) after {elapsed:.0f}s "
                    f"(timeout: {timeout_seconds}s, status: {booking.status})"
                )
                _notify_trip_timeout_cancelled(booking, elapsed, timeout_seconds)

            except Exception as e:
                logger.warning(
                    f"Trip timeout recovery failed for booking {booking.id}: {e}",
                    exc_info=True,
                )
                skipped.append({
                    "booking_id": booking.id,
                    "reason": "error",
                    "error": str(e),
                })

        if recovered:
            logger.info(
                f"Transport trip timeout recovery handled {len(recovered)} "
                f"overstayed trip(s): {recovered}"
            )

        continuation_queued = False
        if not dry_run and len(candidates) >= batch:
            try:
                self.apply_async(
                    kwargs={
                        "dry_run": False,
                        "batch": batch,
                        "after_booking_id": candidates[-1].id,
                    },
                    countdown=5,
                )
                continuation_queued = True
            except Exception:
                logger.exception(
                    "Could not schedule next trip-timeout-recovery batch; Beat will retry"
                )

        return {
            "candidates": [b.id for b in candidates],
            "recovered": recovered,
            "skipped": skipped,
            "dry_run": dry_run,
            "batch_size": batch,
            "continuation_queued": continuation_queued,
        }
    except Exception as e:
        logger.error(f"Transport trip timeout recovery failed: {e}", exc_info=True)
        return {"candidates": [], "recovered": [], "error": str(e)}
    finally:
        db.session.rollback()


def _calculate_trip_timeout(
    booking: Booking,
    multiplier: float,
    buffer_seconds: int,
    hard_max: int,
    en_route_max: int,
    arrived_max: int,
    in_progress_min: int,
    arrived_min: int,
    en_route_min: int,
) -> int:
    """Calculate intelligent timeout for a booking based on its data.

    Priority:
    1. estimated_duration_minutes (from booking creation)
    2. route_duration_s from booking_metadata (road network route)
    3. Per-status minimums

    All results capped at hard_max and per-status hard caps.
    """
    metadata = booking.booking_metadata or {}
    if not isinstance(metadata, dict):
        metadata = {}

    # Try estimated_duration_minutes first (set at booking creation)
    estimated_min = booking.estimated_duration_minutes
    if estimated_min and estimated_min > 0:
        timeout = int(estimated_min * 60 * multiplier) + buffer_seconds
        logger.debug(f"Booking {booking.id}: using estimated_duration {estimated_min}min -> {timeout}s")
    else:
        # Fallback: route_duration_s from road network calculation
        route_duration = metadata.get("route_duration_s")
        if route_duration and isinstance(route_duration, (int, float)) and route_duration > 0:
            timeout = int(route_duration * multiplier) + buffer_seconds
            logger.debug(f"Booking {booking.id}: using route_duration {route_duration}s -> {timeout}s")
        else:
            # Final fallback: per-status minimums
            status = booking.status
            if status == BookingStatus.IN_PROGRESS.value:
                timeout = in_progress_min
            elif status == BookingStatus.PICKUP_ARRIVED.value:
                timeout = arrived_min
            elif status == BookingStatus.DRIVER_EN_ROUTE.value:
                timeout = en_route_min
            else:
                timeout = in_progress_min  # conservative default
            logger.debug(f"Booking {booking.id}: using status fallback {status} -> {timeout}s")

    # Apply hard maximum caps
    timeout = min(timeout, hard_max)
    
    # Per-status hard caps (additional safety)
    status = booking.status
    if status == BookingStatus.DRIVER_EN_ROUTE.value:
        timeout = min(timeout, en_route_max)
    elif status == BookingStatus.PICKUP_ARRIVED.value:
        timeout = min(timeout, arrived_max)
    # IN_PROGRESS only gets the global hard_max

    return timeout


def _get_trip_reference_time(booking: Booking) -> datetime | None:
    """Get the reference timestamp for trip timeout calculation.

    Returns the most relevant timestamp based on status:
    - IN_PROGRESS: driver_en_route_at -> pickup_actual_time -> pickup_time -> created_at
    - PICKUP_ARRIVED: pickup_actual_time -> pickup_time -> driver_en_route_at -> created_at
    - DRIVER_EN_ROUTE: driver_en_route_at -> pickup_time -> created_at
    """
    status = booking.status

    if status == BookingStatus.IN_PROGRESS.value:
        # Trip has started - use actual start time if available
        if booking.pickup_actual_time:
            return _ensure_utc(booking.pickup_actual_time)
        if booking.pickup_time:
            return _ensure_utc(booking.pickup_time)
        if booking.driver_en_route_at:
            return _ensure_utc(booking.driver_en_route_at)
    elif status == BookingStatus.PICKUP_ARRIVED.value:
        # Driver arrived at pickup
        if booking.pickup_actual_time:
            return _ensure_utc(booking.pickup_actual_time)
        if booking.pickup_time:
            return _ensure_utc(booking.pickup_time)
        if booking.driver_en_route_at:
            return _ensure_utc(booking.driver_en_route_at)
    elif status == BookingStatus.DRIVER_EN_ROUTE.value:
        # Driver en route to pickup
        if booking.driver_en_route_at:
            return _ensure_utc(booking.driver_en_route_at)
        if booking.pickup_time:
            return _ensure_utc(booking.pickup_time)

    # Final fallback: created_at
    if booking.created_at:
        return _ensure_utc(booking.created_at)

    return None


def _ensure_utc(dt) -> datetime:
    """Ensure datetime is timezone-aware UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _notify_trip_timeout_cancelled(booking: Booking, elapsed: float, timeout: int) -> None:
    """Notify passenger and driver of trip timeout cancellation.

    Includes recovery instructions for false positives.
    """
    try:
        from app.notifications.models import NotificationModule, NotificationType
        from app.notifications.services import NotificationService

        # Passenger notification
        NotificationService.send(
            user_id=booking.user_id,
            notification_type=NotificationType.BOOKING_CANCELLED,
            title="Your ride was cancelled due to timeout",
            message=(
                f"Booking #{booking.booking_reference} was automatically cancelled "
                f"after the trip exceeded the expected duration ({int(elapsed/60)} min elapsed)."
            ),
            data={
                "booking_id": booking.id,
                "reason": "trip_timeout",
                "elapsed_minutes": int(elapsed / 60),
                "timeout_minutes": int(timeout / 60),
                "recovery_url": f"/transport/rides/{booking.booking_reference}/recover",
            },
            channels=["in_app"],
            module=NotificationModule.TRANSPORT,
        )

        # Driver notification (if assigned)
        if booking.assigned_driver_id:
            from app.transport.models import DriverProfile
            driver = db.session.get(DriverProfile, booking.assigned_driver_id)
            if driver and driver.user_id:
                NotificationService.send(
                    user_id=driver.user_id,
                    notification_type=NotificationType.BOOKING_CANCELLED,
                    title="Trip cancelled due to timeout",
                    message=(
                        f"Booking #{booking.booking_reference} was automatically cancelled "
                        f"due to trip timeout. The trip exceeded {int(timeout/60)} minutes."
                    ),
                    data={
                        "booking_id": booking.id,
                        "reason": "trip_timeout",
                        "recovery_url": f"/transport/drivers/trips/{booking.booking_reference}/recover",
                    },
                    channels=["in_app"],
                    module=NotificationModule.TRANSPORT,
                )
    except Exception as e:
        logger.warning(
            f"Trip timeout notification for booking {booking.id} failed: {e}"
        )


def _notify_stall_cancelled(booking: Booking) -> None:
    """Best-effort durable passenger notification after a stall cancel.

    Never raises: a broken notification transport must not fail the task.
    """
    try:
        from app.notifications.models import NotificationModule, NotificationType
        from app.notifications.services import NotificationService

        NotificationService.send(
            user_id=booking.user_id,
            notification_type=NotificationType.BOOKING_CANCELLED,
            title="Your ride was cancelled",
            message=(
                f"Booking #{booking.booking_reference} was cancelled because "
                "the driver did not begin the trip in time."
            ),
            data={"booking_id": booking.id, "reason": "stall_timeout"},
            channels=["in_app"],
            module=NotificationModule.TRANSPORT,
        )
    except Exception as e:
        logger.warning(
            f"Stall-cancel notification for booking {booking.id} failed: {e}"
        )


@celery_app.task(name="transport.scheduled_route_execution", bind=True)
@_with_app_context
def scheduled_route_execution(
    self,
    batch: int = None,
    dry_run: bool = False,
    route_id: int = None,
    departure_marker: str = None,
    after_booking_id: int = 0,
) -> dict:
    """Claim at most one due route and dispatch a bounded page of bookings.

    A continuation is tied to the exact claimed last_departure marker.
    This allows large routes to yield between pages without requiring a
    schema change or claiming the same departure twice. The regular Beat
    invocation starts a new route scan; a failed booking remains eligible
    for the normal dispatch-recovery sweep.
    """
    result = {
        "considered": 0,
        "candidates": [],
        "claimed": [],
        "route_id": route_id,
        "bookings_dispatched": [],
        "offers_created": 0,
        "batch_size": 10,
        "continuation_queued": False,
        "dry_run": dry_run,
    }
    try:
        from flask import current_app

        from app.transport.services.assignment_service import CLAIMABLE_STATUSES
        from app.transport.services.matching_service import MatchingService

        configured_batch = (
            current_app.config.get("TRANSPORT_SCHEDULED_ROUTE_BOOKING_BATCH", 10)
            if batch is None else batch
        )
        batch_size = max(1, min(int(configured_batch), 25))
        result["batch_size"] = batch_size
        after_booking_id = max(0, int(after_booking_id))
        now = datetime.now(timezone.utc)

        if route_id is None:
            due_route = (
                ScheduledRoute.query.filter(
                    ScheduledRoute.next_departure.is_not(None),
                    ScheduledRoute.next_departure <= now,
                    ScheduledRoute.is_active.is_(True),
                    ScheduledRoute.is_cancelled.is_(False),
                    ScheduledRoute.is_deleted.is_(False),
                    or_(
                        ScheduledRoute.last_departure.is_(None),
                        ScheduledRoute.last_departure < ScheduledRoute.next_departure,
                    ),
                )
                .order_by(ScheduledRoute.next_departure.asc(), ScheduledRoute.id.asc())
                .first()
            )
            if due_route is None:
                return result

            result["considered"] = 1
            result["candidates"] = [due_route.id]
            if dry_run:
                return result

            departure_at = due_route.next_departure
            claimed = (
                ScheduledRoute.query.filter(
                    ScheduledRoute.id == due_route.id,
                    ScheduledRoute.is_active.is_(True),
                    ScheduledRoute.is_cancelled.is_(False),
                    ScheduledRoute.is_deleted.is_(False),
                    or_(
                        ScheduledRoute.last_departure.is_(None),
                        ScheduledRoute.last_departure < ScheduledRoute.next_departure,
                    ),
                )
                .update(
                    {ScheduledRoute.last_departure: departure_at},
                    synchronize_session=False,
                )
            )
            db.session.commit()
            if claimed != 1:
                result["claim_skipped"] = True
                return result

            route_id = due_route.id
            departure_marker = departure_at.isoformat()
            after_booking_id = 0
            result["route_id"] = route_id
            result["claimed"] = [route_id]
        else:
            # Continue only the exact departure originally claimed. A
            # cancelled/deleted route or changed marker stops continuation.
            route = db.session.get(ScheduledRoute, int(route_id))
            if route is None or not (
                route.is_active and not route.is_cancelled and not route.is_deleted
            ):
                result["stopped"] = "route_unavailable"
                return result
            if not departure_marker:
                result["stopped"] = "missing_departure_marker"
                return result
            try:
                expected_departure = datetime.fromisoformat(departure_marker)
            except ValueError:
                result["stopped"] = "invalid_departure_marker"
                return result
            if route.last_departure is None or route.last_departure != expected_departure:
                result["stopped"] = "departure_marker_changed"
                return result

        # The route is claimed already. Read one booking page, then return
        # control to the broker before scheduling the next page.
        bookings = (
            Booking.query.filter(
                Booking.assigned_route_id == route_id,
                Booking.status.in_(CLAIMABLE_STATUSES),
                Booking.assigned_driver_id.is_(None),
                Booking.is_deleted.is_(False),
                Booking.id > after_booking_id,
            )
            .order_by(Booking.id.asc())
            .limit(batch_size)
            .all()
        )

        for booking in bookings:
            try:
                outcome = MatchingService.discover_and_offer(booking.id)
                result["bookings_dispatched"].append(booking.id)
                result["offers_created"] += int(outcome.get("offers_created", 0))
            except Exception:
                db.session.rollback()
                logger.exception(
                    "Scheduled route %s dispatch failed for booking %s",
                    route_id,
                    booking.id,
                )

        if len(bookings) >= batch_size:
            try:
                self.apply_async(
                    kwargs={
                        "batch": batch_size,
                        "dry_run": False,
                        "route_id": route_id,
                        "departure_marker": departure_marker,
                        "after_booking_id": bookings[-1].id,
                    },
                    countdown=5,
                )
                result["continuation_queued"] = True
            except Exception:
                logger.exception(
                    "Could not schedule next scheduled-route booking page for route %s",
                    route_id,
                )

        result["examined"] = len(bookings)
        result["after_booking_id"] = (
            bookings[-1].id if bookings else after_booking_id
        )
        logger.info(
            "Scheduled route %s departure %s examined %s bookings; dispatched %s; continuation=%s",
            route_id,
            departure_marker,
            len(bookings),
            len(result["bookings_dispatched"]),
            result["continuation_queued"],
        )
    except Exception as e:
        logger.error("Scheduled-route execution failed: %s", e, exc_info=True)
        result["error"] = str(e)
    finally:
        db.session.rollback()

    return result


@celery_app.task(name="transport.scheduled_booking_dispatch", bind=True)
@_with_app_context
def scheduled_booking_dispatch(
    self,
    batch: int = None,
    dry_run: bool = False,
    after_booking_id: int = 0,
) -> dict:
    """Release a bounded page of due SCHEDULED bookings into matching.

    Uses a stable Booking.id cursor so each continuation handles a small page.
    The next regular Beat run starts again at ID zero and catches bookings
    created after an earlier continuation passed their ID.
    """
    result = {
        "considered": 0,
        "confirmed": [],
        "dispatched": [],
        "offers_created": 0,
        "skipped": {},
        "dry_run": dry_run,
        "continuation_queued": False,
    }
    due_bookings = []
    try:
        from flask import current_app

        from app.transport.services.booking_service import get_booking_service
        from app.transport.services.matching_service import MatchingService

        configured_batch = (
            current_app.config.get("TRANSPORT_SCHEDULED_DISPATCH_BATCH", 25)
            if batch is None else batch
        )
        batch = max(1, min(int(configured_batch), 50))
        after_booking_id = max(0, int(after_booking_id))

        now = datetime.now(timezone.utc)
        horizon = now + timedelta(
            minutes=MatchingService._scheduled_dispatch_lead_minutes()
        )

        scheduled_mode = or_(
            Booking.pickup_mode == "scheduled",
            and_(
                Booking.pickup_mode.is_(None),
                Booking.booking_metadata["booking_mode"].astext == "scheduled",
            ),
        )
        due_bookings = (
            Booking.query.filter(
                Booking.status.in_(
                    (
                        BookingStatus.CONFIRMED.value,
                        BookingStatus.PENDING_PAYMENT.value,
                    )
                ),
                Booking.assigned_driver_id.is_(None),
                Booking.assigned_vehicle_id.is_(None),
                Booking.is_deleted.is_(False),
                Booking.pickup_time.is_not(None),
                Booking.pickup_time <= horizon,
                scheduled_mode,
                Booking.id > after_booking_id,
            )
            .order_by(Booking.id.asc())
            .limit(batch)
            .all()
        )

        for booking in due_bookings:
            result["considered"] += 1
            if dry_run:
                result["dispatched"].append(booking.id)
                continue
            try:
                if booking.status == BookingStatus.PENDING_PAYMENT.value:
                    payment_method = str(
                        getattr(booking, "payment_method", "") or ""
                    ).strip().lower()
                    if payment_method != "cash":
                        result["skipped"][booking.id] = "awaiting_payment"
                        continue
                    get_booking_service().transition_status(
                        booking.id,
                        BookingStatus.CONFIRMED,
                        reason="scheduled_release",
                        initiated_by="system",
                    )
                    result["confirmed"].append(booking.id)

                not_due = MatchingService.scheduled_not_due_reason(booking)
                if not_due:
                    result["skipped"][booking.id] = not_due
                    continue

                outcome = MatchingService.discover_and_offer(booking.id)
                result["dispatched"].append(booking.id)
                result["offers_created"] += int(outcome.get("offers_created", 0))
            except Exception as e:
                db.session.rollback()
                logger.warning(
                    "Scheduled release failed for booking %s: %s",
                    booking.id,
                    e,
                )
                result["skipped"][booking.id] = "error"

        continuation_queued = False
        if not dry_run and len(due_bookings) >= batch:
            try:
                self.apply_async(
                    kwargs={
                        "batch": batch,
                        "dry_run": False,
                        "after_booking_id": due_bookings[-1].id,
                    },
                    countdown=5,
                )
                continuation_queued = True
            except Exception:
                logger.exception(
                    "Could not schedule the next scheduled-booking dispatch page"
                )
        result["continuation_queued"] = continuation_queued
    except Exception as e:
        logger.error(
            "Scheduled-booking dispatch failed: %s",
            e,
            exc_info=True,
        )
        result["error"] = str(e)
    finally:
        db.session.rollback()

    return result

# =============================================================================
# ENHANCED HELPER FUNCTIONS FOR TRIP TIMEOUT RECOVERY
# =============================================================================

def _check_abandoned_trip(booking: Booking, now: datetime, abandoned_max: int, activity_ttl: int) -> dict:
    """
    Check if a trip is abandoned (both driver and passenger offline for >24hrs).
    
    Returns: {"abandoned": bool, "details": str}
    """
    try:
        from app.transport.models import DriverProfile
        from app.transport.services.tracking_service import get_tracking_service
        
        driver = None
        if booking.assigned_driver_id:
            driver = db.session.get(DriverProfile, booking.assigned_driver_id)
        
        # Check driver activity
        driver_active = False
        if driver and driver.last_seen_at:
            driver_last_seen = _ensure_utc(driver.last_seen_at)
            driver_offline_duration = (now - driver_last_seen).total_seconds()
            driver_active = driver_offline_duration < activity_ttl
        
        # Check passenger activity (via location updates or polling)
        passenger_active = False
        # For passenger, we check if they've been polling for trip updates
        # This could be via last_location on user or recent API calls
        if booking.user_id:
            from app.identity.models.user import User
            user = db.session.get(User, booking.user_id)
            if user and user.last_login:
                user_last_login = _ensure_utc(user.last_login)
                user_offline_duration = (now - user_last_login).total_seconds()
                passenger_active = user_offline_duration < activity_ttl
        
        # Both offline for > abandoned_max
        driver_offline_long = driver and driver.last_seen_at and (now - _ensure_utc(driver.last_seen_at)).total_seconds() > abandoned_max
        passenger_offline_long = True  # Default to true, will be refined
        
        if booking.user_id:
            from app.identity.models.user import User
            user = db.session.get(User, booking.user_id)
            if user and user.last_login:
                user_offline_duration = (now - _ensure_utc(user.last_login)).total_seconds()
                passenger_offline_long = user_offline_duration > abandoned_max
        
        abandoned = False
        details = ""
        if driver and driver_offline_long and passenger_offline_long:
            abandoned = True
            details = f"driver_offline_since={driver.last_seen_at}, passenger_offline_since={user.last_login if 'user' in locals() else 'unknown'}"
        elif not driver and passenger_offline_long:
            # No driver assigned but passenger abandoned
            abandoned = True
            details = f"no_driver_assigned, passenger_offline_since={user.last_login if 'user' in locals() else 'unknown'}"
        
        return {"abandoned": abandoned, "details": details}
    except Exception as e:
        logger.warning(f"Error checking abandoned trip for booking {booking.id}: {e}")
        return {"abandoned": False, "details": f"error: {e}"}


def _was_system_outage_during(ref_time: datetime, now: datetime, grace_period: int) -> bool:
    """
    Check if there was a system outage during the trip duration.
    
    This is a placeholder - in production, you'd check against an outage log/DB table.
    For now, checks if the trip started during a known maintenance window.
    """
    try:
        # Check if there's an outage log file or Redis key
        # This is a simplified check - in production, check actual outage records
        from app.extensions import redis_client
        
        # Check Redis for system outage flag during this period
        # Outage keys would be set like: "system:outage:{start_timestamp}"
        outage_keys = redis_client.keys("system:outage:*")
        for key in outage_keys:
            try:
                outage_start = int(key.split(":")[-1])
                outage_start_dt = datetime.fromtimestamp(outage_start, tz=timezone.utc)
                # If outage started during the trip, apply grace period
                if ref_time <= outage_start_dt <= now:
                    return True
            except (ValueError, IndexError):
                continue
    except Exception:
        pass
    return False


def _check_short_trip_offline(booking: Booking, now: datetime, activity_ttl: int, offline_check: int) -> dict:
    """
    Check short trip scenario where both parties are offline.
    
    Returns: {"should_cancel": bool, "driver_offline_passenger_active": bool, "details": str}
    """
    try:
        from app.transport.models import DriverProfile
        from app.identity.models.user import User
        
        driver_active = False
        passenger_active = False
        
        # Check driver
        if booking.assigned_driver_id:
            driver = db.session.get(DriverProfile, booking.assigned_driver_id)
            if driver and driver.last_seen_at:
                driver_last_seen = _ensure_utc(driver.last_seen_at)
                driver_offline_duration = (now - driver_last_seen).total_seconds()
                driver_active = driver_offline_duration < activity_ttl
        
        # Check passenger
        if booking.user_id:
            user = db.session.get(User, booking.user_id)
            if user and user.last_login:
                user_last_login = _ensure_utc(user.last_login)
                user_offline_duration = (now - user_last_login).total_seconds()
                passenger_active = user_offline_duration < activity_ttl
        
        # Short trip with both offline for > offline_check interval
        if not driver_active and not passenger_active:
            return {
                "should_cancel": True,
                "driver_offline_passenger_active": False,
                "details": f"short_trip_both_offline_driver_offline={not driver_active}_passenger_offline={not passenger_active}"
            }
        
        # Driver offline but passenger active
        if not driver_active and passenger_active:
            return {
                "should_cancel": False,
                "driver_offline_passenger_active": True,
                "details": "driver_offline_passenger_polling"
            }
        
        return {"should_cancel": False, "driver_offline_passenger_active": False, "details": "at_least_one_active"}
    except Exception as e:
        logger.warning(f"Error checking short trip offline for booking {booking.id}: {e}")
        return {"should_cancel": False, "driver_offline_passenger_active": False, "details": f"error: {e}"}


def _check_party_activity(booking: Booking, now: datetime, activity_ttl: int) -> dict:
    """
    Check if driver or passenger have recent activity.
    
    Returns: {"driver_active": bool, "passenger_active": bool}
    """
    driver_active = False
    passenger_active = False
    
    try:
        from app.transport.models import DriverProfile
        from app.identity.models.user import User
        from app.transport.services.tracking_service import get_tracking_service
        
        # Check driver via last_seen_at
        if booking.assigned_driver_id:
            driver = db.session.get(DriverProfile, booking.assigned_driver_id)
            if driver and driver.last_seen_at:
                driver_last_seen = _ensure_utc(driver.last_seen_at)
                driver_offline_duration = (now - driver_last_seen).total_seconds()
                driver_active = driver_offline_duration < activity_ttl
        
        # Check passenger via last_login
        if booking.user_id:
            user = db.session.get(User, booking.user_id)
            if user and user.last_login:
                user_last_login = _ensure_utc(user.last_login)
                user_offline_duration = (now - user_last_login).total_seconds()
                passenger_active = user_offline_duration < activity_ttl
        
    except Exception as e:
        logger.warning(f"Error checking party activity for booking {booking.id}: {e}")
    
    return {"driver_active": driver_active, "passenger_active": passenger_active}


def _cancel_with_reason(booking: Booking, reason: str, elapsed: float, timeout: int, details: str) -> None:
    """
    Cancel booking with specific reason and audit trail.
    """
    from app.transport.services.assignment_service import get_assignment_service
    
    get_assignment_service().release(
        booking.id,
        BookingStatus.CANCELLED,
        actor=None,
        reason=reason,
        audit_extra={
            "timeout_seconds": timeout,
            "elapsed_seconds": elapsed,
            "status_when_cancelled": booking.status,
            "cancel_reason": reason,
            "cancel_details": details,
        },
    )
    logger.info(
        f"Trip timeout recovery cancelled booking {booking.id} "
        f"(ref {booking.booking_reference}) after {elapsed:.0f}s "
        f"(reason: {reason}, details: {details})"
    )
    _notify_trip_timeout_cancelled(booking, elapsed, timeout)


# Add recovery endpoint markers (these should be implemented in routes)
# Recovery endpoints:
# POST /transport/rides/{booking_reference}/recover - passenger recovers
# POST /transport/drivers/trips/{booking_reference}/recover - driver recovers
# Both endpoints should:
# 1. Verify the booking was cancelled via trip_timeout/abandoned_trip
# 2. Verify the requester is the passenger/driver
# 3. Restore booking to IN_PROGRESS (or appropriate status)
# 4. Re-assign driver/vehicle if they're still available
# 5. Log recovery in audit trail