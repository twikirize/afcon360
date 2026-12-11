# app/transport/services/go_live_service.py
"""
AFCON360 Transport - Driver GO-LIVE capability service.

The Driver Workspace is a *participation* surface: any authenticated user with
their own live DriverProfile (and not blocked) may enter it.  Going *live*
(switching ``is_online`` so dispatch / offers can reach the driver) is a
separate, stricter capability that composes the existing authoritative gates —
it does not invent new rules.

``can_go_live`` composes (in priority order):

1. Live profile       — an existing, non-deleted ``DriverProfile``.
2. KYC capability     — ``driver_go_live_kyc_qualified`` (canonical KYC
   authority at the driver capability threshold, see KYC compliance).
3. Not blocked        — compliance not in the blocked states used by the
   workspace context gate (suspended / revoked / blacklisted).
4. Admin approval     — ``compliance_status == APPROVED`` (the same gate the
   dispatch/claim contract enforces).
5. Driver licence     — ONE gate: a licence number is present, not expired,
   AND an operator has reviewed it (``license_verified``).  Presence, expiry
   and the operator decision are the same requirement seen from three sides,
   so they compose into a single row instead of two nearly identical ones.
6. Certification      — ``verification_tier`` is PLATFORM_VERIFIED or
   EVENT_CERTIFIED (an operator decision).
7. Vehicle            — ONE gate: an assigned vehicle when (and only when) the
   driver's operating mode needs one (on-demand dispatch rejects offer-accept
   without a current vehicle), plus document verification (moderator-approved
   status, verified unexpired insurance, unexpired roadworthiness) while the
   ``require_vehicle_verification_for_go_live`` setting is on.  With that
   setting off -- the default -- the gate enforces assignment only.

Two branches emit the gates.  The normal branch is what a standard driver
sees.  When an admin online override is active, the requirement gates (KYC,
approval, licence data entry, vehicle assignment) are bypassed while profile
existence, blocked state, certification, the operator licence verification and
vehicle document verification stay hard gates.  Both branches use the SAME key
set (``profile``, ``blocked``, ``verification_tier``, ``licence``, ``vehicle``)
so one UI can render either without special cases.

``GoLiveChecklist.to_dict()`` is a PUBLISHED CONTRACT: it is served to the
mobile client through ``app/auth/mobile_api.py``.  Adding, renaming or removing
a key is a contract change and its consumers must be updated in the same commit.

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

    A driver may go online ONLY when every required gate passes:
    1. Driver is certified (PLATFORM_VERIFIED or EVENT_CERTIFIED), compliance
       APPROVED, licence on file + unexpired + operator-verified, KYC Tier 2+
       met, not blocked.
    2. Vehicle: an assigned one when the operating mode needs it, and -- while
       ``require_vehicle_verification_for_go_live`` is on -- that vehicle's
       documents are verified (status active from moderation, insurance
       verified and unexpired, roadworthiness unexpired).

    Admin override bypasses KYC, compliance approval, licence data entry and
    vehicle assignment, but NEVER bypasses certification, the operator licence
    verification or vehicle document verification.  Profile existence and
    blocked status are never bypassed.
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
            # Same key as the normal branch so one UI renders either branch.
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
            # Same key and label as the normal branch: one licence
            # requirement, one row.  The override bypasses the driver's own
            # licence *data entry*, never the operator's verification decision.
            GoLiveCheckItem(
                key="licence",
                label="Driver licence (verified)",
                ok=license_verified_ok,
                required=True,
                hint=(
                    "Your driver licence must be reviewed and verified by the "
                    "transport team before going online."
                    if not license_verified_ok
                    else ""
                ),
            ),
            GoLiveCheckItem(
                key="vehicle",
                label="Verified vehicle",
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

    # --- 9. Driver licence (present + unexpired + operator-verified) -------
    # ONE gate: the three conditions are the same requirement seen from three
    # sides, so the driver sees a single row instead of "Valid driver licence"
    # plus "Licence verified by support".
    licence_number = getattr(driver, "license_number", None)
    licence_expiry = getattr(driver, "license_expiry", None)
    licence_present = bool(licence_number)
    licence_expiry_missing = licence_expiry is None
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
    licence_ok = licence_present and licence_not_expired and license_verified_ok
    # The gate stays unsatisfied in every one of these cases (identical to the
    # pre-merge composition, where a missing expiry also failed), but the driver
    # must be told the truth about WHICH fact is missing: "your licence has
    # expired" is wrong for a licence that has no expiry date on file at all.
    licence_hint = ""
    if not licence_ok:
        if not licence_present:
            licence_hint = "Add your driver licence number and its expiry date."
        elif licence_expiry_missing:
            licence_hint = (
                "Your licence has no expiry date on file. Add it so the transport "
                "team can verify your licence."
            )
        elif not licence_not_expired:
            licence_hint = "Your driver licence has expired. Update its expiry date."
        elif not license_verified_ok:
            licence_hint = (
                "Your driver licence must be reviewed and verified by the "
                "transport team before going online."
            )

    # --- 10. Vehicle (assignment + document verification) ------------------
    # ONE gate replacing the old "Assigned vehicle" + "Vehicle verification"
    # pair.  ``require_vehicle_verification_for_go_live`` keeps its exact
    # meaning: with the setting off (the default) only assignment is enforced.
    requires_vehicle = service_requires_own_vehicle(driver)
    current_vehicle = getattr(driver, "current_vehicle", None)
    vehicle_hints: List[str] = []
    if not requires_vehicle:
        vehicle_ok = True
    elif current_vehicle is None:
        vehicle_ok = False
        vehicle_hints.append(
            "Your current operating mode requires an assigned vehicle (on-demand)."
        )
    elif require_vehicle_verification:
        vehicle_ok, document_hints = _vehicle_documents(current_vehicle, now)
        vehicle_hints.extend(document_hints)
    else:
        vehicle_ok = True
    vehicle_required = requires_vehicle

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
            label="Driver licence (verified)",
            ok=licence_ok,
            required=True,
            hint=licence_hint if not licence_ok else "",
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
            label="Verified vehicle",
            ok=vehicle_ok,
            required=vehicle_required,
            hint="; ".join(vehicle_hints) if vehicle_hints else "",
        ),
    ]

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


def _vehicle_documents(vehicle: Any, now: datetime) -> "tuple[bool, List[str]]":
    """Verify one vehicle's own documents: moderation status, insurance, roadworthiness.

    Returns ``(ok, hints)``; the hint strings are user-facing and must stay
    stable -- they are the explanation a driver sees for a rejected vehicle.
    """
    hints: List[str] = []

    # Vehicle must be moderator-approved (status active from moderation)
    moderator_approved = str(getattr(vehicle, "status", "")).lower() == "active"

    # Vehicle must be marked available (not reserved)
    is_available = bool(getattr(vehicle, "is_available", False))
    is_reserved = bool(getattr(vehicle, "is_reserved", False))
    available_ok = is_available and not is_reserved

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

    if not insurance_ok:
        hints.append("Vehicle insurance not verified or expired")
    if not roadworthiness_ok:
        hints.append("Vehicle roadworthiness certificate expired or missing")
    if not moderator_approved:
        hints.append("Vehicle not approved by moderator")
    if not available_ok:
        if not is_available:
            hints.append("Vehicle is not marked available")
        if is_reserved:
            hints.append("Vehicle is currently reserved")

    return (insurance_ok and roadworthiness_ok and moderator_approved and available_ok), hints


def _check_vehicle_verification(driver: Any, now: datetime) -> bool:
    """Check if driver's assigned vehicle is verified."""
    requires_vehicle = service_requires_own_vehicle(driver)
    if not requires_vehicle:
        return True
    current_vehicle = getattr(driver, "current_vehicle", None)
    if current_vehicle is None:
        return False
    ok, _hints = _vehicle_documents(current_vehicle, now)
    return ok


def vehicle_dispatch_requirements(
    vehicle: Any,
    now: datetime,
    *,
    require_vehicle_verification: bool = False,
) -> List[dict]:
    """The distinct facts this vehicle must satisfy to be dispatchable.

    One row per requirement, never duplicated. Read-only: it *describes* the
    vehicle the driver already has and never approves or mutates it. This is
    the vehicle half of the dispatch predicate in
    ``availability_service.available_candidates`` (assigned, active/approved,
    available/not reserved) plus the document gates that apply when
    ``require_vehicle_verification_for_go_live`` is on.
    """
    if vehicle is None:
        return [{
            "key": "assigned",
            "label": "Assigned vehicle",
            "ok": False,
            "required": True,
            "hint": "No vehicle is currently assigned to this driver.",
        }]

    items: List[dict] = [{
        "key": "assigned",
        "label": "Assigned vehicle",
        "ok": True,
        "required": True,
        "hint": "",
    }]

    is_deleted = bool(getattr(vehicle, "is_deleted", False))
    items.append({
        "key": "active_record",
        "label": "Vehicle record active",
        "ok": not is_deleted,
        "required": True,
        "hint": "Vehicle record has been deleted." if is_deleted else "",
    })

    approved = str(getattr(vehicle, "status", "")).lower() == "active"
    items.append({
        "key": "approved",
        "label": "Vehicle approved by moderator (active)",
        "ok": approved,
        "required": True,
        "hint": (
            "" if approved
            else f"Vehicle status is '{getattr(vehicle, 'status', None)}'; "
                 "a moderator must approve it to active."
        ),
    })

    available = (
        bool(getattr(vehicle, "is_available", False))
        and not bool(getattr(vehicle, "is_reserved", False))
    )
    items.append({
        "key": "available",
        "label": "Vehicle available (not reserved)",
        "ok": available,
        "required": True,
        "hint": (
            "" if available
            else "Vehicle is not marked available or is currently reserved."
        ),
    })

    if require_vehicle_verification:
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
        items.append({
            "key": "insurance",
            "label": "Insurance verified and unexpired",
            "ok": insurance_ok,
            "required": True,
            "hint": (
                "" if insurance_ok
                else "Vehicle insurance is not verified or has expired."
            ),
        })

        roadworthiness_expiry = getattr(vehicle, "roadworthiness_expiry", None)
        roadworthiness_ok = True
        if roadworthiness_expiry is not None:
            try:
                if roadworthiness_expiry.tzinfo is None:
                    roadworthiness_expiry = roadworthiness_expiry.replace(
                        tzinfo=timezone.utc
                    )
                roadworthiness_ok = roadworthiness_expiry >= now
            except Exception:
                roadworthiness_ok = False
        items.append({
            "key": "roadworthiness",
            "label": "Roadworthiness certificate valid",
            "ok": roadworthiness_ok,
            "required": True,
            "hint": (
                "" if roadworthiness_ok
                else "Roadworthiness certificate is expired or missing."
            ),
        })

    return items