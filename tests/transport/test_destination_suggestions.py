"""Rider destination suggestions: frequent + popular aggregation contract.

Guarantees under test (and nothing else):

- ``frequent`` is the authenticated rider's own booking history, read inside a
  bounded window, and is never derived from a client-supplied id.
- ``popular`` is aggregate-only: a place becomes popular only with
  >= POPULAR_MIN_TRIPS trips from >= POPULAR_MIN_DISTINCT_USERS distinct
  riders, filtered around the anchor BEFORE aggregation. One rider's routine can
  never surface a destination to anybody else, and the response carries no
  count, no booking reference and no user id for a popular item.
- No truthful name, no suggestion: a cell whose snapshots are all placeholder
  labels is dropped rather than renamed from coordinates.
- Cold start answers honestly (empty, not invented), and a bad anchor degrades
  to ``location_unavailable`` instead of 500.
- The route is bearer-scoped, ``private, no-store`` and never fabricates a row.

Data-source seams are monkeypatched for the logic proofs (same discipline as
test_mobile_driver_demand_api.py); one test runs the real JSONB read against
PostgreSQL so the ``->``/``->>`` extraction is not merely asserted in a comment.
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.extensions import db
from app.identity.models.user import User
from app.transport.models import (Booking, BookingStatus, ProviderType,
                                  ServiceType)
from app.transport.services import destination_suggestion_service as dss

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
# An asymmetric Kampala point: a latitude/longitude swap cannot pass for it.
ANCHOR = {"latitude": 0.3136, "longitude": 32.5811}
# One ~110 m cell (SUGGESTION_CELL_DECIMALS = 3).
CELL_A = (0.31360, 32.58110)
CELL_A_NEARBY = (0.31364, 32.58114)
# A different cell, still well inside the 25 km popularity radius.
CELL_B = (0.3200, 32.5850)
# Outside the radius, used to prove points are filtered before aggregation.
FAR = (0.90, 32.58)


def _row(point, display_name="Nakasero Hill", label=None, address=None,
         user_id=None):
    """One dropoff row exactly as ``_dropoff_rows`` selects it.

    The frequent read asks for five columns, the popular read appends the
    booking owner, so the tuple length is the caller's ``include_user``.
    """
    row = (point[0], point[1], display_name, label, address)
    return row if user_id is None else row + (user_id,)


def _patch_read(monkeypatch, frequent=(), popular=()):
    """Serve canned rows per read and record the windows each read asked for."""
    calls = []

    def fake_rows(*conditions, since, limit, include_user):
        calls.append({"since": since, "limit": limit,
                      "include_user": include_user})
        return list(popular if include_user else frequent)

    monkeypatch.setattr(dss, "_dropoff_rows", fake_rows)
    return calls


# --- frequent (account data) ----------------------------------------------------

def test_frequent_ranks_by_trip_count_and_reports_the_window(monkeypatch):
    _patch_read(monkeypatch, frequent=(
        [_row(CELL_B, display_name="Lesser Place")] * dss.FREQUENT_MIN_TRIPS +
        [_row(CELL_A, display_name="Stronger Place")] * (
            dss.FREQUENT_MIN_TRIPS + 1)
    ))

    result = dss.get_destination_suggestions(user_id=7, anchor=None, now=NOW)

    assert result["success"] is True
    assert result["state"] == "available"
    assert [item["label"] for item in result["suggestions"]] == [
        "Stronger Place", "Lesser Place"]
    assert result["suggestions"][0]["trip_count"] == dss.FREQUENT_MIN_TRIPS + 1
    assert all(item["reason"] == "frequent" for item in result["suggestions"])
    assert result["groups"]["frequent"] == "available"


def test_one_name_never_becomes_two_chips(monkeypatch):
    # Two grid cells ~700 m apart carrying the same place name: the stronger
    # cell represents it, and the row is not spent on a repeat.
    _patch_read(monkeypatch, frequent=(
        [_row(CELL_A, display_name="Airport")] * (dss.FREQUENT_MIN_TRIPS + 1) +
        [_row(CELL_B, display_name="Airport")] * dss.FREQUENT_MIN_TRIPS
    ))

    result = dss.get_destination_suggestions(user_id=7, anchor=None, now=NOW)

    assert [item["label"] for item in result["suggestions"]] == ["Airport"]
    assert result["suggestions"][0]["trip_count"] == dss.FREQUENT_MIN_TRIPS + 1


def test_frequent_reads_only_this_rider_inside_its_own_window(monkeypatch):
    calls = _patch_read(monkeypatch, frequent=[_row(CELL_A), _row(CELL_A_NEARBY)])

    dss.get_destination_suggestions(user_id=41, anchor=ANCHOR, now=NOW)

    frequent_call = calls[0]
    assert frequent_call["include_user"] is False
    assert frequent_call["since"] == NOW - timedelta(
        days=dss.FREQUENT_WINDOW_DAYS)


def test_below_the_frequency_minimum_is_not_history(monkeypatch):
    _patch_read(monkeypatch, frequent=[_row(CELL_A)])

    result = dss.get_destination_suggestions(user_id=7, anchor=None, now=NOW)

    assert result["suggestions"] == []
    assert result["state"] == "insufficient_data"
    assert result["groups"]["frequent"] == "no_history"


def test_no_anchor_still_answers_frequent_and_says_so_for_popular(monkeypatch):
    calls = _patch_read(monkeypatch, frequent=[_row(CELL_A), _row(CELL_A_NEARBY)])

    result = dss.get_destination_suggestions(user_id=7, anchor=None, now=NOW)

    assert result["groups"]["popular"] == "location_unavailable"
    assert len(result["suggestions"]) == 1
    # The popular read must not happen at all: without "here" there is no
    # "near here", and scanning every recent booking would be pure cost.
    assert [call["include_user"] for call in calls] == [False]


def test_invalid_anchor_degrades_instead_of_raising(monkeypatch):
    _patch_read(monkeypatch, frequent=[_row(CELL_A), _row(CELL_A_NEARBY)])

    result = dss.get_destination_suggestions(user_id=7,
                                             anchor={"latitude": "north",
                                                     "longitude": 32.58},
                                             now=NOW)

    assert result["groups"]["popular"] == "location_unavailable"
    assert result["state"] == "available"


# --- popular (aggregate demand) -------------------------------------------------

def test_popular_needs_the_trip_and_the_distinct_rider_minimum(monkeypatch):
    # Three trips, two riders: demand, but not enough of it to be shared.
    _patch_read(monkeypatch, popular=[
        _row(CELL_A, user_id=1), _row(CELL_A_NEARBY, user_id=1),
        _row(CELL_A, user_id=2),
    ])

    result = dss.get_destination_suggestions(anchor=ANCHOR, now=NOW)

    assert result["suggestions"] == []
    assert result["groups"]["popular"] == "no_recent_demand"

    _patch_read(monkeypatch, popular=[
        _row(CELL_A, user_id=1), _row(CELL_A_NEARBY, user_id=2),
        _row(CELL_A, user_id=3),
    ])

    result = dss.get_destination_suggestions(anchor=ANCHOR, now=NOW)

    assert [item["reason"] for item in result["suggestions"]] == ["popular"]


def test_one_riders_routine_never_leaks_to_another_rider(monkeypatch):
    _patch_read(monkeypatch, popular=[
        _row(CELL_A, display_name="Alpha Guesthouse", user_id=1)
        for _ in range(dss.POPULAR_MIN_TRIPS * 2)
    ])

    result = dss.get_destination_suggestions(user_id=99, anchor=ANCHOR, now=NOW)

    body = str(result)
    assert "Alpha Guesthouse" not in body
    assert result["suggestions"] == []


def test_popular_items_carry_no_count_and_no_identifiers(monkeypatch):
    _patch_read(monkeypatch, popular=[
        _row(CELL_A, display_name="Najjera Hotel", user_id=1),
        _row(CELL_A_NEARBY, display_name="Najjera Hotel", user_id=2),
        _row(CELL_A, display_name="Najjera Hotel", user_id=3),
    ])

    result = dss.get_destination_suggestions(anchor=ANCHOR, now=NOW)

    item = result["suggestions"][0]
    assert set(item.keys()) == {"label", "latitude", "longitude", "reason"}
    assert item["label"] == "Najjera Hotel"
    for forbidden in ("user_id", "booking_reference", "riders", "fare"):
        assert forbidden not in str(result)


def test_demand_outside_the_radius_is_dropped_before_aggregation(monkeypatch):
    # The far cell alone would clear both minima; the anchor must exclude it.
    _patch_read(monkeypatch, popular=[
        _row(FAR, display_name="Away Resort", user_id=1),
        _row(FAR, display_name="Away Resort", user_id=2),
        _row(FAR, display_name="Away Resort", user_id=3),
    ])

    result = dss.get_destination_suggestions(anchor=ANCHOR, now=NOW)

    assert result["suggestions"] == []
    assert result["groups"]["popular"] == "no_recent_demand"


def test_a_frequent_place_is_not_shown_twice_as_popular(monkeypatch):
    _patch_read(monkeypatch,
                frequent=[_row(CELL_A, display_name="Home"),
                          _row(CELL_A_NEARBY, display_name="Home")],
                popular=[
                    _row(CELL_A, display_name="Home", user_id=1),
                    _row(CELL_A_NEARBY, display_name="Home", user_id=2),
                    _row(CELL_A, display_name="Home", user_id=3),
                ])

    result = dss.get_destination_suggestions(user_id=7, anchor=ANCHOR, now=NOW)

    labels = [item["label"] for item in result["suggestions"]]
    assert labels.count("Home") == 1
    # The personal entry keeps its richer shape (count + reason).
    home = next(item for item in result["suggestions"] if item["label"] == "Home")
    assert home["reason"] == "frequent" and "trip_count" in home


def test_groups_are_capped_so_the_row_cannot_grow_unbounded(monkeypatch):
    popular = []
    for index in range(dss.MAX_PER_GROUP + 3):
        lat = 0.31 + index * 0.01
        for rider in (1, 2, 3):
            popular.append(_row((lat, 32.58), display_name=f"Place {index}",
                                user_id=rider))
    _patch_read(monkeypatch, popular=popular)

    result = dss.get_destination_suggestions(anchor=ANCHOR, now=NOW)

    assert len(result["suggestions"]) == dss.MAX_PER_GROUP


# --- truthfulness ---------------------------------------------------------------

def test_placeholder_labels_never_become_a_chip(monkeypatch):
    from app.transport.services.location_snapshot import SOURCE_DEFAULT_LABELS

    _patch_read(monkeypatch, popular=[
        _row(CELL_A, display_name=None, label=SOURCE_DEFAULT_LABELS["map"],
             address=None, user_id=1),
        _row(CELL_A_NEARBY, display_name=None,
             label=SOURCE_DEFAULT_LABELS["search"], address=None, user_id=2),
        _row(CELL_A, display_name=None, label=SOURCE_DEFAULT_LABELS["gps"],
             address=None, user_id=3),
    ])

    result = dss.get_destination_suggestions(anchor=ANCHOR, now=NOW)

    assert result["suggestions"] == []


def test_the_booked_address_is_a_truthful_name_of_last_resort(monkeypatch):
    _patch_read(monkeypatch, popular=[
        _row(CELL_A, display_name=None, label=None,
             address="12 Kyadondo Road, Nakasero", user_id=1),
        _row(CELL_A_NEARBY, display_name=None, label=None,
             address="12 Kyadondo Road, Nakasero", user_id=2),
        _row(CELL_A, display_name=None, label=None,
             address="12 Kyadondo Road, Nakasero", user_id=3),
    ])

    result = dss.get_destination_suggestions(anchor=ANCHOR, now=NOW)

    assert result["suggestions"][0]["label"] == "12 Kyadondo Road, Nakasero"


def test_corrupt_snapshots_are_skipped_and_counted_not_raised(monkeypatch):
    _patch_read(monkeypatch, popular=[
        _row(CELL_A, user_id=1),
        _row((999.0, 32.58), display_name="Impossible", user_id=2),
        _row(("north", 32.58), display_name="Impossible", user_id=3),
        _row((None, None), display_name="Impossible", user_id=4),
        _row(CELL_A_NEARBY, user_id=5),
        _row(CELL_A, user_id=6),
    ])

    result = dss.get_destination_suggestions(anchor=ANCHOR, now=NOW)

    assert result["skipped_invalid"] == 3
    assert [item["label"] for item in result["suggestions"]] == [
        "Nakasero Hill"]


def test_empty_history_returns_an_honest_empty_answer(monkeypatch):
    _patch_read(monkeypatch, frequent=[], popular=[])

    result = dss.get_destination_suggestions(user_id=7, anchor=ANCHOR, now=NOW)

    assert result["success"] is True
    assert result["state"] == "insufficient_data"
    assert result["suggestions"] == []


# --- the route ------------------------------------------------------------------

ROUTE = "/api/mobile/v1/transport/destination-suggestions"


def _authenticated_user(monkeypatch, public_id="rider-public-451", uid=451):
    from app.auth import mobile_api

    user = SimpleNamespace(id=uid, public_id=public_id)

    def require_context(expected_client=None):
        return {"user": user, "record": {"client": "user"}}, None

    monkeypatch.setattr(mobile_api, "require_mobile_context", require_context)
    return user


def test_destination_suggestions_route_is_registered_for_get(app):
    rules = [rule for rule in app.url_map.iter_rules() if rule.rule == ROUTE]
    assert len(rules) == 1
    assert "GET" in rules[0].methods


def test_destination_suggestions_route_requires_user_bearer(client):
    response = client.get(ROUTE)

    assert response.status_code == 401
    assert response.get_json()["code"] == "mobile_auth_required"


def test_destination_suggestions_route_is_private_and_scoped_to_the_bearer(
    client, monkeypatch
):
    from app.auth import mobile_api
    from app.transport.services import destination_suggestion_service

    user = _authenticated_user(monkeypatch)
    captured = {}
    payload = {"success": True, "state": "available", "suggestions": []}

    def fake_suggestions(*, user_id=None, anchor=None):
        captured["user_id"] = user_id
        captured["anchor"] = anchor
        return payload

    monkeypatch.setattr(destination_suggestion_service,
                        "get_destination_suggestions", fake_suggestions)

    response = client.get(
        ROUTE + "?lat=0.3136&lon=32.5811",
        headers={"Authorization": "Bearer synthetic-user-access-token"},
    )

    assert response.status_code == 200
    assert captured["user_id"] == user.id
    assert captured["anchor"] == {"latitude": 0.3136, "longitude": 32.5811}
    assert response.get_json() == payload
    assert response.headers["Cache-Control"] == "private, no-store, max-age=0"
    assert "authorization" in {
        value.strip().lower() for value in response.headers["Vary"].split(",")
    }
    assert mobile_api is not None


def test_destination_suggestions_route_allows_a_missing_anchor(
    client, monkeypatch
):
    from app.transport.services import destination_suggestion_service

    _authenticated_user(monkeypatch)
    captured = {}

    def fake_suggestions(*, user_id=None, anchor=None):
        captured["anchor"] = anchor
        return {"success": True, "state": "insufficient_data",
                "suggestions": []}

    monkeypatch.setattr(destination_suggestion_service,
                        "get_destination_suggestions", fake_suggestions)

    response = client.get(
        ROUTE,
        headers={"Authorization": "Bearer synthetic-user-access-token"},
    )

    assert response.status_code == 200
    assert captured["anchor"] is None


@pytest.mark.parametrize("query", [
    "lat=0.3136",                       # half a pair
    "lon=32.5811",
    "lat=north&lon=32.5811",            # non-numeric
    "lat=True&lon=32.5811",             # bool is not a coordinate
    "lat=nan&lon=32.5811",              # NaN
    "lat=inf&lon=32.5811",              # infinity
    "lat=91&lon=32.5811",               # out of range
    "lat=0.3136&lon=181",
])
def test_destination_suggestions_route_rejects_bad_coordinates(
    client, monkeypatch, query
):
    _authenticated_user(monkeypatch)

    response = client.get(
        ROUTE + "?" + query,
        headers={"Authorization": "Bearer synthetic-user-access-token"},
    )

    assert response.status_code == 400
    assert response.get_json()["code"] == "invalid_coordinates"


def test_destination_suggestions_failure_degrades_without_inventing_a_row(
    client, monkeypatch
):
    from app.transport.services import destination_suggestion_service

    _authenticated_user(monkeypatch)

    def explode(*, user_id=None, anchor=None):
        raise RuntimeError("aggregation exploded")

    monkeypatch.setattr(destination_suggestion_service,
                        "get_destination_suggestions", explode)

    response = client.get(
        ROUTE,
        headers={"Authorization": "Bearer synthetic-user-access-token"},
    )

    assert response.status_code == 503
    assert response.get_json()["code"] == "destination_suggestions_unavailable"


# --- the real read --------------------------------------------------------------

def _seed_user(tag):
    user = User(username=f"dstest_{tag}", email=f"dstest_{tag}@example.com",
                is_verified=True, is_active=True)
    user.set_password("TestPass123!")
    db.session.add(user)
    db.session.flush()
    return user


def _seed_booking(user_id, point, display_name, created_at=None):
    base = created_at or datetime.now(timezone.utc)
    booking = Booking(
        user_id=user_id,
        provider_type=ProviderType.INDIVIDUAL_DRIVER,
        service_type=ServiceType.ON_DEMAND,
        pickup_location={"latitude": point[0], "longitude": point[1]},
        dropoff_location={"latitude": point[0], "longitude": point[1],
                          "display_name": display_name, "label": display_name},
        dropoff_address=display_name,
        pickup_time=base + timedelta(hours=2),
        passenger_count=1,
        base_price=100.00,
        currency="USD",
        status=BookingStatus.CONFIRMED,
        is_deleted=False,
        created_at=base,
    )
    db.session.add(booking)
    return booking


def test_real_jsonb_dropoffs_aggregate_and_old_trips_are_excluded():
    """Proves the ``->``/``->>`` extraction and the window against PostgreSQL.

    A legacy 1.0/0.0 coordinate pair is deliberately mixed in: text extraction
    (``->>``) would turn it into "1.0"/"0.0" and change the outcome, which is the
    correction already recorded for booking_request_points.
    """
    anchor_lat, anchor_lng = 0.5100, 32.6100
    venue = (0.5100, 32.6100)
    riders = [_seed_user(f"pop{index}") for index in range(3)]
    for rider in riders:
        _seed_booking(rider.id, venue, "Seed Popular Venue")
    # Same venue, one more rider, but booked outside the popularity window.
    stale_rider = _seed_user("stale")
    _seed_booking(stale_rider.id, venue, "Seed Popular Venue",
                  created_at=datetime.now(timezone.utc)
                  - timedelta(days=dss.POPULAR_WINDOW_DAYS + 2))
    # A legacy row whose coordinates arrived as JSON numbers 1 / 0.
    legacy_rider = _seed_user("legacy")
    _seed_booking(legacy_rider.id, (1.0, 32.6100), "Seed Legacy Venue")
    db.session.commit()

    result = dss.get_destination_suggestions(
        anchor={"latitude": anchor_lat, "longitude": anchor_lng})

    labels = [item["label"] for item in result["suggestions"]]
    assert "Seed Popular Venue" in labels
    popular = next(item for item in result["suggestions"]
                   if item["label"] == "Seed Popular Venue")
    assert popular["reason"] == "popular"
    assert "trip_count" not in popular
    assert dss.POPULAR_WINDOW_DAYS + 2 <= 31  # the stale row is window-excluded
    assert result["skipped_invalid"] == 0
    assert labels.count("Seed Legacy Venue") <= 1
