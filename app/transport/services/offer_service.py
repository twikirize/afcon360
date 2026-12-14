# app/transport/services/offer_service.py
"""
AFCON360 Transport - Transient Offer Service (TH-3-D2).

Redis-backed, short-TTL offer surface used to *advertise* a proposed
(driver, vehicle) match to a driver. Offers are purely transient and are
NEVER authoritative: ownership is decided exclusively by the canonical
``AssignmentService.claim``. All operations here must degrade safely when
Redis is unavailable -- a lost/expired offer must never corrupt, stall, or
bypass assignment state.

Keys:
  transport:offer:{booking_ref}:{driver_id}     -> HASH (per-driver offer metadata + status)
  transport:driver:{driver_id}:offers           -> SET  (booking refs offered to the driver)
  transport:offer:index:booking:{booking_ref}   -> SET  (driver ids offered on the booking)

One offer hash per (booking, driver). The previous single shared hash
``transport:offer:{booking_ref}`` let one driver's accept/decline overwrite
another driver's offer on the same booking (offer-collision); it is still
*read* as a legacy fallback but never written. Offer status values:
``offered`` -> ``accepted`` (via atomic Lua CAS only).
"""
import logging
import math
import time
from typing import Any, Dict, List, Optional

from flask import current_app

from app.extensions import redis_client as _redis_wrapper


class _FastRedisProxy:
    """Resolve the fast optional client at call time; never use the long-timeout client."""

    def __getattr__(self, name):
        client = getattr(_redis_wrapper, "optional_cache_client", _redis_wrapper)
        if client is None:
            raise RuntimeError("Shared Redis is required for offer state")
        return getattr(client, name)


redis_client = _FastRedisProxy()
from app.transport.services.assignment_service import DispatchClaimError

logger = logging.getLogger(__name__)

OFFER_STATUS_OFFERED = "offered"
OFFER_STATUS_ACCEPTED = "accepted"

_DEFAULT_TTL_SECONDS = 300

# Lua is atomic: a single offer can be accepted exactly once and only by
# its intended driver. KEYS[1]=offer hash, KEYS[2]=driver set,
# KEYS[3]=booking index; ARGV[1]=driver_id, ARGV[2]=expected status,
# ARGV[3]=target status, ARGV[4]=booking_ref.
_ACCEPT_SCRIPT = """
local state = redis.call('HGET', KEYS[1], 'status')
if state ~= ARGV[2] then
    return 0
end
local owner = redis.call('HGET', KEYS[1], 'driver_id')
if owner ~= ARGV[1] then
    return 0
end
redis.call('HSET', KEYS[1], 'status', ARGV[3])
redis.call('SREM', KEYS[2], ARGV[4])
redis.call('SREM', KEYS[3], ARGV[1])
return 1
"""

# Lua: withdraw an offer that still belongs to the given driver (decline).
_DECLINE_SCRIPT = """
local owner = redis.call('HGET', KEYS[1], 'driver_id')
if owner ~= ARGV[1] then
    return 0
end
local state = redis.call('HGET', KEYS[1], 'status')
redis.call('SREM', KEYS[2], ARGV[2])
redis.call('SREM', KEYS[3], ARGV[1])
redis.call('DEL', KEYS[1])
return 1
"""


class OfferUnavailableError(Exception):
    """The offer store (Redis) is unavailable or the operation failed."""


def _to_str(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if value is None:
        return ""
    return str(value)


def _enum_value(value: Any) -> Optional[str]:
    """Unwrap a SQLAlchemy Enum member to its plain string value."""
    if value is None:
        return None
    return getattr(value, "value", value)


def format_endpoint_display(
    address: Optional[str], location: Any
) -> Dict[str, Any]:
    """Canonical safe display for one trip endpoint (pickup OR dropoff).

    Authority chain (no invention, no PII):
      1. explicit address text (``pickup_address`` / ``dropoff_address``);
      2. ``pickup_location`` / ``dropoff_location`` JSONB text keys
         (``address`` -> ``name`` -> ``label``) — same chain as
         ``Booking.pickup_location_text`` and the rider ``loc_text`` macro;
      3. canonical coordinates ``"lat, lng"`` when the JSONB carries
         valid numbers (truthful, map-usable, never fabricated);
      4. None when nothing authoritative exists (callers render an
         honest "to be confirmed" line — never a literal
         "Pickup"/"Dropoff" masquerading as data).
    """
    text: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    if isinstance(address, str) and address.strip():
        text = address.strip()
    if text is None and isinstance(location, dict):
        for key in ("address", "name", "label"):
            candidate = location.get(key)
            if isinstance(candidate, str) and candidate.strip():
                text = candidate.strip()
                break
        try:
            raw_lat = location.get("latitude")
            raw_lng = location.get("longitude")
            latitude = float(raw_lat) if raw_lat is not None else None
            longitude = float(raw_lng) if raw_lng is not None else None
        except (TypeError, ValueError):
            latitude, longitude = None, None
        if not (
            isinstance(latitude, float)
            and isinstance(longitude, float)
            and -90.0 <= latitude <= 90.0
            and -180.0 <= longitude <= 180.0
        ):
            latitude, longitude = None, None
    elif text is None and isinstance(location, str) and location.strip():
        text = location.strip()
    if text is None and latitude is not None and longitude is not None:
        text = f"{latitude:.4f}, {longitude:.4f}"
    return {"text": text, "latitude": latitude, "longitude": longitude}


class OfferService:
    """Transient offer store. Never authoritative for assignment state."""

    PREFIX_OFFER = "transport:offer"
    PREFIX_DRIVER = "transport:driver"
    PREFIX_INDEX = "transport:offer:index"
    PREFIX_SWEEP = "transport:offer:sweep"
    DEFAULT_TTL_SECONDS = _DEFAULT_TTL_SECONDS

    # ------------------------------------------------------------------ #
    # Keys
    # ------------------------------------------------------------------ #
    @classmethod
    def _offer_key(cls, booking_ref: str, driver_id: Optional[int] = None) -> str:
        """Per-driver offer hash key.

        The old layout used ONE shared hash ``transport:offer:{booking_ref}``,
        so driver A's accept/decline overwrote the offer being shown to
        driver B on the same booking. Every write is now scoped to the
        driver; ``driver_id`` omitted addresses the legacy unnamed fallback
        key for backward-compatible reads only.
        """
        base = f"{cls.PREFIX_OFFER}:{booking_ref}"
        if driver_id is None:
            return base
        return f"{base}:{driver_id}"

    @classmethod
    def _driver_key(cls, driver_id: int) -> str:
        return f"{cls.PREFIX_DRIVER}:{driver_id}:offers"

    @classmethod
    def _index_key(cls, booking_ref: str) -> str:
        return f"{cls.PREFIX_INDEX}:booking:{booking_ref}"

    @classmethod
    def _driver_id_from_key(cls, driver_key: str) -> Optional[int]:
        """Parse the driver id out of ``transport:driver:{id}:offers``."""
        try:
            return int(_to_str(driver_key).split(":")[-2])
        except (IndexError, ValueError, TypeError):
            return None

    @classmethod
    def _ttl(cls) -> int:
        return int(
            current_app.config.get("TRANSPORT_OFFER_TTL_SECONDS", cls.DEFAULT_TTL_SECONDS)
        )

    # ------------------------------------------------------------------ #
    # Create
    # ------------------------------------------------------------------ #
    @classmethod
    def create_offer(
        cls,
        booking_ref: str,
        driver_id: int,
        vehicle_id: int,
        *,
        ttl: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Advertise a proposed (driver, vehicle) match for a booking.

        Raises ``OfferUnavailableError`` when Redis is unavailable; the
        caller must treat this as a soft failure and leave the booking
        CONFIRMED/unassigned for rediscovery.
        """
        ttl = ttl or cls._ttl()
        expires_at = int(time.time()) + ttl
        key = cls._offer_key(booking_ref, driver_id)
        dkey = cls._driver_key(driver_id)
        ikey = cls._index_key(booking_ref)
        try:
            redis_client.hset(
                key,
                mapping={
                    "booking_reference": booking_ref,
                    "driver_id": _to_str(driver_id),
                    "vehicle_id": _to_str(vehicle_id),
                    "status": OFFER_STATUS_OFFERED,
                    "expires_at": _to_str(expires_at),
                },
            )
            redis_client.expire(key, ttl)
            redis_client.sadd(dkey, booking_ref)
            redis_client.sadd(ikey, _to_str(driver_id))
        except Exception as exc:
            logger.warning("offer create failed (Redis) for %s: %s", booking_ref, exc)
            raise OfferUnavailableError(f"offer store unavailable: {exc}") from exc

        offer = {
            "booking_reference": booking_ref,
            "driver_id": driver_id,
            "vehicle_id": vehicle_id,
            "status": OFFER_STATUS_OFFERED,
            "expires_at": expires_at,
            "ttl": ttl,
        }
        logger.info("Offer created for booking %s -> driver %s (ttl=%ss)",
                    booking_ref, driver_id, ttl)
        # MATCH-01-owned: durable offered-ledger (best-effort, never raises).
        cls.record_offer_ledger(booking_ref, driver_id, "offered",
                                vehicle_id=vehicle_id)
        return offer

    @classmethod
    def record_offer_ledger(
        cls,
        booking_ref: str,
        driver_id: int,
        outcome: str,
        vehicle_id: Optional[int] = None,
    ) -> bool:
        """MATCH-01-owned: durable per-offer ledger entry (admin-visible only).

        Appends ``{"driver_id","vehicle_id","outcome","at"}`` to
        ``booking.booking_metadata["offer_attempts"]`` in ONE SQL UPDATE
        using native ``jsonb_set(... || ...)`` (review Condition 3):
        under READ_COMMITTED the row lock serializes concurrent decliners,
        so parallel declines can never lose an entry (no read-modify-write
        in Python). ``outcome`` is ``offered`` (dispatch) or ``declined``
        (driver said no). Best-effort: returns False instead of raising so
        dispatch/decline degrade safely. The key is NEVER read by any rider
        serializer or template — admin detail only.
        """
        from datetime import datetime, timezone

        from sqlalchemy.dialects.postgresql import JSONB

        import sqlalchemy as sa

        if outcome not in ("offered", "declined"):
            return False
        try:
            from app.transport.models import Booking

            entry = {
                "driver_id": int(driver_id),
                "vehicle_id": int(vehicle_id) if vehicle_id is not None else None,
                "outcome": outcome,
                "at": datetime.now(timezone.utc).isoformat(),
            }
            meta_col = Booking.__table__.c.booking_metadata
            attempts = sa.func.coalesce(
                meta_col.op("->")("offer_attempts"),
                sa.text("'[]'::jsonb"),
            )
            # NOTE: the entry MUST be bound as a dict with the JSONB type.
            # Binding a pre-dumped str (even under CAST AS jsonb) double
            # encodes it into a jsonb *string* scalar instead of an object.
            entry_param = sa.bindparam(
                "match01_entry", value=entry, type_=JSONB)
            stmt = (
                sa.update(Booking.__table__)
                .where(Booking.__table__.c.booking_reference == booking_ref)
                .where(Booking.__table__.c.is_deleted.is_(False))
                .values(
                    booking_metadata=sa.func.jsonb_set(
                        sa.func.coalesce(meta_col, sa.text("'{}'::jsonb")),
                        "{offer_attempts}",
                        attempts.op("||")(entry_param),
                    )
                )
                .execution_options(synchronize_session=False)
            )
            # Deferred: importing db here avoids a hard import cycle at
            # module load (matching_service imports this module lazily too).
            from app.extensions import db as _db

            result = _db.session.execute(stmt)
            _db.session.commit()
            return result.rowcount == 1
        except Exception as exc:
            try:
                from app.extensions import db as _db2

                _db2.session.rollback()
            except Exception:
                pass
            logger.warning("offer ledger append failed for %s: %s", booking_ref, exc)
            return False

    # ------------------------------------------------------------------ #
    # Read
    # ------------------------------------------------------------------ #
    @classmethod
    def get_offer(
        cls, booking_ref: str, driver_id: Optional[int] = None
    ) -> Optional[Dict[str, Any]]:
        """Read the current offer for a booking.

        With ``driver_id``: the independent per-driver offer hash for exactly
        that driver, any status. Without it: the booking-wide live offer —
        the first index member still holding an OFFERED hash (an accepted
        winner was removed from the index, so a consumed offer is never
        reported as still available); the legacy unnamed hash is consulted
        last. Returns None when missing/expired/Redis unavailable.
        """
        if driver_id is not None:
            return cls._read_offer(booking_ref, int(driver_id))
        return cls._booking_offer(booking_ref)

    @classmethod
    def _read_offer(
        cls, booking_ref: str, driver_id: int
    ) -> Optional[Dict[str, Any]]:
        try:
            data = redis_client.hgetall(cls._offer_key(booking_ref, driver_id))
        except Exception:
            return None
        if not data:
            return None
        offer: Dict[str, Any] = {_to_str(k): _to_str(v) for k, v in data.items()}
        if offer.get("driver_id") and offer.get("driver_id") != _to_str(driver_id):
            return None
        return cls._coerce_offer(offer)

    @classmethod
    def _booking_offer(cls, booking_ref: str) -> Optional[Dict[str, Any]]:
        """First index member that still holds an independent OFFERED hash."""
        try:
            members = redis_client.smembers(cls._index_key(booking_ref)) or []
        except Exception:
            members = []
        for raw in members:
            try:
                member_driver = int(_to_str(raw))
            except (TypeError, ValueError):
                continue
            offer = cls._read_offer(booking_ref, member_driver)
            if offer and offer.get("status") == OFFER_STATUS_OFFERED:
                return offer
        try:
            data = redis_client.hgetall(cls._offer_key(booking_ref))
        except Exception:
            return None
        if not data:
            return None
        legacy = {_to_str(k): _to_str(v) for k, v in data.items()}
        if legacy.get("status") != OFFER_STATUS_OFFERED:
            return None
        return cls._coerce_offer(legacy)

    @staticmethod
    def _coerce_offer(offer: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(offer)
        out["driver_id"] = int(out.get("driver_id") or 0) or None
        out["vehicle_id"] = int(out.get("vehicle_id") or 0) or None
        try:
            out["expires_at"] = int(out.get("expires_at") or 0)
        except (TypeError, ValueError):
            out["expires_at"] = 0
        return out

    @classmethod
    def list_driver_offers(cls, driver_id: int) -> List[Dict[str, Any]]:
        """All live (status=offered) offers for a driver.

        Presentation enrichment is performed at read time from the
        authoritative Booking row. Redis remains transient lifecycle state.

        Expired offer hashes disappear from Redis automatically, but the
        shared driver SET can retain stale references. Prune those
        references lazily when they are observed.
        """
        try:
            refs = redis_client.smembers(cls._driver_key(driver_id))
        except Exception:
            return []

        offers: List[Dict[str, Any]] = []
        stale_refs: List[Any] = []

        for ref in refs or []:
            offer = cls.get_offer(_to_str(ref), driver_id=driver_id)

            if offer and offer.get("status") == OFFER_STATUS_OFFERED:
                offers.append(cls.enrich_offer(offer))
            elif offer is None:
                stale_refs.append(ref)

        if stale_refs:
            try:
                redis_client.srem(cls._driver_key(driver_id), *stale_refs)
            except Exception:
                pass

        return offers

    @classmethod
    def get_offer_detail(
        cls, booking_ref: str, driver_id: Optional[int] = None
    ) -> Optional[Dict[str, Any]]:
        """Single live offer with the driver-visible enrichment applied."""
        offer = cls.get_offer(booking_ref, driver_id=driver_id)
        if not offer:
            return None
        return cls.enrich_offer(offer)

    @classmethod
    def enrich_offer(cls, offer: Dict[str, Any]) -> Dict[str, Any]:
        """Attach the approved driver-visible contract to a thin offer.

        Explicit shaped contract (no ORM serialization, no user/org
        internals, no passenger PII, no extra booking columns, and —
        per the operating-system identity rule — no internal database
        IDs: the booking reference is the public identifier, so the
        thin ``driver_id`` / ``vehicle_id`` lifecycle keys are stripped
        here and never reach the browser):

          booking_reference, status,
          expires_at, ttl_remaining,
          pickup {text, latitude, longitude},
          destination {text, latitude, longitude},
          fare_estimate {amount (base_price estimate, NEVER the final
            fare, NEVER driver earnings), currency} | None,
          ride_class | None, service_type | None,
          passenger_count (int),
          passenger {first_name} — FIRST NAME ONLY of the actual
            passenger for this trip (DRIVER-OFFER-UX-REPAIR-1E; see
            _passenger_first_name_or_none); the key is omitted
            entirely when no safe name exists,
          distance_km + distance_basis (only when the stored basis is
            an authoritative measured road route; legacy straight-line
            planning values remain separately labelled),
          estimated_duration_minutes + route_duration_s + route_provider
            when the booking carries signed road-route facts,
          vehicle {license_plate, make, model, vehicle_class} | None,
            and only when a valid driver↔vehicle relationship is
            proven at read time (see _offer_vehicle_or_none).

        Route duration is the estimated driving duration from the same
        provider route used for the fare quote; it is not a live pickup ETA.
        Passenger identity is narrowed to exactly one safe field — ``passenger
        {first_name}`` (1E) — the first name of the actual passenger
        only: no surname guarantee beyond the first token, no contact
        details, no passenger/user identifiers.

        Failure handling (1C-6), each class distinct:
          * missing Booking row (stale index) → thin offer + info log;
          * booking lookup failure → thin offer + warning log;
          * unexpected mapping error → thin offer + exception log
            (traceback preserved for operators);
          * passenger identity derivation failure → ``passenger`` key
            omitted + warning log (the offer itself never fails).
        The dashboard/API therefore survive any enrichment failure,
        and no failure mode is silent.
        """
        ref = offer.get("booking_reference")
        enriched: Dict[str, Any] = {
            "booking_reference": ref,
            "status": offer.get("status"),
            "expires_at": offer.get("expires_at"),
        }
        try:
            now = int(time.time())
            expires_at = int(offer.get("expires_at") or 0)
        except (TypeError, ValueError):
            now, expires_at = 0, 0
        enriched["ttl_remaining"] = max(0, expires_at - now) if expires_at else 0

        try:
            from app.transport.models import Booking

            booking = (
                Booking.query.filter(
                    Booking.booking_reference == ref,
                    Booking.is_deleted == False,  # noqa: E712
                ).first()
                if ref
                else None
            )
        except Exception as exc:
            logger.warning(
                "offer enrichment booking lookup failed for %s: %s",
                ref,
                exc,
            )
            return enriched
        if booking is None:
            logger.info(
                "offer enrichment: no booking row for %s (stale index); "
                "serving thin offer",
                ref,
            )
            return enriched

        detail: Dict[str, Any] = {}
        try:
            detail["pickup"] = format_endpoint_display(
                getattr(booking, "pickup_address", None),
                getattr(booking, "pickup_location", None),
            )
            detail["destination"] = format_endpoint_display(
                getattr(booking, "dropoff_address", None),
                getattr(booking, "dropoff_location", None),
            )

            base_price = getattr(booking, "base_price", None)
            detail["fare_estimate"] = {
                "amount": float(base_price) if base_price is not None else None,
                "currency": _enum_value(getattr(booking, "currency", None))
                or "USD",
            }

            metadata = getattr(booking, "booking_metadata", None) or {}
            ride_class = getattr(booking, "service_subtype", None) or (
                metadata.get("vehicle_class") if isinstance(metadata, dict) else None
            )
            detail["ride_class"] = ride_class
            detail["service_type"] = _enum_value(
                getattr(booking, "service_type", None)
            )
            try:
                detail["passenger_count"] = int(
                    getattr(booking, "passenger_count", 1) or 1
                )
            except (TypeError, ValueError):
                detail["passenger_count"] = 1

            passenger_first_name = cls._passenger_first_name_or_none(
                booking, ref
            )
            if passenger_first_name:
                detail["passenger"] = {"first_name": passenger_first_name}

            basis = (
                metadata.get("distance_basis")
                if isinstance(metadata, dict)
                else None
            )
            # The Booking summary column is NUMERIC(8, 2). Road-route offer
            # distance must come from the exact persisted quote measurement in
            # JSONB, not that rounded display/storage column. Legacy explicitly
            # labelled planning values retain their separate legacy projection.
            if basis == "road_network":
                distance = metadata.get("distance_km")
            elif basis == "straight_line_planner":
                distance = getattr(booking, "estimated_distance_km", None)
            else:
                distance = None

            try:
                parsed_distance = float(distance)
                if not math.isfinite(parsed_distance) or parsed_distance < 0:
                    raise ValueError("invalid distance")
                detail["distance_km"] = parsed_distance
                detail["distance_basis"] = basis
            except (TypeError, ValueError, OverflowError):
                detail["distance_km"] = None
                detail["distance_basis"] = basis
            # Only a signed road-route booking carries an authoritative
            # driving duration/provider. Older estimates may be caller input
            # and must not be presented to drivers as a route ETA.
            if basis == "road_network":
                detail["estimated_duration_minutes"] = getattr(
                    booking, "estimated_duration_minutes", None
                )
                detail["route_duration_s"] = (
                    metadata.get("route_duration_s")
                    if isinstance(metadata, dict) else None
                )
                detail["route_provider"] = (
                    metadata.get("route_provider")
                    if isinstance(metadata, dict) else None
                )
                detail["route_identity"] = (
                    metadata.get("route_identity")
                    if isinstance(metadata, dict) else None
                )

            detail["vehicle"] = cls._offer_vehicle_or_none(
                offer, booking, ref
            )
        except Exception:
            logger.exception(
                "offer enrichment mapping failed for %s; serving thin offer",
                ref,
            )
            return enriched
        enriched.update(detail)
        return enriched

    @classmethod
    def _passenger_first_name_or_none(
        cls, booking: Any, ref: Any
    ) -> Optional[str]:
        """FIRST NAME ONLY of the actual passenger for this trip (1E).

        Canonical identity path reuses existing transport domain
        sources — no second passenger mechanism is invented:

          1. first active ``TransportPassenger`` row (the existing
             canonical order: ``created_at`` asc, soft-deleted and
             cancelled excluded — ``passengers_for_booking``): first
             whitespace token of its free-text ``name``; when such a
             row has no usable name but is account-linked, the linked
             ``User.display_name`` first token;
          2. no passenger row at all — the common row-less
             self-booking case (``create_booking`` never writes a
             passenger row) → the booking creator's
             ``display_name`` first token.

        When a passenger row EXISTS but yields no safe name, the
        creator is never substituted (the row's subject is not the
        creator). Never returns a surname, contact field, internal
        id, or an email-shaped token. ``None`` means the caller must
        OMIT the ``passenger`` key entirely — safe degradation: this
        path can never fail the offer (1C-6).
        """
        try:
            from app.transport.services.passenger_service import (
                get_passenger_service,
            )

            rows = get_passenger_service().passengers_for_booking(
                booking.id
            )
            if rows:
                passenger = rows[0]
                token = cls._first_name_token(passenger.name)
                if token:
                    return token
                if passenger.user_id is None:
                    return None
                subject_user = passenger.user
            else:
                subject_user = getattr(booking, "user", None)
            if subject_user is None:
                return None
            return cls._first_name_token(
                getattr(subject_user, "display_name", None)
            )
        except Exception:
            logger.warning(
                "offer enrichment: passenger identity derivation failed "
                "for %s; omitting passenger field",
                ref,
                exc_info=True,
            )
            return None

    @staticmethod
    def _first_name_token(value: Any) -> Optional[str]:
        """First whitespace token of a canonical name; None if unsafe.

        Email-shaped values are rejected outright so a fallback
        identity can never leak an address as the "first name".
        """
        if not value:
            return None
        tokens = str(value).strip().split()
        if not tokens:
            return None
        first = tokens[0]
        if "@" in first:
            return None
        return first

    @classmethod
    def _offer_vehicle_or_none(
        cls, offer: Dict[str, Any], booking: Any, ref: Any
    ) -> Optional[Dict[str, Any]]:
        """Proposed vehicle details, only with a proven association.

        The offer carries the candidate ``vehicle_id`` chosen at
        dispatch time. At read time the requesting driver must still be
        associated with that vehicle, proven by EITHER:
          * an active ``DriverVehicleHistory`` row
            (driver_id + vehicle_id + ``ended_at`` NULL) — the same
            relation behind ``DriverProfile.current_vehicle``; or
          * direct ownership (``Vehicle.owner_type == 'driver'`` and
            ``owner_id`` == requesting profile id) — covers
            owned-but-not-yet-driven vehicles.
        Anything else (cross-driver id, reassigned vehicle, deleted
        row) yields None: another driver's or a stale vehicle's details
        must never render on this driver's card. Read-only; no
        ownership mutation, no history redesign.
        """
        from app.transport.models import DriverVehicleHistory, Vehicle

        try:
            driver_key = offer.get("driver_id")
            driver_id = int(driver_key) if driver_key is not None else None
            candidate = offer.get("vehicle_id") or getattr(
                booking, "assigned_vehicle_id", None
            )
            vehicle_id = int(candidate) if candidate is not None else None
        except (TypeError, ValueError):
            return None
        if not driver_id or not vehicle_id:
            return None
        try:
            associated = (
                DriverVehicleHistory.query.filter(
                    DriverVehicleHistory.driver_id == driver_id,
                    DriverVehicleHistory.vehicle_id == vehicle_id,
                    DriverVehicleHistory.ended_at == None,  # noqa: E711,E712
                    DriverVehicleHistory.is_deleted == False,  # noqa: E712
                ).first()
            )
            vehicle = Vehicle.query.filter(
                Vehicle.id == vehicle_id,
                Vehicle.is_deleted == False,  # noqa: E712
            ).first()
        except Exception as exc:
            logger.warning(
                "offer vehicle lookup failed for %s: %s",
                ref,
                exc,
            )
            return None
        if vehicle is None:
            return None
        owned = (
            getattr(vehicle, "owner_type", None) == "driver"
            and getattr(vehicle, "owner_id", None) == driver_id
        )
        if associated is None and not owned:
            logger.info(
                "offer vehicle %s not associated with driver %s for %s; "
                "withholding vehicle details",
                vehicle_id,
                driver_id,
                ref,
            )
            return None
        return {
            "license_plate": vehicle.license_plate,
            "make": vehicle.make,
            "model": vehicle.model,
            "vehicle_class": _enum_value(
                getattr(vehicle, "vehicle_class", None)
            ),
        }

    @classmethod
    def count_driver_offers(cls, driver_id: int) -> int:
        try:
            return int(redis_client.scard(cls._driver_key(driver_id)) or 0)
        except Exception:
            return 0

    # ------------------------------------------------------------------ #
    # Accept (atomic Lua CAS) and decline
    # ------------------------------------------------------------------ #
    @classmethod
    def accept_offer(cls, booking_ref: str, driver_id: int) -> Dict[str, Any]:
        """Atomically accept an offer. On success, the caller MUST then run
        ``AssignmentService.claim`` -- the offer is only a pace gate.

        Raises ``DispatchClaimError`` with kind ``offer_expired`` /
        ``offer_conflict`` when the offer is gone or already accepted, and
        ``OfferUnavailableError`` when Redis fails.
        """
        key = cls._offer_key(booking_ref, driver_id)
        dkey = cls._driver_key(driver_id)
        ikey = cls._index_key(booking_ref)
        try:
            accepted = redis_client.eval(
                _ACCEPT_SCRIPT,
                3,
                key,
                dkey,
                ikey,
                _to_str(driver_id),
                OFFER_STATUS_OFFERED,
                OFFER_STATUS_ACCEPTED,
                booking_ref,
            )
        except OfferUnavailableError:
            raise
        except Exception as exc:
            raise OfferUnavailableError(f"offer store unavailable: {exc}") from exc

        if accepted is not None and int(accepted) == 1:
            return {
                "booking_reference": booking_ref,
                "driver_id": driver_id,
                "accepted": True,
            }

        status = None
        try:
            raw_status = redis_client.hget(key, "status")
            status = _to_str(raw_status) if raw_status else None
        except Exception:
            status = None

        if status is None and cls._booking_offer(booking_ref) is None:
            raise DispatchClaimError(
                "offer_expired",
                "offer has expired or no longer exists",
                booking_ref=booking_ref,
            )
        raise DispatchClaimError(
            "offer_conflict",
            "offer is not in an acceptable state (already accepted or withdrawn "
            "for another driver on this booking)",
            booking_ref=booking_ref,
        )

    @classmethod
    def decline_offer(cls, booking_ref: str, driver_id: int) -> bool:
        """Withdraw an offer. Non-authoritative; safe in any state.

        MATCH-01-owned additions: records the decline in the durable
        offer ledger (atomic append; admin-visible only, never rider
        rendered) and fires the pool-exhausted terminal check. A decline
        is NOT a cancellation and NEVER touches DriverProfile
        cancellation_rate/acceptance_rate (verified by
        tests/transport/test_match01_retry.py).
        """
        key = cls._offer_key(booking_ref, driver_id)
        dkey = cls._driver_key(driver_id)
        ikey = cls._index_key(booking_ref)
        try:
            result = redis_client.eval(
                _DECLINE_SCRIPT,
                3,
                key,
                dkey,
                ikey,
                _to_str(driver_id),
                booking_ref,
            )
        except Exception as exc:
            logger.warning("offer decline failed (Redis) for %s: %s", booking_ref, exc)
            return False
        declined = result is not None and int(result) == 1
        if declined:
            cls.record_offer_ledger(booking_ref, driver_id, "declined")
            # all_rejected fast path (review Condition 2): after the last
            # decline of a pool, close immediately. Best-effort and
            # idempotent — never fails the decline itself.
            try:
                from app.transport.models import Booking as _Booking

                row = _Booking.query.filter(
                    _Booking.booking_reference == booking_ref,
                    _Booking.is_deleted == False,  # noqa: E712
                ).first()
                if row is not None:
                    from app.transport.services.matching_service import (
                        MatchingService as _MS,
                    )

                    _MS.check_matching_outcome(row.id)
            except Exception as exc:
                logger.warning("post-decline terminal check failed for %s: %s",
                               booking_ref, exc)
        return declined

    @classmethod
    def cleanup_offer(cls, booking_ref: str, driver_id: Optional[int] = None) -> None:
        """Best-effort removal of an offer from all transient structures.
        Used after a failed claim, on the winning driver's successful claim,
        or on cancellation/release.

        Scoped call (``driver_id``): removes exactly that driver's per-driver
        hash plus its references in the driver SET and the booking index.
        Booking-wide call (``driver_id=None``): iterates the booking index,
        removes every per-driver hash and driver-SET reference, then the
        legacy unnamed hash and the index key itself. Never raises (D-15);
        Redis failures are logged and swallowed.
        """
        try:
            index_key = cls._index_key(booking_ref)
            if driver_id is not None:
                target = _to_str(driver_id)
                redis_client.delete(cls._offer_key(booking_ref, driver_id))
                redis_client.srem(index_key, target)
                redis_client.srem(cls._driver_key(int(driver_id)), booking_ref)
                return
            try:
                members = redis_client.smembers(index_key) or []
            except Exception:
                members = []
            for raw in members:
                try:
                    member_driver = int(_to_str(raw))
                except (TypeError, ValueError):
                    continue
                redis_client.delete(cls._offer_key(booking_ref, member_driver))
                redis_client.srem(cls._driver_key(member_driver), booking_ref)
            redis_client.delete(cls._offer_key(booking_ref))
            redis_client.delete(index_key)
        except Exception as exc:
            logger.warning("offer cleanup failed (Redis) for %s: %s", booking_ref, exc)

    # ------------------------------------------------------------------ #
    # Expiry sweep (defensive; Redis TTL is the primary expiry mechanism)
    # ------------------------------------------------------------------ #
    @classmethod
    def sweep_expired_page(
        cls,
        batch_size: int = 50,
        driver_cursor: int = 0,
        index_cursor: int = 0,
    ) -> Dict[str, Any]:
        """Prune one bounded SCAN page of stale driver and booking-index refs.

        Redis SCAN is incremental and avoids the server-blocking KEYS command.
        Cursors are passed through Celery continuations; duplicate SCAN results
        are harmless because SREM/DEL are idempotent.

        A Redis lock prevents concurrent scan chains from the beat schedule
        and self-continuation running simultaneously. Only the first task in
        a chain acquires the lock; subsequent beat triggers return early.
        """
        batch_size = max(1, min(int(batch_size), 200))
        cleared = 0

        # Lock key for this sweep chain - prevents dual trigger (beat + continuation)
        lock_key = f"{cls.PREFIX_SWEEP}:lock"
        # Only acquire lock if we're at the start of a chain (cursors at 0 or -1)
        # Continuations pass cursors forward, so they don't re-acquire.
        is_chain_start = int(driver_cursor) <= 0 and int(index_cursor) <= 0
        if is_chain_start:
            acquired = bool(redis_client.set(lock_key, "1", nx=True, ex=300))
            if not acquired:
                # Another chain is running; don't queue continuation
                return {
                    "cleared": 0,
                    "driver_cursor": -1,
                    "index_cursor": -1,
                    "has_more": False,
                    "batch_size": batch_size,
                }
        else:
            # Continuation: verify lock still exists (chain not stolen)
            if not redis_client.exists(lock_key):
                # Lock lost - chain was interrupted, don't continue
                return {
                    "cleared": 0,
                    "driver_cursor": -1,
                    "index_cursor": -1,
                    "has_more": False,
                    "batch_size": batch_size,
                }

        try:
            # -1 is the completed sentinel. Without it, a cursor that reached
            # zero would restart from the beginning while the other key pattern
            # was still being scanned.
            if int(driver_cursor) >= 0:
                next_driver_cursor, driver_keys = redis_client.scan(
                    cursor=int(driver_cursor),
                    match=f"{cls.PREFIX_DRIVER}:*:offers",
                    count=batch_size,
                )
                next_driver_cursor = int(next_driver_cursor or 0)
            else:
                next_driver_cursor, driver_keys = -1, []

            for dkey in driver_keys or []:
                driver_id = cls._driver_id_from_key(dkey)
                if driver_id is None:
                    continue
                try:
                    members = redis_client.smembers(dkey) or []
                except Exception:
                    continue

                stale = [
                    member for member in members
                    if cls.get_offer(_to_str(member), driver_id) is None
                ]
                if stale:
                    try:
                        redis_client.srem(dkey, *stale)
                        cleared += len(stale)
                    except Exception:
                        logger.debug("Could not prune stale offer refs from %s", dkey,
                                     exc_info=True)

            if int(index_cursor) >= 0:
                next_index_cursor, index_keys = redis_client.scan(
                    cursor=int(index_cursor),
                    match=f"{cls.PREFIX_INDEX}:booking:*",
                    count=batch_size,
                )
                next_index_cursor = int(next_index_cursor or 0)
            else:
                next_index_cursor, index_keys = -1, []

            prefix = f"{cls.PREFIX_INDEX}:booking:"
            for ref_key in index_keys or []:
                booking_ref = _to_str(ref_key)
                if booking_ref.startswith(prefix):
                    booking_ref = booking_ref[len(prefix):]
                if not booking_ref:
                    continue

                if cls.get_offer(booking_ref) is None:
                    try:
                        redis_client.delete(ref_key)
                        cleared += 1
                    except Exception:
                        logger.debug("Could not prune stale offer index %s", ref_key,
                                     exc_info=True)

            # A just-finished cursor is encoded as -1 in continuation args.
            next_driver_cursor = -1 if next_driver_cursor == 0 else next_driver_cursor
            next_index_cursor = -1 if next_index_cursor == 0 else next_index_cursor
            has_more = next_driver_cursor >= 0 or next_index_cursor >= 0

            # If chain completes, release the lock so next beat can start fresh
            if not has_more:
                try:
                    redis_client.delete(lock_key)
                except Exception:
                    pass

            return {
                "cleared": cleared,
                "driver_cursor": next_driver_cursor,
                "index_cursor": next_index_cursor,
                "has_more": has_more,
                "batch_size": batch_size,
            }
        except Exception as exc:
            logger.warning("offer sweep page failed (Redis): %s", exc, exc_info=True)
            # On error, release lock so next beat can retry
            try:
                redis_client.delete(lock_key)
            except Exception:
                pass
            return {
                "cleared": cleared,
                "driver_cursor": int(driver_cursor or 0),
                "index_cursor": int(index_cursor or 0),
                "has_more": False,
                "batch_size": batch_size,
                "error": type(exc).__name__,
            }

    @classmethod
    def sweep_expired(cls, batch_size: int = 100) -> int:
        """Synchronous compatibility wrapper for tests and maintenance tools.

        Production Beat uses :meth:`sweep_expired_page` through a Celery
        continuation task so the entire keyspace is never swept in one task.
        """
        driver_cursor = index_cursor = 0
        cleared = 0
        while True:
            page = cls.sweep_expired_page(
                batch_size=batch_size,
                driver_cursor=driver_cursor,
                index_cursor=index_cursor,
            )
            cleared += int(page.get("cleared", 0))
            if page.get("error"):
                break
            driver_cursor = int(page.get("driver_cursor", 0))
            index_cursor = int(page.get("index_cursor", 0))
            if not page.get("has_more"):
                break
        return cleared


def get_offer_service():
    """Service-locator helper consistent with the transport module pattern."""
    return OfferService