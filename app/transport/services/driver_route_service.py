"""Assigned-driver access to the passenger route bound to the accepted fare."""

from __future__ import annotations

import math
from typing import Any, Dict, Optional

from app.utils.enums import BookingStatus
from app.utils.exceptions import ServiceUnavailableError


ACTIVE_ROUTE_STATUSES = (
    BookingStatus.ASSIGNED,
    BookingStatus.DRIVER_EN_ROUTE,
    BookingStatus.PICKUP_ARRIVED,
    BookingStatus.IN_PROGRESS,
)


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
            Booking.status.in_(ACTIVE_ROUTE_STATUSES),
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
