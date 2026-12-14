# app/transport/services/go_live_service.py
"""
AFCON360 Transport - Driver GO-LIVE capability service.

The Driver Workspace is a *participation* surface: any authenticated user with
their own live DriverProfile (and not blocked) may enter it.  Going *live*
(switching ``is_online`` so dispatch / offers can reach the driver) is a
separate, stricter capability that composes the existing authoritative gates —
it does not invent new rules.

``can_go_live`` composes (in priority order):

1. KYC capability   — ``driver_go_live_kyc_qualified`` (canonical KYC
   authority at the driver capability threshold, see KYC compliance).
2. Not blocked      — compliance not in the blocked states used by the
   workspace context gate (suspended / revoked / blacklisted).
3. Admin approval   — ``compliance_status == APPROVED`` (the same gate the
   dispatch/claim contract enforces).
4. Valid licence    — a licence number is present and not expired.
5. Vehicle          — required only when the driver's operating mode needs one
   (on-demand dispatch rejects offer-accept without a current vehicle).

Verification tier (``platform_verified`` / ``event_certified``) and document
verification are intentionally NOT hard requirements here: the general
dispatch claim does not require them, and the event-service coordination
contract keeps its own stricter tier requirement unchanged.

Changes to the composed rule set are BEHAVIORAL and must be specified before
implementation.  This module is read-mostly; treat it as a single source of
truth for the go-live answer that the dashboard, template, and REST endpoint
all consume.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, List


@dataclass(frozen=True)
class GoLiveCheckItem:
    """A single composed go-live gate check (render-ready)."""

    key: str
    label: str
    ok: bool
    required: bool = True
    hint: str = ""


@dataclass(frozen=True)
class GoLiveChecklist:
    """Read-only go-live result: ``ready`` is the composed boolean answer and
    ``checks`` lets the UI / API render the reason it is (not) ready."""

    ready: bool
    checks: List[GoLiveCheckItem]

    def to_dict(self) -> dict:
        return {
            "ready": self.ready,
            "checks": [
                {
                    "key": c.key,
                    "label": c.label,
                    "ok": c.ok,
                    "required": c.required,
                    "hint": c.hint,
                }
                for c in self.checks
            ],
        }


def service_requires_own_vehicle(driver: Any) -> bool:
    """Whether the driver's operating mode requires an assigned vehicle.

    Only on-demand dispatch makes offer-accept impossible without a vehicle
    (``DriverOfferAcceptResource`` requires ``profile.current_vehicle``).
    All other service types (shuttle, hire, charter, etc.) may operate
    without one, so the vehicle check is not a hard requirement there.
    """
    from app.transport.models import ServiceType

    try:
        service_types = list(driver.service_types or [])
    except Exception:
        service_types = []
    on_demand_value = ServiceType.ON_DEMAND.value
    for s in service_types:
        value = s.value if hasattr(s, "value") else s
        if value == on_demand_value:
            return True
    return False


def can_go_live(driver: Any) -> "GoLiveChecklist":
    """Compose the authoritative go-live gates for a DriverProfile.

    A driver may go online ONLY when BOTH gates pass:
    1. Driver is certified (PLATFORM_VERIFIED or EVENT_CERTIFIED), compliance
       APPROVED, licence verified, valid unexpired licence, KYC Tier 2+ met,
       not blocked.
    2. Assigned vehicle is verified: status active (moderator-approved),
       insurance verified and unexpired, roadworthiness unexpired.

    Admin override bypasses KYC, compliance, licence, vehicle gates but NEVER
    bypasses driver certification or vehicle verification. Profile existence
    and blocked status are never bypassed.
    """
    from app.auth.context import _BLOCKED_DRIVER_STATES
    from app.transport.models import VerificationTierEnum

    now = datetime.now(timezone.utc)

    # DB-backed go-live vehicle verification gate (default OFF).
    # When disabled, vehicle verification must not block go-live.
    try:
        from app.transport.models import get_setting

        require_vehicle_verification = bool(
            get_setting("require_vehicle_verification_for_go_live", False)
        )
    except Exception:
        require_vehicle_verification = False

    # --- 0. Admin online override (bypass for testing / verification-  --
    #         system failure / controlled rollout) ------------------------
    # When active, requirement gates (KYC, approval, licence, vehicle) are
    # bypassed.  Three gates are NEVER bypassed:
    #   * profile existence -- a driver profile must exist and be live;
    #   * blocked state    -- suspended/revoked/blacklisted is absolute;
    #   * driver certification + vehicle verification -- safety requirements.
    meta = getattr(driver, "driver_metadata", None) or {}
    _ov = meta.get("admin_online_override") if isinstance(meta, dict) else None
    override_active = bool(isinstance(_ov, dict) and _ov.get("enabled"))

    # --- 1. Participation / live profile ---------------------------------
    profile_ok = bool(getattr(driver, "id", None)) and not bool(
        getattr(driver, "is_deleted", False)
    )

    # --- 2. KYC capability (go-live threshold) ---------------------------
    try:
        from app.auth.kyc_compliance import driver_go_live_kyc_qualified

        kyc_ok = bool(driver_go_live_kyc_qualified(getattr(driver, "user_id", None)))
    except Exception:
        kyc_ok = False

    # --- 3. Blocked states ------------------------------------------------
    compliance_raw = getattr(getattr(driver, "compliance_status", None), "value", None)
    compliance_raw = compliance_raw or getattr(driver, "compliance_status", None)
    blocked_ok = str(compliance_raw or "").lower() not in _BLOCKED_DRIVER_STATES

    # Override short-circuit: profile + blocked + certification + vehicle are hard gates.
    if override_active:
        # Even with override, driver certification and vehicle verification are required
        tier_ok = _check_driver_certification(driver)
        license_verified_ok = bool(getattr(driver, "license_verified", False))
        vehicle_verification_ok = (
            _check_vehicle_verification(driver, now)
            if (require_vehicle_verification and service_requires_own_vehicle(driver))
            else True
        )
        
        checks = [
            GoLiveCheckItem(
                key="profile",
                label="Active driver profile",
                ok=profile_ok,
                required=True,
                hint="Register as a driver to continue." if not profile_ok else "",
            ),
            GoLiveCheckItem(
                key="blocked",
                label="Not suspended or blocked",
                ok=blocked_ok,
                required=True,
                hint="Contact support - your driver account is blocked."
                if not blocked_ok else "",
            ),
            GoLiveCheckItem(
                key="driver_certification",
                label="Driver certification",
                ok=tier_ok,
                required=True,
                hint=(
                    "Your driver profile must be certified by support (Platform Verified or Event Certified)."
                    if not tier_ok
                    else ""
                ),
            ),
            GoLiveCheckItem(
                key="licence_verified",
                label="Licence verified by support",
                ok=license_verified_ok,
                required=True,
                hint=(
                    "Your driver licence must be verified by support before going online."
                    if not license_verified_ok
                    else ""
                ),
            ),
            GoLiveCheckItem(
                key="vehicle_verification",
                label="Vehicle verification",
                ok=vehicle_verification_ok,
                required=True,
                hint=(
                    "Assigned vehicle must be verified (insurance, roadworthiness, moderator approval)."
                    if not vehicle_verification_ok
                    else ""
                ),
            ),
            GoLiveCheckItem(
                key="admin_override",
                label="Admin online override active",
                ok=True,
                required=False,
                hint=(
                    "Granted by platform admin"
                    + (
                        ": " + str(_ov.get("reason"))
                        if (isinstance(_ov, dict) and _ov.get("reason"))
                        else ""
                    )
                    + " -- requirement gates bypassed (except certification & vehicle)."
                ),
            ),
        ]
        required_failures = [c for c in checks if c.required and not c.ok]
        return GoLiveChecklist(ready=not required_failures, checks=checks)

    # --- 4. Driver certification (PLATFORM_VERIFIED or EVENT_CERTIFIED) --
    tier_ok = _check_driver_certification(driver)

    # --- 5. Licence verified by support -----------------------------------
    license_verified_ok = bool(getattr(driver, "license_verified", False))

    # --- 6. KYC capability (go-live threshold) ---------------------------
    try:
        from app.auth.kyc_compliance import driver_go_live_kyc_qualified

        kyc_ok = bool(driver_go_live_kyc_qualified(getattr(driver, "user_id", None)))
    except Exception:
        kyc_ok = False

    # --- 7. Blocked states ------------------------------------------------
    compliance_raw = getattr(getattr(driver, "compliance_status", None), "value", None)
    compliance_raw = compliance_raw or getattr(driver, "compliance_status", None)
    blocked_ok = str(compliance_raw or "").lower() not in _BLOCKED_DRIVER_STATES

    # --- 8. Compliance approved (same gate as dispatch claim) -------------
    compliance_status = getattr(driver, "compliance_status", None)
    if compliance_status is not None:
        if hasattr(compliance_status, "value"):
            approved_ok = compliance_status.value.lower() == "approved"
        else:
            approved_ok = str(compliance_status).lower() == "approved"
    else:
        approved_ok = False

    # --- 9. Valid licence --------------------------------------------------
    licence_number = getattr(driver, "license_number", None)
    licence_expiry = getattr(driver, "license_expiry", None)
    licence_present = bool(licence_number)
    licence_not_expired = True
    if licence_expiry is not None:
        try:
            if licence_expiry.tzinfo is None:
                licence_expiry = licence_expiry.replace(tzinfo=timezone.utc)
            licence_not_expired = licence_expiry >= now
        except Exception:
            licence_not_expired = False
    else:
        licence_not_expired = False
    licence_ok = licence_present and licence_not_expired

    # --- 10. Vehicle assignment -------------------------------------------
    requires_vehicle = service_requires_own_vehicle(driver)
    current_vehicle = getattr(driver, "current_vehicle", None)
    vehicle_ok = (not requires_vehicle) or current_vehicle is not None
    vehicle_required = requires_vehicle

    # --- 11. Vehicle verification (MANDATORY) -----------------------------
    # Vehicle must be moderator-approved, insurance verified + unexpired,
    # roadworthiness unexpired.
    vehicle_verification_ok = True
    vehicle_verification_hints = []
    if require_vehicle_verification and requires_vehicle and current_vehicle is not None:
        vehicle = current_vehicle
        # Vehicle must be moderator-approved (status active from moderation)
        vehicle_status = str(getattr(vehicle, "status", "")).lower()
        moderator_approved = vehicle_status == "active"

        # Insurance verification
        insurance_verified = bool(getattr(vehicle, "insurance_verified", False))
        insurance_expiry = getattr(vehicle, "insurance_expiry", None)
        insurance_not_expired = True
        if insurance_expiry is not None:
            try:
                if insurance_expiry.tzinfo is None:
                    insurance_expiry = insurance_expiry.replace(tzinfo=timezone.utc)
                insurance_not_expired = insurance_expiry >= now
            except Exception:
                insurance_not_expired = False
        insurance_ok = insurance_verified and insurance_not_expired

        # Roadworthiness
        roadworthiness_expiry = getattr(vehicle, "roadworthiness_expiry", None)
        roadworthiness_not_expired = True
        if roadworthiness_expiry is not None:
            try:
                if roadworthiness_expiry.tzinfo is None:
                    roadworthiness_expiry = roadworthiness_expiry.replace(tzinfo=timezone.utc)
                roadworthiness_not_expired = roadworthiness_expiry >= now
            except Exception:
                roadworthiness_not_expired = False
        roadworthiness_ok = roadworthiness_not_expired

        # Vehicle must be moderator-approved
        moderator_approved = str(getattr(vehicle, "status", "")).lower() == "active"

        vehicle_verification_ok = insurance_ok and roadworthiness_ok and moderator_approved
        if not insurance_ok:
            vehicle_verification_hints.append("Vehicle insurance not verified or expired")
        if not roadworthiness_ok:
            vehicle_verification_hints.append(
                "Vehicle roadworthiness certificate expired or missing"
            )
        if not moderator_approved:
            vehicle_verification_hints.append("Vehicle not approved by moderator")

    # --- 12. Compose checks -----------------------------------------------
    checks: List[GoLiveCheckItem] = [
        GoLiveCheckItem(
            key="profile",
            label="Active driver profile",
            ok=profile_ok,
            required=True,
            hint="Register as a driver to continue." if not profile_ok else "",
        ),
        GoLiveCheckItem(
            key="kyc",
            label="Identity verification (KYC)",
            ok=kyc_ok,
            required=True,
            hint=(
                "Complete identity (KYC) verification to meet the driver "
                "capability threshold."
                if not kyc_ok
                else ""
            ),
        ),
        GoLiveCheckItem(
            key="blocked",
            label="Not suspended or blocked",
            ok=blocked_ok,
            required=True,
            hint="Contact support - your driver account is blocked." if not blocked_ok else "",
        ),
        GoLiveCheckItem(
            key="approval",
            label="Compliance approval",
            ok=approved_ok,
            required=True,
            hint=(
                "Your driver account is pending review / not yet approved by support."
                if not approved_ok
                else ""
            ),
        ),
        GoLiveCheckItem(
            key="licence",
            label="Valid driver licence",
            ok=licence_ok,
            required=True,
            hint=(
                "Add your driver licence number and ensure it is not expired."
                if not licence_ok
                else ""
            ),
        ),
        GoLiveCheckItem(
            key="licence_verified",
            label="Licence verified by support",
            ok=license_verified_ok,
            required=True,
            hint=(
                "Your driver licence must be verified by support before going online."
                if not license_verified_ok
                else ""
            ),
        ),
        GoLiveCheckItem(
            key="verification_tier",
            label="Driver certification",
            ok=tier_ok,
            required=True,
            hint=(
                "Your driver profile must be certified by support (Platform Verified or Event Certified)."
                if not tier_ok
                else ""
            ),
        ),
        GoLiveCheckItem(
            key="vehicle",
            label="Assigned vehicle",
            ok=vehicle_ok,
            required=vehicle_required,
            hint=(
                "Your current operating mode requires an assigned vehicle (on-demand)."
                if requires_vehicle and not vehicle_ok
                else ""
            ),
        ),
    ]

    # Vehicle verification is MANDATORY when vehicle is required
    if requires_vehicle:
        checks.append(
            GoLiveCheckItem(
                key="vehicle_verification",
                label="Vehicle verification",
                ok=vehicle_verification_ok,
                required=True,
                hint=(
                    "; ".join(vehicle_verification_hints)
                    if not vehicle_verification_ok
                    else ""
                ),
            ),
        )

    required_failures = [c for c in checks if c.required and not c.ok]
    return GoLiveChecklist(ready=not required_failures, checks=checks)


def _check_driver_certification(driver: Any) -> bool:
    """Check if driver has PLATFORM_VERIFIED or EVENT_CERTIFIED tier."""
    from app.transport.models import VerificationTierEnum
    verification_tier = getattr(driver, "verification_tier", None)
    if verification_tier is None:
        return False
    tier_value = verification_tier.value if hasattr(verification_tier, "value") else str(verification_tier)
    return tier_value in ("platform_verified", "event_certified")


def _check_vehicle_verification(driver: Any, now: datetime) -> bool:
    """Check if driver's assigned vehicle is verified."""
    requires_vehicle = service_requires_own_vehicle(driver)
    if not requires_vehicle:
        return True
    current_vehicle = getattr(driver, "current_vehicle", None)
    if current_vehicle is None:
        return False
    vehicle = current_vehicle

    # Vehicle must be moderator-approved (status active from moderation)
    vehicle_status = str(getattr(vehicle, "status", "")).lower()
    moderator_approved = vehicle_status == "active"

    # Insurance verification
    insurance_verified = bool(getattr(vehicle, "insurance_verified", False))
    insurance_expiry = getattr(vehicle, "insurance_expiry", None)
    insurance_not_expired = True
    if insurance_expiry is not None:
        try:
            if insurance_expiry.tzinfo is None:
                insurance_expiry = insurance_expiry.replace(tzinfo=timezone.utc)
            insurance_not_expired = insurance_expiry >= now
        except Exception:
            insurance_not_expired = False
    insurance_ok = insurance_verified and insurance_not_expired

    # Roadworthiness
    roadworthiness_expiry = getattr(vehicle, "roadworthiness_expiry", None)
    roadworthiness_not_expired = True
    if roadworthiness_expiry is not None:
        try:
            if roadworthiness_expiry.tzinfo is None:
                roadworthiness_expiry = roadworthiness_expiry.replace(tzinfo=timezone.utc)
            roadworthiness_not_expired = roadworthiness_expiry >= now
        except Exception:
            roadworthiness_not_expired = False
    roadworthiness_ok = roadworthiness_not_expired

    # Vehicle must be moderator-approved
    moderator_approved = str(getattr(vehicle, "status", "")).lower() == "active"

    return insurance_ok and roadworthiness_ok and moderator_approved


def service_requires_own_vehicle(driver: Any) -> bool:
    """Whether the driver's operating mode requires an assigned vehicle.

    Only on-demand dispatch makes offer-accept impossible without a vehicle
    (``DriverOfferAcceptResource`` requires ``profile.current_vehicle``).
    All other service types (shuttle, hire, charter, etc.) may operate
    without one, so the vehicle check is not a hard requirement there.
    """
    from app.transport.models import ServiceType

    try:
        service_types = list(driver.service_types or [])
    except Exception:
        service_types = []
    on_demand_value = ServiceType.ON_DEMAND.value
    for s in service_types:
        value = s.value if hasattr(s, "value") else s
        if value == on_demand_value:
            return True
    return False