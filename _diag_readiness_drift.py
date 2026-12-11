"""DEVELOPMENT-ONLY - DO NOT SHIP IN PRODUCTION.

Diagnostic for verify_transport_review.py READINESS_DRIFT. Re-runs the same
8192-row matrix and reports, for each mismatch, which required gate the real
can_go_live() failed. Read-only: touches no database rows.
"""
import itertools
import os
import sys
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("FLASK_ENV", "testing")
os.environ.setdefault("APP_ENV", "local")

from app import create_app

app = create_app()

NOW = datetime.now(timezone.utc)
FUTURE = NOW + timedelta(days=365)
PAST = NOW - timedelta(days=365)

AXIS = (
    "profile_ok", "blocked_ok", "approved_ok", "kyc_ok", "tier_ok",
    "licence_present", "licence_not_expired", "license_verified",
    "requires_vehicle", "vehicle_assigned", "docs_ok",
    "override_active", "setting_on",
)


def legacy_ready(*, profile_ok, blocked_ok, approved_ok, kyc_ok, tier_ok,
                 licence_present, licence_not_expired, license_verified,
                 requires_vehicle, vehicle_assigned, docs_ok,
                 override_active, setting_on):
    if not profile_ok or not blocked_ok:
        return False
    if override_active:
        if not tier_ok or not license_verified:
            return False
        if setting_on and requires_vehicle:
            if not vehicle_assigned or not docs_ok:
                return False
        return True
    if not (kyc_ok and approved_ok and tier_ok):
        return False
    if not (licence_present and licence_not_expired and license_verified):
        return False
    if requires_vehicle:
        if not vehicle_assigned:
            return False
        if setting_on and not docs_ok:
            return False
    return True


def make_driver(d):
    vehicle = None
    if d["vehicle_assigned"]:
        vehicle = SimpleNamespace(
            id=1, license_plate="UBQ-001",
            status="active" if d["docs_ok"] else "pending",
            insurance_verified=d["docs_ok"],
            insurance_expiry=FUTURE if d["docs_ok"] else PAST,
            roadworthiness_expiry=FUTURE if d["docs_ok"] else PAST,
        )
    return SimpleNamespace(
        id=1, is_deleted=not d["profile_ok"], user_id=1,
        driver_code="DRV0001",
        driver_metadata={"admin_online_override": {"enabled": True}}
        if d["override_active"] else {},
        compliance_status="suspended" if not d["blocked_ok"]
        else ("approved" if d["approved_ok"] else "pending_review"),
        verification_tier="platform_verified" if d["tier_ok"] else "pending",
        license_number="L1234567" if d["licence_present"] else None,
        license_expiry=FUTURE if d["licence_not_expired"] else PAST,
        license_verified=d["license_verified"],
        current_vehicle=vehicle,
        service_types=["on_demand"] if d["requires_vehicle"] else ["city_tour"],
    )


from app.transport.services import go_live_service  # noqa: E402


def merged_ready(combo):
    import app.auth.kyc_compliance as kyc_mod
    import app.transport.models as models_mod

    kyc_backup = kyc_mod.driver_go_live_kyc_qualified
    setting_backup = models_mod.get_setting

    kyc_mod.driver_go_live_kyc_qualified = lambda _uid: combo["kyc_ok"]

    def fake_get_setting(key, default=None):
        if key == "require_vehicle_verification_for_go_live":
            return combo["setting_on"]
        return setting_backup(key, default)

    models_mod.get_setting = fake_get_setting
    try:
        return go_live_service.can_go_live(make_driver(combo))
    finally:
        kyc_mod.driver_go_live_kyc_qualified = kyc_backup
        models_mod.get_setting = setting_backup


with app.app_context():
    mismatches = []
    for values in itertools.product([False, True], repeat=len(AXIS)):
        combo = dict(zip(AXIS, values))
        checklist = merged_ready(combo)
        expected = legacy_ready(**combo)
        if checklist.ready != expected:
            failed = [c.key for c in checklist.checks if c.required and not c.ok]
            mismatches.append((combo, checklist.ready, expected, failed))

    print(f"MISMATCH_COUNT {len(mismatches)}")
    for combo, real, exp, failed in mismatches:
        axes = {k: v for k, v in combo.items() if v}
        print(f"  real={real} legacy={exp} failed_required={failed} true_axes={axes}")
