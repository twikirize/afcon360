# app/transport/services/assignment_service.py
"""
AFCON360 Transport - Canonical Dispatch Assignment Service (TH-3-D2).

Single authority for claim (atomic driver+vehicle assignment) and release
(resource-freeing terminal transitions). Every assignment path -- admin
assign, driver offer accept, dispatch recovery -- MUST converge here.

Decision A compliance: zero schema change. This module executes guarded
SQL UPDATE statements against the existing tables only; no new tables,
columns, enums, CHECK constraints, or migrations.
"""
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import sqlalchemy as sa
from flask import current_app

from app.extensions import db
from app.transport.models import (
    Booking,
    DriverProfile,
    DriverVehicleHistory,
    Vehicle,
    BookingStatus,
    ComplianceStatus,
    LocationLifecycleEvent,
)
from app.geo.models import LocationObservation
from app.utils.audit import audit_log

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Status sets -- single source of truth for active-assignment semantics
# ---------------------------------------------------------------------------

ACTIVE_ASSIGNMENT_STATUSES = frozenset({
    BookingStatus.ASSIGNED.value,
    BookingStatus.DRIVER_EN_ROUTE.value,
    BookingStatus.PICKUP_ARRIVED.value,
    BookingStatus.IN_PROGRESS.value,
    BookingStatus.DISPUTED.value,
})

TERMINAL_RELEASE_STATUSES = frozenset({
    BookingStatus.COMPLETED.value,
    BookingStatus.CANCELLED.value,
    BookingStatus.NO_SHOW.value,
})

CLAIMABLE_STATUSES = frozenset({BookingStatus.CONFIRMED.value})

VEHICLE_ACTIVE_STATUS = "active"


class DispatchClaimError(Exception):
    """Typed failure surfaced by the canonical assignment service.

    ``kind`` is a stable machine-readable code used by API layers and tests:
    booking_unavailable, driver_unavailable, vehicle_unavailable,
    unauthorized, invalid_state, offer_expired, offer_conflict.
    """

    def __init__(self, kind: str, message: str, **context: Any):
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.context = context or {}


def _invalidate_booking_read_cache(booking_id: int) -> None:
    """Drop the cached ``BookingService.get_booking`` dict after an
    assignment write (claim/release). The read cache lives 300s and no
    assignment path may leave it serving a pre-transition status.
    Best-effort and never fatal: a failed invalidation must not roll
    back an already-committed assignment. Lazy import avoids a
    booking_service <-> assignment_service import cycle."""
    try:
        from app.transport.services import get_booking_service
        get_booking_service()._invalidate_booking_caches(booking_id)
    except Exception:
        logger.warning("booking read-cache invalidation failed for %s",
                       booking_id, exc_info=True)


def _actor_is_admin(actor) -> bool:
    """Admin/owner/super_admin detection that does not depend on a request.

    ``flask.session`` is unavailable outside request contexts (tests, beat
    tasks), so this walks the actor's assigned roles directly.
    """
    if actor is None:
        return False
    for ur in getattr(actor, "roles", None) or []:
        role = getattr(ur, "role", None)
        if role is not None and role.name in ("admin", "super_admin", "owner"):
            return True
    return False


class AssignmentService:
    """Canonical dispatch assignment service (claim / release)."""

    # ------------------------------------------------------------------ #
    # Claim
    # ------------------------------------------------------------------ #
    @staticmethod
    def claim(
        booking_ref: str,
        driver_id: int,
        vehicle_id: int,
        *,
        actor=None,
        force: bool = False,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """Atomically claim a CONFIRMED, unassigned booking for one
        (driver, vehicle) pair.

        All three guarded UPDATEs run in a single transaction; if any guard
        fails the whole transaction is rolled back and a typed
        ``DispatchClaimError`` is raised. A successful claim commits, frees
        the driver/vehicle from further claiming, and returns the result.

        ``force`` is admin-only and MAY relax the driver's ``is_online`` /
        readiness and the vehicle readiness gates. It NEVER relaxes the
        booking state gate, the reverse active-booking conflict check, or
        any ownership/authorization/transaction guarantee.
        """
        if force and not _actor_is_admin(actor):
            raise DispatchClaimError(
                "unauthorized",
                "force claims are restricted to admin/super_admin/owner actors",
            )

        booking_row = db.session.execute(
            sa.select(
                Booking.__table__.c.id,
                Booking.__table__.c.user_id,
                Booking.__table__.c.booking_reference,
                Booking.__table__.c.service_type,
                Booking.__table__.c.passenger_count,
                Booking.__table__.c.pickup_location,
                Booking.__table__.c.booking_metadata,
            ).where(Booking.__table__.c.booking_reference == booking_ref)
        ).first()
        if booking_row is None:
            raise DispatchClaimError(
                "booking_unavailable", "booking not found", booking_ref=booking_ref
            )
        booking_id = booking_row.id
        passenger_user_id = booking_row.user_id

        now = datetime.now(timezone.utc)
        forced = bool(force)

        # r0 - acquire driver row lock first to establish total lock order
        r0 = db.session.execute(
            sa.select(DriverProfile.__table__.c.id)
            .where(DriverProfile.__table__.c.id == driver_id)
            .with_for_update()
        )
        if r0.first() is None:
            db.session.rollback()
            raise DispatchClaimError(
                "driver_unavailable",
                "driver not found",
                driver_id=driver_id,
                booking_ref=booking_ref,
            )

        # The force flag does not bypass a terminal/expired override. The
        # driver must first complete a successful normal go-live transition.
        from app.transport.services.admin_online_override_service import (
            AdminOnlineOverrideService,
        )
        locked_driver = (
            DriverProfile.query
            .filter_by(id=driver_id, is_deleted=False)
            .with_for_update()
            .populate_existing()
            .first()
        )
        # Re-evaluate against UTC after acquiring the driver lock. A request
        # that waited behind another transaction must not use a pre-lock time
        # from before the override expiry boundary.
        claim_now = datetime.now(timezone.utc)
        if (
            locked_driver is None
            or AdminOnlineOverrideService.requires_normal_reactivation(
                locked_driver, now=claim_now
            )
        ):
            db.session.rollback()
            raise DispatchClaimError(
                "driver_unavailable",
                "driver override is expired/revoked and normal go-live reactivation is required",
                driver_id=driver_id,
                booking_ref=booking_ref,
            )

        # The Driver must still hold this exact active vehicle assignment.
        # Lock the history row so an assignment change cannot race between
        # offer acceptance and the subsequent vehicle claim.
        active_assignments = db.session.execute(
            sa.select(
                DriverVehicleHistory.__table__.c.id,
                DriverVehicleHistory.__table__.c.driver_id,
                DriverVehicleHistory.__table__.c.vehicle_id,
            )
            .where(
                sa.or_(
                    DriverVehicleHistory.__table__.c.driver_id == driver_id,
                    DriverVehicleHistory.__table__.c.vehicle_id == vehicle_id,
                ),
                DriverVehicleHistory.__table__.c.ended_at.is_(None),
                DriverVehicleHistory.__table__.c.is_deleted.is_(False),
            )
            .with_for_update()
        ).all()
        if (
            len(active_assignments) != 1
            or int(active_assignments[0].driver_id) != int(driver_id)
            or int(active_assignments[0].vehicle_id) != int(vehicle_id)
        ):
            db.session.rollback()
            raise DispatchClaimError(
                "vehicle_unavailable",
                "vehicle is not the Driver's current active assignment",
                driver_id=driver_id,
                vehicle_id=vehicle_id,
                booking_ref=booking_ref,
            )

        from app.transport.services.availability_service import (
            vehicle_source_is_authorized,
        )
        if not vehicle_source_is_authorized(
            driver_id=driver_id,
            vehicle_id=vehicle_id,
            service_type=booking_row.service_type,
            lock=True,
        ):
            db.session.rollback()
            raise DispatchClaimError(
                "vehicle_unavailable",
                "vehicle source or driver authorization is no longer active",
                driver_id=driver_id,
                vehicle_id=vehicle_id,
                booking_ref=booking_ref,
            )

        if not forced:
            booking_metadata = booking_row.booking_metadata or {}
            requested_class = (
                booking_metadata.get("vehicle_class")
                if isinstance(booking_metadata, dict) else None
            )
            from app.transport.services.matching_service import MatchingService
            currently_matchable = MatchingService.matchable_candidates_for_trip(
                pickup_location=booking_row.pickup_location or {},
                service_type=booking_row.service_type,
                vehicle_class=requested_class,
                passenger_count=int(booking_row.passenger_count or 1),
            )
            exact_pair_is_matchable = any(
                int(candidate.get("driver_id") or 0) == int(driver_id)
                and int(candidate.get("vehicle_id") or 0) == int(vehicle_id)
                for candidate in currently_matchable
            )
            if not exact_pair_is_matchable:
                db.session.rollback()
                raise DispatchClaimError(
                    "driver_unavailable",
                    "Driver/vehicle no longer meets the current dispatch eligibility rules",
                    driver_id=driver_id,
                    vehicle_id=vehicle_id,
                    booking_ref=booking_ref,
                )

        # ------------------------------------------------------------------
        # r1 - booking must be CONFIRMED and completely unassigned
        # ------------------------------------------------------------------
        r1 = db.session.execute(
            sa.update(Booking.__table__)
            .where(
                Booking.__table__.c.id == booking_id,
                Booking.__table__.c.status == BookingStatus.CONFIRMED.value,
                Booking.__table__.c.assigned_driver_id.is_(None),
                Booking.__table__.c.assigned_vehicle_id.is_(None),
                Booking.__table__.c.is_deleted.is_(False),
            )
            .values(
                status=BookingStatus.ASSIGNED.value,
                assigned_driver_id=driver_id,
                assigned_vehicle_id=vehicle_id,
                driver_assigned_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        if r1.rowcount != 1:
            db.session.rollback()
            raise DispatchClaimError(
                "booking_unavailable",
                "booking is no longer claimable (already assigned, cancelled, or deleted)",
                booking_ref=booking_ref,
                booking_id=booking_id,
            )

        # ------------------------------------------------------------------
        # r2 - driver: admin-ready and not engaged on another active booking
        # ------------------------------------------------------------------
        driver_engaged_other = sa.exists(
            sa.select(sa.literal(1))
            .select_from(Booking.__table__)
            .where(
                Booking.__table__.c.assigned_driver_id == driver_id,
                Booking.__table__.c.id != booking_id,
                Booking.__table__.c.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
                Booking.__table__.c.is_deleted.is_(False),
            )
        )
        # SUPPLY-00a: claim no longer writes is_available. Under the corrected
        # model, is_available means "qualified" and is not affected by trip
        # lifecycle. Busy protection comes from driver_engaged_other below.
        r2 = db.session.execute(
            sa.select(DriverProfile.__table__.c.id)
            .where(
                DriverProfile.__table__.c.id == driver_id,
                DriverProfile.__table__.c.is_deleted.is_(False),
                DriverProfile.__table__.c.compliance_status
                == ComplianceStatus.APPROVED.value,
                sa.or_(DriverProfile.__table__.c.is_online.is_(True), forced),
                ~driver_engaged_other,
            )
        )
        if r2.first() is None:
            db.session.rollback()
            raise DispatchClaimError(
                "driver_unavailable",
                "driver is not claimable (missing, offline, busy on another "
                "active booking, unapproved, or deleted)",
                driver_id=driver_id,
                booking_ref=booking_ref,
            )

        # ------------------------------------------------------------------
        # r3 - vehicle: active and not engaged on another active booking
        # ------------------------------------------------------------------
        vehicle_engaged_other = sa.exists(
            sa.select(sa.literal(1))
            .select_from(Booking.__table__)
            .where(
                Booking.__table__.c.assigned_vehicle_id == vehicle_id,
                Booking.__table__.c.id != booking_id,
                Booking.__table__.c.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
                Booking.__table__.c.is_deleted.is_(False),
            )
        )
        r3 = db.session.execute(
            sa.update(Vehicle.__table__)
            .where(
                Vehicle.__table__.c.id == vehicle_id,
                Vehicle.__table__.c.is_deleted.is_(False),
                Vehicle.__table__.c.status == VEHICLE_ACTIVE_STATUS,
                Vehicle.__table__.c.is_reserved.is_(False),
                sa.or_(Vehicle.__table__.c.is_available.is_(True), forced),
                ~vehicle_engaged_other,
            )
            .values(is_available=False)
            .execution_options(synchronize_session=False)
        )
        if r3.rowcount != 1:
            db.session.rollback()
            raise DispatchClaimError(
                "vehicle_unavailable",
                "vehicle is not claimable (missing, inactive, busy on another "
                "active booking, or deleted)",
                vehicle_id=vehicle_id,
                booking_ref=booking_ref,
            )

        audit_log(
            action="dispatch_claim",
            resource_type="booking",
            resource_id=booking_id,
            user_id=getattr(actor, "id", None),
            details={
                "booking_reference": booking_ref,
                "driver_id": driver_id,
                "vehicle_id": vehicle_id,
                "force": bool(force),
            },
            db_session=db.session,
        )

        if commit:
            db.session.commit()
            db.session.expire_all()

            _invalidate_booking_read_cache(booking_id)

            if passenger_user_id:
                AssignmentService._notify_assigned(passenger_user_id, booking_id, booking_ref)

            # Offer-scoped cleanup is only safe after the authoritative
            # assignment transaction commits. When called with commit=False,
            # the enclosing request-conversion transaction owns cleanup.
            try:
                from app.transport.services.offer_service import OfferService

                OfferService.cleanup_offer(booking_ref, driver_id)
            except Exception:
                current_app.logger.warning(
                    "offer cleanup after claim failed (non-fatal) for booking %s",
                    booking_ref,
                    exc_info=True,
                )
            logger.info(
                "Dispatch claim committed for booking %s (driver=%s, vehicle=%s)",
                booking_ref, driver_id, vehicle_id,
            )
        else:
            # Caller owns the surrounding transaction (the request-first
            # conversion path uses this to commit Booking + assignment +
            # RideRequest/SearchCycle updates atomically).
            db.session.flush()
            logger.info(
                "Dispatch claim staged in caller transaction for booking %s "
                "(driver=%s, vehicle=%s)",
                booking_ref, driver_id, vehicle_id,
            )

        return {
            "booking_id": booking_id,
            "booking_reference": booking_ref,
            "status": BookingStatus.ASSIGNED.value,
            "driver_id": driver_id,
            "vehicle_id": vehicle_id,
            "force": bool(force),
        }

    @staticmethod
    def _notify_assigned(user_id: int, booking_id: int, booking_ref: str) -> None:
        """Best-effort durable driver_assigned notification (never fatal)."""
        try:
            from app.notifications.services import NotificationService

            booking = db.session.get(Booking, booking_id)
            if booking is None:
                return
            NotificationService.send_transport_notification(
                user_id=user_id,
                booking=booking,
                notification_type="driver_assigned",
                channel="in_app",
            )
        except Exception:
            current_app.logger.warning(
                "driver_assigned notification failed (non-fatal) for booking %s",
                booking_ref,
                exc_info=True,
            )

    @staticmethod
    def _capture_actual_end(booking_id: int, driver_id: Optional[int], vehicle_id: Optional[int]) -> None:
        """Capture ACTUAL_END lifecycle event referencing closest GEO observation."""
        if not driver_id:
            return
        driver = db.session.get(DriverProfile, driver_id)
        if not driver or not driver.driver_code:
            return
        
        transition_at = datetime.now(timezone.utc)
        
        # Find the closest existing GEO observation for this driver
        obs = LocationObservation.query.filter(
            LocationObservation.entity_type == 'driver',
            LocationObservation.public_ref == driver.driver_code,
            LocationObservation.is_deleted == False,
            LocationObservation.observed_at <= transition_at
        ).order_by(LocationObservation.observed_at.desc()).first()
        
        freshness = "missing"
        age_at_transition = None
        geo_obs_id = None
        reason = "no_observation"
        
        if obs:
            age_at_transition = (transition_at - obs.observed_at).total_seconds()
            geo_obs_id = obs.public_id
            # Freshness threshold - configurable, default 120s
            threshold = 120  # seconds
            if age_at_transition <= threshold:
                freshness = "fresh"
                reason = None
            else:
                freshness = "stale"
                reason = "stale_beyond_threshold"
        
        event = LocationLifecycleEvent(
            booking_id=booking_id,
            endpoint="dropoff",
            event_type="ACTUAL_END",
            snapshot=None,  # actual events don't carry snapshot
            geo_observation_public_id=geo_obs_id,
            # Actor is the DRIVER'S USER id (users.id FK) — driver_id here
            # is the DriverProfile id (see row.assigned_driver_id), so it
            # must be resolved through the profile, never stored directly.
            actor_user_id=driver.user_id,
            transition_at=transition_at,
            event_metadata={
                "freshness": freshness,
                "age_at_transition": age_at_transition,
                "reason": reason,
                "captured_by": "assignment_service_release"
            } if (age_at_transition is not None or freshness == "missing") else {
                "freshness": freshness,
                "reason": reason,
                "captured_by": "assignment_service_release"
            }
        )
        db.session.add(event)

    # ------------------------------------------------------------------ #
    # Release
    # ------------------------------------------------------------------ #
    @staticmethod
    def release(
        booking_id: int,
        terminal_status,
        *,
        actor=None,
        reason: Optional[str] = None,
        audit_extra: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Transition a booking to a terminal status.

        If the booking currently holds an assignment, the resource-freeing
        transition runs in the SAME transaction. Late-release protection:
        a driver/vehicle that has already been re-claimed by another active
        booking is NEVER freed (guarded by a reverse ``NOT EXISTS``) -- the
        release cannot clobber a newer claim. Repeated release of an already
        terminal booking is idempotent.
        """
        terminal = (
            terminal_status.value
            if hasattr(terminal_status, "value")
            else terminal_status
        )
        if terminal not in TERMINAL_RELEASE_STATUSES:
            raise DispatchClaimError(
                "invalid_state", f"{terminal} is not a terminal release status"
            )

        row = db.session.execute(
            sa.select(
                Booking.__table__.c.id,
                Booking.__table__.c.status,
                Booking.__table__.c.assigned_driver_id,
                Booking.__table__.c.assigned_vehicle_id,
                Booking.__table__.c.booking_reference,
            ).where(Booking.__table__.c.id == booking_id)
        ).first()
        if row is None:
            raise DispatchClaimError("booking_unavailable", "booking not found")

        assigned = row.assigned_driver_id is not None or row.assigned_vehicle_id is not None

        if assigned:
            transition = db.session.execute(
                sa.update(Booking.__table__)
                .where(
                    Booking.__table__.c.id == booking_id,
                    Booking.__table__.c.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
                    Booking.__table__.c.is_deleted.is_(False),
                )
                .values(
                    status=terminal,
                    assigned_driver_id=None,
                    assigned_vehicle_id=None,
                )
                .execution_options(synchronize_session=False)
            )
            if transition.rowcount != 1:
                db.session.rollback()
                raise DispatchClaimError(
                    "invalid_state",
                    "booking is not in an active assignment state",
                    booking_id=booking_id,
                )

            # Capture ACTUAL_END lifecycle event when transitioning to
            # COMPLETED. Placed after the guarded transition so the event
            # exists only when the transition actually occurs; it commits
            # in the same transaction below (atomic with the release).
            if terminal == BookingStatus.COMPLETED.value:
                AssignmentService._capture_actual_end(
                    booking_id, row.assigned_driver_id,
                    row.assigned_vehicle_id)

            # SUPPLY-00a: release no longer writes is_available. Under the
            # corrected model, is_available means "qualified" and is not
            # affected by trip lifecycle. SUPPLY-01's predicate is superseded
            # because the write itself is removed. Busy protection during a
            # trip comes from booking status (ACTIVE_ASSIGNMENT_STATUSES),
            # not from is_available.

            if row.assigned_vehicle_id is not None:
                db.session.execute(
                    sa.update(Vehicle.__table__)
                    .where(
                        Vehicle.__table__.c.id == row.assigned_vehicle_id,
                        Vehicle.__table__.c.is_available.is_(False),
                        Vehicle.__table__.c.is_deleted.is_(False),
                        ~sa.exists(
                            sa.select(sa.literal(1))
                            .select_from(Booking.__table__)
                            .where(
                                Booking.__table__.c.assigned_vehicle_id
                                == row.assigned_vehicle_id,
                                Booking.__table__.c.id != booking_id,
                                Booking.__table__.c.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
                                Booking.__table__.c.is_deleted.is_(False),
                            )
                        ),
                    )
                    .values(is_available=True)
                    .execution_options(synchronize_session=False)
                )
        else:
            transition = db.session.execute(
                sa.update(Booking.__table__)
                .where(
                    Booking.__table__.c.id == booking_id,
                    Booking.__table__.c.is_deleted.is_(False),
                )
                .values(status=terminal)
                .execution_options(synchronize_session=False)
            )
            if transition.rowcount != 1:
                db.session.rollback()
                raise DispatchClaimError("invalid_state", "booking is not releasable")

        audit_log(
            action="dispatch_release",
            resource_type="booking",
            resource_id=booking_id,
            user_id=getattr(actor, "id", None),
            details={
                "status": terminal,
                "reason": reason,
                **(audit_extra or {}),
            },
            db_session=db.session,
        )

        db.session.commit()
        db.session.expire_all()

        _invalidate_booking_read_cache(booking_id)

        logger.info("Dispatch release committed for booking %s -> %s",
                    row.booking_reference, terminal)

        # D-15: clean transient offer state. Offer state is non-authoritative
        # and must never roll back a committed release.
        try:
            from app.transport.services.offer_service import OfferService
            OfferService.cleanup_offer(row.booking_reference)
        except Exception:
            logger.warning(
                "offer cleanup failed after release for %s",
                row.booking_reference,
                exc_info=True,
            )

        return {
            "booking_id": booking_id,
            "booking_reference": row.booking_reference,
            "status": terminal,
            "released": assigned,
        }

    @staticmethod
    def release_to_no_match(
        booking_id: int,
        reason: str,
        *,
        actor=None,
        audit_extra: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Close a pre-trip assignment as NO_MATCH (driver cancelled).

        This is deliberately NOT a cancellation: the booking is a failed
        match and the rider is prompted to search again. No cancellation_*
        field, fee, wallet, or earnings write occurs. The no_match_reason is
        written in the SAME guarded UPDATE as the status so
        ``chk_no_match_reason`` never observes an intermediate invalid row.

        Only ASSIGNED / DRIVER_EN_ROUTE / PICKUP_ARRIVED are eligible.
        IN_PROGRESS and DISPUTED are refused: once the trip starts, the
        normal completion/support path owns the outcome.
        """
        from app.transport.services.matching_service import NO_MATCH_REASONS

        if reason not in NO_MATCH_REASONS:
            raise DispatchClaimError(
                "invalid_state", f"{reason} is not a no-match reason"
            )

        driver_cancellable = frozenset({
            BookingStatus.ASSIGNED.value,
            BookingStatus.DRIVER_EN_ROUTE.value,
            BookingStatus.PICKUP_ARRIVED.value,
        })

        row = db.session.execute(
            sa.select(
                Booking.__table__.c.id,
                Booking.__table__.c.status,
                Booking.__table__.c.no_match_reason,
                Booking.__table__.c.assigned_driver_id,
                Booking.__table__.c.assigned_vehicle_id,
                Booking.__table__.c.booking_reference,
            ).where(Booking.__table__.c.id == booking_id).with_for_update()
        ).first()
        if row is None:
            raise DispatchClaimError("booking_unavailable", "booking not found")

        if row.status == BookingStatus.NO_MATCH.value:
            return {
                "booking_id": booking_id,
                "booking_reference": row.booking_reference,
                "status": BookingStatus.NO_MATCH.value,
                "no_match_reason": row.no_match_reason,
                "released": False,
                "replayed": True,
            }

        if (row.assigned_driver_id is None
                and row.assigned_vehicle_id is None):
            raise DispatchClaimError(
                "invalid_state", "booking has no active assignment to release"
            )
        if row.status not in driver_cancellable:
            raise DispatchClaimError(
                "invalid_state",
                "booking is not in a pre-trip assignment state",
                booking_id=booking_id,
            )

        transition = db.session.execute(
            sa.update(Booking.__table__)
            .where(
                Booking.__table__.c.id == booking_id,
                Booking.__table__.c.status.in_(driver_cancellable),
                Booking.__table__.c.is_deleted.is_(False),
            )
            .values(
                status=BookingStatus.NO_MATCH.value,
                no_match_reason=reason,
                assigned_driver_id=None,
                assigned_vehicle_id=None,
                driver_assigned_at=None,
                driver_en_route_at=None,
                driver_arrived_at=None,
            )
            .execution_options(synchronize_session=False)
        )
        if transition.rowcount != 1:
            db.session.rollback()
            raise DispatchClaimError(
                "invalid_state",
                "booking is no longer in the assigned state",
                booking_id=booking_id,
            )

        if row.assigned_vehicle_id is not None:
            db.session.execute(
                sa.update(Vehicle.__table__)
                .where(
                    Vehicle.__table__.c.id == row.assigned_vehicle_id,
                    Vehicle.__table__.c.is_available.is_(False),
                    Vehicle.__table__.c.is_deleted.is_(False),
                    ~sa.exists(
                        sa.select(sa.literal(1))
                        .select_from(Booking.__table__)
                        .where(
                            Booking.__table__.c.assigned_vehicle_id
                            == row.assigned_vehicle_id,
                            Booking.__table__.c.id != booking_id,
                            Booking.__table__.c.status.in_(
                                ACTIVE_ASSIGNMENT_STATUSES
                            ),
                            Booking.__table__.c.is_deleted.is_(False),
                        )
                    ),
                )
                .values(is_available=True)
                .execution_options(synchronize_session=False)
            )

        audit_log(
            action="dispatch_release",
            resource_type="booking",
            resource_id=booking_id,
            user_id=getattr(actor, "id", None),
            details={
                "status": BookingStatus.NO_MATCH.value,
                "reason": reason,
                "cancelled_by": "driver",
                **(audit_extra or {}),
            },
            db_session=db.session,
        )

        db.session.commit()
        db.session.expire_all()

        _invalidate_booking_read_cache(booking_id)

        logger.info(
            "Driver-cancel release committed for booking %s -> no_match (%s)",
            row.booking_reference, reason,
        )

        # D-15 parity with release(): transient offer state is
        # non-authoritative and must never roll back a committed close.
        try:
            from app.transport.services.offer_service import OfferService
            OfferService.cleanup_offer(row.booking_reference)
        except Exception:
            logger.warning(
                "offer cleanup failed after driver-cancel release for %s",
                row.booking_reference,
                exc_info=True,
            )

        return {
            "booking_id": booking_id,
            "booking_reference": row.booking_reference,
            "status": BookingStatus.NO_MATCH.value,
            "no_match_reason": reason,
            "released": True,
            "replayed": False,
        }


def get_assignment_service():
    """Service-locator helper consistent with the transport module pattern."""
    return AssignmentService