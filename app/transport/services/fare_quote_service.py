"""Short-lived signed fare quotes with an immutable GEO route snapshot.

A quote binds the fare, endpoints, road measurements, provider, and a bounded
precision-six encoded route. The route identity is a server-generated digest
of those facts. A booking must consume this snapshot rather than re-route or
trust client-supplied geometry.
"""
import hashlib
import json
import math
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict

from flask import current_app
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.utils.exceptions import ValidationError

QUOTE_SALT = "transport-fare-quote-v3"
DEFAULT_QUOTE_MAX_AGE_SECONDS = 15 * 60
MAX_ROUTE_GEOMETRY_POINTS = 4096
MAX_ROUTE_GEOMETRY_POLYLINE_CHARS = 65536
_ROUTE_GEOMETRY_PRECISION = 6
_ROUTE_GEOMETRY_FACTOR = 10 ** _ROUTE_GEOMETRY_PRECISION
_CENT = Decimal("0.01")


def money_amount(value: Any) -> Decimal:
    """Normalize a fare to the two decimals shown and accepted by the rider."""
    try:
        amount = Decimal(str(value)).quantize(_CENT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationError(
            message="Invalid fare amount. Please request a new fare quote.",
            field="confirmed_fare_amount",
        ) from exc
    if not amount.is_finite() or amount <= 0:
        raise ValidationError(
            message="Invalid fare amount. Please request a new fare quote.",
            field="confirmed_fare_amount",
        )
    return amount


def _finite_nonnegative(value: Any) -> bool:
    if isinstance(value, bool) or value is None:
        return False
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return False
    return math.isfinite(number) and number >= 0


def _serializer() -> URLSafeTimedSerializer:
    secret = current_app.config.get("SECRET_KEY")
    if not secret:
        raise RuntimeError("SECRET_KEY is required to sign transport fare quotes")
    return URLSafeTimedSerializer(secret, salt=QUOTE_SALT)


def _coords(location: Dict[str, Any]):
    try:
        lat = round(float(location["latitude"]), 7)
        lng = round(float(location["longitude"]), 7)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValidationError(
            message="Resolved pickup and destination coordinates are required.",
            field="pickup",
        ) from exc
    if not (math.isfinite(lat) and math.isfinite(lng)
            and -90 <= lat <= 90 and -180 <= lng <= 180):
        raise ValidationError(
            message="Resolved pickup and destination coordinates are required.",
            field="pickup",
        )
    return [lat, lng]



def _coordinate_value(value: Any, bound: float) -> float:
    """Validate and normalize one route coordinate to six decimal places."""
    if isinstance(value, bool) or value is None:
        raise ValueError("Invalid route coordinate")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Invalid route coordinate") from exc
    if not math.isfinite(number) or not -bound <= number <= bound:
        raise ValueError("Invalid route coordinate")
    return round(number, _ROUTE_GEOMETRY_PRECISION)


def _encode_route_geometry(geometry: Any) -> str:
    """Encode latitude/longitude points as a bounded precision-six polyline."""
    if not isinstance(geometry, (list, tuple)):
        raise ValidationError(
            message="A valid road-route geometry is required before quoting a fare.",
            field="fare_quote_token",
        )
    if len(geometry) < 2 or len(geometry) > MAX_ROUTE_GEOMETRY_POINTS:
        raise ValidationError(
            message="The road-route geometry is outside the supported size limits.",
            field="fare_quote_token",
        )

    encoded = []
    previous_lat = 0
    previous_lng = 0

    def append_delta(delta: int) -> None:
        value = ~(delta << 1) if delta < 0 else (delta << 1)
        while value >= 0x20:
            encoded.append(chr((0x20 | (value & 0x1F)) + 63))
            value >>= 5
        encoded.append(chr(value + 63))

    try:
        for point in geometry:
            if isinstance(point, dict):
                latitude = _coordinate_value(point.get("latitude"), 90)
                longitude = _coordinate_value(point.get("longitude"), 180)
            else:
                latitude = _coordinate_value(getattr(point, "latitude", None), 90)
                longitude = _coordinate_value(getattr(point, "longitude", None), 180)

            lat = int(round(latitude * _ROUTE_GEOMETRY_FACTOR))
            lng = int(round(longitude * _ROUTE_GEOMETRY_FACTOR))
            append_delta(lat - previous_lat)
            append_delta(lng - previous_lng)
            previous_lat = lat
            previous_lng = lng
    except (ValueError, OverflowError) as exc:
        raise ValidationError(
            message="The road-route geometry contains an invalid coordinate.",
            field="fare_quote_token",
        ) from exc

    result = "".join(encoded)
    if not result or len(result) > MAX_ROUTE_GEOMETRY_POLYLINE_CHARS:
        raise ValidationError(
            message="The road-route geometry is outside the supported size limits.",
            field="fare_quote_token",
        )
    return result


def _decode_route_geometry(encoded: Any) -> list:
    """Decode and strictly validate a precision-six encoded route snapshot."""
    if (not isinstance(encoded, str) or not encoded
            or len(encoded) > MAX_ROUTE_GEOMETRY_POLYLINE_CHARS):
        raise ValidationError(
            message="Your road-route fare quote has an invalid route snapshot.",
            field="fare_quote_token",
        )

    points = []
    index = 0
    latitude = 0
    longitude = 0
    size = len(encoded)

    def read_delta(position: int):
        result = 0
        shift = 0
        while True:
            if position >= size:
                raise ValueError("Truncated encoded route")
            byte = ord(encoded[position]) - 63
            if byte < 0 or byte > 0x3F:
                raise ValueError("Invalid encoded route character")
            position += 1
            result |= (byte & 0x1F) << shift
            shift += 5
            if byte < 0x20:
                break
            if shift > 60:
                raise ValueError("Encoded route coordinate is too large")
        delta = ~(result >> 1) if (result & 1) else (result >> 1)
        return delta, position

    try:
        while index < size:
            delta_lat, index = read_delta(index)
            delta_lng, index = read_delta(index)
            latitude += delta_lat
            longitude += delta_lng
            lat = latitude / _ROUTE_GEOMETRY_FACTOR
            lng = longitude / _ROUTE_GEOMETRY_FACTOR
            if (not math.isfinite(lat) or not math.isfinite(lng)
                    or not -90 <= lat <= 90 or not -180 <= lng <= 180):
                raise ValueError("Decoded route coordinate is out of range")
            points.append({
                "latitude": round(lat, _ROUTE_GEOMETRY_PRECISION),
                "longitude": round(lng, _ROUTE_GEOMETRY_PRECISION),
            })
            if len(points) > MAX_ROUTE_GEOMETRY_POINTS:
                raise ValueError("Decoded route has too many points")
        if len(points) < 2 or _encode_route_geometry(points) != encoded:
            raise ValueError("Encoded route is incomplete or non-canonical")
    except (ValueError, OverflowError) as exc:
        raise ValidationError(
            message="Your road-route fare quote has an invalid route snapshot.",
            field="fare_quote_token",
        ) from exc
    return points


def build_route_snapshot(
    *,
    pickup: Dict[str, Any],
    dropoff: Dict[str, Any],
    distance_km: Any,
    route_duration_s: Any,
    route_provider: str,
    route_geometry: Any,
) -> Dict[str, Any]:
    """Return canonical geometry and identity for a server-measured route."""
    if not _finite_nonnegative(distance_km) or not _finite_nonnegative(route_duration_s):
        raise ValidationError(
            message="A resolved road route is required before quoting a fare.",
            field="fare_quote_token",
        )
    if (not isinstance(route_provider, str) or not route_provider.strip()
            or route_provider.strip().lower() == "unresolved"):
        raise ValidationError(
            message="A resolved road route is required before quoting a fare.",
            field="fare_quote_token",
        )

    pickup_coords = _coords(pickup)
    dropoff_coords = _coords(dropoff)
    distance = round(float(distance_km), 6)
    duration = round(float(route_duration_s), 3)
    provider = route_provider.strip()[:64]
    encoded = _encode_route_geometry(route_geometry)
    points = _decode_route_geometry(encoded)

    identity_payload = {
        "v": 3,
        "pickup": pickup_coords,
        "dropoff": dropoff_coords,
        "distance_km": distance,
        "route_duration_s": duration,
        "route_provider": provider,
        "route_geometry_polyline": encoded,
    }
    canonical = json.dumps(
        identity_payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )
    identity = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return {
        "distance_km": distance,
        "route_duration_s": duration,
        "route_provider": provider,
        "route_geometry_polyline": encoded,
        "route_geometry": points,
        "route_identity": identity,
    }


def road_measurements_from_quote(quote: Dict[str, Any]) -> Dict[str, Any]:
    """Validate and extract the signed road facts and exact route snapshot."""
    if not isinstance(quote, dict) or quote.get("distance_basis") != "road_network":
        raise ValidationError(
            message="Your road-route fare quote is invalid. Please review the fare again.",
            field="fare_quote_token",
        )
    try:
        geometry = _decode_route_geometry(quote.get("route_geometry_polyline"))
        snapshot = build_route_snapshot(
            pickup={"latitude": quote["pickup"][0], "longitude": quote["pickup"][1]},
            dropoff={"latitude": quote["dropoff"][0], "longitude": quote["dropoff"][1]},
            distance_km=quote.get("distance_km"),
            route_duration_s=quote.get("route_duration_s"),
            route_provider=quote.get("route_provider"),
            route_geometry=geometry,
        )
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ValidationError(
            message="Your road-route fare quote has an invalid route snapshot.",
            field="fare_quote_token",
        ) from exc

    if snapshot["route_identity"] != quote.get("route_identity"):
        raise ValidationError(
            message="Your road-route fare quote has an invalid route identity.",
            field="fare_quote_token",
        )
    return snapshot


def issue_fare_quote(
    *,
    service_type: str,
    vehicle_class: str,
    currency: str,
    amount: Any,
    fare_version: Any,
    pickup: Dict[str, Any],
    dropoff: Dict[str, Any],
    distance_km: Any,
    route_duration_s: Any,
    route_provider: str,
    route_geometry: Any,
    quoted_at: datetime,
) -> str:
    """Sign the fare, authoritative road measurements, and route snapshot."""
    snapshot = build_route_snapshot(
        pickup=pickup,
        dropoff=dropoff,
        distance_km=distance_km,
        route_duration_s=route_duration_s,
        route_provider=route_provider,
        route_geometry=route_geometry,
    )
    payload = {
        "v": 3,
        "distance_basis": "road_network",
        "service_type": str(service_type or "on_demand").strip().lower(),
        "vehicle_class": str(vehicle_class or "").strip().lower(),
        "currency": str(currency or "").strip().upper(),
        "amount": format(money_amount(amount), ".2f"),
        "fare_version": str(fare_version or ""),
        "pickup": _coords(pickup),
        "dropoff": _coords(dropoff),
        "distance_km": snapshot["distance_km"],
        "route_duration_s": snapshot["route_duration_s"],
        "route_provider": snapshot["route_provider"],
        "route_geometry_polyline": snapshot["route_geometry_polyline"],
        "route_identity": snapshot["route_identity"],
        "quoted_at": quoted_at.replace(microsecond=0).isoformat(),
    }
    if not payload["vehicle_class"] or not payload["currency"] or not payload["fare_version"]:
        raise ValidationError(
            message="The fare quote is incomplete. Please try again.",
            field="fare_quote_token",
        )
    return _serializer().dumps(payload)


def load_fare_quote(token: Any) -> Dict[str, Any]:
    """Verify quote authenticity and expiry before using any quoted field."""
    if not isinstance(token, str) or not token.strip():
        raise ValidationError(
            message="Please review and confirm a current fare before requesting a driver.",
            field="fare_quote_token",
        )
    max_age = int(current_app.config.get(
        "TRANSPORT_FARE_QUOTE_MAX_AGE_SECONDS",
        DEFAULT_QUOTE_MAX_AGE_SECONDS,
    ))
    try:
        payload = _serializer().loads(token, max_age=max_age)
    except SignatureExpired as exc:
        raise ValidationError(
            message="Your fare quote has expired. Please review the updated fare before continuing.",
            field="fare_quote_token",
        ) from exc
    except BadSignature as exc:
        raise ValidationError(
            message="Your fare quote could not be verified. Please review the fare again.",
            field="fare_quote_token",
        ) from exc
    if not isinstance(payload, dict) or payload.get("v") != 3:
        raise ValidationError(
            message="Your fare quote is invalid. Please review the fare again.",
            field="fare_quote_token",
        )
    road_measurements_from_quote(payload)
    return payload


def validate_fare_quote(
    quote: Dict[str, Any],
    *,
    service_type: str,
    vehicle_class: str,
    currency: str,
    pickup: Dict[str, Any],
    dropoff: Dict[str, Any],
    distance_km: Any,
    route_duration_s: Any,
    route_provider: str,
    fare_version: Any,
    server_amount: Any,
    confirmed_amount: Any,
) -> Decimal:
    """Require the accepted amount, trip and road-route facts to match."""
    accepted = money_amount(confirmed_amount)
    quoted = money_amount(quote.get("amount"))
    current = money_amount(server_amount)
    if not _finite_nonnegative(distance_km) or not _finite_nonnegative(route_duration_s):
        raise ValidationError(
            message="The route could not be verified. Please request a new fare.",
            field="pickup",
        )
    measured_distance = round(float(distance_km), 6)
    measured_duration = round(float(route_duration_s), 3)
    route_facts = road_measurements_from_quote(quote)

    matches = (
        quote.get("distance_basis") == "road_network"
        and quote.get("service_type") == str(service_type or "on_demand").strip().lower()
        and quote.get("vehicle_class") == str(vehicle_class or "").strip().lower()
        and quote.get("currency") == str(currency or "").strip().upper()
        and quote.get("pickup") == _coords(pickup)
        and quote.get("dropoff") == _coords(dropoff)
        and route_facts["distance_km"] == measured_distance
        and route_facts["route_duration_s"] == measured_duration
        and route_facts["route_provider"] == str(route_provider or "").strip()[:64]
        and quote.get("fare_version") == str(fare_version or "")
        and accepted == quoted == current
    )
    if not matches:
        raise ValidationError(
            message="The fare or trip details have changed. Please review the current fare and confirm again.",
            field="confirmed_fare_amount",
        )
    return accepted
