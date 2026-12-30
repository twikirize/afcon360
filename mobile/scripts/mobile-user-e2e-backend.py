#!/usr/bin/env python3
"""Test-only AFCON360 backend for disposable Android end-to-end CI.

This script uses only the workflow's ephemeral PostgreSQL and Redis services.
It never targets the public AFCON360 deployment.
"""
from __future__ import annotations

import atexit
import json
import math
import os
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from mobile_e2e_audit_contracts import authenticated_request_sequence_succeeded

ROOT = Path(
    os.environ.get(
        "AFCON360_E2E_BACKEND_ROOT",
        str(Path(__file__).resolve().parents[2]),
    )
).resolve()
if not ROOT.is_dir():
    raise RuntimeError("The isolated E2E backend root does not exist.")
sys.path.insert(0, str(ROOT))

EVIDENCE = Path(os.environ.get("AFCON360_E2E_EVIDENCE_DIR", "mobile-e2e-evidence"))
REQUEST_LOG = Path(os.environ.get("AFCON360_E2E_REQUEST_LOG", str(EVIDENCE / "backend-requests.tsv")))
LOGOUT_TARGET = Path(os.environ.get("AFCON360_E2E_LOGOUT_TARGET", "/tmp/afcon360-user-e2e-logout-target.json"))
USERNAME = os.environ.get("AFCON360_E2E_USERNAME", "native_e2e_user")
EMAIL = os.environ.get("AFCON360_E2E_EMAIL", "native-e2e@afcon360.test")
PASSWORD = os.environ.get("AFCON360_E2E_PASSWORD", "NativeE2ePassword2026")

# Synthetic driver constants
DRIVER_USERNAME = os.environ.get("AFCON360_E2E_DRIVER_USERNAME", "e2e_test_driver")
DRIVER_EMAIL = os.environ.get("AFCON360_E2E_DRIVER_EMAIL", "e2e-driver@afcon360.test")
DRIVER_PASSWORD = os.environ.get("AFCON360_E2E_DRIVER_PASSWORD", "E2eDriverPassword2026")
DRIVER_PHONE = os.environ.get("AFCON360_E2E_DRIVER_PHONE", "+256700000001")
DRIVER_CODE = os.environ.get("AFCON360_E2E_DRIVER_CODE", "E2ETESTDRV001")
VEHICLE_PLATE = os.environ.get("AFCON360_E2E_VEHICLE_PLATE", "E2ETEST001")

# Synthetic pickup coordinates (Kampala area)
SYNTHETIC_PICKUP_LAT = float(os.environ.get("AFCON360_E2E_PICKUP_LAT", "0.3136"))
SYNTHETIC_PICKUP_LNG = float(os.environ.get("AFCON360_E2E_PICKUP_LNG", "32.5811"))
SYNTHETIC_DROPOFF_LAT = float(os.environ.get("AFCON360_E2E_DROPOFF_LAT", "0.3476"))
SYNTHETIC_DROPOFF_LNG = float(os.environ.get("AFCON360_E2E_DROPOFF_LNG", "32.5825"))

# Location heartbeat interval (seconds)
HEARTBEAT_INTERVAL = int(os.environ.get("AFCON360_E2E_HEARTBEAT_INTERVAL", "60"))

# GEO fixtures
GEO_FIXTURES_ENABLED = os.environ.get("AFCON360_E2E_GEO_FIXTURES") == "1"
GEO_FIXTURE_URL = "http://127.0.0.1:5101"


def _encode_fixture_polyline(points: list[tuple[float, float]]) -> str:
    """Encode latitude/longitude pairs using Valhalla's precision-6 polyline."""
    result: list[str] = []
    previous_latitude = 0
    previous_longitude = 0
    for latitude, longitude in points:
        scaled_latitude = int(round(latitude * 1_000_000))
        scaled_longitude = int(round(longitude * 1_000_000))
        for delta in (
            scaled_latitude - previous_latitude,
            scaled_longitude - previous_longitude,
        ):
            value = ~(delta << 1) if delta < 0 else delta << 1
            while value >= 0x20:
                result.append(chr((0x20 | (value & 0x1F)) + 63))
                value >>= 5
            result.append(chr(value + 63))
        previous_latitude = scaled_latitude
        previous_longitude = scaled_longitude
    return "".join(result)


def _fixture_segment_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Haversine segment length for the deterministic local routing fixture."""
    earth_radius_km = 6371.0088
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    delta_latitude = lat2 - lat1
    delta_longitude = lon2 - lon1
    haversine = (
        math.sin(delta_latitude / 2) ** 2
        + math.cos(lat1) * math.cos(lat2)
        * math.sin(delta_longitude / 2) ** 2
    )
    return 2 * earth_radius_km * math.asin(math.sqrt(haversine))


def start_geo_fixture_server() -> ThreadingHTTPServer:
    """Start disposable Photon/Valhalla protocol fixtures on loopback only."""
    places = {
        "pickup": {
            "name": "AFCON360 E2E Pickup",
            "city": "Kampala",
            "country": "Uganda",
            "osm_type": "node",
            "osm_id": 92746001,
            "latitude": 0.3136,
            "longitude": 32.5811,
        },
        "destination": {
            "name": "AFCON360 E2E Destination",
            "city": "Kampala",
            "country": "Uganda",
            "osm_type": "node",
            "osm_id": 92746002,
            "latitude": 0.3476,
            "longitude": 32.5825,
        },
    }

    class FixtureHandler(BaseHTTPRequestHandler):
        def log_message(self, _format: str, *_args) -> None:
            # The fixture carries only synthetic search terms and coordinates.
            return

        def _json(self, status: int, payload: dict) -> None:
            body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path != "/api":
                self._json(404, {"error": "fixture route not found"})
                return
            query = parse_qs(parsed.query).get("q", [""])[0].strip().lower()
            # The normal typed-search path sends the synthetic token without
            # spaces; a remembered destination chip re-resolves the full
            # presentable label (including spaces and city/country). Match the
            # same stable token in both forms so this fixture proves the real
            # chip resolver rather than only the typed-query path.
            query_key = "".join(character for character in query if character.isalnum())
            selected = (
                places["pickup"] if "afcon360e2epickup" in query_key
                else places["destination"] if "afcon360e2edestination" in query_key
                else None
            )
            features = []
            if selected is not None:
                properties = {
                    key: selected[key]
                    for key in ("name", "city", "country", "osm_type", "osm_id")
                }
                features.append({
                    "type": "Feature",
                    "geometry": {
                        "type": "Point",
                        "coordinates": [selected["longitude"], selected["latitude"]],
                    },
                    "properties": properties,
                })
            self._json(200, {"type": "FeatureCollection", "features": features})

        def do_POST(self) -> None:
            if urlparse(self.path).path != "/route":
                self._json(404, {"error": "fixture route not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length) or b"{}")
                locations = payload.get("locations")
                origin = (float(locations[0]["lat"]), float(locations[0]["lon"]))
                destination = (float(locations[1]["lat"]), float(locations[1]["lon"]))
                midpoint = (
                    (origin[0] + destination[0]) / 2 + 0.00045,
                    (origin[1] + destination[1]) / 2 - 0.00035,
                )
                geometry = [origin, midpoint, destination]
                distance_km = sum(
                    _fixture_segment_km(geometry[index], geometry[index + 1])
                    for index in range(len(geometry) - 1)
                )
                duration_seconds = max(90, round(distance_km / 24 * 3600))
                shape = _encode_fixture_polyline(geometry)
            except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError):
                self._json(400, {"error": "invalid Valhalla fixture request"})
                return
            self._json(200, {
                "trip": {
                    "status": 0,
                    "units": "kilometers",
                    "summary": {
                        "length": distance_km,
                        "time": duration_seconds,
                    },
                    "legs": [{"shape": shape}],
                },
            })

    server = ThreadingHTTPServer(("127.0.0.1", 5101), FixtureHandler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, name="afcon360-e2e-geo", daemon=True).start()
    print("LOCAL_E2E_GEO_FIXTURES_READY on 127.0.0.1:5101", flush=True)
    return server


def build_app():
    from app import create_app
    from app.config import TestingConfig
    from flask import g, request

    app = create_app(config_object=TestingConfig)
    app.config.update(
        TESTING=False, DEBUG=False, WTF_CSRF_ENABLED=False, RATELIMIT_ENABLED=False,
        SERVER_NAME=None, PREFERRED_URL_SCHEME="http", SESSION_TYPE="simple",
    )
    if GEO_FIXTURES_ENABLED:
        app.config["GEO"] = {
            **(app.config.get("GEO") or {}),
            "photon_url": GEO_FIXTURE_URL,
            "photon_enabled": True,
            "valhalla_url": GEO_FIXTURE_URL,
            "valhalla_enabled": True,
        }

    @app.after_request
    def record_e2e_request(response):
        # Record method/path/status only. Never record credentials, bodies,
        # cookies, bearer tokens, query-string values, or personal data.
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        with REQUEST_LOG.open("a", encoding="utf-8") as handle:
            handle.write(
                f"{response.status_code}\t{request.method}\t{request.path}\t{time.time():.6f}\n"
            )

        # Keep a sanitized copy of the server-signed route facts for the
        # later PostgreSQL comparison. Never persist quote_token or request data.
        if (
            response.status_code == 200
            and request.method == "POST"
            and request.path == "/api/mobile/v1/transport/ride-options"
        ):
            payload = response.get_json(silent=True) or {}
            data = payload.get("data") if isinstance(payload, dict) else None
            if payload.get("success") is True and isinstance(data, dict):
                options = data.get("options") if isinstance(data.get("options"), list) else []
                EVIDENCE.mkdir(parents=True, exist_ok=True)
                (EVIDENCE / "ride-route-quote.json").write_text(
                    json.dumps(
                        {
                            "distance_basis": data.get("distance_basis"),
                            "distance_km": data.get("distance_km"),
                            "duration_s": data.get("duration_s"),
                            "route_provider": data.get("route_provider"),
                            "route_geometry": data.get("route_geometry"),
                            "route_identity": data.get("route_identity"),
                            "options": [
                                {
                                    "vehicle_class": item.get("vehicle_class"),
                                    "display_name": item.get("display_name"),
                                    "fare_total": item.get("fare_total"),
                                    "currency": item.get("currency"),
                                }
                                for item in options if isinstance(item, dict)
                            ],
                        },
                        separators=(",", ":"),
                    ),
                    encoding="utf-8",
                )

        if (
            response.status_code == 200
            and request.method == "POST"
            and request.path == "/api/mobile/v1/transport/payment-methods/options"
        ):
            payload = response.get_json(silent=True) or {}
            data = payload.get("data") if isinstance(payload, dict) else None
            methods = data.get("payment_methods") if isinstance(data, dict) else []
            if payload.get("success") is True and isinstance(methods, list):
                EVIDENCE.mkdir(parents=True, exist_ok=True)
                (EVIDENCE / "ride-payment-options.json").write_text(
                    json.dumps(
                        {
                            "currency": data.get("currency"),
                            "methods": [
                                {
                                    "code": item.get("code"),
                                    "label": item.get("label"),
                                    "status": item.get("status"),
                                }
                                for item in methods if isinstance(item, dict)
                            ],
                        },
                        separators=(",", ":"),
                    ),
                    encoding="utf-8",
                )

        if (
            response.status_code in (200, 201)
            and request.method == "POST"
            and request.path == "/api/mobile/v1/transport/ride-requests"
        ):
            payload = response.get_json(silent=True) or {}
            data = payload.get("data") if isinstance(payload, dict) else None
            reference = (
                payload.get("booking_reference")
                if isinstance(payload, dict) else None
            ) or (
                data.get("request_id")
                if isinstance(data, dict) else None
            )
            if payload.get("success") is True and reference:
                EVIDENCE.mkdir(parents=True, exist_ok=True)
                (EVIDENCE / "ride-request.json").write_text(
                    json.dumps(
                        {
                            "request_reference": str(reference),
                            "status": data.get("status") if isinstance(data, dict) else None,
                        },
                        separators=(",", ":"),
                    ),
                    encoding="utf-8",
                )

        # Capture only the session IDs resolved from the logout bearer token.
        # Never write access tokens, refresh tokens, headers, or request bodies.
        if (
            response.status_code == 200
            and request.method == "POST"
            and request.path == "/api/mobile/v1/auth/logout"
        ):
            context = getattr(g, "_afcon360_mobile_auth_context", None)
            record = context.get("record") if isinstance(context, dict) else None
            if isinstance(record, dict):
                LOGOUT_TARGET.parent.mkdir(parents=True, exist_ok=True)
                LOGOUT_TARGET.write_text(
                    json.dumps(
                        {
                            "session_id": str(record.get("session_id") or ""),
                            "server_session_id": str(record.get("server_session_id") or ""),
                            "user_public_id": str(record.get("user_public_id") or ""),
                            # Store only the SHA-256 digest already used in the
                            # Redis key; never persist the bearer credential.
                            "access_token_hash": str(context.get("token_hash") or ""),
                        },
                        separators=(",", ":"),
                    ),
                    encoding="utf-8",
                )
        return response

    return app


def seed_user(app) -> None:
    from app.extensions import db
    from app.identity.individuals.individual_verification import IndividualVerification
    from app.identity.models.user import User
    from app.notifications.models import (
        Notification,
        NotificationChannel,
        NotificationModule,
        NotificationStatus,
        NotificationType,
    )
    from app.profile.models import UserProfile
    from app.wallet.models.payment_method import PaymentMethodConfig

    with app.app_context():
        existing = User.query.filter(
            (User.username == USERNAME) | (User.email == EMAIL)
        ).first()
        if existing is not None:
            raise RuntimeError("The disposable CI database unexpectedly already contains the E2E user.")

        now = datetime.now(timezone.utc)
        user = User(
            username=USERNAME,
            email=EMAIL,
            phone="+256700000001",
            phone_verified=True,
            phone_verified_at=now,
            is_verified=True,
            email_verified=True,
            is_active=True,
            is_deleted=False,
            mfa_enabled=False,
        )
        user.set_password(PASSWORD)
        db.session.add(user)
        db.session.flush()

        # The disposable account meets the same canonical profile and Tier-2
        # KYC gates as a real rider. These are synthetic test facts only.
        db.session.add(UserProfile(
            user_id=str(user.public_id),
            full_name="AFCON360 Native E2E Rider",
            profile_completed=True,
        ))
        db.session.add(IndividualVerification(
            user_id=user.id,
            status="verified",
            scope={"national_id": True, "biometric": True},
            # provider_id is intentionally omitted: IDGuard treats populated
            # *_id fields as UUID public identifiers. The disposable KYC
            # fixture does not need an external verification-provider ID.
            decided_at=now,
        ))
        # Seed real shared-inbox rows for the authenticated User screen journey.
        # These fixtures exist only in the workflow's disposable PostgreSQL DB.
        db.session.add_all([
            Notification(
                user_id=user.id,
                type=NotificationType.BOOKING_UPDATE.value,
                module=NotificationModule.TRANSPORT.value,
                channel=NotificationChannel.IN_APP.value,
                subject="Native E2E Transport update",
                body="Your Pamoja ride update is ready to review.",
                priority="normal",
                status=NotificationStatus.DELIVERED.value,
                is_read=False,
                is_important=True,
                link="/transport/rides/native-e2e",
                created_at=now,
            ),
            Notification(
                user_id=user.id,
                type=NotificationType.EVENT_REGISTERED.value,
                module=NotificationModule.EVENTS.value,
                channel=NotificationChannel.IN_APP.value,
                subject="Native E2E Events update",
                body="Your Pamoja event registration is confirmed.",
                priority="normal",
                status=NotificationStatus.DELIVERED.value,
                is_read=False,
                is_important=False,
                link="/events/native-e2e",
                created_at=now,
            ),
        ])
        db.session.commit()

        # The new Rider fare-options contract advertises only vehicle classes
        # that the shared dispatch pipeline can currently match. Seed one
        # synthetic, fully eligible Driver + assigned Vehicle in this
        # disposable E2E database so the native journey can exercise a real
        # road quote and post-confirmation request. This never touches a
        # production account, supply pool, or database.
        import uuid
        from app.transport.models import (
            ComplianceStatus,
            DriverProfile,
            DriverVehicleHistory,
            Vehicle,
            VehicleClass,
            VerificationTier,
        )
        from app.transport.services.tracking_service import TrackingService

        driver_user = User(
            username=f"{USERNAME}_driver",
            email=f"driver+{EMAIL}",
            phone="+256700000002",
            phone_verified=True,
            phone_verified_at=now,
            is_verified=True,
            email_verified=True,
            is_active=True,
            is_deleted=False,
            mfa_enabled=False,
        )
        driver_user.set_password("NativeE2eDriverPassword2026")
        db.session.add(driver_user)
        db.session.flush()

        driver = DriverProfile(
            user_id=driver_user.id,
            driver_code=f"NATIVE-E2E-{uuid.uuid4().hex[:8].upper()}",
            verification_tier=VerificationTier.PLATFORM_VERIFIED,
            compliance_status=ComplianceStatus.APPROVED,
            is_active=True,
            is_online=True,
            is_available=True,
            max_passenger_capacity=4,
            vehicle_classes=["comfort"],
            service_types=["on_demand"],
        )
        db.session.add(driver)
        db.session.flush()
        TrackingService.update_location(
            "driver",
            driver.id,
            {"latitude": 0.3136, "longitude": 32.5811, "accuracy": 5.0},
        )

        vehicle = Vehicle(
            owner_type="driver",
            owner_id=driver.id,
            license_plate=f"UGE2E{uuid.uuid4().hex[:8].upper()}",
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
            driver_id=driver.id,
            vehicle_id=vehicle.id,
            assignment_reason="native_user_e2e_matchable_supply",
            started_at=now,
            ended_at=None,
        ))
        db.session.commit()
        print("MOBILE_E2E_MATCHABLE_DRIVER_AND_VEHICLE_SEEDED", flush=True)

        # Use Wallet's real payment catalogue and eligibility service. Make
        # only the disposable database's Cash capability deterministic for
        # the server-issued USD quote and pay-on-completion timing. This mirrors
        # the existing Wallet invoice regression fixture; no live provider or
        # rider wallet balance is created/charged.
        PaymentMethodConfig.initialize_defaults()
        cash = PaymentMethodConfig.query.filter_by(method_id="cash").one_or_none()
        if cash is None:
            raise RuntimeError("Wallet did not initialize the Cash payment method for E2E.")
        cash.is_enabled = True
        cash.is_active = True
        cash.marketplace_collection_implemented = True
        supported_currencies = list(cash.supported_currencies or [])
        if "USD" not in {str(value).upper() for value in supported_currencies}:
            supported_currencies.append("USD")
        cash.supported_currencies = supported_currencies
        allowed_timings = list(cash.allowed_timings or [])
        if "pay_on_completion" not in {
            str(value).strip().lower() for value in allowed_timings
        }:
            allowed_timings.append("pay_on_completion")
        cash.allowed_timings = allowed_timings
        db.session.commit()
        print("MOBILE_E2E_SYNTHETIC_USER_SEEDED_WITH_PROFILE_KYC_AND_CASH", flush=True)


_WORKSPACE_NEXT_RIDE_REFERENCE = "E2EWSNEXTUP246"


def _require_isolated_e2e_database() -> None:
    database_url = os.environ.get("DATABASE_URL", "")
    database_name = urlparse(database_url).path.rsplit("/", 1)[-1]
    if (
        os.environ.get("FLASK_ENV") != "testing"
        or database_name != "afcon360_mobile_e2e_test"
    ):
        raise RuntimeError(
            "Workspace ride fixtures are restricted to the disposable "
            "afcon360_mobile_e2e_test database with FLASK_ENV=testing."
        )


def seed_workspace_next_ride(app) -> None:
    """Create one disposable scheduled Booking for the workspace next-up UI test."""
    _require_isolated_e2e_database()
    from decimal import Decimal
    from app.extensions import db
    from app.identity.models.user import User
    from app.transport.models import (
        Booking,
        BookingStatus,
        Currency,
        PaymentStatus,
        ProviderType,
        ServiceType,
    )

    with app.app_context():
        user = User.query.filter_by(username=USERNAME, email=EMAIL).one_or_none()
        if user is None:
            raise RuntimeError("The synthetic User required for the workspace fixture was not seeded.")

        # Make the command idempotent after an interrupted UI job. This row is
        # not a RideRequest and has no Wallet invoice or payment transaction.
        existing = Booking.query.filter_by(
            user_id=user.id,
            booking_reference=_WORKSPACE_NEXT_RIDE_REFERENCE,
        ).one_or_none()
        if existing is not None:
            db.session.delete(existing)
            db.session.flush()

        now = datetime.now(timezone.utc)
        pickup_time = now + timedelta(hours=2)
        booking = Booking(
            booking_reference=_WORKSPACE_NEXT_RIDE_REFERENCE,
            user_id=user.id,
            user_type="fan",
            provider_type=ProviderType.INDIVIDUAL_DRIVER,
            provider_id=None,
            service_type=ServiceType.ON_DEMAND,
            pickup_location={
                "latitude": 0.3136,
                "longitude": 32.5811,
                "address": "Pamoja E2E Pickup, Kampala, Uganda",
            },
            pickup_address="Pamoja E2E Pickup",
            dropoff_location={
                "latitude": 0.3476,
                "longitude": 32.5825,
                "address": "Pamoja E2E Destination, Kampala, Uganda",
            },
            dropoff_address="Pamoja E2E Destination",
            # Set the required timestamp before mode: SQLAlchemy's
            # pickup_mode validator runs immediately on attribute assignment.
            pickup_time=pickup_time,
            pickup_mode="scheduled",
            request_received_at=now,
            passenger_count=1,
            base_price=Decimal("25.00"),
            subtotal=Decimal("25.00"),
            total_amount=Decimal("25.00"),
            final_price=Decimal("25.00"),
            currency=Currency.USD,
            payment_status=PaymentStatus.PENDING,
            payment_method="cash",
            status=BookingStatus.CONFIRMED.value,
            booking_metadata={
                "booking_mode": "scheduled",
                "e2e_fixture": "workspace_next_up_visual_test",
            },
        )
        db.session.add(booking)
        db.session.commit()
        print(
            "MOBILE_E2E_WORKSPACE_NEXT_RIDE_SEEDED: "
            f"{_WORKSPACE_NEXT_RIDE_REFERENCE}; pickup={pickup_time.isoformat()}",
            flush=True,
        )


def cleanup_workspace_next_ride(app) -> None:
    """Remove the synthetic next-up row before backend integrity checks."""
    _require_isolated_e2e_database()
    from app.extensions import db
    from app.identity.models.user import User
    from app.transport.models import Booking

    with app.app_context():
        user = User.query.filter_by(username=USERNAME, email=EMAIL).one_or_none()
        if user is None:
            raise RuntimeError("The synthetic User required to clean up the workspace fixture was not found.")
        rows = Booking.query.filter_by(
            user_id=user.id,
            booking_reference=_WORKSPACE_NEXT_RIDE_REFERENCE,
        ).all()
        for row in rows:
            db.session.delete(row)
        db.session.commit()
        print(
            "MOBILE_E2E_WORKSPACE_NEXT_RIDE_CLEANED: "
            f"removed={len(rows)} reference={_WORKSPACE_NEXT_RIDE_REFERENCE}",
            flush=True,
        )


_E2E_HEARTBEAT_INTERVAL_SECONDS = max(
    15, int(os.environ.get("AFCON360_E2E_HEARTBEAT_INTERVAL", "60"))
)
_E2E_HEARTBEAT_STOP = threading.Event()
_E2E_HEARTBEAT_THREAD: threading.Thread | None = None


def _synthetic_driver_location_heartbeat(app, driver_id: int) -> None:
    """Refresh only the disposable E2E driver's canonical GPS observation."""
    from app.transport.services.tracking_service import TrackingService

    while not _E2E_HEARTBEAT_STOP.wait(_E2E_HEARTBEAT_INTERVAL_SECONDS):
        try:
            with app.app_context():
                TrackingService.update_location(
                    "driver",
                    driver_id,
                    {"latitude": 0.3136, "longitude": 32.5811, "accuracy": 5.0},
                )
        except Exception:
            app.logger.exception(
                "MOBILE_E2E_HEARTBEAT_ERROR: synthetic Driver location refresh failed"
            )


def _stop_synthetic_driver_location_heartbeat() -> None:
    _E2E_HEARTBEAT_STOP.set()
    if _E2E_HEARTBEAT_THREAD and _E2E_HEARTBEAT_THREAD.is_alive():
        _E2E_HEARTBEAT_THREAD.join(timeout=5)


def _start_synthetic_driver_location_heartbeat(app) -> None:
    """Fail closed unless this is the isolated mobile E2E database."""
    global _E2E_HEARTBEAT_THREAD

    if not GEO_FIXTURES_ENABLED:
        return

    database_url = os.environ.get("DATABASE_URL", "")
    database_name = urlparse(database_url).path.rsplit("/", 1)[-1]
    if (
        os.environ.get("FLASK_ENV") != "testing"
        or database_name != "afcon360_mobile_e2e_test"
    ):
        raise RuntimeError(
            "Synthetic Driver heartbeat is restricted to the disposable "
            "afcon360_mobile_e2e_test database with FLASK_ENV=testing."
        )

    from app.identity.models.user import User
    from app.transport.models import DriverProfile
    from app.transport.services.tracking_service import TrackingService
    from app.transport.services.availability_service import available_candidates

    with app.app_context():
        driver_user = User.query.filter_by(username=f"{USERNAME}_driver").one_or_none()
        if driver_user is None:
            raise RuntimeError("The seeded synthetic E2E Driver account was not found.")

        driver = DriverProfile.query.filter_by(user_id=driver_user.id).one_or_none()
        if driver is None:
            raise RuntimeError("The seeded synthetic E2E Driver profile was not found.")

        driver_id = int(driver.id)
        pickup_location = {"latitude": 0.3136, "longitude": 32.5811}
        TrackingService.update_location(
            "driver",
            driver_id,
            {**pickup_location, "accuracy": 5.0},
        )

        # Validate fixture using the canonical availability query
        candidates = available_candidates(
            service_type="on_demand",
            passenger_count=1,
        )
        comfort_candidates = [c for c in candidates if c.get("vehicle_class") == "comfort"]
        if not comfort_candidates:
            raise AssertionError(
                "E2E fixture validation failed: the seeded synthetic Driver "
                "is not currently matchable for the Comfort class. "
                f"Total candidates: {len(candidates)}"
            )

        # Debug: log available candidates at startup
        print(f"MOBILE_E2E_DEBUG: available_candidates at startup: {len(candidates)} candidates", flush=True)
        for c in candidates:
            print(f"  driver_id={c['driver_id']} vehicle_class={c['vehicle_class']} location={c['current_location']} updated_at={c['location_updated_at']}", flush=True)

    _E2E_HEARTBEAT_STOP.clear()
    _E2E_HEARTBEAT_THREAD = threading.Thread(
        target=_synthetic_driver_location_heartbeat,
        args=(app, driver_id),
        daemon=True,
        name="afcon360-e2e-driver-location-heartbeat",
    )
    _E2E_HEARTBEAT_THREAD.start()
    atexit.register(_stop_synthetic_driver_location_heartbeat)
    print(
        "MOBILE_E2E_HEARTBEAT_STARTED: "
        f"driver_id={driver_id}, interval={_E2E_HEARTBEAT_INTERVAL_SECONDS}s",
        flush=True,
    )


def prebuild_checks(app) -> None:
    """Test mobile auth, protected reads and logout without an APK or emulator."""
    from app.auth.mobile_tokens import _load_json, _revoked_key, _token_key
    from app.auth.sessions import ServerSession
    from app.extensions import db, redis_client
    from app.identity.models.user import User, Session as DeviceSession

    evidence = {
        "result": "failed",
        "checks": {},
        "api_statuses": {},
        "production_backend_used": False,
        "money_moved": False,
        "bookings_created": False,
    }
    failures: list[str] = []

    def check(name: str, passed: bool, detail: str | None = None) -> None:
        evidence["checks"][name] = "PASS" if passed else "FAIL"
        if detail:
            evidence["checks"][name] += f" ({detail})"
        if not passed:
            failures.append(name)

    with app.app_context():
        user = User.query.filter_by(username=USERNAME, email=EMAIL).one_or_none()
        if user is None:
            raise AssertionError("The disposable synthetic E2E user was not seeded.")
        user_id = int(user.id)
        user_public_id = str(user.public_id)

    client = app.test_client()
    login_response = client.post(
        "/api/mobile/v1/auth/login",
        json={
            "identifier": USERNAME,
            "password": PASSWORD,
            "client": "user",
            "device_id": "afcon360-prebuild-user-device",
            "device_name": "AFCON360 pre-build integration test",
        },
    )
    login_payload = login_response.get_json(silent=True) or {}
    login_data = login_payload.get("data") if isinstance(login_payload, dict) else None
    access_token = login_data.get("access_token") if isinstance(login_data, dict) else None

    check(
        "native password login",
        login_response.status_code == 200 and bool(access_token),
        f"HTTP {login_response.status_code}; code={login_payload.get('code', 'none')}",
    )
    if not access_token:
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        (EVIDENCE / "prebuild-backend-report.json").write_text(
            json.dumps(evidence, indent=2) + "\n",
            encoding="utf-8",
        )
        raise AssertionError("Pre-build native login failed; APK build remains blocked.")

    headers = {"Authorization": f"Bearer {access_token}"}
    access_key = _token_key("access", access_token)
    with app.app_context():
        token_record = _load_json(redis_client.client.get(access_key))
        valid_record = bool(
            token_record
            and token_record.get("token_type") == "access"
            and token_record.get("session_id")
            and token_record.get("server_session_id")
        )
        check("Redis bearer record links both session authorities", valid_record)
        if not valid_record:
            raise AssertionError("The bearer token does not map to both session authorities.")

        device_session_id = str(token_record["session_id"])
        server_session_id = str(token_record["server_session_id"])
        device_session = DeviceSession.query.filter_by(
            session_id=device_session_id,
            user_id=user_id,
        ).one_or_none()
        server_session = ServerSession.query.filter_by(
            session_id=server_session_id,
            user_id=user_public_id,
        ).one_or_none()
        check(
            "device and server sessions active before logout",
            bool(
                device_session
                and device_session.revoked_at is None
                and server_session
                and not server_session.is_revoked
            ),
        )

    api_paths = [
        ("native identity", "/api/mobile/v1/auth/me"),
        ("Activity read", "/api/mobile/v1/activity"),
        ("Wallet balance read", "/api/mobile/v1/wallet"),
        ("Wallet transaction history", "/api/mobile/v1/wallet/transactions"),
        ("Wallet PIN status", "/api/mobile/v1/wallet/pin"),
        ("Accommodation discovery", "/api/mobile/v1/accommodation/properties"),
        ("Accommodation booking history", "/api/mobile/v1/accommodation/bookings"),
        ("Events discovery", "/api/mobile/v1/events"),
        ("Event registration history", "/api/mobile/v1/events/registrations"),
    ]
    for label, path in api_paths:
        response = client.get(path, headers=headers)
        evidence["api_statuses"][label] = response.status_code
        check(label, response.status_code == 200, f"HTTP {response.status_code}")

    inbox_response = client.get(
        "/api/mobile/v1/notifications?limit=30&offset=0",
        headers=headers,
    )
    inbox_payload = inbox_response.get_json(silent=True) or {}
    inbox_data = inbox_payload.get("data") if isinstance(inbox_payload, dict) else {}
    inbox_data = inbox_data if isinstance(inbox_data, dict) else {}
    inbox_items = inbox_data.get("items") if isinstance(inbox_data.get("items"), list) else []
    inbox_modules = {item.get("module") for item in inbox_items if isinstance(item, dict)}
    unread_by_module = inbox_data.get("unread_by_module")
    unread_by_module = unread_by_module if isinstance(unread_by_module, dict) else {}
    initial_unread_count = int(inbox_data.get("unread_count") or 0)
    initial_transport_unread = int(unread_by_module.get("transport") or 0)
    initial_events_unread = int(unread_by_module.get("events") or 0)
    evidence["api_statuses"]["User notification inbox"] = inbox_response.status_code
    check(
        "User notification inbox and module unread counts",
        inbox_response.status_code == 200
        and {"transport", "events"}.issubset(inbox_modules)
        and inbox_data.get("unread_count", 0) >= 2
        and unread_by_module.get("transport", 0) >= 1
        and unread_by_module.get("events", 0) >= 1,
        f"HTTP {inbox_response.status_code}; modules={sorted(str(value) for value in inbox_modules)}",
    )

    transport_unread_response = client.get(
        "/api/mobile/v1/notifications?limit=30&offset=0&module=transport&unread_only=true",
        headers=headers,
    )
    transport_unread_payload = transport_unread_response.get_json(silent=True) or {}
    transport_unread_data = transport_unread_payload.get("data") if isinstance(transport_unread_payload, dict) else {}
    transport_unread_data = transport_unread_data if isinstance(transport_unread_data, dict) else {}
    transport_unread_items = (
        transport_unread_data.get("items")
        if isinstance(transport_unread_data.get("items"), list)
        else []
    )
    evidence["api_statuses"]["User notification module and unread filter"] = transport_unread_response.status_code
    check(
        "User notification module and unread filters",
        transport_unread_response.status_code == 200
        and len(transport_unread_items) == 1
        and transport_unread_items[0].get("module") == "transport"
        and transport_unread_data.get("total") == 1,
        f"HTTP {transport_unread_response.status_code}; matching={len(transport_unread_items)}",
    )

    transport_reference = next(
        (
            item.get("notification_ref")
            for item in transport_unread_items
            if isinstance(item, dict) and item.get("notification_ref")
        ),
        None,
    )
    if transport_reference:
        single_read_response = client.post(
            f"/api/mobile/v1/notifications/{transport_reference}/read",
            headers=headers,
        )
        single_read_payload = single_read_response.get_json(silent=True) or {}
        single_read_data = single_read_payload.get("data") if isinstance(single_read_payload, dict) else {}
        single_read_data = single_read_data if isinstance(single_read_data, dict) else {}
        single_read_counts = single_read_data.get("unread_by_module")
        single_read_counts = single_read_counts if isinstance(single_read_counts, dict) else {}
        single_read_ok = (
            single_read_response.status_code == 200
            and single_read_data.get("unread_count") == initial_unread_count - 1
            and single_read_counts.get("transport", 0) == initial_transport_unread - 1
            and single_read_counts.get("events", 0) == initial_events_unread
        )
        evidence["api_statuses"]["User notification mark-one-read"] = single_read_response.status_code
        check(
            "User notification mark-one-read updates module unread counts",
            single_read_ok,
            f"HTTP {single_read_response.status_code}; unread={single_read_data.get('unread_count')}",
        )
    else:
        evidence["api_statuses"]["User notification mark-one-read"] = None
        check("User notification mark-one-read updates module unread counts", False, "no opaque transport reference returned")

    read_all_response = client.post(
        "/api/mobile/v1/notifications/read-all",
        headers=headers,
    )
    read_all_payload = read_all_response.get_json(silent=True) or {}
    read_all_data = read_all_payload.get("data") if isinstance(read_all_payload, dict) else {}
    read_all_data = read_all_data if isinstance(read_all_data, dict) else {}
    evidence["api_statuses"]["User notification mark-all-read"] = read_all_response.status_code
    check(
        "User notification mark-all-read",
        read_all_response.status_code == 200
        and read_all_data.get("marked") == initial_unread_count - 1
        and read_all_data.get("unread_count") == 0,
        f"HTTP {read_all_response.status_code}; marked={read_all_data.get('marked')}; unread={read_all_data.get('unread_count')}",
    )

    unread_after_response = client.get(
        "/api/mobile/v1/notifications?limit=30&offset=0&unread_only=true",
        headers=headers,
    )
    unread_after_payload = unread_after_response.get_json(silent=True) or {}
    unread_after_data = unread_after_payload.get("data") if isinstance(unread_after_payload, dict) else {}
    unread_after_data = unread_after_data if isinstance(unread_after_data, dict) else {}
    evidence["api_statuses"]["User notification empty unread inbox"] = unread_after_response.status_code
    check(
        "User notification unread inbox is empty after mark-all-read",
        unread_after_response.status_code == 200
        and unread_after_data.get("total") == 0
        and unread_after_data.get("unread_count") == 0,
        f"HTTP {unread_after_response.status_code}; remaining={unread_after_data.get('total')}",
    )

    logout_response = client.post("/api/mobile/v1/auth/logout", headers=headers)
    logout_payload = logout_response.get_json(silent=True) or {}
    logout_data = logout_payload.get("data") if isinstance(logout_payload, dict) else None
    check(
        "logout endpoint confirms device revocation",
        logout_response.status_code == 200
        and isinstance(logout_data, dict)
        and logout_data.get("revoked") is True,
        f"HTTP {logout_response.status_code}",
    )

    with app.app_context():
        revoked_device = DeviceSession.query.filter_by(
            session_id=device_session_id,
            user_id=user_id,
        ).one_or_none()
        revoked_server = ServerSession.query.filter_by(
            session_id=server_session_id,
            user_id=user_public_id,
        ).one_or_none()
        check(
            "exact device session revoked in PostgreSQL",
            bool(revoked_device and revoked_device.revoked_at is not None),
        )
        check(
            "exact server session revoked in PostgreSQL",
            bool(revoked_server and revoked_server.is_revoked),
        )
        check(
            "exact mobile session revoked in Redis",
            bool(redis_client.client.exists(_revoked_key(device_session_id))),
        )
        check(
            "logged-out access token deleted from Redis",
            not bool(redis_client.client.exists(access_key)),
        )

    after_logout = client.get("/api/mobile/v1/auth/me", headers=headers)
    check(
        "logged-out bearer token rejected",
        after_logout.status_code == 401,
        f"HTTP {after_logout.status_code}",
    )

    evidence["result"] = "failed" if failures else "passed"
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / "prebuild-backend-report.json").write_text(
        json.dumps(evidence, indent=2) + "\n",
        encoding="utf-8",
    )
    for name, result in evidence["checks"].items():
        print(f"{result}: {name}", flush=True)
    for name, status in evidence["api_statuses"].items():
        print(f"API {status}: {name}", flush=True)
    if failures:
        raise AssertionError("Pre-build backend checks failed: " + ", ".join(failures))
    print(
        "USER_PREBUILD_BACKEND_PASS: login, protected reads, exact PostgreSQL/Redis "
        "session revocation, and rejection of the logged-out bearer token.",
        flush=True,
    )


def assert_evidence(app) -> None:
    from app.auth.sessions import ServerSession
    from app.auth.mobile_tokens import _revoked_key
    from app.extensions import db, redis_client
    from app.identity.models.user import User, Session as DeviceSession

    if not REQUEST_LOG.is_file():
        raise AssertionError("The Android app did not reach the disposable backend; request audit is missing.")

    records = []
    for line in REQUEST_LOG.read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if len(parts) == 4:
            status, method, path, timestamp = parts
            records.append((int(status), method, path, float(timestamp)))

    def count_ok(method: str, path: str) -> int:
        return sum(
            status == 200 and actual_method == method and actual_path == path
            for status, actual_method, actual_path, _ in records
        )

    def attempted(method: str, path: str) -> bool:
        return any(
            actual_method == method and actual_path == path
            for _, actual_method, actual_path, _ in records
        )

    progress = {"completed_stages": []}
    progress_path = EVIDENCE / "journey-progress.json"
    if progress_path.is_file():
        try:
            progress = json.loads(progress_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            progress = {"completed_stages": []}
    stages = set(progress.get("completed_stages", []))
    restore_started = "session_restore_started" in stages
    stage_timestamps = progress.get("stage_timestamps", {})
    restore_started_at = (
        float(stage_timestamps.get("session_restore_started"))
        if isinstance(stage_timestamps, dict) and stage_timestamps.get("session_restore_started") is not None
        else None
    )
    activity_started = "activity_navigation_started" in stages
    wallet_started = "wallet_navigation_started" in stages
    logout_started = "logout_started" in stages or attempted(
        "POST", "/api/mobile/v1/auth/logout"
    )
    logout_succeeded = count_ok("POST", "/api/mobile/v1/auth/logout") >= 1

    def read_evidence_file(name: str) -> dict:
        path = EVIDENCE / name
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return {}
        return value if isinstance(value, dict) else {}

    route_quote = read_evidence_file("ride-route-quote.json")
    payment_options = read_evidence_file("ride-payment-options.json")
    ride_submission = read_evidence_file("ride-request.json")

    progress = {"completed_stages": []}
    progress_path = EVIDENCE / "journey-progress.json"
    if progress_path.is_file():
        try:
            progress = json.loads(progress_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            progress = {"completed_stages": []}
    stages = set(progress.get("completed_stages", []))
    restore_started = "session_restore_started" in stages
    stage_timestamps = progress.get("stage_timestamps", {})
    restore_started_at = (
        float(stage_timestamps.get("session_restore_started"))
        if isinstance(stage_timestamps, dict) and stage_timestamps.get("session_restore_started") is not None
        else None
    )
    activity_started = "activity_navigation_started" in stages
    wallet_started = "wallet_navigation_started" in stages
    logout_started = "logout_started" in stages or attempted(
        "POST", "/api/mobile/v1/auth/logout"
    )
    logout_succeeded = count_ok("POST", "/api/mobile/v1/auth/logout") >= 1
    ride_expected = "native_ride_route_request_started" in stages
    ride_request_succeeded = any(
        status in (200, 201)
        and method == "POST"
        and path == "/api/mobile/v1/transport/ride-requests"
        for status, method, path, _ in records
    )
    quote_geometry = route_quote.get("route_geometry")
    quote_options = route_quote.get("options")
    quote_is_road_network = (
        count_ok("POST", "/api/mobile/v1/transport/ride-options") >= 1
        and route_quote.get("distance_basis") == "road_network"
        and isinstance(route_quote.get("distance_km"), (int, float))
        and route_quote.get("distance_km", 0) > 0
        and isinstance(route_quote.get("duration_s"), (int, float))
        and route_quote.get("duration_s", 0) > 0
        and bool(route_quote.get("route_identity"))
        and isinstance(route_quote.get("route_provider"), str)
        and bool(route_quote.get("route_provider"))
        and isinstance(quote_geometry, list) and len(quote_geometry) >= 2
        and isinstance(quote_options, list) and bool(quote_options)
    )
    cash_ready = any(
        isinstance(method, dict)
        and method.get("code") == "cash"
        and method.get("status") == "ready"
        for method in payment_options.get("methods", [])
    )
    ride_request_succeeded = any(
        status in (200, 201)
        and method == "POST"
        and path == "/api/mobile/v1/transport/ride-requests"
        for status, method, path, _ in records
    )
    quote_geometry = route_quote.get("route_geometry")
    quote_options = route_quote.get("options")
    quote_is_road_network = (
        count_ok("POST", "/api/mobile/v1/transport/ride-options") >= 1
        and route_quote.get("distance_basis") == "road_network"
        and isinstance(route_quote.get("distance_km"), (int, float))
        and route_quote.get("distance_km", 0) > 0
        and isinstance(route_quote.get("duration_s"), (int, float))
        and route_quote.get("duration_s", 0) > 0
        and bool(route_quote.get("route_identity"))
        and isinstance(route_quote.get("route_provider"), str)
        and bool(route_quote.get("route_provider"))
        and isinstance(quote_geometry, list) and len(quote_geometry) >= 2
        and isinstance(quote_options, list) and bool(quote_options)
    )
    cash_ready = any(
        isinstance(method, dict)
        and method.get("code") == "cash"
        and method.get("status") == "ready"
        for method in payment_options.get("methods", [])
    )
    ride_request_succeeded = any(
        status in (200, 201)
        and method == "POST"
        and path == "/api/mobile/v1/transport/ride-requests"
        for status, method, path, _ in records
    )
    quote_geometry = route_quote.get("route_geometry")
    quote_options = route_quote.get("options")
    quote_is_road_network = (
        count_ok("POST", "/api/mobile/v1/transport/ride-options") >= 1
        and route_quote.get("distance_basis") == "road_network"
        and isinstance(route_quote.get("distance_km"), (int, float))
        and route_quote.get("distance_km", 0) > 0
        and isinstance(route_quote.get("duration_s"), (int, float))
        and route_quote.get("duration_s", 0) > 0
        and bool(route_quote.get("route_identity"))
        and isinstance(route_quote.get("route_provider"), str)
        and bool(route_quote.get("route_provider"))
        and isinstance(quote_geometry, list) and len(quote_geometry) >= 2
        and isinstance(quote_options, list) and bool(quote_options)
    )
    cash_ready = any(
        isinstance(method, dict)
        and method.get("code") == "cash"
        and method.get("status") == "ready"
        for method in payment_options.get("methods", [])
    )
    checks = {
        "successful password login": "PASS" if count_ok("POST", "/api/mobile/v1/auth/login") >= 1 else "FAIL",
        "identity endpoint after initial login": "PASS" if count_ok("GET", "/api/mobile/v1/auth/me") >= 1 else "FAIL",
        "identity endpoint after app relaunch": (
            (
                "PASS"
                if restore_started_at is not None and any(
                    status == 200
                    and method == "GET"
                    and path == "/api/mobile/v1/auth/me"
                    and timestamp >= restore_started_at
                    for status, method, path, timestamp in records
                )
                else "FAIL"
            )
            if restore_started else "NOT_EXERCISED"
        ),
        "protected Activity read": (
            "PASS" if count_ok("GET", "/api/mobile/v1/activity") >= 1
            else "FAIL" if activity_started else "NOT_EXERCISED"
        ),
        "Wallet balance read": (
            "PASS" if count_ok("GET", "/api/mobile/v1/wallet") >= 1
            else "FAIL" if wallet_started else "NOT_EXERCISED"
        ),
        "Wallet transaction-history read": (
            "PASS" if count_ok("GET", "/api/mobile/v1/wallet/transactions") >= 1
            else "FAIL" if wallet_started else "NOT_EXERCISED"
        ),
        "Wallet PIN-status read": (
            "PASS" if count_ok("GET", "/api/mobile/v1/wallet/pin") >= 1
            else "FAIL" if wallet_started else "NOT_EXERCISED"
        ),
        "server-side logout": (
            ("PASS" if logout_succeeded else "FAIL")
            if logout_started else "NOT_EXERCISED"
        ),
        "native Rider road-network fare quote": (
            "PASS" if quote_is_road_network
            else "FAIL" if ride_expected else "NOT_EXERCISED"
        ),
        "native Rider Wallet payment options include ready cash": (
            "PASS" if cash_ready
            else "FAIL" if ride_expected else "NOT_EXERCISED"
        ),
        "native Rider submitted a public ride-request reference": (
            "PASS" if (
                ride_request_succeeded
                and bool(ride_submission.get("request_reference"))
            )
            else "FAIL" if ride_expected else "NOT_EXERCISED"
        ),
    }

    route_persistence = {}
    payment_obligation = {}
    booking_count = None
    ride_request_created = False
    with app.app_context():
        user = User.query.filter_by(username=USERNAME, email=EMAIL).one_or_none()
        if user is None:
            raise AssertionError("The synthetic E2E user disappeared from the disposable database.")

        if ride_expected:
            from app.transport.models import Booking, RideRequest
            from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

            request_reference = str(ride_submission.get("request_reference") or "")
            saved_request = (
                RideRequest.query.filter_by(
                    public_id=request_reference,
                    user_id=user.id,
                    is_deleted=False,
                ).one_or_none()
                if request_reference else None
            )
            ride_request_created = saved_request is not None
            metadata = dict(saved_request.request_metadata or {}) if saved_request else {}
            stored_identity = str(metadata.get("route_identity") or "")
            quoted_identity = str(route_quote.get("route_identity") or "")
            try:
                stored_distance = float(metadata.get("distance_km"))
                quoted_distance = float(route_quote.get("distance_km"))
                distance_matches = math.isclose(
                    stored_distance, quoted_distance, rel_tol=0, abs_tol=0.000001
                )
            except (TypeError, ValueError):
                distance_matches = False
            route_persistence = {
                "request_reference_found_for_synthetic_user": ride_request_created,
                "distance_basis": metadata.get("distance_basis"),
                "route_provider": metadata.get("route_provider"),
                "route_identity_matches_quote": bool(
                    quoted_identity and stored_identity == quoted_identity
                ),
                "distance_km_matches_quote": distance_matches,
                "route_geometry_polyline_present": bool(
                    metadata.get("route_geometry_polyline")
                ),
            }
            checks["Rider request persisted in PostgreSQL for the signed-in user"] = (
                "PASS" if ride_request_created else "FAIL"
            )
            checks["persisted request uses the exact quoted route identity"] = (
                "PASS" if (
                    ride_request_created
                    and metadata.get("distance_basis") == "road_network"
                    and stored_identity
                    and stored_identity == quoted_identity
                    and distance_matches
                    and metadata.get("route_provider") == route_quote.get("route_provider")
                    and bool(metadata.get("route_geometry_polyline"))
                ) else "FAIL"
            )

            booking_count = Booking.query.filter_by(
                user_id=user.id, is_deleted=False
            ).count()
            checks["request-first confirmation does not create a Booking before driver acceptance"] = (
                "PASS" if booking_count == 0 else "FAIL"
            )

            invoice = (
                MarketplaceInvoiceService.find_invoice(
                    "transport", request_reference
                )
                if saved_request else None
            )
            payment_obligation = {
                "found": invoice is not None,
                "payment_method": getattr(invoice, "payment_method", None),
                "settlement_timing": getattr(invoice, "settlement_timing", None),
                "status": getattr(invoice, "status", None),
                "transaction_id_present": bool(getattr(invoice, "transaction_id", None)),
            }
            checks["cash ride creates only a pending Wallet invoice, with no transaction"] = (
                "PASS" if (
                    invoice is not None
                    and invoice.payment_method == "cash"
                    and invoice.settlement_timing == "pay_on_completion"
                    and invoice.status == "pending"
                    and invoice.transaction_id is None
                ) else "FAIL"
            )
        else:
            for name in (
                "Rider request persisted in PostgreSQL for the signed-in user",
                "persisted request uses the exact quoted route identity",
                "request-first confirmation does not create a Booking before driver acceptance",
                "cash ride creates only a pending Wallet invoice, with no transaction",
            ):
                checks[name] = "NOT_EXERCISED"

        if logout_succeeded:
            try:
                target = json.loads(LOGOUT_TARGET.read_text(encoding="utf-8"))
            except (OSError, ValueError, TypeError):
                target = {}
            target_device_id = str(target.get("session_id") or "")
            target_server_id = str(target.get("server_session_id") or "")
            target_user_id = str(target.get("user_public_id") or "")
            target_access_hash = str(target.get("access_token_hash") or "")
            target_matches_user = target_user_id == str(user.public_id)
            device_session = (
                DeviceSession.query.filter_by(
                    session_id=target_device_id,
                    user_id=user.id,
                ).one_or_none()
                if target_device_id and target_matches_user else None
            )
            server_session = (
                ServerSession.query.filter_by(
                    session_id=target_server_id,
                    user_id=str(user.public_id),
                ).one_or_none()
                if target_server_id and target_matches_user else None
            )
            checks["logout target correlated to synthetic user"] = (
                "PASS" if target_device_id and target_server_id and target_matches_user else "FAIL"
            )
            checks["server session revoked on logout"] = (
                "PASS" if server_session and server_session.is_revoked else "FAIL"
            )
            checks["device session revoked on logout"] = (
                "PASS" if device_session and device_session.revoked_at is not None else "FAIL"
            )
            checks["Redis mobile session revoked on logout"] = (
                "PASS" if target_device_id and bool(
                    redis_client.client.exists(_revoked_key(target_device_id))
                ) else "FAIL"
            )
            access_key = (
                f"afcon360:mobile:access:{target_access_hash}"
                if target_access_hash else ""
            )
            checks["exact logged-out access token removed from Redis"] = (
                "PASS" if access_key and not redis_client.client.exists(access_key) else "FAIL"
            )
        else:
            checks["server session revoked on logout"] = "NOT_EXERCISED"
            checks["device session revoked on logout"] = "NOT_EXERCISED"
            checks["Redis mobile session revoked on logout"] = "NOT_EXERCISED"
            checks["exact logged-out access token removed from Redis"] = "NOT_EXERCISED"

        service_api_requests = {}
        for name, method, path, required_stage in (
            ("Accommodation property discovery", "GET", "/api/mobile/v1/accommodation/properties", "stays_screen"),
            ("Accommodation booking history", "GET", "/api/mobile/v1/accommodation/bookings", "stays_screen"),
            ("Events discovery", "GET", "/api/mobile/v1/events", "events_screen"),
            ("Event registration history", "GET", "/api/mobile/v1/events/registrations", "events_screen"),
        ):
            statuses = [
                status for status, actual_method, actual_path, _ in records
                if actual_method == method and actual_path == path
            ]
            service_api_requests[name] = statuses or ["not-requested"]
            if statuses:
                checks[f"native service API: {name}"] = (
                    "PASS"
                    if authenticated_request_sequence_succeeded(records, method, path)
                    else "FAIL"
                )
            elif required_stage in stages:
                checks[f"native service API: {name}"] = "FAIL"
            else:
                checks[f"native service API: {name}"] = "NOT_EXERCISED"

        db.session.rollback()

    result = (
        "failed" if "FAIL" in checks.values()
        else "incomplete" if "NOT_EXERCISED" in checks.values()
        else "passed"
    )
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    report = {
        "result": result,
        "synthetic_user": USERNAME,
        "checks": checks,
        "journey_progress": progress,
        "native_service_api_requests": service_api_requests,
        "ride_route_quote": route_quote,
        "ride_payment_options": payment_options,
        "ride_request": {
            "request_reference": ride_submission.get("request_reference"),
            "status": ride_submission.get("status"),
            "persisted": ride_request_created,
        },
        "route_persistence": route_persistence,
        "wallet_payment_obligation": payment_obligation,
        "ride_requests_created": ride_request_created,
        "bookings_created": bool(booking_count) if booking_count is not None else False,
        "money_moved": bool(payment_obligation.get("transaction_id_present")),
        "backend_request_audit": [
            {"status": status, "method": method, "path": path, "timestamp": timestamp}
            for status, method, path, timestamp in records
        ],
        "production_backend_used": False,
        "money_moved": False,
        "bookings_created": False,
    }
    (EVIDENCE / "backend-e2e-report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )

    for label, status in checks.items():
        print(f"{status}: {label}", flush=True)

    for label, statuses in service_api_requests.items():
        status = checks[f"native service API: {label}"]
        print(f"{status}: {label}: {statuses}", flush=True)

    failures = [label for label, status in checks.items() if status == "FAIL"]
    if failures:
        raise AssertionError("Backend checks that were actually exercised failed: " + ", ".join(failures))


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else "serve"
    if GEO_FIXTURES_ENABLED and command in {"serve", "seed", "prebuild", "assert", "seed-workspace-next-ride", "cleanup-workspace-next-ride"}:
        # These provider overrides exist only in the disposable E2E process.
        os.environ["GEO_PHOTON_URL"] = GEO_FIXTURE_URL
        os.environ["GEO_PHOTON_ENABLED"] = "true"
        os.environ["GEO_VALHALLA_URL"] = GEO_FIXTURE_URL
        os.environ["GEO_VALHALLA_ENABLED"] = "true"
    app = build_app()

    if command == "seed":
        seed_user(app)
    elif command == "serve":
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        if REQUEST_LOG.exists():
            REQUEST_LOG.unlink()
        if LOGOUT_TARGET.exists():
            LOGOUT_TARGET.unlink()
        for evidence_name in (
            "ride-route-quote.json",
            "ride-payment-options.json",
            "ride-request.json",
        ):
            evidence_path = EVIDENCE / evidence_name
            if evidence_path.exists():
                evidence_path.unlink()
        fixture_server = start_geo_fixture_server() if GEO_FIXTURES_ENABLED else None
        _start_synthetic_driver_location_heartbeat(app)
        print("MOBILE_E2E_BACKEND_STARTING on 0.0.0.0:5000", flush=True)
        try:
            app.run(host="0.0.0.0", port=5000, debug=False, use_reloader=False, threaded=True)
        finally:
            _stop_synthetic_driver_location_heartbeat()
            if fixture_server is not None:
                fixture_server.shutdown()
    elif command == "prebuild":
        if REQUEST_LOG.exists():
            REQUEST_LOG.unlink()
        if LOGOUT_TARGET.exists():
            LOGOUT_TARGET.unlink()
        prebuild_checks(app)
    elif command == "seed-workspace-next-ride":
        seed_workspace_next_ride(app)
    elif command == "cleanup-workspace-next-ride":
        cleanup_workspace_next_ride(app)
    elif command == "assert":
        assert_evidence(app)
    else:
        raise SystemExit("Usage: mobile-user-e2e-backend.py [seed|seed-workspace-next-ride|cleanup-workspace-next-ride|prebuild|serve|assert]")


if __name__ == "__main__":
    main()