"""Owner-scoped native Dashboard feed and Next Up adapters.

Domain state remains owned by Transport, Accommodation, Events and Wallet.
This module only reads their canonical records and creates a small, stable
projection for the native User experience.
"""
from __future__ import annotations

import hashlib
from datetime import date, datetime, time, timezone, timedelta
from urllib.parse import quote

from flask import current_app, g, jsonify, request
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy import and_, case, cast, exists, or_, String
from sqlalchemy.orm import joinedload

from app.auth.mobile_api import _bearer_required, _error, mobile_api_bp
from app.extensions import db


_SOURCE_RANK = {
    "transport_request": 5,
    "transport_booking": 4,
    "accommodation": 3,
    "event": 2,
    "wallet": 1,
}
_CURSOR_MAX_AGE_SECONDS = 7 * 24 * 60 * 60
_SOURCE_STATUS = {
    "transport": "available",
    "accommodation": "available",
    "events": "available",
    "wallet": "available",
    # The Tourism package currently has no TourismListing model or persistence
    # module on main. Do not fabricate results or create a parallel schema here.
    "tourism": "unavailable",
}


def _owner():
    return g._afcon360_mobile_auth_context["user"]


def _has_active_search_cycle(ride_request_model, search_cycle_model):
    """Match only requests whose current search cycle is still dispatch-active."""
    return exists().where(
        search_cycle_model.ride_request_id == ride_request_model.id,
        search_cycle_model.is_deleted.is_(False),
        search_cycle_model.status.in_(("searching", "converting")),
    )


def _serializer():
    if not current_app.secret_key:
        return None
    return URLSafeTimedSerializer(
        current_app.secret_key,
        salt="pamoja-mobile-dashboard-feed-v1",
    )


def _owner_binding(user_id):
    return hashlib.sha256(
        ("pamoja-mobile-dashboard-owner:" + str(int(user_id))).encode("utf-8")
    ).hexdigest()


def _normal_datetime(value):
    if isinstance(value, date) and not isinstance(value, datetime):
        value = datetime.combine(value, time.min, tzinfo=timezone.utc)
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _iso_datetime(value):
    normalized = _normal_datetime(value)
    return normalized.isoformat() if normalized else None


def _db_cursor_datetime(column, cursor_at):
    """Bind the UTC cursor to each model's actual timestamp column type."""
    normalized = _normal_datetime(cursor_at)
    if normalized is None:
        return None
    if getattr(getattr(column, "type", None), "timezone", False):
        return normalized
    # Legacy BaseModel timestamps are timestamp-without-time-zone. Their
    # application writer stores UTC wall time, so compare using naive UTC.
    return normalized.replace(tzinfo=None)


def _after_cursor(query, created_column, reference_column, source, cursor):
    if cursor is None:
        return query

    source_rank = _SOURCE_RANK[source]
    cursor_rank = _SOURCE_RANK[cursor["source"]]
    boundary = _db_cursor_datetime(created_column, cursor["created_at"])

    if source_rank < cursor_rank:
        return query.filter(created_column <= boundary)
    if source_rank > cursor_rank:
        return query.filter(created_column < boundary)

    return query.filter(
        or_(
            created_column < boundary,
            and_(
                created_column == boundary,
                reference_column.collate("C") < cursor["ref"],
            ),
        )
    )


def _parse_cursor(token, user_id, scope):
    if not token:
        return None
    if len(token) > 4096:
        raise ValueError("cursor_too_large")

    serializer = _serializer()
    if serializer is None:
        raise RuntimeError("cursor_signing_unavailable")

    try:
        payload = serializer.loads(token, max_age=_CURSOR_MAX_AGE_SECONDS)
        if (
            not isinstance(payload, dict)
            or payload.get("v") != 1
            or payload.get("owner") != _owner_binding(user_id)
            or payload.get("scope") != scope
            or payload.get("source") not in _SOURCE_RANK
            or not isinstance(payload.get("ref"), str)
            or not payload["ref"]
            or len(payload["ref"]) > 128
            or not isinstance(payload.get("created_at"), str)
        ):
            raise BadSignature("Invalid Dashboard feed cursor")
        created_at = datetime.fromisoformat(payload["created_at"])
        if created_at.tzinfo is None or created_at.utcoffset() is None:
            raise BadSignature("Cursor timestamp must include a timezone")
        return {
            "created_at": created_at.astimezone(timezone.utc),
            "source": payload["source"],
            "ref": payload["ref"],
        }
    except (BadSignature, TypeError, ValueError, OverflowError) as exc:
        raise ValueError("cursor_invalid") from exc


def _make_cursor(row, user_id, scope):
    serializer = _serializer()
    if serializer is None:
        raise RuntimeError("cursor_signing_unavailable")
    return serializer.dumps({
        "v": 1,
        "owner": _owner_binding(user_id),
        "scope": scope,
        "created_at": _normal_datetime(row["created_at"]).isoformat(),
        "source": row["source"],
        "ref": row["ref"],
    })


def _value(value):
    return str(getattr(value, "value", value) or "")


def _location_label(value):
    if isinstance(value, str):
        return value.strip()[:255] or None
    if isinstance(value, dict):
        for key in ("address", "label", "name", "display_name", "description"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()[:255]
    return None


def _transport_booking_item(booking):
    from app.transport.services.booking_service import rider_trip_row

    projected = rider_trip_row(booking)
    reference = str(booking.booking_reference)
    status = _value(booking.status).lower()
    # pickup_time is the domain-authoritative schedule. An estimate must
    # never replace a missing or stale confirmed pickup time.
    pickup_time = getattr(booking, "pickup_time", None)
    booking_metadata = getattr(booking, "booking_metadata", None)
    if not isinstance(booking_metadata, dict):
        booking_metadata = {}
    pickup_mode = (
        str(booking_metadata.get("booking_mode") or "").strip().lower()
        or _value(getattr(booking, "pickup_mode", None)).lower()
        or None
    )
    if status in {"driver_en_route", "pickup_arrived", "in_progress"}:
        phase = "ongoing"
    elif status in {"confirmed", "assigned", "pending_payment"}:
        phase = "upcoming"
    else:
        phase = "past"

    pickup = projected.get("pickup_location") or _location_label(
        getattr(booking, "pickup_address", None)
    )
    dropoff = projected.get("dropoff_location") or _location_label(
        getattr(booking, "dropoff_address", None)
    )
    route_line = " → ".join(part for part in (pickup, dropoff) if part) or None
    return {
        "reference": reference,
        "domain": "transport",
        "kind": "ride",
        "title": f"Ride to {dropoff}" if dropoff else "Your ride",
        "subtitle": route_line,
        "status": status,
        "phase": phase,
        "created_at": _iso_datetime(booking.created_at),
        "schedule_at": _iso_datetime(pickup_time),
        "schedule_type": "pickup",
        "pickup_mode": pickup_mode,
        "pickup_location": pickup,
        "dropoff_location": dropoff,
        "pickup_time": _iso_datetime(pickup_time),
        "amount": str(
            getattr(booking, "final_price", None)
            or getattr(booking, "total_amount", None)
            or ""
        ) or None,
        "currency": _value(getattr(booking, "currency", None)) or None,
        "detail_endpoint": (
            "/api/mobile/v1/transport/bookings/" + quote(reference, safe="")
        ),
    }


def _transport_request_item(ride_request, cycle):
    from app.transport.services.ride_request_service import serialize_request

    serialized = serialize_request(ride_request, cycle)
    reference = str(ride_request.public_id)
    status = _value(ride_request.status).lower()
    pickup = _location_label(getattr(ride_request, "pickup_location", None))
    dropoff = _location_label(getattr(ride_request, "dropoff_location", None))
    route_line = " → ".join(part for part in (pickup, dropoff) if part) or None
    cycle_status = _value(getattr(cycle, "status", None)).lower()
    attempt_is_active = (
        status in {"searching", "converting"}
        and cycle_status in {"searching", "converting"}
    )
    phase = "ongoing" if attempt_is_active else "past"
    fare = serialized.get("fare_estimate") if isinstance(serialized, dict) else None
    return {
        "reference": reference,
        "domain": "transport",
        "kind": "ride",
        "title": "Finding a driver" if attempt_is_active else "Ride request",
        "subtitle": route_line,
        "status": status,
        "phase": phase,
        "search_cycle_status": cycle_status or None,
        "created_at": _iso_datetime(ride_request.created_at),
        "schedule_at": _iso_datetime(getattr(ride_request, "requested_pickup_time", None)),
        "schedule_type": "pickup",
        "pickup_location": pickup,
        "dropoff_location": dropoff,
        "pickup_time": _iso_datetime(getattr(ride_request, "requested_pickup_time", None)),
        "amount": (fare or {}).get("amount") if isinstance(fare, dict) else None,
        "currency": (fare or {}).get("currency") if isinstance(fare, dict) else None,
        "detail_endpoint": (
            "/api/mobile/v1/transport/ride-requests/" + quote(reference, safe="")
        ),
        "terminal_reason": getattr(cycle, "terminal_reason", None),
    }


def _accommodation_phase(booking, property_row):
    status = _value(booking.status).lower()
    if status in {"cancelled", "checked_out", "closed", "no_show", "expired", "refunded"}:
        return "past"
    if bool(getattr(booking, "is_checked_out", False)):
        return "past"

    try:
        local_today = property_row.local_today() if property_row else None
    except Exception:
        local_today = None
    if local_today is None:
        return "unknown"

    check_in = booking.check_in
    check_out = booking.check_out
    # The property's own calendar wins over a stale checked-in flag/status:
    # once checkout day has arrived, the stay is no longer an active commitment.
    if check_out < local_today:
        return "past"
    if (
        status == "checked_in"
        or bool(getattr(booking, "is_checked_in", False))
        or check_in <= local_today < check_out
    ):
        return "ongoing"
    if check_in > local_today:
        return "upcoming"
    return "past"


def _accommodation_item(booking):
    property_row = getattr(booking, "accommodation_property", None)
    reference = str(booking.booking_reference)
    status = _value(booking.status).lower()
    phase = _accommodation_phase(booking, property_row)
    title = getattr(property_row, "title", None) or "Your stay"
    city = getattr(property_row, "city", None)
    country = getattr(property_row, "country", None)
    subtitle = ", ".join(
        str(value).strip() for value in (city, country) if value
    ) or None
    check_in = getattr(booking, "check_in", None)
    return {
        "reference": reference,
        "domain": "accommodation",
        "kind": "stay",
        "title": str(title)[:200],
        "subtitle": subtitle,
        "status": status,
        "payment_status": _value(getattr(booking, "payment_status", None)).lower(),
        "phase": phase,
        "created_at": _iso_datetime(booking.created_at),
        "schedule_at": check_in.isoformat() if check_in else None,
        "schedule_type": "check_in",
        "check_in": check_in.isoformat() if check_in else None,
        "check_out": booking.check_out.isoformat() if booking.check_out else None,
        "amount": str(getattr(booking, "total_amount", "") or "") or None,
        "currency": str(getattr(booking, "currency", "") or "").upper() or None,
        "detail_endpoint": (
            "/api/mobile/v1/accommodation/bookings/" + quote(reference, safe="")
        ),
    }


def _event_item(registration):
    from app.events.native_event_service import NativeEventService

    event = getattr(registration, "event", None)
    if event is None or bool(getattr(event, "is_deleted", False)):
        return None

    status = str(getattr(registration, "status", "") or "").lower()
    payment_status = str(getattr(registration, "payment_status", "") or "").lower()
    phase = NativeEventService._event_phase(event)
    if status in {"cancelled", "no_show", "expired"}:
        phase = "past"
    elif phase == "in_progress":
        phase = "ongoing"
    elif phase not in {"upcoming", "past"}:
        phase = "unknown"

    reference = str(registration.registration_ref)
    start_date = event.start_date
    end_date = event.end_date
    image_url = NativeEventService._event_summary(event).get("image_url")
    return {
        "reference": reference,
        "domain": "events",
        "kind": "event",
        "title": str(event.name or "Your event")[:200],
        "subtitle": ", ".join(
            str(value).strip() for value in (event.venue or event.city, event.country)
            if value
        ) or None,
        "status": status,
        "payment_status": payment_status,
        "phase": phase,
        "created_at": _iso_datetime(registration.created_at),
        "schedule_at": start_date.isoformat() if start_date else None,
        "schedule_type": "event_start",
        "event_start": start_date.isoformat() if start_date else None,
        "event_end": end_date.isoformat() if end_date else None,
        "image_url": image_url,
        "detail_endpoint": (
            "/api/mobile/v1/events/registrations/" + quote(reference, safe="")
        ),
        "access_pass_endpoint": (
            "/api/mobile/v1/events/registrations/" + quote(reference, safe="") + "/access-pass"
        ),
    }


def _wallet_item(transaction, user_id):
    status = _value(transaction.status).lower()
    phase = "ongoing" if status == "pending" else "past"
    direction = (
        "received"
        if transaction.recipient_user_id == int(user_id)
        and transaction.user_id != int(user_id)
        else "sent"
    )
    tx_type = _value(transaction.tx_type).lower()
    title = {
        "deposit": "Wallet deposit",
        "withdraw": "Wallet withdrawal",
        "transfer": "Wallet transfer",
        "refund": "Wallet refund",
        "fee": "Wallet fee",
        "adjustment": "Wallet adjustment",
    }.get(tx_type, "Wallet transaction")
    metadata = transaction.tx_metadata if isinstance(transaction.tx_metadata, dict) else {}
    description = metadata.get("description")
    if isinstance(description, str) and description.strip():
        title = description.strip()[:200]
    reference = str(transaction.id)
    return {
        "reference": reference,
        "domain": "wallet",
        "kind": "wallet_transaction",
        "title": title,
        "subtitle": direction.title(),
        "status": status,
        "phase": phase,
        "created_at": _iso_datetime(transaction.created_at),
        "schedule_at": None,
        "schedule_type": None,
        "amount": str(transaction.amount),
        "currency": str(transaction.currency).upper(),
        "direction": direction,
        "detail_endpoint": (
            "/api/mobile/v1/wallet/transactions/" + quote(reference, safe="")
        ),
    }


def _row_sort_key(row):
    return (
        _normal_datetime(row["created_at"]),
        _SOURCE_RANK[row["source"]],
        row["ref"],
    )


def _matches_feed_scope(item, scope):
    """Return whether a projected item belongs in a requested feed scope."""
    return scope == "all" or item.get("phase") == scope


def _scan_domain_query(
    base_query,
    *,
    source,
    created_column,
    reference_column,
    cursor,
    item_builder,
    scope,
    limit,
    scan_size=100,
):
    """Scan one domain until it has limit+1 matching rows or is exhausted.

    Each chunk advances with that domain's own keyset boundary. This is
    essential for filtered scopes: cancelled/past rows from one domain cannot
    cause an older active row from another domain to be skipped.
    """
    matches = []
    scan_cursor = cursor
    exhausted = False

    while len(matches) < limit + 1:
        query = _after_cursor(
            base_query,
            created_column,
            reference_column,
            source,
            scan_cursor,
        )
        batch = (
            query
            .order_by(created_column.desc(), reference_column.collate("C").desc())
            .limit(scan_size + 1)
            .all()
        )
        has_next_chunk = len(batch) > scan_size
        rows = batch[:scan_size]
        if not rows:
            exhausted = True
            break

        for model in rows:
            item = item_builder(model)
            if item is None:
                continue
            if _matches_feed_scope(item, scope):
                ref = str(item["reference"])
                matches.append({
                    "source": source,
                    "ref": ref,
                    "created_at": model.created_at,
                    "item": item,
                })
                if len(matches) >= limit + 1:
                    break

        last_model = rows[-1]
        scan_cursor = {
            "source": source,
            "created_at": _normal_datetime(last_model.created_at),
            "ref": str(getattr(last_model, "public_id", None)
                       or getattr(last_model, "booking_reference", None)
                       or getattr(last_model, "registration_ref", None)
                       or last_model.id),
        }

        if len(matches) >= limit + 1:
            break
        if not has_next_chunk:
            exhausted = True
            break

    # If a source yielded limit+1 rows, its next unscanned row cannot precede
    # all limit+1 rows already found for that source, so it cannot affect the
    # global top limit. If exhausted, every eligible row from that source was
    # considered.
    return matches, (not exhausted and len(matches) >= limit + 1)


def _collect_source_rows(user, cursor, *, limit=20, scope="all", include_wallet=True):
    """Fetch a correct merged page by scanning each domain with its own keyset."""
    from app.transport.models import Booking, RideRequest, SearchCycle
    from app.accommodation.models.booking import AccommodationBooking
    from app.events.models import EventRegistration
    from app.wallet.models.transaction import TransactionModel

    collected = []
    has_more_by_source = {}

    # Request-first rides: converted requests are represented by their
    # canonical Booking below. Bulk-load SearchCycles per chunk.
    request_base = (
        RideRequest.query
        .filter_by(user_id=int(user.id), is_deleted=False)
        .filter(RideRequest.status != "converted")
        .filter(RideRequest.created_at.is_not(None))
        .filter(exists().where(
            SearchCycle.ride_request_id == RideRequest.id,
            SearchCycle.is_deleted.is_(False),
        ))
    )

    def scan_requests():
        matches = []
        scan_cursor = cursor
        exhausted = False
        while len(matches) < limit + 1:
            query = _after_cursor(
                request_base,
                RideRequest.created_at,
                RideRequest.public_id,
                "transport_request",
                scan_cursor,
            )
            batch = (
                query
                .order_by(
                    RideRequest.created_at.desc(),
                    RideRequest.public_id.collate("C").desc(),
                )
                .limit(101)
                .all()
            )
            has_next_chunk = len(batch) > 100
            request_rows = batch[:100]
            if not request_rows:
                exhausted = True
                break

            cycles_by_request = {}
            cycle_rows = (
                SearchCycle.query
                .filter(
                    SearchCycle.ride_request_id.in_([row.id for row in request_rows]),
                    SearchCycle.is_deleted.is_(False),
                )
                .order_by(
                    SearchCycle.ride_request_id.asc(),
                    SearchCycle.cycle_number.desc(),
                )
                .all()
            )
            for cycle in cycle_rows:
                cycles_by_request.setdefault(cycle.ride_request_id, cycle)

            for ride_request in request_rows:
                cycle = cycles_by_request.get(ride_request.id)
                if cycle is None:
                    continue
                item = _transport_request_item(ride_request, cycle)
                if _matches_feed_scope(item, scope):
                    matches.append({
                        "source": "transport_request",
                        "ref": str(ride_request.public_id),
                        "created_at": ride_request.created_at,
                        "item": item,
                    })
                    if len(matches) >= limit + 1:
                        break

            last = request_rows[-1]
            scan_cursor = {
                "source": "transport_request",
                "created_at": _normal_datetime(last.created_at),
                "ref": str(last.public_id),
            }
            if len(matches) >= limit + 1:
                break
            if not has_next_chunk:
                exhausted = True
                break
        return matches, (not exhausted and len(matches) >= limit + 1)

    rows, more = scan_requests()
    collected.extend(rows)
    has_more_by_source["transport_request"] = more

    booking_base = (
        Booking.query
        .filter_by(user_id=int(user.id), is_deleted=False)
        .filter(Booking.created_at.is_not(None))
    )
    rows, more = _scan_domain_query(
        booking_base,
        source="transport_booking",
        created_column=Booking.created_at,
        reference_column=Booking.booking_reference,
        cursor=cursor,
        item_builder=_transport_booking_item,
        scope=scope,
        limit=limit,
    )
    collected.extend(rows)
    has_more_by_source["transport_booking"] = more

    accommodation_base = (
        AccommodationBooking.query
        .filter(or_(
            AccommodationBooking.guest_user_id == int(user.id),
            AccommodationBooking.primary_guest_id == int(user.id),
            AccommodationBooking.booked_by_user_id == int(user.id),
            AccommodationBooking.booking_owner_id == int(user.id),
        ))
        .filter(
            AccommodationBooking.is_deleted.is_(False),
            AccommodationBooking.created_at.is_not(None),
        )
        .options(joinedload(AccommodationBooking.accommodation_property))
    )
    rows, more = _scan_domain_query(
        accommodation_base,
        source="accommodation",
        created_column=AccommodationBooking.created_at,
        reference_column=AccommodationBooking.booking_reference,
        cursor=cursor,
        item_builder=_accommodation_item,
        scope=scope,
        limit=limit,
    )
    collected.extend(rows)
    has_more_by_source["accommodation"] = more

    event_base = (
        EventRegistration.query
        .filter(or_(
            EventRegistration.user_id == int(user.id),
            EventRegistration.booked_by_user_id == int(user.id),
            EventRegistration.attendee_user_id == int(user.id),
        ))
        .filter(
            EventRegistration.is_deleted.is_(False),
            EventRegistration.created_at.is_not(None),
        )
        .options(joinedload(EventRegistration.event))
    )
    rows, more = _scan_domain_query(
        event_base,
        source="event",
        created_column=EventRegistration.created_at,
        reference_column=EventRegistration.registration_ref,
        cursor=cursor,
        item_builder=_event_item,
        scope=scope,
        limit=limit,
    )
    collected.extend(rows)
    has_more_by_source["event"] = more

    if include_wallet:
        wallet_reference = cast(TransactionModel.id, String)
        wallet_base = TransactionModel.query.filter(or_(
            TransactionModel.user_id == int(user.id),
            TransactionModel.recipient_user_id == int(user.id),
        )).filter(TransactionModel.created_at.is_not(None))
        rows, more = _scan_domain_query(
            wallet_base,
            source="wallet",
            created_column=TransactionModel.created_at,
            reference_column=wallet_reference,
            cursor=cursor,
            item_builder=lambda row: _wallet_item(row, int(user.id)),
            scope=scope,
            limit=limit,
        )
        collected.extend(rows)
        has_more_by_source["wallet"] = more
    else:
        has_more_by_source["wallet"] = False

    collected.sort(key=_row_sort_key, reverse=True)
    # Every source was scanned until it was exhausted or returned at least
    # limit+1 matching rows. Therefore the first global page is complete.
    return collected, any(has_more_by_source.values())


def _collect_next_up_rows(user):
    """Query active/future commitments directly, not a recent activity slice."""
    from app.transport.models import Booking, RideRequest, SearchCycle
    from app.accommodation.models.booking import AccommodationBooking
    from app.events.models import EventRegistration

    rows = []

    request_rows = (
        RideRequest.query
        .filter_by(user_id=int(user.id), is_deleted=False)
        .filter(RideRequest.status.in_(("searching", "converting")))
        .filter(_has_active_search_cycle(RideRequest, SearchCycle))
        .order_by(RideRequest.created_at.desc())
        .limit(50)
        .all()
    )
    if request_rows:
        cycles = (
            SearchCycle.query
            .filter(
                SearchCycle.ride_request_id.in_([row.id for row in request_rows]),
                SearchCycle.is_deleted.is_(False),
                SearchCycle.status.in_(("searching", "converting")),
            )
            .order_by(
                SearchCycle.ride_request_id.asc(),
                SearchCycle.cycle_number.desc(),
            )
            .all()
        )
        cycle_by_request = {}
        for cycle in cycles:
            cycle_by_request.setdefault(cycle.ride_request_id, cycle)
        for ride_request in request_rows:
            cycle = cycle_by_request.get(ride_request.id)
            if cycle is None:
                continue
            item = _transport_request_item(ride_request, cycle)
            rows.append({
                "source": "transport_request",
                "ref": str(ride_request.public_id),
                "created_at": ride_request.created_at,
                "item": item,
            })

    now = datetime.now(timezone.utc)
    confirmed_booking_status = Booking.status.in_(("confirmed", "assigned"))
    scheduled_booking = and_(
        Booking.booking_metadata["booking_mode"].astext == "scheduled",
        or_(Booking.pickup_time.is_(None), Booking.pickup_time >= now),
    )
    recent_instant_booking = and_(
        Booking.pickup_time >= now - timedelta(minutes=2),
        or_(
            Booking.pickup_mode == "instant",
            Booking.pickup_mode.is_(None),
        ),
    )
    booking_rows = (
        Booking.query
        .filter_by(user_id=int(user.id), is_deleted=False)
        .filter(or_(
            Booking.status.in_(("driver_en_route", "in_progress")),
            and_(confirmed_booking_status, scheduled_booking),
            and_(confirmed_booking_status, recent_instant_booking),
        ))
        .order_by(
            case(
                (Booking.status.in_(("driver_en_route", "in_progress")), 0),
                else_=1,
            ),
            Booking.pickup_time.asc().nullslast(),
            Booking.created_at.desc(),
        )
        .limit(50)
        .all()
    )
    for booking in booking_rows:
        rows.append({
            "source": "transport_booking",
            "ref": str(booking.booking_reference),
            "created_at": booking.created_at,
            "item": _transport_booking_item(booking),
        })

    relevant_local_date_floor = datetime.now(timezone.utc).date() - timedelta(days=1)
    accommodation_rows = (
        AccommodationBooking.query
        .filter(or_(
            AccommodationBooking.guest_user_id == int(user.id),
            AccommodationBooking.primary_guest_id == int(user.id),
            AccommodationBooking.booked_by_user_id == int(user.id),
            AccommodationBooking.booking_owner_id == int(user.id),
        ))
        .filter(
            AccommodationBooking.is_deleted.is_(False),
            AccommodationBooking.status.in_(("confirmed", "checked_in")),
            or_(
                AccommodationBooking.status == "checked_in",
                AccommodationBooking.is_checked_in.is_(True),
                AccommodationBooking.check_out >= relevant_local_date_floor,
            ),
        )
        .options(joinedload(AccommodationBooking.accommodation_property))
        .order_by(
            case(
                (
                    or_(
                        AccommodationBooking.status == "checked_in",
                        AccommodationBooking.is_checked_in.is_(True),
                    ),
                    0,
                ),
                else_=1,
            ),
            AccommodationBooking.check_in.asc(),
            AccommodationBooking.created_at.desc(),
        )
        .limit(50)
        .all()
    )
    for booking in accommodation_rows:
        rows.append({
            "source": "accommodation",
            "ref": str(booking.booking_reference),
            "created_at": booking.created_at,
            "item": _accommodation_item(booking),
        })

    from app.events.models import Event
    from app.events.constants import EventStatus

    event_date_floor = datetime.now(timezone.utc).date() - timedelta(days=1)
    event_rows = (
        EventRegistration.query
        .join(EventRegistration.event)
        .filter(or_(
            EventRegistration.user_id == int(user.id),
            EventRegistration.booked_by_user_id == int(user.id),
            EventRegistration.attendee_user_id == int(user.id),
        ))
        .filter(
            EventRegistration.is_deleted.is_(False),
            EventRegistration.status.in_(("confirmed", "checked_in")),
            EventRegistration.payment_status.in_(("free", "paid")),
            Event.is_deleted.is_(False),
            Event.status == EventStatus.PUBLISHED.value,
            Event.start_date.is_not(None),
            or_(
                Event.end_date >= event_date_floor,
                and_(Event.end_date.is_(None), Event.start_date >= event_date_floor),
            ),
        )
        .options(joinedload(EventRegistration.event))
        .order_by(Event.start_date.asc(), EventRegistration.created_at.desc())
        .limit(50)
        .all()
    )
    for registration in event_rows:
        item = _event_item(registration)
        if item is not None:
            rows.append({
                "source": "event",
                "ref": str(registration.registration_ref),
                "created_at": registration.created_at,
                "item": item,
            })

    rows.sort(key=_row_sort_key, reverse=True)
    return rows

def _safe_feed_limit():
    try:
        limit = int(request.args.get("limit", 20))
    except (TypeError, ValueError):
        return None
    return limit if 1 <= limit <= 50 else None


@mobile_api_bp.get("/feed")
@_bearer_required("user")
def mobile_dashboard_feed():
    """Return one signed-cursor feed across Transport, Stays, Events and Wallet."""
    user = _owner()
    limit = _safe_feed_limit()
    if limit is None:
        return _error("pagination_invalid", "Use a limit between 1 and 50.", 400)

    scope = str(request.args.get("scope") or "all").strip().lower()
    if scope not in {"all", "ongoing", "upcoming", "past"}:
        return _error("feed_scope_invalid", "Use all, ongoing, upcoming or past.", 400)

    try:
        cursor = _parse_cursor(str(request.args.get("cursor") or "").strip(), user.id, scope)
    except RuntimeError:
        return _error("feed_unavailable", "The Dashboard feed is temporarily unavailable.", 503)
    except ValueError:
        return _error("pagination_cursor_invalid", "The Dashboard cursor is invalid or expired.", 400)

    try:
        rows, _source_more = _collect_source_rows(
            user,
            cursor,
            limit=limit,
            scope=scope,
            include_wallet=True,
        )
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Native Dashboard feed aggregation failed")
        return _error("feed_unavailable", "Your activity could not be loaded.", 503)

    # Enforce the public scope contract at the response boundary as well as
    # during per-domain scanning; this prevents an internal collector adapter
    # from ever leaking a row from another scope.
    rows = [row for row in rows if _matches_feed_scope(row["item"], scope)]

    page = rows[:limit]
    has_more = len(rows) > limit
    cursor_row = page[-1] if has_more and page else None

    try:
        next_cursor = _make_cursor(cursor_row, user.id, scope) if cursor_row else None
    except RuntimeError:
        current_app.logger.exception("Native Dashboard feed cursor signing is unavailable")
        return _error("feed_unavailable", "The Dashboard cursor could not be prepared.", 503)
    if has_more and next_cursor is None:
        return _error("feed_unavailable", "The Dashboard cursor could not be prepared.", 503)

    response = jsonify({
        "success": True,
        "data": {
            "scope": scope,
            "items": [row["item"] for row in page],
            "pagination": {
                "limit": limit,
                "has_more": bool(has_more),
                "next_cursor": next_cursor,
            },
            "source_status": dict(_SOURCE_STATUS),
        },
    })
    response.headers["Cache-Control"] = "private, no-store, max-age=0"
    response.headers["Vary"] = "Authorization"
    return response, 200


def _next_up_candidate_sort(row):
    item = row["item"]
    phase_rank = 0 if item.get("phase") == "ongoing" else 1
    schedule = item.get("schedule_at")
    try:
        schedule_at = datetime.fromisoformat(str(schedule))
    except (TypeError, ValueError):
        schedule_at = None
    normalized_schedule = _normal_datetime(schedule_at)
    return (
        phase_rank,
        (
            -_normal_datetime(row["created_at"]).timestamp()
            if phase_rank == 0
            else normalized_schedule.timestamp() if normalized_schedule else float("inf")
        ),
        -_normal_datetime(row["created_at"]).timestamp(),
        -_SOURCE_RANK[row["source"]],
        str(row["ref"]),
    )


def _eligible_for_next_up(row):
    item = row["item"]
    if item.get("phase") not in {"ongoing", "upcoming"}:
        return False

    status = str(item.get("status") or "").lower()
    if item.get("domain") == "transport":
        if status in {"pickup_arrived", "completed", "cancelled", "no_show", "no_match", "pending_payment"}:
            return False
        if status in {"confirmed", "assigned"}:
            schedule = item.get("schedule_at")
            try:
                pickup_at = _normal_datetime(datetime.fromisoformat(str(schedule)))
            except (TypeError, ValueError):
                pickup_at = None
            now = datetime.now(timezone.utc)
            pickup_mode = str(item.get("pickup_mode") or "").strip().lower()
            if pickup_mode == "scheduled":
                # Keep scheduled bookings whose server pickup time has not
                # been released, but do not surface a known past pickup as
                # an upcoming commitment merely because status is stale.
                return pickup_at is None or pickup_at >= now
            if pickup_at is None:
                return False
            # Instant and legacy mode-less rows use Transport's two-minute
            # pickup-time freshness window.
            return pickup_at >= now - timedelta(minutes=2)
        return status in {
            "searching", "converting", "driver_en_route", "in_progress",
        }
    if item.get("domain") == "accommodation":
        if status in {"cancelled", "checked_out", "closed", "no_show", "expired", "refunded"}:
            return False
        return status in {"confirmed", "checked_in"}
    if item.get("domain") == "events":
        if status not in {"confirmed", "checked_in"}:
            return False
        if item.get("payment_status") not in {"free", "paid"}:
            return False
        if status == "checked_in":
            return item.get("phase") == "ongoing"
        return True
    return False


@mobile_api_bp.get("/dashboard/next-up")
@_bearer_required("user")
def mobile_dashboard_next_up():
    """Return the user's current or nearest future commitment; never a Wallet row."""
    user = _owner()
    try:
        rows = _collect_next_up_rows(user)
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Native Dashboard Next Up aggregation failed")
        return _error("next_up_unavailable", "Your next commitment could not be loaded.", 503)

    candidates = [row for row in rows if _eligible_for_next_up(row)]
    candidates.sort(key=_next_up_candidate_sort)
    selected = candidates[0]["item"] if candidates else None

    response = jsonify({
        "success": True,
        "data": {
            "status": "selected" if selected else "empty",
            "item": selected,
            "source_status": dict(_SOURCE_STATUS),
        },
    })
    response.headers["Cache-Control"] = "private, no-store, max-age=0"
    response.headers["Vary"] = "Authorization"
    return response, 200
