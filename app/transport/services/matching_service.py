# app/transport/services/matching_service.py
"""
AFCON360 Transport Module - Matching Service
Matches bookings with available drivers/vehicles
"""

from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
from typing import Dict, List, Optional, Any, cast, Tuple
from flask import current_app

from app.extensions import db, cache
from app.geo.interfaces import GeoPoint
from app.geo.services import straight_line_distance_m
from app.transport.models import Booking, DriverProfile, BookingStatus, ProviderType
from app.transport.services import get_provider_service
from app.transport.services.tracking_service import TrackingService
from app.utils.exceptions import ValidationError, NotFoundError
from app.utils.monitoring import monitor_endpoint, record_metric


def _pickup_zone(booking) -> Optional[str]:
    """Extract pickup zone from a JSONB pickup_location that may be
    a dict, a string, or None."""
    loc = getattr(booking, "pickup_location", None)
    if isinstance(loc, dict):
        return loc.get("zone")
    return None


# --- MATCH-01-owned: terminal matching-failure reasons (single state,
# single reason field — never a second terminal state per reason) ---
NO_MATCH_NO_SUPPLY = "no_supply"
NO_MATCH_ALL_REJECTED = "all_rejected"
NO_MATCH_REASONS = frozenset({NO_MATCH_NO_SUPPLY, NO_MATCH_ALL_REJECTED})


class MatchingService:
    """Service for matching bookings with providers"""

    CACHE_PREFIX = "transport:matching"

    # --- MATCH-01-owned: matching-cycle constants (pre-approved) ---
    # Window: 3 minutes per matching attempt. Pool: 5 drivers per cycle.
    # Per-offer timeout: 25 seconds (overrides the legacy 300s default via
    # config; set TRANSPORT_OFFER_TTL_SECONDS=25 in config.py).
    MATCHING_WINDOW_SECONDS = 180
    MATCHING_POOL_SIZE = 5
    OFFER_TIMEOUT_SECONDS = 25

    # PICKUP-TIME-AUTHORITY-P1 (Deploy 2): scheduled rides enter matching
    # only inside this lead window before pickup.
    SCHEDULED_DISPATCH_LEAD_MINUTES = 30

    @staticmethod
    def _scheduled_dispatch_lead_minutes() -> int:
        try:
            return int(current_app.config.get(
                "TRANSPORT_SCHEDULED_DISPATCH_LEAD_MINUTES",
                MatchingService.SCHEDULED_DISPATCH_LEAD_MINUTES,
            ))
        except (TypeError, ValueError):
            return MatchingService.SCHEDULED_DISPATCH_LEAD_MINUTES

    @staticmethod
    def _booking_mode(booking: Booking) -> Optional[str]:
        mode = getattr(booking, "pickup_mode", None)
        if not mode:
            meta = cast(Dict[str, Any], booking.booking_metadata or {})
            mode = meta.get("booking_mode")
        mode = str(mode or "").strip().lower()
        return mode or None

    @staticmethod
    def scheduled_not_due_reason(booking: Booking) -> Optional[str]:
        """Return why a scheduled ride must not enter matching yet, else None.

        Central gate for every dispatch entry point (route dispatch,
        retry_matching, dispatch_recovery, scheduled_route_execution and the
        scheduled-release beat): a SCHEDULED ride is dispatchable only when
        pickup_time is set and now >= pickup_time - lead. NULL pickup_time or
        non-scheduled/mode-less (legacy) rows are never held back.
        """
        if MatchingService._booking_mode(booking) != "scheduled":
            return None
        pickup_time = getattr(booking, "pickup_time", None)
        if pickup_time is None:
            return "scheduled_pickup_time_unset"
        if pickup_time.tzinfo is None:
            pickup_time = pickup_time.replace(tzinfo=timezone.utc)
        due_at = pickup_time - timedelta(
            minutes=MatchingService._scheduled_dispatch_lead_minutes())
        if datetime.now(timezone.utc) < due_at:
            return "scheduled_not_due"
        return None

    @staticmethod
    def _booking_vehicle_class(booking: Booking) -> Optional[str]:
        """Canonical vehicle-class preference lives in booking_metadata (JSONB)."""
        meta = cast(Dict[str, Any], booking.booking_metadata or {})
        return meta.get('vehicle_class')

    @staticmethod
    def _driver_vehicle_id(driver: DriverProfile) -> Optional[int]:
        """Resolve the driver's current vehicle id (DriverProfile has no vehicle_id column)."""
        assignment = driver.current_assignment
        if assignment is not None:
            return cast(int, assignment.vehicle_id)
        owned = driver.owned_vehicles or []
        if owned:
            return cast(int, owned[0].id)
        return None

    @staticmethod
    def _ranked_candidates(booking: Booking):
        """Canonical active vehicle pool -> the dispatch ranker."""
        from app.transport.services.availability_service import available_candidates

        raw_service = getattr(booking, "service_type", "on_demand")
        service_type = str(getattr(raw_service, "value", raw_service) or "").lower()
        raw_passengers = (
            getattr(booking, "passenger_count", None)
            or getattr(booking, "group_size", None)
            or 1
        )
        try:
            passenger_count = int(raw_passengers)
        except (TypeError, ValueError):
            return [], []
        available_drivers = available_candidates(
            service_type=service_type,
            passenger_count=passenger_count,
            vehicle_class=MatchingService._booking_vehicle_class(booking),
            zone=_pickup_zone(booking),
        )
        if not available_drivers:
            return [], []
        ranked_drivers = MatchingService._rank_drivers_for_booking(
            drivers=available_drivers,
            booking=booking,
        )
        return available_drivers, ranked_drivers

    @staticmethod
    def matchable_candidates_for_trip(
        pickup_location: Dict[str, Any],
        service_type: Any,
        vehicle_class: str,
        passenger_count: int = 1,
    ) -> List[Dict[str, Any]]:
        """Use the exact dispatch pool and ranker for one requested class."""
        booking_view = SimpleNamespace(
            pickup_location=pickup_location,
            service_type=service_type,
            passenger_count=passenger_count,
            booking_metadata={"vehicle_class": vehicle_class},
        )
        return MatchingService._ranked_candidates(booking_view)[1]

    @staticmethod
    def matchable_candidates_by_class_for_trip(
        pickup_location: Dict[str, Any],
        service_type: Any,
        passenger_count: int = 1,
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Rank one supply snapshot by actual assigned vehicle class.

        One database read discovers the supply pool. Each class is then
        passed through the exact dispatch ranker. This avoids repeating the
        candidate SQL query for every priced class during fare discovery.
        """
        from app.transport.services.availability_service import available_candidates

        service_key = str(getattr(service_type, "value", service_type) or "").lower()
        zone = pickup_location.get("zone") if isinstance(pickup_location, dict) else None
        pool = available_candidates(
            service_type=service_key,
            passenger_count=passenger_count,
            zone=zone,
        )
        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for candidate in pool:
            class_value = str(candidate.get("vehicle_class") or "").strip().lower()
            if class_value:
                grouped.setdefault(class_value, []).append(candidate)

        result: Dict[str, List[Dict[str, Any]]] = {}
        for class_value, class_pool in grouped.items():
            booking_view = SimpleNamespace(
                pickup_location=pickup_location,
                service_type=service_type,
                passenger_count=passenger_count,
                booking_metadata={"vehicle_class": class_value},
            )
            ranked = MatchingService._rank_drivers_for_booking(
                drivers=class_pool,
                booking=booking_view,
            )
            if ranked:
                result[class_value] = ranked
        return result

    @staticmethod
    @monitor_endpoint("find_driver_for_booking")
    def find_driver_for_booking(booking_id: int) -> Dict[str, Any]:
        """
        Find suitable driver for a booking
        """
        try:
            # Get booking details
            booking = db.session.get(Booking, booking_id)
            if not booking:
                raise NotFoundError(
                    message="Booking not found",
                    resource_type="booking",
                    resource_id=booking_id
                )

            available_drivers, ranked_drivers = MatchingService._ranked_candidates(booking)

            if not available_drivers:
                return {
                    'success': False,
                    'message': 'No available drivers found',
                    'data': {
                        'booking_id': booking_id,
                        'available_drivers': 0
                    }
                }

            if not ranked_drivers:
                return {
                    'success': False,
                    'message': 'No suitable drivers found',
                    'data': {
                        'booking_id': booking_id,
                        'available_drivers': len(available_drivers),
                        'suitable_drivers': 0
                    }
                }

            # Select best driver
            best_driver = ranked_drivers[0]

            # Record metrics
            record_metric(
                'driver_matched',
                tags={
                    'service_type': booking.service_type.value,
                    'vehicle_class': MatchingService._booking_vehicle_class(booking)
                },
                value=1
            )

            return {
                'success': True,
                'message': 'Driver found for booking',
                'data': {
                    'booking_id': booking_id,
                    'driver_id': best_driver['driver_id'],
                    'driver_code': best_driver['driver_code'],
                    'estimated_arrival_time': best_driver.get('estimated_arrival_time', 10),
                    'match_score': best_driver.get('match_score', 0),
                    'total_drivers_considered': len(available_drivers),
                    'ranked_drivers': len(ranked_drivers)
                }
            }

        except NotFoundError:
            raise
        except Exception as e:
            current_app.logger.error(f"Error finding driver for booking: {e}", exc_info=True)
            return {
                'success': False,
                'message': f"Error finding driver: {str(e)}",
                'data': {'booking_id': booking_id}
            }

    @staticmethod
    @monitor_endpoint("discover_and_offer")
    def discover_and_offer(booking_id: int, max_candidates: Optional[int] = None) -> Dict[str, Any]:
        """TH-3-D2: wire the dispatch loop for a booking.

        CONFIRMED+unassigned -> rediscover (pool -> ranker) -> transient offer
        for the top ranked candidate(s). Offers are never authoritative;
        ownership still transfers exclusively through ``AssignmentService.claim``.
        Offer creation degrades safely: any Redis failure leaves the booking
        CONFIRMED/unassigned for rediscovery on the next recovery beat.
        """
        from app.transport.services.offer_service import (
                    OfferService,
                    OfferUnavailableError,
                    OFFER_STATUS_ACCEPTED,
                )

        try:
            booking = db.session.get(Booking, booking_id)
            if not booking:
                return {'success': False, 'reason': 'booking_not_found', 'offers_created': 0}

            not_due = MatchingService.scheduled_not_due_reason(booking)
            if not_due:
                return {
                    'success': False,
                    'reason': not_due,
                    'offers_created': 0,
                }

            _, ranked_drivers = MatchingService._ranked_candidates(booking)
            if not ranked_drivers:
                return {
                    'success': False,
                    'reason': 'no_suitable_drivers',
                    'offers_created': 0,
                    'ranked_count': 0,
                }

            if max_candidates is None:
                max_candidates = int(
                    current_app.config.get(
                        "TRANSPORT_DISPATCH_MAX_CANDIDATES",
                        MatchingService.MATCHING_POOL_SIZE,
                    )
                )

            created: List[int] = []
            for candidate in ranked_drivers[:max_candidates]:
                driver_id = candidate.get('driver_id')
                vehicle_id = candidate.get('vehicle_id')
                if not driver_id or not vehicle_id:
                    continue
                try:
                    # Freshness gate: notify only when this driver had no
                    # live offer before this create, so the recovery beat
                    # re-offering the same trip never spams the inbox.
                    existing = OfferService.get_offer(
                        booking.booking_reference, driver_id=driver_id
                    )
                    if existing is not None and (
                        existing.get("status") == OFFER_STATUS_ACCEPTED
                    ):
                        # The driver already accepted this trip and is
                        # mid-claim (or the claim finished and cleanup owned
                        # it). Never reset an accepted CAS state to offered.
                        continue
                    fresh = existing is None
                    OfferService.create_offer(
                        booking.booking_reference, driver_id, vehicle_id
                    )
                    created.append(driver_id)
                    if fresh:
                        _notify_driver_new_offer(booking, driver_id)
                except OfferUnavailableError:
                    current_app.logger.warning(
                        "dispatch offer creation unavailable for booking %s; "
                        "leaving for rediscovery", booking.booking_reference
                    )
                    break
                except Exception as e:
                    current_app.logger.warning(
                        "dispatch offer creation failed for booking %s: %s",
                        booking.booking_reference, e,
                    )

            return {
                'success': True,
                'offers_created': len(created),
                'driver_ids': created,
                'ranked_count': len(ranked_drivers),
            }
        except Exception as e:
            current_app.logger.error(f"Error discovering/offering booking: {e}", exc_info=True)
            return {'success': False, 'reason': 'error', 'offers_created': 0}

    @staticmethod
    def _matching_window_seconds() -> int:
        try:
            return int(current_app.config.get(
                "TRANSPORT_MATCHING_WINDOW_SECONDS",
                MatchingService.MATCHING_WINDOW_SECONDS,
            ))
        except (TypeError, ValueError):
            return MatchingService.MATCHING_WINDOW_SECONDS

    @staticmethod
    def _matching_pool_size() -> int:
        try:
            return int(current_app.config.get(
                "TRANSPORT_DISPATCH_MAX_CANDIDATES",
                MatchingService.MATCHING_POOL_SIZE,
            ))
        except (TypeError, ValueError):
            return MatchingService.MATCHING_POOL_SIZE

    @staticmethod
    @monitor_endpoint("check_matching_outcome")
    def check_matching_outcome(booking_id: int) -> Dict[str, Any]:
        """MATCH-01-owned: idempotent terminal detection for one booking.

        Called from three triggers (review Conditions 2+5): post-decline
        (all_rejected fast path), the rider page render (no_supply fast
        path), and the dispatch_recovery beat (safety net). Safe to call
        from all three: bookings outside CONFIRMED+unassigned return
        ``{"terminal": False}`` without writing, and mark_no_match replays
        NO_MATCH rows without rewriting.

        Distinguishes the two reasons WITHOUT touching cancellation state:
          * pool exhausted (declined distinct drivers >= pool size, no live
            offer, still unassigned) -> all_rejected, closes immediately
            even if the 3-minute window has not elapsed;
          * window expired with zero offers ever created -> no_supply.
        """
        from app.transport.services.booking_service import (
            _matching_window_start,
        )
        from app.transport.services.offer_service import OfferService

        try:
            booking = db.session.get(Booking, booking_id)
            if not booking or booking.is_deleted:
                return {'terminal': False, 'reason': 'booking_not_found'}
            if booking.status == BookingStatus.NO_MATCH:
                return {'terminal': True, 'replayed': True,
                        'reason': booking.no_match_reason}
            if (booking.status != BookingStatus.CONFIRMED
                    or booking.assigned_driver_id is not None
                    or booking.assigned_vehicle_id is not None):
                return {'terminal': False, 'reason': 'not_awaiting_matching'}

            not_due = MatchingService.scheduled_not_due_reason(booking)
            if not_due:
                return {'terminal': False, 'reason': not_due}

            db.session.refresh(booking)
            meta = booking.booking_metadata or {}
            attempts = meta.get("offer_attempts") if isinstance(meta, dict) else None
            attempts = attempts if isinstance(attempts, list) else []
            offered = {str(a.get("driver_id")) for a in attempts
                       if isinstance(a, dict) and a.get("driver_id") is not None
                       and a.get("outcome") in ("offered", "declined", "expired")}
            declined = {str(a.get("driver_id")) for a in attempts
                        if isinstance(a, dict) and a.get("driver_id") is not None
                        and a.get("outcome") == "declined"}

            live_offer = OfferService.get_offer(booking.booking_reference)
            pool_size = MatchingService._matching_pool_size()

            # Pool exhausted -> all_rejected, immediately (no full-window wait).
            if live_offer is None and len(declined) >= pool_size:
                from app.transport.services.booking_service import BookingService
                out = BookingService.mark_no_match(
                    booking_id, NO_MATCH_ALL_REJECTED, initiated_by="system")
                return {'terminal': True, 'replayed': bool(out.get("replayed")),
                        'reason': NO_MATCH_ALL_REJECTED}

            # Window expiry (only when no live offer is pending a decision).
            # Zero offers ever -> no_supply; anything offered -> all_rejected
            # (covers small pools that can never reach the pool-size bar).
            window = MatchingService._matching_window_seconds()
            started = _matching_window_start(booking)
            if started is not None and live_offer is None:
                elapsed = (datetime.now(timezone.utc) - started).total_seconds()
                if elapsed >= window:
                    from app.transport.services.booking_service import BookingService
                    reason = (NO_MATCH_ALL_REJECTED if offered
                              else NO_MATCH_NO_SUPPLY)
                    out = BookingService.mark_no_match(
                        booking_id, reason, initiated_by="system")
                    return {'terminal': True,
                            'replayed': bool(out.get("replayed")),
                            'reason': reason}
            return {'terminal': False, 'reason': 'matching_in_progress',
                    'offered': len(offered), 'declined': len(declined)}
        except Exception as e:
            try:
                db.session.rollback()
            except Exception:
                pass
            current_app.logger.error(
                f"Error checking matching outcome for {booking_id}: {e}",
                exc_info=True)
            return {'terminal': False, 'reason': 'error'}

    @staticmethod
    def _rank_drivers_for_booking(drivers: List[Dict[str, Any]], booking: Booking) -> List[Dict[str, Any]]:
        """
        Rank drivers based on suitability for a booking
        """
        now = datetime.now(timezone.utc)
        freshness_cutoff = now - timedelta(seconds=TrackingService.LOCATION_TTL_SECONDS)

        # Load the owner-managed policy once per ranking pass, not once per
        # candidate. If it cannot be read, fail closed rather than widening
        # the dispatch pool.
        try:
            from app.geo.service_areas import (
                assess_driver_for_pickup_area,
                get_service_area_config,
            )
            service_area_config = get_service_area_config()
        except Exception:
            current_app.logger.exception(
                "Service-area configuration unavailable during driver matching"
            )
            return []

        geofencing_enabled = service_area_config.get("enabled") is True
        pickup_lat = pickup_lon = None
        if geofencing_enabled:
            pickup_lat, pickup_lon = MatchingService._coordinates_or_none(
                booking.pickup_location
            )
            if pickup_lat is None or pickup_lon is None:
                return []

        ranked_drivers = []

        for driver in drivers:
            driver_location = driver.get('current_location')
            location_updated_at = driver.get('location_updated_at')

            # Geographic contract: only drivers with a fresh CANONICAL location are matchable.
            # A driver whose location is legacy ('lat'/'lng'), partial, malformed, or
            # out-of-range has no usable geographic position and must be excluded —
            # even if the timestamp is fresh — so non-geographic scoring criteria
            # (rating, acceptance, vehicle class) cannot silently promote them.
            is_matchable = False
            if driver_location and location_updated_at:
                try:
                    updated = datetime.fromisoformat(str(location_updated_at))
                    if updated >= freshness_cutoff:
                        lat, lon = MatchingService._coordinates_or_none(driver_location)
                        is_matchable = lat is not None and lon is not None
                except (TypeError, ValueError):
                    is_matchable = False
            if not is_matchable:
                continue

            # Drivers outside the pickup's active Transport area are
            # excluded before ranking/offer generation.
            if geofencing_enabled:
                driver_lat, driver_lon = MatchingService._coordinates_or_none(
                    driver_location
                )
                if driver_lat is None or driver_lon is None:
                    continue
                area_check = assess_driver_for_pickup_area(
                    driver_lat, driver_lon, pickup_lat, pickup_lon,
                    service="transport", config=service_area_config,
                )
                if not area_check.get("supported"):
                    continue

            requested_class = MatchingService._booking_vehicle_class(booking)
            actual_class = str(driver.get("vehicle_class") or "").strip().lower()
            service_value = str(getattr(
                getattr(booking, "service_type", None),
                "value",
                getattr(booking, "service_type", ""),
            ) or "").strip().lower()
            service_types = [
                str(getattr(item, "value", item)).strip().lower()
                for item in (driver.get("service_types") or [])
            ]
            passenger_count = int(
                getattr(booking, "passenger_count", None)
                or getattr(booking, "group_size", None)
                or 1
            )
            # Eligibility is exact: the assigned physical vehicle must be
            # the requested class, be able to carry the party, and the driver
            # must have opted into this service. Profile-class fallbacks and
            # service-type score bonuses cannot make an incompatible driver
            # dispatchable.
            if requested_class and actual_class != str(requested_class).lower():
                continue
            profile_classes = [
                str(getattr(item, "value", item)).strip().lower()
                for item in (driver.get("vehicle_classes") or [])
            ]
            if (
                not actual_class
                or service_value not in service_types
                or actual_class not in profile_classes
            ):
                continue
            if passenger_count > int(driver.get("passenger_capacity") or 0):
                continue
            if passenger_count > int(driver.get("driver_passenger_capacity") or 0):
                continue

            score = 0

            # 1. Proximity
            distance = None
            if driver_location and booking.pickup_location:
                distance = MatchingService._calculate_distance(
                    driver_location,
                    booking.pickup_location
                )
                if distance is not None:
                    if distance < 5:
                        score += 30
                    elif distance < 10:
                        score += 20
                    elif distance < 15:
                        score += 10

            # 2. Exact assigned-vehicle class (never a profile-only promise)
            if not requested_class or actual_class == str(requested_class).lower():
                score += 25

            # 3. Driver rating
            score += int(driver.get('average_rating', 0) * 4)

            # 4. Acceptance rate
            score += int(driver.get('acceptance_rate', 100) / 100 * 15)

            # 5. Service-type eligibility (required above)
            score += 10

            # Estimated arrival time
            if distance is not None:
                estimated_arrival = distance * 2 + 5
            else:
                estimated_arrival = 15

            # Add driver if minimum score met
            if score >= 40:
                driver['match_score'] = score
                driver['estimated_arrival_time'] = estimated_arrival
                ranked_drivers.append(driver)

        ranked_drivers.sort(key=lambda x: x.get('match_score', 0), reverse=True)
        return ranked_drivers

    @staticmethod
    def _coordinates_or_none(location: Dict) -> Tuple[Optional[float], Optional[float]]:
        """Return (lat, lon) floats only when BOTH canonical values are valid, else (None, None)."""
        try:
            latitude = location.get('latitude')
            longitude = location.get('longitude')
            if latitude is None or longitude is None:
                return None, None
            lat = float(latitude)
            lon = float(longitude)
            if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
                return None, None
            return lat, lon
        except (TypeError, ValueError, AttributeError):
            return None, None

    @staticmethod
    def _calculate_distance(location1: Dict, location2: Dict) -> Optional[float]:
        """Distance between two locations in kilometres.

        Generic math is owned by canonical GEO (radians-correct haversine,
        metres); this boundary converts metres → km to preserve
        Transport's kilometre contract (proximity bands, ETA heuristic).
        Returns None if either location lacks valid canonical coordinates.
        """
        lat1, lon1 = MatchingService._coordinates_or_none(location1)
        lat2, lon2 = MatchingService._coordinates_or_none(location2)

        if None in (lat1, lon1, lat2, lon2):
            return None

        dist_m = straight_line_distance_m(
            GeoPoint(lat1, lon1), GeoPoint(lat2, lon2))
        return dist_m / 1000.0  # km

    @staticmethod
    @monitor_endpoint("assign_driver_to_booking")
    def assign_driver_to_booking(booking_id: int, driver_id: int, force_assignment: bool = False) -> Dict[str, Any]:
        """Assign a driver to a booking (TH-3-D2).

        DEPRECATED legacy entry point with no known callers. It now
        DELEGATES to the canonical dispatch claim so no legacy path can
        bypass atomic assignment guarantees. ``force_assignment`` maps to the
        admin-only ``force`` flag of the claim.
        """
        from app.transport.services.assignment_service import (
            AssignmentService,
            DispatchClaimError,
        )

        try:
            booking = db.session.get(Booking, booking_id)
            if not booking:
                raise NotFoundError("Booking not found", resource_type="booking", resource_id=booking_id)

            driver = db.session.get(DriverProfile, driver_id)
            if not driver:
                raise NotFoundError("Driver not found", resource_type="driver", resource_id=driver_id)

            driver_vehicle_id = MatchingService._driver_vehicle_id(driver)
            if not driver_vehicle_id:
                raise ValidationError(
                    message=f"Driver has no vehicle assigned (driver_id={driver_id})",
                )

            result = AssignmentService.claim(
                booking.booking_reference,
                driver_id,
                driver_vehicle_id,
                actor=None,
                force=bool(force_assignment),
            )

            db.session.expire_all()
            booking = db.session.get(Booking, booking_id)

            record_metric('driver_assigned', tags={'booking_id': booking_id}, value=1)

            return {
                'success': True,
                'message': 'Driver assigned to booking',
                'data': {
                    'booking_id': booking_id,
                    'driver_id': driver_id,
                    'vehicle_id': driver_vehicle_id,
                    'booking_status': booking.status if booking else result['status'],
                }
            }

        except DispatchClaimError as e:
            db.session.rollback()
            raise ValidationError(message=e.message)
        except (NotFoundError, ValidationError):
            db.session.rollback()
            raise
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Error assigning driver: {e}", exc_info=True)
            raise


# ------------------------
# Singleton getter
# ------------------------
from threading import Lock

def _notify_driver_new_offer(booking: Booking, driver_id: int) -> None:
    """Best-effort durable inbox notification for a FRESH offer.

    Called by ``discover_and_offer`` only after a successful Redis write and
    only when no offer existed for this driver beforehand. Never raises:
    a broken notification transport must not undo the dispatch work already
    committed.
    """
    from app.transport.services.notification_service import (
        NotificationService,
    )
    from app.transport.services.offer_service import format_endpoint_display

    try:
        pickup = format_endpoint_display(
            booking.pickup_address,
            getattr(booking, "pickup_location", None),
        )
        dropoff = format_endpoint_display(
            booking.dropoff_address,
            getattr(booking, "dropoff_location", None),
        )
        NotificationService.send_driver_notification(
            driver_id,
            "new_booking",
            {
                "booking_reference": booking.booking_reference,
                "pickup_location": pickup.get("text") or "a nearby pickup",
                "dropoff_location": dropoff.get("text") or "the drop-off",
            },
        )
    except Exception as exc:
        current_app.logger.warning(
            "offer notification failed for driver %s / booking %s: %s",
            driver_id, booking.booking_reference, exc,
        )


_matching_service_instance = None
_matching_service_lock = Lock()

def get_matching_service():
    """Singleton getter for MatchingService"""
    global _matching_service_instance
    if _matching_service_instance is None:
        with _matching_service_lock:
            if _matching_service_instance is None:
                _matching_service_instance = MatchingService()
    return _matching_service_instance

