"""Transport booking -> GEO geocoding and road-fare integration.

Proves the integration: map-pin flat coordinates resolve to canonical
booking endpoints, the signed GEO road distance/duration price and persist
on the booking (instead of a straight-line measurement or silent 5 km
default), text-only bookings remain unbookable, invalid coordinates fail
honestly, and coordinate bookings become matchable. Routing is stubbed;
no live Photon or Valhalla service is required by these tests.
"""

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest


LAT_A, LNG_A = 0.3150, 32.5820
LAT_B, LNG_B = 0.3350, 32.6000


def _user(app, tag="geo"):
    from app.extensions import db
    from app.identity.models.user import User
    with app.app_context():
        uid = uuid.uuid4().hex[:8]
        user = User(username=f"{tag}_{uid}",
                    email=f"{tag}_{uid}@test.example.com", is_active=True)
        user.set_password("TestPassword123!")
        db.session.add(user)
        db.session.commit()
        return user.id


def _attach_vehicle(app, driver_id, label="geo"):
    from app.extensions import db
    from app.transport.models import DriverVehicleHistory, Vehicle
    from app.utils.enums import VehicleClass
    with app.app_context():
        vehicle = Vehicle(
            owner_type="driver",
            owner_id=driver_id,
            # The production column is VARCHAR(20); keep the test plate
            # valid regardless of the descriptive fixture label's length.
            license_plate=f"UGGEO{uuid.uuid4().hex[:12].upper()}",
            make="Toyota",
            model="Corolla",
            year=2022,
            vehicle_type="sedan",
            vehicle_class=VehicleClass.COMFORT,
            passenger_capacity=4,
            luggage_capacity=2,
            status="active",
            is_available=True,
            is_reserved=False,
        )
        db.session.add(vehicle)
        db.session.flush()
        db.session.add(DriverVehicleHistory(
            driver_id=driver_id,
            vehicle_id=vehicle.id,
            assignment_reason="test_geo_matchable_supply",
            started_at=datetime.now(timezone.utc),
            ended_at=None,
        ))
        db.session.commit()
        return vehicle.id


def _seed_matchable_driver(app, label="geo"):
    from app.transport.services.tracking_service import TrackingService
    from app.transport.models import ComplianceStatus, DriverProfile, VerificationTier

    driver_uid = _user(app, f"drv_{label}")
    with app.app_context():
        profile = DriverProfile(
            user_id=driver_uid,
            driver_code=f"GEO-{uuid.uuid4().hex[:8].upper()}",
            verification_tier=VerificationTier.PLATFORM_VERIFIED,
            compliance_status=ComplianceStatus.APPROVED,
            is_active=True,
            is_online=True,
            is_available=True,
            max_passenger_capacity=4,
            vehicle_classes=["comfort"],
            service_types=["on_demand"],
        )
        from app.extensions import db
        db.session.add(profile)
        db.session.commit()
        driver_id = profile.id
        TrackingService.update_location("driver", driver_id, {
            "latitude": LAT_A, "longitude": LNG_A,
        })
    _attach_vehicle(app, driver_id, label)
    return driver_id


def _payload(**over):
    data = {
        "pickup_location": "Nile Stadium, Kampala",
        "dropoff_location": "Entebbe Airport",
        "booking_mode": "instant",
        "pickup_time": (datetime.now(timezone.utc)
                        + timedelta(hours=1)).isoformat(),
        "service_type": "on_demand", "passenger_count": 1,
    }
    data.update(over)
    return data


def _create(app, user_id, **over):
    from app.transport.services.booking_service import get_booking_service
    from tests.transport_road_quote_helpers import add_test_road_quote
    data = _payload(**over)
    with app.app_context():
        if all(data.get(key) is not None for key in (
            "pickup_latitude", "pickup_longitude",
            "dropoff_latitude", "dropoff_longitude",
        )):
            add_test_road_quote(data)
        result = get_booking_service().create_booking(user_id, data)
    assert result["success"] is True, result
    return result["data"]["booking_id"]


def _booking(app, booking_id):
    from app.extensions import db
    from app.transport.models import Booking
    with app.app_context():
        return db.session.get(Booking, booking_id)


# --- canonical assembly -----------------------------------------------------------------

def test_pin_coordinates_become_canonical_endpoints(app):
    _seed_matchable_driver(app, "pin")
    user_id = _user(app)
    booking_id = _create(
        app, user_id, pickup_latitude=LAT_A, pickup_longitude=LNG_A,
        dropoff_latitude=LAT_B, dropoff_longitude=LNG_B)
    booking = _booking(app, booking_id)
    assert booking.pickup_location["latitude"] == pytest.approx(LAT_A)
    assert booking.pickup_location["longitude"] == pytest.approx(LNG_A)
    # Node 1 contract: canonical snapshot carries `label`, never a
    # presentation-only `address` key.
    assert booking.pickup_location["label"] == "Nile Stadium, Kampala"
    assert "address" not in booking.pickup_location
    assert booking.dropoff_location["latitude"] == pytest.approx(LAT_B)


def test_booking_confirmation_rejects_class_when_supply_disappears(app):
    from app.extensions import db
    from app.transport.models import Booking, DriverProfile
    from app.transport.services.booking_service import get_booking_service
    from app.utils.exceptions import ValidationError
    from tests.transport_road_quote_helpers import add_test_road_quote

    driver_id = _seed_matchable_driver(app, "supply_race")
    user_id = _user(app, "supply_race_pax")
    payload = _payload(
        pickup_latitude=LAT_A,
        pickup_longitude=LNG_A,
        dropoff_latitude=LAT_B,
        dropoff_longitude=LNG_B,
    )
    with app.app_context():
        add_test_road_quote(payload)
        driver = db.session.get(DriverProfile, driver_id)
        driver.is_online = False
        db.session.commit()

        with pytest.raises(ValidationError) as caught:
            get_booking_service().create_booking(user_id, payload)
        assert caught.value.code == "NO_SUPPLY"
        assert Booking.query.filter_by(
            user_id=user_id, is_deleted=False
        ).count() == 0


def test_text_only_booking_rejected(app):
    from app.utils.exceptions import ValidationError
    user_id = _user(app)
    with app.app_context():
        with pytest.raises(ValidationError):
            _create(app, user_id)


def test_partial_coordinates_rejected(app):
    from app.transport.services.booking_service import get_booking_service
    from app.utils.exceptions import ValidationError
    user_id = _user(app)
    with app.app_context():
        with pytest.raises(ValidationError):
            get_booking_service().create_booking(
                user_id, _payload(pickup_latitude=LAT_A))


def test_out_of_range_coordinates_rejected(app):
    from app.transport.services.booking_service import get_booking_service
    from app.utils.exceptions import ValidationError
    user_id = _user(app)
    with app.app_context():
        with pytest.raises(ValidationError):
            get_booking_service().create_booking(
                user_id, _payload(pickup_latitude=999.0,
                                  pickup_longitude=LNG_A,
                                  dropoff_latitude=LAT_B,
                                  dropoff_longitude=LNG_B))


# --- signed road distance --------------------------------------------------------------------

def test_signed_road_distance_prices_booking(app):
    _seed_matchable_driver(app, "roadfare")
    user_id = _user(app)
    booking_id = _create(
        app, user_id, pickup_latitude=LAT_A, pickup_longitude=LNG_A,
        dropoff_latitude=LAT_B, dropoff_longitude=LNG_B)
    booking = _booking(app, booking_id)
    expected_km = 8.75
    assert float(booking.estimated_distance_km) == pytest.approx(expected_km,
                                                                 abs=0.01)
    assert booking.booking_metadata["distance_basis"] == "road_network"
    assert booking.booking_metadata["distance_km"] == pytest.approx(expected_km)
    assert booking.booking_metadata["route_duration_s"] == 1260.0
    assert booking.booking_metadata["route_provider"] == "test-routing-provider"
    assert booking.booking_metadata["route_geometry_polyline"]
    assert len(booking.booking_metadata["route_identity"]) == 64
    from app.transport.services.fare_quote_service import _decode_route_geometry
    assert len(_decode_route_geometry(
        booking.booking_metadata["route_geometry_polyline"])) == 3
    assert booking.estimated_duration_minutes == 21
    assert booking.booking_metadata["fare_version"] >= 1
    # Same canonical engine: (10 + km*2.5) * 1.2 [* surge].
    # Money columns keep cent precision; compare accordingly.
    assert float(booking.base_price) == pytest.approx(float(
        (Decimal("10") + Decimal(str(expected_km)) * Decimal("2.5"))
        * Decimal("1.2") * booking.surge_multiplier), abs=0.01)


def test_client_distance_without_coordinates_rejected(app):
    from app.utils.exceptions import ValidationError
    user_id = _user(app)
    with app.app_context():
        with pytest.raises(ValidationError):
            _create(app, user_id, estimated_distance=12)


# --- matchability ------------------------------------------------------------------------------

def test_coordinate_booking_is_matchable_text_is_not(app):
    from app.transport.services.tracking_service import TrackingService

    driver_uid = _user(app, "drv")
    from app.extensions import db
    from app.identity.models.user import User
    from app.transport.models import (ComplianceStatus, DriverProfile,
                                      VerificationTier)
    with app.app_context():
        profile = DriverProfile(
            user_id=driver_uid, driver_code=f"GC-{uuid.uuid4().hex[:6]}",
            verification_tier=VerificationTier.PLATFORM_VERIFIED,
            compliance_status=ComplianceStatus.APPROVED,
            is_active=True, is_online=True, is_available=True,
            max_passenger_capacity=4, vehicle_classes=["comfort"],
            service_types=["on_demand"])
        db.session.add(profile)
        db.session.commit()
        driver_id = profile.id
        TrackingService.update_location("driver", driver_id, {
            "latitude": LAT_A, "longitude": LNG_A})
    _attach_vehicle(app, driver_id, "coordinate")
    user_id = _user(app, "pax")
    coord_id = _create(
        app, user_id, pickup_latitude=LAT_A, pickup_longitude=LNG_A,
        dropoff_latitude=LAT_B, dropoff_longitude=LNG_B)
    # UI-LOC-02A: text-only bookings are rejected at creation (safety
    # closure). The valuable original behavior — text cannot book — is
    # proven here at creation, not merely at the matching helper.
    from app.utils.exceptions import ValidationError
    with app.app_context():
        from app.transport.services.booking_service import get_booking_service
        with pytest.raises(ValidationError):
            get_booking_service().create_booking(user_id, _payload())
    # The coordinate booking's own pickup resolves for matching, while
    # text resolves to nothing — the product gap, proven at the boundary.
    from app.transport.services.matching_service import MatchingService
    assert MatchingService._coordinates_or_none(
        {"latitude": LAT_A, "longitude": LNG_A}) == (LAT_A, LNG_A)
    assert MatchingService._coordinates_or_none(
        "Nile Stadium, Kampala") == (None, None)
    assert coord_id
