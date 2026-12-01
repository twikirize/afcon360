"""Assigned-driver access to the passenger route bound to the accepted fare."""

from __future__ import annotations

import math
from typing import Any, Dict, Optional

from app.utils.enums import BookingStatus
from app.utils.exceptions import ServiceUnavailableError, ValidationError
from app.transport.services.assignment_service import ACTIVE_ASSIGNMENT_STATUSES


DRIVER_TO_PICKUP_STATUSES = frozenset({
    BookingStatus.ASSIGNED.value,
    BookingStatus.DRIVER_EN_ROUTE.value,
})


class DriverRouteService:
    """Resolve only the currently assigned driver's stored fare route.

    The caller supplies a DriverProfile identity obtained from authentication.
    This service never accepts a driver id from the request body or trusts
    client-supplied route facts.
    """

    @classmethod
    def get_assigned_passenger_route(
        cls,
        driver_profile_id: int,
        booking_reference: str,
    ) -> Optional[Dict[str, Any]]:
        from app.transport.models import Booking
        from app.transport.services.fare_quote_service import (
            _decode_route_geometry,
            build_route_snapshot,
        )

        reference = str(booking_reference or "").strip()
        if not reference or not driver_profile_id:
            return None

        # Assignment authorization is part of the query, not a later check.
        # Returning the same not-found result for unknown and other-driver
        # references avoids disclosing another driver's booking existence.
        booking = Booking.query.filter(
            Booking.booking_reference == reference,
            Booking.assigned_driver_id == int(driver_profile_id),
            Booking.is_deleted.is_(False),
            Booking.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
        ).first()
        if booking is None:
            return None

        metadata = booking.booking_metadata or {}
        if not isinstance(metadata, dict) or metadata.get("distance_basis") != "road_network":
            raise ServiceUnavailableError(
                "The accepted passenger route is not available for this trip."
            )

        try:
            pickup = booking.pickup_location
            dropoff = booking.dropoff_location
            if not isinstance(pickup, dict) or not isinstance(dropoff, dict):
                raise ValueError("Missing persisted route endpoints")

            geometry = _decode_route_geometry(metadata.get("route_geometry_polyline"))
            snapshot = build_route_snapshot(
                pickup=pickup,
                dropoff=dropoff,
                distance_km=metadata.get("distance_km"),
                route_duration_s=metadata.get("route_duration_s"),
                route_provider=metadata.get("route_provider"),
                route_geometry=geometry,
            )

            stored_distance = float(booking.estimated_distance_km)
            # Booking.estimated_distance_km is NUMERIC(8, 2), while the
            # signed route snapshot retains six decimal places in JSONB. Allow
            # only that column's rounding error; the exact six-decimal value
            # remains bound by the signed metadata route identity.
            if (not math.isfinite(stored_distance)
                    or abs(stored_distance - snapshot["distance_km"]) > 0.0051):
                raise ValueError("Booking distance differs from its route snapshot")

            stored_identity = metadata.get("route_identity")
            if (not isinstance(stored_identity, str)
                    or stored_identity != snapshot["route_identity"]):
                raise ValueError("Booking route identity does not match its geometry")
        except ServiceUnavailableError:
            raise
        except Exception as exc:
            raise ServiceUnavailableError(
                "The accepted passenger route could not be verified."
            ) from exc

        return {
            "booking_reference": booking.booking_reference,
            "status": str(getattr(booking.status, "value", booking.status)),
            "distance_basis": "road_network",
            "distance_km": snapshot["distance_km"],
            "route_duration_s": snapshot["route_duration_s"],
            "estimated_duration_minutes": booking.estimated_duration_minutes,
            "route_provider": snapshot["route_provider"],
            "route_geometry": snapshot["route_geometry"],
            "route_identity": snapshot["route_identity"],
        }


    @classmethod
    def get_driver_to_pickup_route(
        cls,
        driver_profile_id: int,
        booking_reference: str,
    ) -> Optional[Dict[str, Any]]:
        """Calculate a separate, fresh road route from this Driver to pickup."""
        from datetime import datetime, timezone

        from app.transport.models import Booking, DriverProfile
        from app.transport.services.fare_quote_service import build_route_snapshot
        from app.transport.services.road_distance_service import measure_road_route
        from app.transport.services.tracking_service import TrackingService

        reference = str(booking_reference or "").strip()
        if not reference or not driver_profile_id:
            return None

        booking = Booking.query.filter(
            Booking.booking_reference == reference,
            Booking.assigned_driver_id == int(driver_profile_id),
            Booking.is_deleted.is_(False),
            Booking.status.in_(DRIVER_TO_PICKUP_STATUSES),
        ).first()
        if booking is None:
            return None

        driver = DriverProfile.query.filter(
            DriverProfile.id == int(driver_profile_id),
            DriverProfile.is_deleted.is_(False),
        ).first()
        if driver is None:
            return None

        observed_at = driver.location_updated_at
        location = driver.last_location
        if observed_at is None or not isinstance(location, dict):
            raise ServiceUnavailableError(
                "A fresh Driver location is required to calculate pickup navigation."
            )

        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        age_seconds = (now - observed_at).total_seconds()
        if (not math.isfinite(age_seconds)
                or age_seconds < -30
                or age_seconds > TrackingService.LOCATION_TTL_SECONDS):
            raise ServiceUnavailableError(
                "The Driver location is stale. Refresh location before navigating to pickup."
            )

        # The pickup navigation origin is the server-stored location of the
        # authenticated, assigned Driver. No browser-supplied coordinate is
        # accepted as a routing origin.
        pickup = booking.pickup_location
        if not isinstance(pickup, dict):
            raise ServiceUnavailableError(
                "The passenger pickup coordinates are unavailable."
            )

        try:
            route = measure_road_route(location, pickup)
            snapshot = build_route_snapshot(
                pickup=location,
                dropoff=pickup,
                distance_km=route["distance_km"],
                route_duration_s=route["duration_s"],
                route_provider=route["provider"],
                route_geometry=route["geometry"],
            )
        except ServiceUnavailableError:
            raise
        except ValidationError as exc:
            # Invalid persisted GPS/pickup coordinates or a provider geometry
            # outside the bounded route contract are unavailable navigation,
            # not a client-side validation error.
            raise ServiceUnavailableError(
                "The Driver location or pickup route could not be verified.",
                service_name="road_routing",
                code="ROUTING_UNAVAILABLE",
            ) from exc

        return {
            "booking_reference": booking.booking_reference,
            "route_type": "driver_to_pickup",
            "distance_basis": "driver_to_pickup_road_network",
            "distance_km": snapshot["distance_km"],
            "pickup_eta_seconds": snapshot["route_duration_s"],
            "pickup_eta_minutes": int(math.ceil(snapshot["route_duration_s"] / 60.0)),
            "route_duration_s": snapshot["route_duration_s"],
            "route_provider": snapshot["route_provider"],
            "route_geometry": snapshot["route_geometry"],
            "route_identity": snapshot["route_identity"],
            "driver_location_observed_at": observed_at.isoformat(),
            "driver_location_age_seconds": max(0, int(age_seconds)),
        }
