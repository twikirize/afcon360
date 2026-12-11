# app/transport/api/ride_options_routes.py
"""Pre-confirmation fare quotes for vehicle classes that can be dispatched.

The endpoint reads current matchable supply but never initiates matching,
creates offers, contacts drivers or reserves vehicles. Only classes with at
least one candidate that passes the dispatch pool, pickup-area and ranking
rules receive a signed fare quote. A quote is a short-lived supply snapshot;
the exact class is checked again at confirmation. Every quote uses one
resolved GEO road route; straight-line distance is never a fare substitute.
"""
import logging

from flask import request
from flask_login import current_user
from flask_restful import Resource

from app.extensions import limiter
from app.transport.models import Currency, VehicleClass
from app.transport.services import fare_service
from datetime import datetime

from app.transport.services.fare_quote_service import (
    build_route_snapshot,
    issue_fare_quote,
    money_amount,
)

logger = logging.getLogger(__name__)

_DISPLAY_NAMES = {
    VehicleClass.ECONOMY: "Economy",
    VehicleClass.COMFORT: "Comfort",
    VehicleClass.PREMIUM: "Premium",
    VehicleClass.LUXURY: "Luxury",
    VehicleClass.VAN:     "Van",
    VehicleClass.BUS:     "Bus",
}

# Rider-facing tier names are a presentation contract; the specific class
# remains the signed pricing/matching key.
_VEHICLE_GROUPS = {
    "economy": ("ordinary", "Ordinary"),
    "comfort": ("ordinary", "Ordinary"),
    "premium": ("vip", "VIP"),
    "luxury": ("vip", "VIP"),
    "van": ("group", "Group"),
    "bus": ("bus", "Bus"),
}

# Rider-facing copy for a failed road-route measurement. The provider-level
# reason stays in the log: a rider is told what they cannot get (a price) and
# what to do next, never which subsystem failed.
_ROUTING_UNAVAILABLE_MESSAGE = (
    "We could not confirm the road route for this journey, so no price can be "
    "shown yet. Please try again in a moment."
)


def _rate_limit_key():
    """Per-caller rate-limit key shared by the public estimate endpoints.

    Authenticated callers are keyed by user id; anonymous callers by IP.
    Server-side limiter key only — never rendered or exposed.
    """
    if current_user.is_authenticated:
        return f"user:{current_user.id}"
    return f"ip:{request.remote_addr}"


class RideOptionsResource(Resource):
    """POST /api/transport/ride-options

    Anonymous-allowed so riders can see prices before signing in. The
    booking action still goes through transport.book_transport (auth +
    KYC + rate limit unchanged).
    """

    method_decorators = [
        limiter.limit("30 per minute", key_func=_rate_limit_key),
    ]

    def post(self):
        data = request.get_json(silent=True) or {}
        service_type = data.get("service_type") or "on_demand"

        currency = str(data.get("currency") or "USD").upper()
        try:
            Currency(currency)
        except ValueError:
            return {"success": False,
                    "error": f"Unknown currency: {currency}"}, 400

        # UI-LOC-02A: booking-bound quote inputs must carry resolved
        # coordinates. Validate RAW values with the canonical validator
        # (no float() pre-conversion — that launders bool/nan/inf).
        # Only after validation converts to float for distance/fare.
        from app.core.validators import validate_coordinates
        pickup_lat = data.get("pickup_latitude")
        pickup_lng = data.get("pickup_longitude")
        dropoff_lat = data.get("dropoff_latitude")
        dropoff_lng = data.get("dropoff_longitude")

        # All four coordinate fields must be present and numeric
        coord_fields = {
            "pickup_latitude": pickup_lat,
            "pickup_longitude": pickup_lng,
            "dropoff_latitude": dropoff_lat,
            "dropoff_longitude": dropoff_lng,
        }
        for name, value in coord_fields.items():
            if value is None or (isinstance(value, str) and value == ""):
                return {"success": False, "error": f"Missing coordinate: {name}"}, 400
            # Canonical verdict on the RAW value, paired with a known-valid
            # peer (0.0 is in range on both axes), so any rejection is
            # attributable to `value` alone. No float() pre-conversion here.
            try:
                if name.endswith("latitude"):
                    validate_coordinates(value, 0)
                else:
                    validate_coordinates(0, value)
            except Exception:
                # Message granularity only (not a second verdict): the
                # rejection above is authoritative. Non-numeric (incl. bool)
                # keeps the historic "Invalid coordinate" text; numeric but
                # rejected (range/non-finite) keeps axis-specific text.
                if isinstance(value, bool):
                    return {"success": False, "error": f"Invalid coordinate: {name}"}, 400
                try:
                    float(value)
                except (TypeError, ValueError):
                    return {"success": False, "error": f"Invalid coordinate: {name}"}, 400
                if name.endswith("latitude"):
                    return {"success": False, "error": f"Invalid latitude: {name}"}, 400
                return {"success": False, "error": f"Invalid longitude: {name}"}, 400

        # The rider's Wallet currency is a presentation preference only.
        # The signed fare quote and eventual Wallet invoice stay denominated
        # in the fare table's authoritative currency (currently USD).
        preferred_currency = currency
        if current_user.is_authenticated:
            try:
                from app.wallet.services.home_currency_service import get_user_home_currency
                preferred_currency = get_user_home_currency(current_user)
            except Exception:
                logger.warning("Could not resolve rider home currency; retaining fare currency")

        quote_at = datetime.now().replace(microsecond=0)
        pickup = {"latitude": float(pickup_lat), "longitude": float(pickup_lng)}
        dropoff = {"latitude": float(dropoff_lat), "longitude": float(dropoff_lng)}

        try:
            raw_passengers = data.get("passenger_count", 1)
            if isinstance(raw_passengers, bool):
                raise ValueError
            passenger_count = int(raw_passengers)
            if float(raw_passengers) != float(passenger_count):
                raise ValueError
            if passenger_count < 1 or passenger_count > 100:
                raise ValueError
        except (TypeError, ValueError):
            return {
                "success": False,
                "code": "INVALID_PASSENGER_COUNT",
                "error": "Passenger count must be a whole number from 1 to 100.",
            }, 400

        booking_mode = str(data.get("booking_mode") or "instant").strip().lower()
        if booking_mode not in ("instant", "scheduled"):
            return {
                "success": False,
                "code": "INVALID_BOOKING_MODE",
                "error": "booking_mode must be 'instant' or 'scheduled'.",
            }, 400

        # Enforce owner-managed operating areas before checking supply or
        # spending a routing call. The client-side search verdict is advisory.
        from app.geo.service_areas import (
            assess_service_area_trip,
            service_area_error,
        )
        service_area = assess_service_area_trip(
            pickup, dropoff, service="transport"
        )
        if not service_area.get("supported"):
            return {
                "success": False,
                "error": service_area_error(service_area),
                "code": "OUTSIDE_SERVICE_AREA",
                "service_area": service_area,
            }, 422

        # A class is advertised only when at least one Driver/vehicle pair
        # passes the exact pool, pickup-area and ranker used by dispatch.
        # This is read-only discovery: it creates no RideRequest, SearchCycle,
        # Booking, offer, notification or reservation.
        active_tables, _, _ = fare_service.resolve_tables(at=quote_at)
        explicitly_priced_classes = set(
            (active_tables.get("class_multipliers") or {}).keys()
        )
        from app.transport.services.matching_service import MatchingService
        supply_by_class = MatchingService.matchable_candidates_by_class_for_trip(
            pickup_location=pickup,
            service_type=service_type,
            passenger_count=passenger_count,
        )
        matchable_by_class = {
            class_value: candidates
            for class_value, candidates in supply_by_class.items()
            if class_value in explicitly_priced_classes and candidates
        }

        if not matchable_by_class:
            return {
                "success": False,
                "code": "NO_SUPPLY",
                "error": (
                    "No eligible vehicle option is currently available for this "
                    "pickup, service and passenger count. Try another pickup, "
                    "reduce the passenger count or check again shortly."
                ),
            }, 409

        from app.transport.services.road_distance_service import measure_road_route
        from app.utils.exceptions import ServiceUnavailableError
        try:
            route = measure_road_route(pickup, dropoff)
        except ServiceUnavailableError as exc:
            # Keep provider details in server logs, not in the rider-facing API.
            logger.warning("Ride-options road routing unavailable: %s", exc)
            return {
                "success": False,
                "code": "ROUTING_UNAVAILABLE",
                "error": _ROUTING_UNAVAILABLE_MESSAGE,
            }, 503

        from app.utils.exceptions import ValidationError
        try:
            route_snapshot = build_route_snapshot(
                pickup=pickup,
                dropoff=dropoff,
                distance_km=route["distance_km"],
                route_duration_s=route["duration_s"],
                route_provider=route["provider"],
                route_geometry=route["geometry"],
            )
        except ValidationError as exc:
            logger.warning("Ride-options route snapshot rejected: %s", exc)
            return {
                "success": False,
                "code": "ROUTING_UNAVAILABLE",
                "error": "A verified driving route could not be prepared. Please try again.",
            }, 503

        distance_km = route_snapshot["distance_km"]
        distance_basis = route["distance_basis"]

        # The fare engine currently denominates transport quotes in its own
        # currency. A separate Wallet-currency amount is display-only.
        from app.wallet.services.display_fx_service import build_display_amount
        options = []
        for vc in VehicleClass:
            vc_value = str(getattr(vc, "value", vc)).lower()
            # Do not publish a price when either the fare table does not
            # explicitly price the class OR the dispatch ranker has no
            # eligible candidate for it at this pickup.
            candidates = matchable_by_class.get(vc_value) or []
            if not candidates:
                continue
            try:
                estimate = fare_service.calculate_estimate(
                    service_type=service_type,
                    vehicle_class=vc_value,
                    distance_km=distance_km,
                    at=quote_at,
                )
                quote_currency = str(estimate.get("currency") or "USD").upper()
                if quote_currency != currency:
                    return {
                        "success": False,
                        "error": ("Transport fares are currently quoted in %s. "
                                  "No automatic currency conversion is applied." % quote_currency),
                    }, 400
                fare_total = float(money_amount(estimate["total"]))
                quote_token = issue_fare_quote(
                    service_type=service_type,
                    vehicle_class=vc_value,
                    currency=quote_currency,
                    amount=fare_total,
                    fare_version=estimate.get("version"),
                    pickup=pickup,
                    dropoff=dropoff,
                    distance_km=distance_km,
                    route_duration_s=route["duration_s"],
                    route_provider=route_snapshot["route_provider"],
                    route_geometry=route_snapshot["route_geometry"],
                    quoted_at=quote_at,
                )
            except Exception as exc:
                logger.warning("Ride-option fare failed for %s: %s", vc_value, exc)
                continue

            display_fields = build_display_amount(
                fare_total, quote_currency, preferred_currency
            )
            vehicle_group, vehicle_group_label = _VEHICLE_GROUPS.get(
                vc_value, ("other", "Other")
            )
            capacities = [
                int(candidate.get("passenger_capacity") or 0)
                for candidate in candidates
            ]
            luggage_capacities = [
                int(candidate.get("luggage_capacity") or 0)
                for candidate in candidates
            ]
            options.append({
                "vehicle_class": vc_value,
                "display_name": _DISPLAY_NAMES.get(vc, vc_value.title()),
                "vehicle_group": vehicle_group,
                "vehicle_group_label": vehicle_group_label,
                # The count is aggregated and privacy-safe. It is a snapshot,
                # not a reservation or guarantee that a driver will accept.
                "available_count": len(candidates),
                "capacity": {
                    "min": min(capacities),
                    "max": max(capacities),
                },
                "luggage": {
                    "min": min(luggage_capacities),
                    "max": max(luggage_capacities),
                },
                "availability_status": "current_supply_snapshot",
                # fare_total/currency remain the signed, authoritative values.
                "fare_total": fare_total,
                "fare_breakdown": estimate["breakdown"],
                "fare_version": estimate["version"],
                "currency": quote_currency,
                # display_* are non-authoritative, indicative UI fields only.
                **display_fields,
                "quote_token": quote_token,
            })

        options.sort(key=lambda o: o["fare_total"])

        return {
            "success": True,
            "data": {
                "service_type":   service_type,
                "currency":       (options[0]["currency"] if options else currency),
                "home_currency":  preferred_currency,
                "display_currency": (options[0]["display_currency"] if options else currency),
                "distance_km":    float(distance_km),
                "distance_basis": distance_basis,
                "duration_s":     route["duration_s"],
                "duration_minutes": route["duration_minutes"],
                "route_provider": route_snapshot["route_provider"],
                "route_geometry": route_snapshot["route_geometry"],
                "route_identity": route_snapshot["route_identity"],
                "options":        options,
                "booking_mode":   booking_mode,
                "passenger_count": passenger_count,
                "supply_checked_at": quote_at.isoformat(),
                "note": (
                    "Options include only vehicle classes with at least one "
                    "currently matchable online Driver and active assigned vehicle. "
                    "This is a live supply snapshot, not a reservation or guarantee: "
                    "the selected class is checked again when you confirm. "
                    "No Driver has been contacted and no matching or notification "
                    "has started. For a scheduled pickup, current supply is only "
                    "an initial signal; dispatch eligibility is checked again "
                    "near the scheduled pickup window. Any home-currency amount "
                    "is indicative; the signed quote and Wallet invoice remain "
                    "in the fare currency."
                ),
            },
        }, 200


