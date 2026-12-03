#!/usr/bin/env python3
"""Test-only AFCON360 backend for disposable Android end-to-end CI.

This script uses only the workflow's ephemeral PostgreSQL and Redis services.
It never targets the public AFCON360 deployment.
"""
from __future__ import annotations

import json
import os
import sys
import time
import threading
import atexit
from pathlib import Path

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


def build_app():
    from app import create_app
    from app.config import TestingConfig
    from flask import g, request

    app = create_app(config_object=TestingConfig)
    app.config.update(
        TESTING=False, DEBUG=False, WTF_CSRF_ENABLED=False, RATELIMIT_ENABLED=False,
        SERVER_NAME=None, PREFERRED_URL_SCHEME="http", SESSION_TYPE="simple",
    )

    @app.after_request
    def record_e2e_request(response):
        # Record method/path/status only. Never record credentials, bodies,
        # cookies, bearer tokens, query-string values, or personal data.
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        with REQUEST_LOG.open("a", encoding="utf-8") as handle:
            handle.write(
                f"{response.status_code}\t{request.method}\t{request.path}\t{time.time():.6f}\n"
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
    from app.identity.models.user import User

    with app.app_context():
        existing = User.query.filter(
            (User.username == USERNAME) | (User.email == EMAIL)
        ).first()
        if existing is not None:
            raise RuntimeError("The disposable CI database unexpectedly already contains the E2E user.")

        user = User(
            username=USERNAME, email=EMAIL, is_verified=True, email_verified=True,
            is_active=True, is_deleted=False, mfa_enabled=False,
        )
        user.set_password(PASSWORD)
        db.session.add(user)
        db.session.commit()
        print("MOBILE_E2E_SYNTHETIC_USER_SEEDED", flush=True)


def seed_driver(app) -> None:
    """Seed a synthetic driver, vehicle, and initial location for E2E supply."""
    from datetime import datetime, timedelta, timezone
    from app.extensions import db
    from app.identity.models.user import User
    from app.profile.models import UserProfile
    from app.transport.models import (
        ComplianceStatus,
        DriverProfile,
        DriverVehicleHistory,
        Vehicle,
        VehicleClass,
        VerificationTier,
    )
    from app.transport.services.tracking_service import TrackingService
    from app.transport.services.go_live_service import can_go_live
    from app.identity.individuals.individual_verification import IndividualVerification

    with app.app_context():
        # 1. Driver User - create or reuse (matched by fixed email)
        user = User.query.filter_by(email=DRIVER_EMAIL).first()
        if user is None:
            clash = User.query.filter_by(username=DRIVER_USERNAME).first()
            if clash is not None:
                raise RuntimeError(f"username {DRIVER_USERNAME} already belongs to another user")
            user = User(username=DRIVER_USERNAME, email=DRIVER_EMAIL, phone=DRIVER_PHONE)
            db.session.add(user)
        else:
            taken = User.query.filter_by(username=DRIVER_USERNAME).first()
            if taken is not None and taken.id != user.id:
                raise RuntimeError(f"username {DRIVER_USERNAME} already belongs to another user")
            user.username = DRIVER_USERNAME
        user.set_password(DRIVER_PASSWORD)
        user.is_active = True
        user.is_verified = True
        user.email_verified = True
        user.email_verified_at = user.email_verified_at or datetime.now(timezone.utc)
        user.phone_verified = True
        user.phone_verified_at = datetime.now(timezone.utc)
        user.failed_logins = 0
        user.locked_until = None
        user.is_deleted = False
        user.deleted_at = None

        # 1b. UserProfile
        user_profile = UserProfile.query.filter_by(user_id=user.public_id).first()
        if user_profile is None:
            db.session.add(UserProfile(
                user_id=user.public_id,
                full_name="E2E Test Driver",
                display_name="E2E Test Driver",
                verification_status="verified",
                profile_completed=True,
            ))
        else:
            user_profile.full_name = "E2E Test Driver"
            user_profile.display_name = "E2E Test Driver"
            user_profile.verification_status = "verified"
            user_profile.profile_completed = True
            db.session.add(user_profile)

        # 2. DriverProfile - create or reuse; force the pilot-ready state.
        now = datetime.now(timezone.utc)
        profile = DriverProfile.query.filter_by(user_id=user.id).first()
        if profile is None:
            taken = DriverProfile.query.filter_by(driver_code=DRIVER_CODE).first()
            if taken is not None:
                raise RuntimeError(f"driver code {DRIVER_CODE} already belongs to another profile")
            profile = DriverProfile(user_id=user.id, driver_code=DRIVER_CODE)
            db.session.add(profile)
            db.session.flush()
        if not profile.driver_code:
            profile.driver_code = DRIVER_CODE
        profile.compliance_status = ComplianceStatus.APPROVED
        profile.verification_tier = VerificationTier.PLATFORM_VERIFIED
        profile.license_number = "E2E-TEST-DL-001"
        profile.license_expiry = now + timedelta(days=365)
        profile.license_verified = True
        profile.license_verified_at = now
        profile.police_clearance_verified = True
        profile.police_clearance_date = now
        profile.is_online = True
        profile.is_available = True
        profile.is_deleted = False
        profile.languages_spoken = ["en"]
        profile.operational_zones = ["general"]
        profile.preferred_zones = []
        profile.vehicle_classes = ["economy", "comfort"]
        profile.service_types = ["on_demand"]
        profile.max_passenger_capacity = 4
        profile.max_luggage_capacity = 2
        profile.commission_rate = 15.00

        # 3. KYC - IndividualVerification
        kyc_scope = {
            "identity": True,
            "address": True,
            "national_id": True,
            "biometric": True,
        }
        verification = (
            IndividualVerification.query
            .filter_by(user_id=user.id)
            .order_by(IndividualVerification.requested_at.desc())
            .first()
        )
        if verification is None:
            db.session.add(IndividualVerification(
                user_id=user.id,
                status="verified",
                scope=dict(kyc_scope),
            ))
        else:
            merged = dict(verification.scope or {})
            merged.update(kyc_scope)
            verification.scope = merged
            verification.status = "verified"
            db.session.add(verification)

        # 4. Vehicle - find by fixed plate; create only when absent.
        vehicle = Vehicle.query.filter_by(license_plate=VEHICLE_PLATE).first()
        if vehicle is None:
            vehicle = Vehicle(
                owner_type="driver",
                owner_id=profile.id,
                license_plate=VEHICLE_PLATE,
                make="Toyota",
                model="Corolla",
                year=2022,
                vehicle_type="sedan",
                vehicle_class=VehicleClass.COMFORT,
                passenger_capacity=4,
                status="active",
                is_available=True,
            )
            db.session.add(vehicle)
            db.session.flush()
        else:
            if (vehicle.owner_type != "driver" or vehicle.owner_id != profile.id):
                raise RuntimeError(f"vehicle {VEHICLE_PLATE} exists but is not owned by the test driver")
            vehicle.status = "active"
            vehicle.is_available = True
            vehicle.is_deleted = False

        # 5. Active driver-vehicle history link.
        active_link = DriverVehicleHistory.query.filter_by(vehicle_id=vehicle.id, ended_at=None).first()
        if active_link is None:
            db.session.add(DriverVehicleHistory(
                driver_id=profile.id,
                vehicle_id=vehicle.id,
                started_at=now,
                ended_at=None,
                assignment_reason="shift_start",
            ))
        elif active_link.driver_id != profile.id:
            raise RuntimeError(f"vehicle {VEHICLE_PLATE} already has an active assignment to another driver")

        db.session.commit()

        # 6. Verify every required can_go_live gate on committed state.
        db.session.expire_all()
        fresh = db.session.get(DriverProfile, profile.id)
        checklist = can_go_live(fresh)
        if not checklist.ready:
            for check in checklist.checks:
                if not check.ok:
                    print(f"FAIL {check.key}: {check.label} - {check.hint or 'not met'}", flush=True)
            raise RuntimeError("Synthetic driver failed can_go_live checks")

        # 7. Seed initial location for the driver
        TrackingService.update_location(
            "driver",
            profile.id,
            {"latitude": SYNTHETIC_PICKUP_LAT, "longitude": SYNTHETIC_PICKUP_LNG, "accuracy": 5.0},
        )
        print(f"MOBILE_E2E_SYNTHETIC_DRIVER_SEEDED driver_id={profile.id} vehicle_id={vehicle.id}", flush=True)
        return profile.id, vehicle.id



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
    }

    with app.app_context():
        user = User.query.filter_by(username=USERNAME, email=EMAIL).one_or_none()
        if user is None:
            raise AssertionError("The synthetic E2E user disappeared from the disposable database.")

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
                    "PASS" if all(status == 200 for status in statuses) else "FAIL"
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

# Global heartbeat state
_heartbeat_thread: threading.Thread | None = None
_heartbeat_stop = threading.Event()
_heartbeat_driver_id: int | None = None


def _location_heartbeat(app, driver_id: int) -> None:
    """Background thread that refreshes the synthetic driver's location every HEARTBEAT_INTERVAL seconds."""
    from app.transport.services.tracking_service import TrackingService
    while not _heartbeat_stop.is_set():
        time.sleep(HEARTBEAT_INTERVAL)
        if _heartbeat_stop.is_set():
            break
        try:
            with app.app_context():
                TrackingService.update_location(
                    "driver",
                    driver_id,
                    {"latitude": SYNTHETIC_PICKUP_LAT, "longitude": SYNTHETIC_PICKUP_LNG, "accuracy": 5.0},
                )
                print(f"MOBILE_E2E_HEARTBEAT: driver_id={driver_id} location refreshed", flush=True)
        except Exception as e:
            print(f"MOBILE_E2E_HEARTBEAT_ERROR: driver_id={driver_id} error={e}", flush=True)


def _validate_fixture(app) -> None:
    """Validate that the synthetic driver is actually matchable for the synthetic trip."""
    from app.transport.services.matching_service import MatchingService

    with app.app_context():
        # Call the internal matching method to verify the comfort class is matchable
        # Use the synthetic pickup coordinates
        pickup_location = {"latitude": SYNTHETIC_PICKUP_LAT, "longitude": SYNTHETIC_PICKUP_LNG}
        
        candidates_by_class = MatchingService.matchable_candidates_by_class_for_trip(
            pickup_location=pickup_location,
            service_type="on_demand",
            passenger_count=1,
        )
        
        comfort_candidates = candidates_by_class.get("comfort", [])
        
        if not comfort_candidates:
            raise AssertionError(
                "FIXTURE VALIDATION FAILED: No matchable candidates for comfort class "
                f"at pickup=({SYNTHETIC_PICKUP_LAT}, {SYNTHETIC_PICKUP_LNG}). "
                "The synthetic driver/vehicle is not available for matching. "
                f"Available classes: {list(candidates_by_class.keys())}"
            )
        
        print(f"MOBILE_E2E_FIXTURE_VALIDATED: {len(comfort_candidates)} matchable comfort candidate(s) found", flush=True)


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else "serve"
    app = build_app()

    if command == "seed":
        seed_user(app)
    elif command == "seed_driver":
        seed_driver(app)
    elif command == "serve":
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        if REQUEST_LOG.exists():
            REQUEST_LOG.unlink()
        if LOGOUT_TARGET.exists():
            LOGOUT_TARGET.unlink()
        
        # Seed driver and vehicle first
        driver_id, vehicle_id = seed_driver(app)
        
        # Validate fixture
        _validate_fixture(app)
        
        # Debug: log available candidates at startup
        with app.app_context():
            from app.transport.services.availability_service import available_candidates
            candidates = available_candidates(service_type="on_demand", passenger_count=1)
            print(f"MOBILE_E2E_DEBUG: available_candidates at startup: {len(candidates)} candidates", flush=True)
            for c in candidates:
                print(f"  driver_id={c['driver_id']} vehicle_class={c['vehicle_class']} location={c['current_location']} updated_at={c['location_updated_at']}", flush=True)
        
        # Start location heartbeat
        global _heartbeat_thread, _heartbeat_driver_id
        _heartbeat_driver_id = driver_id
        _heartbeat_stop.clear()
        _heartbeat_thread = threading.Thread(
            target=_location_heartbeat,
            args=(app, driver_id),
            daemon=True,
            name="e2e-location-heartbeat",
        )
        _heartbeat_thread.start()
        print(f"MOBILE_E2E_HEARTBEAT_STARTED: driver_id={driver_id} interval={HEARTBEAT_INTERVAL}s", flush=True)
        
        # Register cleanup
        def _cleanup():
            _heartbeat_stop.set()
            if _heartbeat_thread and _heartbeat_thread.is_alive():
                _heartbeat_thread.join(timeout=5)
            print("MOBILE_E2E_HEARTBEAT_STOPPED", flush=True)
        atexit.register(_cleanup)
        
        print("MOBILE_E2E_BACKEND_STARTING on 0.0.0.0:5000", flush=True)
        app.run(host="0.0.0.0", port=5000, debug=False, use_reloader=False, threaded=True)
    elif command == "prebuild":
        if REQUEST_LOG.exists():
            REQUEST_LOG.unlink()
        if LOGOUT_TARGET.exists():
            LOGOUT_TARGET.unlink()
        prebuild_checks(app)
    elif command == "assert":
        assert_evidence(app)
    else:
        raise SystemExit("Usage: mobile-user-e2e-backend.py [seed|seed_driver|prebuild|serve|assert]")


if __name__ == "__main__":
    main()
