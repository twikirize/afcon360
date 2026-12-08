# app/transport/services/destination_suggestion_service.py
"""Rider-side destination suggestions: frequent personal places plus
aggregate popular destinations near the rider's pickup point.

Domain ownership mirrors the driver demand service exactly: Transport owns
which bookings count and who may see them; GEO supplies the grid-cell
primitive (``cell_key_for``) and the canonical coordinate validator. This
module never decides a fare, a driver, supply or dispatch.

Why this exists instead of a static shortlist: a hard-coded "popular
destinations" row is a claim with no evidence behind it and it stays true
only by luck. These suggestions are derived from canonical
``Booking.dropoff_location`` snapshots — places a real rider actually
resolved through a provider search — so every label carries provenance.

Privacy (aggregate-only; Data Protection and Privacy Act obligations):

- A place becomes popular only with >= ``POPULAR_MIN_TRIPS`` trips from
  >= ``POPULAR_MIN_DISTINCT_USERS`` distinct riders inside the window. One
  rider's routine can never surface a destination to anybody else.
- Output carries a cell coordinate and a place label only: never a booking
  reference, user id, fare, or per-trip timestamp.
- The ``frequent`` group is account data and is returned only to its owner;
  the caller must mark the response ``private, no-store``.

Truthfulness rules:

- No label, no suggestion. A cell whose rows carry no usable place name is
  dropped rather than renamed from raw coordinates.
- Cold start is a real answer: a new city or a quiet week returns an empty
  group, and the client hides the row entirely. Nothing is backfilled.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

import sqlalchemy as sa

from app.extensions import db
from app.geo.activity import cell_key_for
from app.geo.services import straight_line_distance_m
from app.geo.validation import normalize_point
from app.transport.models import Booking
from app.transport.services.location_snapshot import SOURCE_DEFAULT_LABELS
from app.utils.exceptions import ValidationError

# --- popularity (cross-rider demand near the rider) -------------------------
POPULAR_WINDOW_DAYS = 7
POPULAR_RADIUS_M = 25_000.0
POPULAR_MIN_TRIPS = 3
POPULAR_MIN_DISTINCT_USERS = 3
# Query-safety bound, not a business rule: bounds how far the JSONB scan
# walks before the cell cap is reached. Same intent as GEO-17's
# MAX_WINDOW_DAYS/MAX_CELLS pair.
POPULAR_SCAN_ROWS = 5_000

# --- frequency (this rider's own habits) ------------------------------------
FREQUENT_WINDOW_DAYS = 180
FREQUENT_MIN_TRIPS = 2
# (user_id, created_at) is indexed (ix_booking_user), so the scan is already
# bounded per rider; the cap keeps a pathological account cheap.
FREQUENT_SCAN_ROWS = 500

# Suggestions group by ~110 m cells, not GEO-17's ~1.1 km demand cells: two
# distinct venues 600 m apart in the same Kampala district must not merge
# into one chip. cell_key_for takes decimals per call for exactly this.
SUGGESTION_CELL_DECIMALS = 3

MAX_PER_GROUP = 4

Label = str

# A snapshot's ``label`` falls back to a per-source placeholder whenever
# nothing more specific was captured. Those words describe how the point
# was made, not where it is, so they must never be shown as a destination.
GENERIC_PLACE_LABELS = frozenset(
    value.strip().lower() for value in SOURCE_DEFAULT_LABELS.values()
)


def _usable_label(*candidates: Any) -> Optional[Label]:
    """First non-empty, whitespace-collapsed, non-placeholder string.

    Never synthesises a name. A suggestion without a truthful label is
    worse than no suggestion: a chip reading "Selected place" promises a
    destination it cannot name, and the rider cannot tell what they are
    booking until after they have booked it.
    """
    for value in candidates:
        if not isinstance(value, str):
            continue
        text = " ".join(value.split())
        if not text or text.lower() in GENERIC_PLACE_LABELS:
            continue
        return text[:120]
    return None


def _dropoff_rows(*additional_conditions: Any, since: datetime,
                  limit: int, include_user: bool) -> List[Tuple]:
    """Read canonical dropoff points, labels and (optionally) owners.

    Mirrors ``booking_request_points``: extract with ``->``/``->>`` so JSON
    keeps its native scalar types, and never cast in SQL -- a single corrupt
    snapshot would otherwise abort the whole read. Values are validated
    row-by-row in ``_rank_cells`` and the skips are counted there.
    """
    columns = [
        Booking.dropoff_location.op("->")("latitude"),
        Booking.dropoff_location.op("->")("longitude"),
        Booking.dropoff_location.op("->>")("display_name"),
        Booking.dropoff_location.op("->>")("label"),
        Booking.dropoff_address,
    ]
    if include_user:
        columns.append(Booking.user_id)

    stmt = (
        sa.select(*columns)
        .where(
            Booking.is_deleted.is_(False),
            Booking.created_at >= since,
            *additional_conditions,
        )
        .order_by(Booking.created_at.desc())
        .limit(limit)
        .execution_options(yield_per=500)
    )
    return [tuple(row) for row in db.session.execute(stmt).all()]


def _rank_cells(rows: Iterable[Tuple], *, anchor: Optional[Any],
                radius_m: Optional[float]) -> Tuple[List[Dict[str, Any]], int]:
    """Bin dropoff rows into labelled cells, freshest name and point first.

    Rows are already ordered newest-first, so the first row seen for a
    cell supplies the representative coordinate and the freshest label,
    while the label Counter picks the name the most riders actually used.
    Points are filtered around the anchor BEFORE aggregation, so demand in
    another city cannot consume the cell cap (the driver-demand rule).
    """
    cells: Dict[str, Dict[str, Any]] = {}
    skipped_invalid = 0
    for row in rows:
        latitude, longitude, display_name, label, address = row[:5]
        rider_id = row[5] if len(row) > 5 else None
        try:
            candidate = normalize_point(latitude, longitude)
        except (TypeError, ValueError, ValidationError):
            # ValidationError does not subclass ValueError in this codebase,
            # so the canonical validator's refusal must be caught by name.
            skipped_invalid += 1
            continue
        if anchor is not None and radius_m is not None:
            # Filter individual points around the rider BEFORE aggregation, so
            # activity in another city cannot consume the cell cap.
            if straight_line_distance_m(anchor, candidate) > radius_m:
                continue

        key = cell_key_for(candidate.latitude, candidate.longitude,
                           SUGGESTION_CELL_DECIMALS)
        cell = cells.get(key)
        if cell is None:
            cell = {
                "latitude": candidate.latitude,
                "longitude": candidate.longitude,
                "trips": 0,
                "riders": set(),
                "names": Counter(),
            }
            cells[key] = cell
        cell["trips"] += 1
        if rider_id is not None:
            cell["riders"].add(rider_id)
        name = _usable_label(display_name, label, address)
        if name:
            cell["names"][name] += 1

    ranked = sorted(cells.values(),
                    key=lambda c: (-c["trips"], c["latitude"], c["longitude"]))
    return ranked, skipped_invalid


def _present(cell: Dict[str, Any], *, reason: str,
             include_count: bool) -> Optional[Dict[str, Any]]:
    item = {
        "label": cell["names"].most_common(1)[0][0] if cell["names"] else None,
        "latitude": cell["latitude"],
        "longitude": cell["longitude"],
        "reason": reason,
    }
    if item["label"] is None:
        return None  # no truthful name available -> no suggestion
    if include_count:
        item["trip_count"] = cell["trips"]
    return item


def _cell_of(item: Dict[str, Any]) -> str:
    """A suggestion's grid cell, so one place can only ever be one chip."""
    return cell_key_for(item["latitude"], item["longitude"],
                        SUGGESTION_CELL_DECIMALS)


def get_destination_suggestions(*, user_id: Optional[int] = None,
                                anchor: Any = None,
                                now: Optional[datetime] = None) -> Dict[str, Any]:
    """Frequent personal destinations plus popular destinations nearby.

    ``anchor`` is the rider's pickup point (a mapping or sequence carrying
    latitude/longitude). A missing or invalid anchor simply removes the
    popular group; the rider's own frequent places do not depend on it.
    ``user_id`` must be the authenticated rider's own id, resolved by the
    caller — never a value supplied by the client.
    """
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    else:
        current = current.astimezone(timezone.utc)
    computed_at = current.isoformat()

    def empty(state: str, **extra: Any) -> Dict[str, Any]:
        return {
            "success": True,
            "state": state,
            "suggestions": [],
            "computed_at": computed_at,
            **extra,
        }

    points = None
    # An absent anchor and an unusable one mean the same thing to the rider:
    # the app never learned where "near me" is.
    anchor_error = anchor is None
    if anchor is not None:
        try:
            latitude = (anchor.get("latitude") if isinstance(anchor, dict)
                        else anchor[0])
            longitude = (anchor.get("longitude") if isinstance(anchor, dict)
                         else anchor[1])
            points = normalize_point(latitude, longitude)
        except (TypeError, ValueError, IndexError, ValidationError):
            anchor_error = True

    groups: List[Dict[str, Any]] = []
    skipped_invalid = 0
    states: Dict[str, str] = {}

    # --- this rider's own habits (cross-device, from real bookings) ---------
    if user_id is not None:
        frequent_since = current - timedelta(days=FREQUENT_WINDOW_DAYS)
        rows = _dropoff_rows(Booking.user_id == user_id,
                             since=frequent_since,
                             limit=FREQUENT_SCAN_ROWS,
                             include_user=False)
        cells, skipped = _rank_cells(rows, anchor=None, radius_m=None)
        skipped_invalid += skipped
        accepted = []
        frequent_labels = set()
        for cell in cells:  # already ordered strongest cell first
            if cell["trips"] < FREQUENT_MIN_TRIPS:
                continue
            item = _present(cell, reason="frequent", include_count=True)
            if item is None:
                continue
            name = item["label"].lower()
            if name in frequent_labels:
                # One name, one chip. Two nearby cells can carry the same
                # place name; repeating it reads as a bug and wastes the row.
                continue
            frequent_labels.add(name)
            accepted.append(item)
        groups.extend(accepted[:MAX_PER_GROUP])
        states["frequent"] = "available" if accepted else "no_history"

    # --- what nearby riders are going to right now -------------------------
    if anchor_error:
        # Say so explicitly: an absent anchor is a different answer from a
        # real area with no recent demand, and the client must not render
        # "nothing popular here" when it never knew where here was.
        states["popular"] = "location_unavailable"
    elif points is not None:
        popular_since = current - timedelta(days=POPULAR_WINDOW_DAYS)
        rows = _dropoff_rows(since=popular_since,
                             limit=POPULAR_SCAN_ROWS,
                             include_user=True)
        cells, skipped = _rank_cells(rows, anchor=points,
                                     radius_m=POPULAR_RADIUS_M)
        skipped_invalid += skipped
        accepted = []
        for cell in cells:
            if cell["trips"] < POPULAR_MIN_TRIPS:
                continue
            if len(cell["riders"]) < POPULAR_MIN_DISTINCT_USERS:
                continue  # a single rider's routine is not public demand
            item = _present(cell, reason="popular", include_count=False)
            if item is not None:
                accepted.append(item)
        # A rider's own frequent place is usually also popular; showing it
        # twice in one row reads as a bug, so the same cell or the same
        # name never appears twice, and the personal entry keeps its label.
        taken_cells = {_cell_of(item) for item in groups}
        taken_labels = {item["label"].lower() for item in groups}
        added = 0
        for item in accepted:
            if added >= MAX_PER_GROUP:
                break
            key = _cell_of(item)
            if key in taken_cells or item["label"].lower() in taken_labels:
                continue
            groups.append(item)
            taken_cells.add(key)
            taken_labels.add(item["label"].lower())
            added += 1
        states["popular"] = "available" if accepted else "no_recent_demand"

    if not groups:
        return empty("insufficient_data", groups=states)

    return {
        "success": True,
        "state": "available",
        "suggestions": groups,
        "computed_at": computed_at,
        "window": {
            "frequent_days": FREQUENT_WINDOW_DAYS,
            "popular_days": POPULAR_WINDOW_DAYS,
            "popular_radius_m": POPULAR_RADIUS_M,
        },
        "groups": states,
        "skipped_invalid": skipped_invalid,
    }


__all__ = [
    "FREQUENT_MIN_TRIPS",
    "FREQUENT_SCAN_ROWS",
    "FREQUENT_WINDOW_DAYS",
    "MAX_PER_GROUP",
    "POPULAR_MIN_DISTINCT_USERS",
    "POPULAR_MIN_TRIPS",
    "POPULAR_RADIUS_M",
    "POPULAR_SCAN_ROWS",
    "POPULAR_WINDOW_DAYS",
    "SUGGESTION_CELL_DECIMALS",
    "get_destination_suggestions",
]
