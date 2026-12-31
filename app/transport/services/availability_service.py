# app/transport/services/availability_service.py
"""
Single source of truth for "which vehicles are actually available right now".

Availability (as specified by the product owner):

    A vehicle is available for an on-demand ride if and only if
      1. it is active and not soft-deleted;
      2. it is currently linked to an active DriverVehicleHistory row
         (i.e., a driver is assigned to it right now);
      3. that driver is online, marked available, and approved;
      4. that driver's location observation is fresh (within TTL);
      5. NEITHER the driver NOR the vehicle is engaged on another
         active booking.

Callers (RideOptionsResource, future matching surface, admin dashboards)
all read from here so "available" can never mean two different things.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import and_, exists, false, func, or_, select

from app.extensions import db
from app.transport.models import (
    Booking,
    BookingStatus,
    ComplianceStatus,
    DriverProfile,
    DriverVehicleHistory,
    Vehicle,
)
from app.utils.enums import (
    ComplianceStatus as CentralComplianceStatus,
    VehicleClass as CentralVehicleClass,
)
from app.transport.services.assignment_service import ACTIVE_ASSIGNMENT_STATUSES
from app.transport.services.tracking_service import TrackingService

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# The engagement predicate (used in both the counting query and the ETA query)
# ---------------------------------------------------------------------------

def _driver_engaged_elsewhere():
    """Exists-subquery: driver has an active booking other than this one."""
    return exists(
        select(Booking.id)
        .where(
            Booking.assigned_driver_id == DriverProfile.id,
            Booking.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
            Booking.is_deleted.is_(False),
        )
    )


def _vehicle_engaged_elsewhere():
    """Exists-subquery: vehicle has an active booking."""
    return exists(
        select(Booking.id)
        .where(
            Booking.assigned_vehicle_id == Vehicle.id,
            Booking.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
            Booking.is_deleted.is_(False),
        )
    )


def _freshness_cutoff() -> datetime:
    return datetime.now(timezone.utc) - timedelta(
        seconds=TrackingService.LOCATION_TTL_SECONDS
    )


def vehicle_source_is_authorized(
    driver_id: int,
    vehicle_id: int,
    service_type: str,
    *,
    lock: bool = False,
) -> bool:
    """Revalidate the legal vehicle source at the final atomic claim boundary.

    Discovery excludes invalid source relationships; this second check closes
    the offer/acceptance race if a fleet membership or marketplace contract
    is revoked after the offer was created.
    """
    from app.transport.models import (
        ContractStatus,
        OrganisationTransportProfile,
        VehicleContract,
        organisation_drivers,
    )

    driver = db.session.get(DriverProfile, driver_id)
    if driver is None or driver.is_deleted:
        return False

    vehicle_query = Vehicle.query.filter_by(id=vehicle_id, is_deleted=False)
    if lock:
        vehicle_query = vehicle_query.with_for_update()
    vehicle = vehicle_query.first()
    if (
        vehicle is None
        or str(vehicle.status).lower() != "active"
        or not bool(vehicle.is_available)
        or bool(vehicle.is_reserved)
    ):
        return False

    owner_type = str(vehicle.owner_type or "").strip().lower()
    owner_id = int(vehicle.owner_id)
    if owner_type == "driver":
        return owner_id == int(driver.id)
    if owner_type == "user" and owner_id == int(driver.user_id):
        return True

    service_key = str(getattr(service_type, "value", service_type) or "").lower()
    capability_field = {
        "on_demand": "can_provide_on_demand",
        "airport_arrival": "can_provide_airport_transfers",
        "airport_departure": "can_provide_airport_transfers",
        "stadium_shuttle": "can_provide_stadium_shuttles",
        "hotel_transfer": "can_provide_hotel_transfers",
        "city_tour": "can_provide_city_tours",
        "custom_tour": "can_provide_city_tours",
    }.get(service_key)

    if owner_type == "organisation" and capability_field:
        org_query = OrganisationTransportProfile.query.filter_by(
            organisation_id=owner_id,
            is_deleted=False,
            accepts_bookings=True,
            is_suspended=False,
            compliance_status=CentralComplianceStatus.APPROVED,
        )
        if lock:
            org_query = org_query.with_for_update()
        org = org_query.first()
        if org is None or not bool(getattr(org, capability_field, False)):
            return False

        membership_stmt = (
            db.session.query(organisation_drivers.c.id)
            .filter(
                organisation_drivers.c.organisation_id == org.id,
                organisation_drivers.c.driver_id == driver.id,
                organisation_drivers.c.is_active.is_(True),
                organisation_drivers.c.left_at.is_(None),
            )
        )
        if lock:
            membership_stmt = membership_stmt.with_for_update()
        return membership_stmt.first() is not None

    if owner_type == "user":
        contract_stmt = VehicleContract.query.filter(
            VehicleContract.vehicle_id == vehicle.id,
            VehicleContract.driver_id == driver.id,
            VehicleContract.owner_id == owner_id,
            VehicleContract.status == ContractStatus.ACTIVE,
            VehicleContract.is_deleted.is_(False),
            VehicleContract.start_date <= datetime.now(timezone.utc),
            or_(
                VehicleContract.end_date.is_(None),
                VehicleContract.end_date > datetime.now(timezone.utc),
            ),
            VehicleContract.actual_end_date.is_(None),
        )
        if lock:
            contract_stmt = contract_stmt.with_for_update()
        return contract_stmt.first() is not None

    return False


def available_candidates(
    *,
    service_type: str = "on_demand",
    passenger_count: int = 1,
    vehicle_class: Optional[str] = None,
    zone: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return the canonical, currently dispatchable driver/vehicle pairs.

    This is deliberately a *read-only discovery* query. It creates no offer,
    request, reservation, notification or lock that survives the statement.
    MatchingService applies the exact same pickup-area and ranking rules to
    this set before either Rider discovery or Driver dispatch can use it.

    A driver with zero or multiple active DriverVehicleHistory rows is
    excluded. The vehicle's actual class and seating capacity—not the
    driver's profile declaration alone—determine the offered category.
    """
    try:
        requested_passengers = int(passenger_count)
    except (TypeError, ValueError):
        return []
    if isinstance(passenger_count, bool) or requested_passengers < 1:
        return []

    service_key = str(getattr(service_type, "value", service_type) or "").strip().lower()
    if not service_key:
        return []

    class_value = None
    if vehicle_class:
        class_value = str(getattr(vehicle_class, "value", vehicle_class)).strip().lower()
        try:
            class_value = CentralVehicleClass(class_value).value
        except ValueError:
            return []

    # Fail closed on ambiguous driver assignments. The partial unique index
    # protects one active assignment per vehicle; this grouped predicate also
    # excludes a driver with multiple active vehicles without requiring a
    # schema migration.
    single_active_assignment = (
        select(
            DriverVehicleHistory.driver_id.label("driver_id"),
            func.count(DriverVehicleHistory.id).label("active_assignment_count"),
        )
        .where(
            DriverVehicleHistory.ended_at.is_(None),
            DriverVehicleHistory.is_deleted.is_(False),
        )
        .group_by(DriverVehicleHistory.driver_id)
        .having(func.count(DriverVehicleHistory.id) == 1)
        .subquery()
    )
    single_active_vehicle_assignment = (
        select(
            DriverVehicleHistory.vehicle_id.label("vehicle_id"),
            func.count(DriverVehicleHistory.id).label("active_assignment_count"),
        )
        .where(
            DriverVehicleHistory.ended_at.is_(None),
            DriverVehicleHistory.is_deleted.is_(False),
        )
        .group_by(DriverVehicleHistory.vehicle_id)
        .having(func.count(DriverVehicleHistory.id) == 1)
        .subquery()
    )

    fresh = _freshness_cutoff()
    source_now = datetime.now(timezone.utc)
    from app.transport.models import (
        ContractStatus,
        OrganisationTransportProfile,
        VehicleContract,
        organisation_drivers,
    )

    # Vehicle assignment alone is not sufficient to prove commercial
    # authority. Validate the owner/source path as well:
    # - driver-owned (including a Driver's own User-owned vehicle);
    # - fleet-owned with approved, active organisation capability and active
    #   Driver membership;
    # - marketplace-owned by a User with a live ACTIVE contract for this
    #   exact Driver/vehicle pair.
    capability_field = {
        "on_demand": "can_provide_on_demand",
        "airport_arrival": "can_provide_airport_transfers",
        "airport_departure": "can_provide_airport_transfers",
        "stadium_shuttle": "can_provide_stadium_shuttles",
        "hotel_transfer": "can_provide_hotel_transfers",
        "city_tour": "can_provide_city_tours",
        "custom_tour": "can_provide_city_tours",
    }.get(service_key)

    if capability_field:
        org_capability = getattr(OrganisationTransportProfile, capability_field)
        org_source_eligible = exists(
            select(OrganisationTransportProfile.id)
            .select_from(OrganisationTransportProfile)
            .join(
                organisation_drivers,
                organisation_drivers.c.organisation_id == OrganisationTransportProfile.id,
            )
            .where(
                OrganisationTransportProfile.organisation_id == Vehicle.owner_id,
                OrganisationTransportProfile.is_deleted.is_(False),
                OrganisationTransportProfile.compliance_status == CentralComplianceStatus.APPROVED,
                OrganisationTransportProfile.accepts_bookings.is_(True),
                OrganisationTransportProfile.is_suspended.is_(False),
                org_capability.is_(True),
                organisation_drivers.c.driver_id == DriverProfile.id,
                organisation_drivers.c.is_active.is_(True),
                organisation_drivers.c.left_at.is_(None),
            )
        )
    else:
        org_source_eligible = false()

    marketplace_contract_eligible = exists(
        select(VehicleContract.id).where(
            VehicleContract.vehicle_id == Vehicle.id,
            VehicleContract.driver_id == DriverProfile.id,
            VehicleContract.owner_id == Vehicle.owner_id,
            VehicleContract.status == ContractStatus.ACTIVE,
            VehicleContract.is_deleted.is_(False),
            VehicleContract.start_date <= source_now,
            or_(
                VehicleContract.end_date.is_(None),
                VehicleContract.end_date > source_now,
            ),
            VehicleContract.actual_end_date.is_(None),
        )
    )

    source_eligible = or_(
        and_(
            Vehicle.owner_type == "driver",
            Vehicle.owner_id == DriverProfile.id,
        ),
        and_(
            Vehicle.owner_type == "user",
            Vehicle.owner_id == DriverProfile.user_id,
        ),
        and_(
            Vehicle.owner_type == "organisation",
            org_source_eligible,
        ),
        and_(
            Vehicle.owner_type == "user",
            marketplace_contract_eligible,
        ),
    )

    stmt = (
        select(DriverProfile, Vehicle)
        .join(
            single_active_assignment,
            single_active_assignment.c.driver_id == DriverProfile.id,
        )
        .join(
            DriverVehicleHistory,
            and_(
                DriverVehicleHistory.driver_id == DriverProfile.id,
                DriverVehicleHistory.ended_at.is_(None),
                DriverVehicleHistory.is_deleted.is_(False),
            ),
        )
        .join(
            single_active_vehicle_assignment,
            single_active_vehicle_assignment.c.vehicle_id == DriverVehicleHistory.vehicle_id,
        )
        .join(
            Vehicle,
            and_(
                Vehicle.id == DriverVehicleHistory.vehicle_id,
                Vehicle.is_deleted.is_(False),
                Vehicle.status == "active",
                Vehicle.is_available.is_(True),
                Vehicle.is_reserved.is_(False),
            ),
        )
        .where(
            DriverProfile.is_deleted.is_(False),
            DriverProfile.is_online.is_(True),
            DriverProfile.is_available.is_(True),
            DriverProfile.compliance_status == CentralComplianceStatus.APPROVED,
            DriverProfile.location_updated_at.isnot(None),
            DriverProfile.location_updated_at >= fresh,
            DriverProfile.last_location.isnot(None),
            DriverProfile.service_types.contains([service_key]),
            DriverProfile.max_passenger_capacity >= requested_passengers,
            Vehicle.passenger_capacity >= requested_passengers,
            source_eligible,
            ~_driver_engaged_elsewhere(),
            ~_vehicle_engaged_elsewhere(),
        )
    )
    if class_value:
        stmt = stmt.where(
            Vehicle.vehicle_class == CentralVehicleClass(class_value),
        )
    if zone:
        stmt = stmt.where(DriverProfile.operational_zones.contains([str(zone)]))

    rows = db.session.execute(stmt).all()
    candidates: List[Dict[str, Any]] = []
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
    )
    for driver, vehicle in rows:
        # The SQL predicate covers the ordinary flags/compliance state. This
        # service-level guard is the time boundary: an expired/revoked override
        # cannot remain matchable while its one-minute cleanup worker is late.
        if AdminOnlineOverrideService.requires_normal_reactivation(driver):
            continue
        actual_class = str(getattr(vehicle.vehicle_class, "value", vehicle.vehicle_class)).lower()
        driver_classes = [
            str(getattr(item, "value", item)).strip().lower()
            for item in (driver.vehicle_classes or [])
        ]
        driver_services = [
            str(getattr(item, "value", item)).strip().lower()
            for item in (driver.service_types or [])
        ]
        # The actual assigned vehicle class determines supply eligibility.
        # The legacy DriverProfile.vehicle_classes declaration must not veto
        # the currently assigned vehicle's class.
        if service_key not in driver_services:
            continue
        updated_at = driver.location_updated_at
        candidates.append({
            "driver_id": int(driver.id),
            "driver_code": driver.driver_code,
            "vehicle_id": int(vehicle.id),
            "vehicle_class": actual_class,
            "vehicle_classes": driver_classes,
            "service_types": driver_services,
            "current_location": driver.last_location,
            "location_updated_at": (
                updated_at.isoformat() if hasattr(updated_at, "isoformat")
                else str(updated_at)
            ),
            "average_rating": float(driver.average_rating or 0),
            "acceptance_rate": float(driver.acceptance_rate or 0),
            "passenger_capacity": int(vehicle.passenger_capacity or 0),
            "driver_passenger_capacity": int(driver.max_passenger_capacity or 0),
            "luggage_capacity": int(vehicle.luggage_capacity or 0),
        })
    return candidates


def _available_vehicle_ids() -> List[int]:
    """IDs for the canonical current on-demand vehicle supply."""
    return [
        int(candidate["vehicle_id"])
        for candidate in available_candidates(service_type="on_demand", passenger_count=1)
    ]

# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def available_by_class() -> List[Dict[str, Any]]:
    """Current on-demand supply summary from the canonical candidate pool."""
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for candidate in available_candidates(service_type="on_demand", passenger_count=1):
        grouped.setdefault(candidate["vehicle_class"], []).append(candidate)
    return [
        {
            "vehicle_class": vc,
            "available_count": len(items),
            "capacity": {
                "min": min(item["passenger_capacity"] for item in items),
                "max": max(item["passenger_capacity"] for item in items),
            },
            "luggage": {
                "min": min(item["luggage_capacity"] for item in items),
                "max": max(item["luggage_capacity"] for item in items),
            },
        }
        for vc, items in sorted(grouped.items())
    ]


# Planning speed for straight-line ETA. Not a routing product.
_PLANNING_SPEED_KMH = 25.0


def nearest_eta_minutes_for_class(
    vehicle_class: str,
    pickup: Optional[Tuple[float, float]],
) -> Optional[int]:
    """Straight-line ETA to the nearest AVAILABLE vehicle of this class.

    Uses the same availability predicate as ``available_by_class`` — the
    vehicle that supplies the ETA is a vehicle the rider could actually
    ride, not just a vehicle that exists.
    """
    if pickup is None:
        return None
    try:
        vehicle_class_enum = CentralVehicleClass(vehicle_class)
    except ValueError:
        return None
    try:
        from app.geo.interfaces import GeoPoint
        from app.geo.services import straight_line_distance_m
    except Exception:
        return None

    lat_p, lng_p = pickup
    if not (-90.0 <= lat_p <= 90.0 and -180.0 <= lng_p <= 180.0):
        return None

    fresh = _freshness_cutoff()
    stmt = (
        select(DriverProfile, DriverProfile.last_location)
        .join(
            DriverVehicleHistory,
            and_(
                DriverVehicleHistory.driver_id == DriverProfile.id,
                DriverVehicleHistory.ended_at.is_(None),
                DriverVehicleHistory.is_deleted.is_(False),
            ),
        )
        .join(Vehicle, Vehicle.id == DriverVehicleHistory.vehicle_id)
        .where(
            Vehicle.is_deleted.is_(False),
            Vehicle.status == "active",
            Vehicle.vehicle_class == vehicle_class_enum,
            DriverProfile.is_deleted.is_(False),
            DriverProfile.is_online.is_(True),
            DriverProfile.is_available.is_(True),
            DriverProfile.compliance_status == CentralComplianceStatus.APPROVED,
            DriverProfile.location_updated_at.isnot(None),
            DriverProfile.location_updated_at >= fresh,
            DriverProfile.last_location.isnot(None),
            ~_driver_engaged_elsewhere(),
            ~_vehicle_engaged_elsewhere(),
        )
    )
    origin = GeoPoint(lat_p, lng_p)
    best_km: Optional[float] = None
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
    )
    for driver, last_location in db.session.execute(stmt).all():
        if AdminOnlineOverrideService.requires_normal_reactivation(driver):
            continue
        loc = last_location or {}
        try:
            lat = float(loc.get("latitude"))
            lng = float(loc.get("longitude"))
        except (TypeError, ValueError):
            continue
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
            continue
        try:
            km = straight_line_distance_m(origin, GeoPoint(lat, lng)) / 1000.0
        except Exception:
            continue
        if best_km is None or km < best_km:
            best_km = km

    if best_km is None:
        return None
    return max(1, round((best_km / _PLANNING_SPEED_KMH) * 60))
