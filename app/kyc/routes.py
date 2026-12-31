# app/kyc/routes.py
"""
KYC blueprint - Bank of Uganda compliance routes.

Endpoints:
  GET  /kyc/upgrade              - show available tier upgrades
  GET  /kyc/limits               - show per-tier transaction limits
  GET  /kyc/verify/national-id   - National ID (NIRA) verification form
  POST /kyc/verify/national-id   - submit National ID verification
"""

from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, current_app
from flask_login import login_required, current_user
from app.core.context import RequestContext
from datetime import datetime, timezone

from app.extensions import db
from app.kyc.nira_verification import verify_national_id, check_id_against_watchlist, generate_nira_report
from app.kyc.models import KycRecord
from app.kyc.services import KycService
from app.profile.services.canonical_identity import get_canonical_identity
from app.media.service import MediaService
from app.identity.models.kyb import (
    OrganisationKYBDocument,
    kyb_storage_reference_checksum,
)
from app.auth.kyc_compliance import (
    TIER_0_UNREGISTERED, TIER_1_BASIC, TIER_2_STANDARD,
    TIER_5_CORPORATE, REQUIREMENT_LABELS,
    TIER_REQUIREMENTS, can_upgrade_to_tier,
    calculate_kyc_tier,
    _aggregate_kyc_scope
)
from app.auth.decorators import require_moderator, require_fresh_user
from app.auth.helpers import is_acting_as_organization, get_current_org_id
from app.kyc.reupload import (
    clear_individual_reupload_request,
    clear_organisation_reupload_request,
    get_individual_reupload_request,
    get_organisation_reupload_requests,
    load_reupload_token,
    make_reupload_token,
)


def flash_form_error(message):
    """Flash an error message (normalized category) for form submissions."""
    flash(message, 'error')
from app.utils.flash_helpers import flash_form_error, flash_notice

kyc_bp = Blueprint("kyc", __name__, url_prefix="/kyc")


# ── Document-type dropdown options (evidence upload) ─────────────────────────
# Ordered list of (value, label) for the id-type selector. The rendered option
# is enabled only when its value is present in the config-driven
# ``kyc_accepted_id_types`` set (server merges enabled + known types so the
# dropdown always reflects what the system actually accepts).
_KYC_ID_TYPE_OPTIONS = [
    ("national_id", "National ID (NIRA)"),
    ("passport", "Passport"),
    ("driver_license", "Driver's License"),
    ("voter_card", "Voter Card"),
    ("proof_of_address", "Proof of Address"),
    ("tin", "Tax ID (TIN)"),
    ("income_source", "Income Source Proof"),
    ("bank_reference", "Bank Reference Letter"),
]

# Identity-bearing document types. A selfie is mandatory only when one of
# these is being submitted (per §48-grade verification semantics).
_IDENTITY_ID_TYPES = frozenset({"national_id", "passport", "driver_license", "voter_card"})


# ── Country normalization (ISO 3166-1 alpha-2) ────────────────────────────────
# The user profile stores a free-text country (String(64)) while
# kyc_records.country is a 2-char ISO 3166-1 alpha-2 code and the rest of the
# platform (organisation, licence, payment gateways) uses alpha-2. Coerce the
# value so a profile name such as "Uganda" can never overflow the column.
_COUNTRY_NAME_TO_ISO2 = {
    "uganda": "UG", "kenya": "KE", "tanzania": "TZ", "rwanda": "RW",
    "burundi": "BI", "south sudan": "SS", "sudan": "SD", "ethiopia": "ET",
    "somalia": "SO", "nigeria": "NG", "ghana": "GH", "south africa": "ZA",
    "egypt": "EG", "morocco": "MA", "algeria": "DZ", "tunisia": "TN",
    "democratic republic of the congo": "CD", "dr congo": "CD",
    "republic of the congo": "CG", "congo": "CG",
    "united kingdom": "GB", "great britain": "GB", "england": "GB",
    "united states": "US", "united states of america": "US", "usa": "US",
    "canada": "CA", "india": "IN", "china": "CN",
    "france": "FR", "germany": "DE", "netherlands": "NL",
    "united arab emirates": "AE", "saudi arabia": "SA", "qatar": "QA",
    "australia": "AU", "brazil": "BR", "japan": "JP",
}


def _normalize_country_iso2(value):
    """Coerce a free-text country into a 2-char ISO 3166-1 alpha-2 code.

    Accepts an existing alpha-2 code as-is; maps a known country name to its
    code; otherwise returns ``None`` so the nullable column stays valid rather
    than raising a truncation error. Never invents a code for unknown input.
    """
    if not value:
        return None
    v = value.strip()
    if not v:
        return None
    if len(v) == 2 and v.isalpha():
        return v.upper()
    return _COUNTRY_NAME_TO_ISO2.get(v.lower())


# ── Tier metadata (used by upgrade + limits pages) ────────────────────────────
TIER_INFO = {
    TIER_0_UNREGISTERED: {
        "name": "Tier 0 - Unregistered",
        "daily_limit":    0,
        "monthly_limit":  0,
        "description":    "No transactions permitted. Complete identity verification to proceed.",
        "requirements":   [],
    },
    TIER_1_BASIC: {
        "name": "Tier 1 - Basic",
        "daily_limit":    1_000_000,   # UGX
        "monthly_limit":  5_000_000,
        "description":    "Phone-verified account with full name. Limited transactions permitted.",
        "requirements":   ["Phone number verified", "Full name (as on ID document)"],
    },
    TIER_2_STANDARD: {
        "name": "Tier 2 - Standard",
        "daily_limit":    10_000_000,
        "monthly_limit":  50_000_000,
        "description":    "National ID verified. Standard transaction limits apply.",
        "requirements":   ["Phone number verified", "National ID (NIRA) verified"],
    },
}

# ── Requirement → fill-form mapping (used by the upgrade page) ─────────────
# Every missing KYC requirement is rendered as a direct link to the existing
# form where the user fills that detail in (mirrors the clickable cards on the
# KYC dashboard). Requirements without a dedicated form fall back to the
# generic document-upload page.
_UPLOAD_PRESELECT = {
    "selfie", "income_source", "bank_reference",
    "tin", "passport", "driver_license",
}


def _requirement_fill_url(req: str):
    """Return the URL of the form where a missing requirement is filled in."""
    dedicated = {
        "phone_verified": lambda: url_for("auth.verify_phone"),
        "full_name": lambda: url_for("profile.edit_profile"),
        "national_id": lambda: url_for("kyc.verify_national_id_page"),
        "selfie": lambda: url_for("kyc.upload", preselect="selfie"),
        "proof_of_address": lambda: url_for("kyc.verify_address"),
        "kyc_verification": lambda: url_for("kyc.upload"),
    }
    if req in dedicated:
        return dedicated[req]()
    if req in _UPLOAD_PRESELECT:
        return url_for("kyc.upload", preselect=req)
    return url_for("kyc.upload")


# ── Shared verification-state helper ───────────────────────────────────────
def _compute_verification_state(user_id):
    """
    Derive the current KYC verification stage for a user.

    Returns a dict the progress tracker UI can consume directly:
      stage          : 1 = Submitted, 2 = Processing, 3 = Verified
      status         : not_started | processing | verified | rejected
      progress       : 33 | 66 | 100  (fill % for the CSS connector line)
      steps          : ordered list of step descriptors for the UI
      message        : human-readable caption

    Stage mapping:
      1 = Submitted (pending)
      2 = Processing (under review / manual_review)
      3 = Verified (approved / verified)
    Rejections hold at stage 2 and are flagged via status='rejected'.
    """
    records = KycService.get_user_kyc(user_id) if user_id else []
    statuses = [r.status for r in records]

    stage = 1
    status = "not_started"
    if "approved" in statuses or "verified" in statuses:
        stage, status = 3, "verified"
    elif "manual_review" in statuses or "pending" in statuses:
        stage, status = 2, "processing"
    elif "rejected" in statuses:
        stage, status = 2, "rejected"
    elif statuses:
        stage, status = 2, "processing"

    progress = {1: 33, 2: 66, 3: 100}.get(stage, 33)

    # Step descriptors the UI maps onto the CSS tracker.
    step_states = {
        1: "completed" if status != "not_started" else "active",
        2: ("rejected" if status == "rejected"
            else ("active" if stage >= 2 else "upcoming")),
        3: "completed" if stage >= 3 else "upcoming",
    }
    steps = [
        {"key": "submitted", "label": "Submitted",
         "state": step_states[1],
         "sub": "Start" if status == "not_started" else "Pending"},
        {"key": "processing", "label": "Processing",
         "state": step_states[2],
         "sub": ("Rejected" if status == "rejected"
                 else ("In Review" if stage >= 2 else "Awaiting"))},
        {"key": "verified", "label": "Verified",
         "state": step_states[3],
         "sub": "Approved" if stage >= 3 else "Pending"},
    ]

    messages = {
        "not_started": "You have not submitted any verification documents yet.",
        "verified": "Your identity has been successfully verified.",
        "rejected": "Your submission was rejected. Please review the feedback and resubmit.",
        "processing": "Your documents are being reviewed by our compliance team.",
    }

    return {
        "stage": stage,
        "status": status,
        "progress": progress,
        "steps": steps,
        "message": messages.get(status, ""),
        "record_count": len(records),
    }


# ── Requirement display metadata (static lookup maps) ──────────────────
REQUIREMENT_ICONS = {
    'phone_verified': 'bi-phone',
    'full_name': 'bi-person-vcard',
    'kyc_verification': 'bi-patch-check',
    'income_source': 'bi-cash-stack',
    'bank_reference': 'bi-bank',
    'proof_of_address': 'bi-house',
    'tin': 'bi-hash',
    'national_id': 'bi-card-text',
    'passport': 'bi-passport',
    'driver_license': 'bi-license',
    'selfie': 'bi-camera',
}
REQUIREMENT_HELPS = {
    'phone_verified': 'Verify your phone number',
    'full_name': 'Use your full legal name',
    'kyc_verification': 'Submit your verification documents',
    'income_source': 'Upload proof of income source',
    'bank_reference': 'Provide a bank reference letter',
    'proof_of_address': 'Upload proof of address',
    'tin': 'Submit Tax Identification Number',
    'national_id': 'Upload your national ID',
    'passport': 'Upload your passport',
    'driver_license': 'Upload your driver license',
    'selfie': 'Submit a selfie verification',
}

# ── /kyc/ ───────────────────────────────────────────────────────────────────
@kyc_bp.route("/", methods=["GET"])
@login_required
def index():
    """Main KYC dashboard."""
    effective = RequestContext.get_effective_user()
    user_id = effective.id if effective else None
    kyc_info = calculate_kyc_tier(user_id)
    records = KycService.get_user_kyc(user_id)

    state = _compute_verification_state(user_id)

    # A document can be approved while the account is still short of the next
    # tier (for example an approved National ID with no selfie yet). In that
    # case the generic "successfully verified" caption is misleading — state
    # exactly what was approved and what remains.
    verification_message = state["message"]
    if state["status"] == "verified" and kyc_info.get("missing_requirements"):
        next_tier_label = kyc_info.get("next_tier_name") or "the next level"
        verification_message = (
            "Your submitted document was approved. Complete the remaining "
            f"requirements below to reach {next_tier_label}."
        )

    in_org_context = is_acting_as_organization()
    show_individual = not in_org_context
    show_organization = in_org_context

    # Build clickable requirement cards from the canonical requirement KEYS
    # (not display labels). Each card links to the form where that requirement
    # is completed, so every outstanding item is actionable — including phone
    # verification, national ID and selfie. Previously the template derived the
    # key from the label text, so labels such as "Phone verification" and
    # "Selfie / Biometric" rendered as dead, unclickable cards.
    raw_keys = kyc_info.get("missing_requirements") or []
    raw_labels = kyc_info.get("missing_requirements_labels") or []
    if not raw_keys:
        raw_keys = kyc_info.get("next_tier_requirements") or []
        raw_labels = kyc_info.get("next_tier_requirements_labels") or []
    requirement_items = [
        {
            "key": key,
            "label": raw_labels[i] if i < len(raw_labels) else REQUIREMENT_LABELS.get(
                key, key.replace("_", " ").title()
            ),
            "url": _requirement_fill_url(key),
        }
        for i, key in enumerate(raw_keys)
    ]

    return render_template('kyc/index.html',
                           kyc_info=kyc_info,
                           records=records,
                           tier_requirements=TIER_INFO,
                           next_tier_name=kyc_info.get("next_tier_name"),
                           requirement_items=requirement_items,
                           fulfillment_percentage=kyc_info.get("fulfillment_percentage", 0),
                           kyc_stage=state["stage"],
                           overall_status=state["status"],
                           verification_message=verification_message,
                           in_org_context=in_org_context,
                           show_individual=show_individual,
                           show_organization=show_organization,
                           requirement_icons=REQUIREMENT_ICONS,
                           requirement_helps=REQUIREMENT_HELPS)


# ── /kyc/api/state ──────────────────────────────────────────────────────────
@kyc_bp.route("/api/state", methods=["GET"])
@login_required
def api_verification_state():
    """
    JSON endpoint the progress tracker UI polls to stay in sync with the
    user's current verification state.
    """
    effective = RequestContext.get_effective_user()
    user_id = effective.id if effective else None
    state = _compute_verification_state(user_id)
    return jsonify({
        "user_id": current_user.public_id,   # External UUID only, never internal id
        "verification": state,
    })

# ── /kyc/upgrade ─────────────────────────────────────────────────────────────
@kyc_bp.route("/upgrade", methods=["GET"])
@login_required
def upgrade():
    """Show current KYC tier and the upgrade path.

    Each missing requirement is rendered as a direct link to the form where
    the user fills that detail in, so the page is an action hub rather than a
    read-only list of tier names.
    """
    effective = RequestContext.get_effective_user()
    if not effective:
        flash_form_error("Please log in to view your KYC upgrade options.")
        return redirect(url_for("auth.login"))

    current = calculate_kyc_tier(effective.id)
    current_tier = current["tier"]
    driver_purpose = request.args.get("purpose") == "driver"

    available_upgrades = []
    target_tiers = (
        [TIER_2_STANDARD]
        if driver_purpose and current_tier < TIER_2_STANDARD
        else []
        if driver_purpose
        else range(current_tier + 1, TIER_5_CORPORATE + 1)
    )
    for tier in target_tiers:
        can_upgrade, missing = can_upgrade_to_tier(effective.id, tier)
        info = TIER_REQUIREMENTS[tier]
        available_upgrades.append({
            "tier": tier,
            "name": info["name"],
            "description": info["description"],
            "limits": info.get("daily_limit"),
            "required_documents": info["required_documents"],
            "can_upgrade": can_upgrade,
            "missing_requirements": missing,
            "missing_actions": [
                {
                    "key": req,
                    "label": REQUIREMENT_LABELS.get(
                        req, req.replace("_", " ").title()
                    ),
                    "url": _requirement_fill_url(req),
                }
                for req in missing
            ],
        })

    return render_template(
        "kyc/upgrade.html",
        current_tier=current_tier,
        current_tier_name=TIER_REQUIREMENTS[current_tier]["name"],
        available_upgrades=available_upgrades,
        TIER_INFO=TIER_INFO,
        driver_purpose=driver_purpose,
    )


# ── /kyc/limits ──────────────────────────────────────────────────────────────
@kyc_bp.route("/limits", methods=["GET"])
@login_required
def limits():
    from app.auth.kyc_compliance import calculate_kyc_tier
    current_tier = calculate_kyc_tier(current_user.id)["tier"]
    return render_template(
        "kyc/limits.html",
        current_tier=current_tier,
        tier_info=TIER_INFO,
    )

# ── /kyc/verify/address ──────────────────────────────────────────────────────
@kyc_bp.route("/verify/address", methods=["GET", "POST"])
@login_required
@require_fresh_user
def verify_address():
    """Submit proof of address through the private, portable KYC media pipeline."""
    if request.method == 'POST':
        document_file = request.files.get('address_proof_file')
        address_line1 = request.form.get('address_line1')
        address_line2 = request.form.get('address_line2')
        city = request.form.get('city')
        state = request.form.get('state')
        postal_code = request.form.get('postal_code')
        country = request.form.get('country')

        if (
            document_file is None
            or not (getattr(document_file, 'filename', '') or '').strip()
            or not all([address_line1, city, country])
        ):
            flash_form_error('Upload a proof-of-address document and complete the required address details.')
            return redirect(url_for('kyc.verify_address'))

        document_url = _save_uploaded_file(
            document_file,
            'address_proof',
            process_async=False,
        )
        if not document_url:
            flash_form_error('The proof-of-address document could not be stored securely. Please try again.')
            return redirect(url_for('kyc.verify_address'))

        try:
            KycService.submit_kyc(
                user_id=current_user.id,
                id_type='address_proof',
                id_number=f'ADDR_{current_user.id}_{datetime.now(timezone.utc).timestamp()}',
                document_url=document_url,
                address_line1=address_line1,
                address_line2=address_line2,
                city=city,
                state=state,
                postal_code=postal_code,
                country=_normalize_country_iso2(country),
                record_type='address_verification'
            )
            flash('Address verification submitted successfully!', 'success')
            return redirect(url_for('kyc.index'))
        except Exception:
            current_app.logger.exception("Address verification submission failed")
            flash_form_error('Could not submit address verification. Please try again.')
            return redirect(url_for('kyc.verify_address'))

    return render_template('kyc/verify_address.html')


# ── Bidirectional canonical identity (KYC-first write) ──────────────────────
def _write_canonical_identity_from_kyc(user, *, full_name=None, date_of_birth=None) -> bool:
    """Write missing shared personal-identity facts (full_name / date_of_birth)
    to the canonical UserProfile identity bank when a KYC workflow is the FIRST
    legitimate source of that fact.

    Bidirectional single-entry contract (IDENT-KYC-4):
    - Only blank/missing canonical values are ever written. An existing
      canonical value is NEVER overwritten (conflict preserves the bank).
    - A verified profile is immutable through ordinary flows, so the write is
      skipped entirely when the profile is already verified.
    - Fail-soft: any error rolls back the profile write and returns False so
      the caller can still submit KYC evidence afterward.

    Returns True when the write (or a no-op because the facts already exist)
    succeeded; False when the write was skipped/degraded for safety.
    """
    if not full_name and date_of_birth is None:
        return True  # nothing to backfill

    try:
        from app.profile.models import UserProfile, get_profile_by_user

        created = False
        profile = get_profile_by_user(user.public_id)
        if profile is None:
            # full_name is NOT NULL with a non-empty CHECK; mirror the
            # canonical get-or-create fallback used by onboarding. A fresh
            # profile is owned by this flow, so the submitted facts always
            # replace the placeholder.
            fallback = getattr(user, "username", None) or "AFCON 360 User"
            profile = UserProfile(user_id=user.public_id, full_name=fallback)
            db.session.add(profile)
            db.session.flush()
            created = True

        if profile.verification_status == "verified":
            # Canonical identity is immutable once verified - never write.
            return False

        changed = False
        if full_name and (created or not (profile.full_name or "").strip()):
            profile.full_name = full_name.strip()
            changed = True

        if date_of_birth is not None and (created or profile.date_of_birth is None):
            # The model validator accepts datetime.date; convert ISO form at
            # the boundary exactly as the profile editor does (%Y-%m-%d).
            if isinstance(date_of_birth, str):
                date_of_birth = datetime.strptime(date_of_birth, "%Y-%m-%d").date()
            profile.date_of_birth = date_of_birth
            changed = True

        if changed:
            db.session.commit()
        return True
    except Exception:
        db.session.rollback()
        current_app.logger.warning("Canonical identity write from KYC skipped", exc_info=True)
        return False


# ── /kyc/verify/national-id ──────────────────────────────────────────────────
@kyc_bp.route("/verify/national-id", methods=["GET"])
@login_required
def verify_national_id_page():
    """Render the NIRA National ID verification form."""
    # Check if user already has a pending or approved verification
    existing = KycRecord.query.filter_by(
        user_id=current_user.id,
        record_type="nira_national_id"
    ).order_by(KycRecord.created_at.desc()).first()

    already_verified  = existing and existing.status in ("verified", "approved")
    pending_review    = existing and existing.status in ("pending", "manual_review")

    # Bidirectional canonical identity (single entry): personal identity lives
    # ONCE in the UserProfile identity bank. Profile-first users already hold
    # the shared facts there (shown read-only). KYC-first users have no profile
    # name yet, so this form collects the missing shared facts and the first
    # legitimate source becomes canonical (written to UserProfile, never
    # re-asked). Do NOT redirect to the profile editor for a missing name.
    try:
        canonical = get_canonical_identity(current_user)
    except Exception:
        canonical = None

    show_collection = not already_verified and not pending_review
    collect_identity = bool(
        show_collection
        and (canonical is None or not (canonical.full_name or "").strip())
    )
    canonical_dob_missing = canonical is None or not canonical.date_of_birth
    raw_profile_status = getattr(canonical, "verification_status", "pending")
    profile_status = str(
        getattr(raw_profile_status, "value", raw_profile_status) or "pending"
    ).lower()
    profile_verified = profile_status == "verified"
    collect_dob = bool(show_collection and canonical_dob_missing and not profile_verified)
    identity_locked_missing_dob = bool(
        show_collection and canonical_dob_missing and profile_verified
    )
    canonical_id_type = (
        getattr(canonical.id_type, "value", canonical.id_type)
        if canonical is not None else None
    )
    canonical_nin = (
        (canonical.id_number or "").strip().upper()
        if canonical is not None and canonical_id_type == "national_id" else ""
    )
    masked_nin = (
        ("*" * max(0, len(canonical_nin) - 4)) + canonical_nin[-4:]
        if canonical_nin else None
    )

    return render_template(
        "kyc/verify_national_id.html",
        already_verified=already_verified,
        pending_review=pending_review,
        existing=existing,
        canonical=canonical,
        collect_identity=collect_identity,
        collect_dob=collect_dob,
        identity_locked_missing_dob=identity_locked_missing_dob,
        has_canonical_nin=bool(canonical_nin),
        masked_nin=masked_nin,
        today=(
            datetime.now(timezone.utc).date().isoformat()
            if collect_identity or collect_dob else None
        ),
    )


@kyc_bp.route("/verify/national-id", methods=["POST"])
@login_required
@require_fresh_user
def submit_national_id():
    """
    Process NIRA National ID verification submission.

    Flow:
      1. Validate NIN format
      2. Check watchlist
      3. Submit to NIRA (currently: manual review queue)
      4. Create KycRecord
      5. Generate compliance report
    """
    submitted_id_number = request.form.get("id_number", "").strip().upper()

    # Bidirectional canonical identity (single entry): shared personal facts
    # (full name / DOB) come from ONE legitimate source. Profile-first users
    # reuse their canonical UserProfile values; KYC-first users supply them on
    # this form and the first source providing a missing fact is written to the
    # canonical bank (never overwritten afterwards).
    try:
        canonical = get_canonical_identity(current_user)
    except Exception:
        canonical = None

    # A canonical profile NIN is authoritative. Never accept a replacement
    # from the browser when one already exists; when absent, KYC is the sole
    # collection point for this evidence value.
    canonical_id_type = (
        getattr(canonical.id_type, "value", canonical.id_type)
        if canonical is not None else None
    )
    canonical_nin = (
        (canonical.id_number or "").strip().upper()
        if canonical is not None and canonical_id_type == "national_id" else ""
    )
    id_number = canonical_nin or submitted_id_number

    kyc_first = not (canonical is not None and (canonical.full_name or "").strip())
    canonical_dob_missing = canonical is None or not canonical.date_of_birth
    raw_profile_status = getattr(canonical, "verification_status", "pending")
    profile_status = str(
        getattr(raw_profile_status, "value", raw_profile_status) or "pending"
    ).lower()
    profile_verified = profile_status == "verified"

    # A verified canonical identity is immutable. If its DOB is missing,
    # correction must be handled by support; never accept a browser-supplied
    # DOB or submit NIRA evidence using a value outside the canonical bank.
    if canonical_dob_missing and profile_verified:
        flash_form_error(
            "Your identity is already verified, but its date of birth is missing. "
            "Please contact support to correct your verified identity before "
            "National ID verification can continue."
        )
        return redirect(url_for("kyc.verify_national_id_page"))

    if kyc_first:
        full_name = (request.form.get("full_name") or "").strip()
        if not full_name:
            flash_form_error("Full name is required to submit your National ID verification.")
            return redirect(url_for("kyc.verify_national_id_page"))
    else:
        # Once present, the canonical name is never re-entered or overwritten.
        full_name = (canonical.full_name or "").strip()

    # Detect the special case: profile verified but DOB missing (identity_locked_missing_dob)
    identity_locked_missing_dob = canonical_dob_missing and profile_verified

    if canonical_dob_missing:
        # Always collect DOB from form - either normal flow or identity_locked_missing_dob case
        dob_raw = (request.form.get("date_of_birth") or "").strip()
        if not dob_raw:
            flash_form_error("Date of birth is required to submit your National ID verification.")
            return redirect(url_for("kyc.verify_national_id_page"))
        try:
            # HTML date input ships YYYY-MM-DD; convert at the boundary
            # exactly like the canonical profile editor (%Y-%m-%d).
            date_of_birth = datetime.strptime(dob_raw, "%Y-%m-%d").date()
        except ValueError:
            flash_form_error("Date of birth must be in YYYY-MM-DD format.")
            return redirect(url_for("kyc.verify_national_id_page"))
    else:
        # Existing DOB is authoritative; ignore any browser-supplied replacement.
        date_of_birth = canonical.date_of_birth

    name_parts = full_name.split()
    if len(name_parts) >= 2:
        given_names, surname = " ".join(name_parts[:-1]), name_parts[-1]
    else:
        given_names, surname = full_name, full_name

    # Basic presence check - be specific about which field is missing
    if not id_number:
        if canonical_id_type == "national_id" and canonical_nin:
            # This shouldn't happen since canonical_nin would be used
            flash_form_error("National ID number is required.")
        else:
            flash_form_error("National ID number is required.")
        return redirect(url_for("kyc.verify_national_id_page"))

    # Server-side re-submission guard: the GET form is hidden once a National ID
    # submission is under review or verified, but that is UI-only. Enforce the
    # rule here so a direct POST cannot create a duplicate record.
    existing_national = KycRecord.query.filter_by(
        user_id=current_user.id, record_type="nira_national_id"
    ).order_by(KycRecord.created_at.desc()).first()
    if existing_national and (existing_national.status or "").lower() in {
        "pending", "manual_review", "under_review", "verified", "approved"
    }:
        flash_form_error(
            "Your National ID verification has already been submitted and is "
            "under review. You will be notified once a review decision is made."
        )
        return redirect(url_for("kyc.verify_national_id_page"))

    # ── 1. Run NIRA verification (format + manual review queue) ──────────────
    result = verify_national_id(
        id_number=id_number,
        surname=surname,
        given_names=given_names,
        date_of_birth=date_of_birth,
    )

    if not result.get("is_valid_format"):
        flash_form_error(f"Invalid National ID format: {result.get('format_error', 'Unknown error')}")
        return redirect(url_for("kyc.verify_national_id_page"))

    # ── 2. Watchlist check ────────────────────────────────────────────────────
    watchlist = check_id_against_watchlist(id_number)
    if watchlist.get("recommended_action") == "block_and_investigate":
        flash_form_error("Your ID could not be processed at this time. Please contact support.")
        return redirect(url_for("kyc.verify_national_id_page"))

    # ── 2b. Canonical identity write ─────────────────────────────────────────
    # KYC is the first legitimate source only for facts still missing from the
    # canonical bank. Run after format + watchlist gates; never overwrite a
    # present value. The helper skips verified profiles and remains fail-soft.
    if kyc_first or canonical_dob_missing:
        _write_canonical_identity_from_kyc(
            current_user,
            full_name=full_name if kyc_first else None,
            date_of_birth=date_of_birth if canonical_dob_missing else None,
        )

    # ── 3. Persist KycRecord ─────────────────────────────────────────────────
    try:
        record = KycRecord(
            user_id=current_user.id,           # BIGINT FK - internal id
            record_type="nira_national_id",    # Business Process ID
            id_type="national_id",             # Required field
            document_type="national_id",       # Required field
            id_number=id_number,               # Actual ID (unmasked for DB)
            status=(
                "verified" if result.get("auto_verified")
                else "manual_review" if result.get("manual_review_required")
                else "pending"
            ),
            id_number_masked=result.get("id_number"), # Masked version from result
            # verification_id is a BIGINT foreign key, not a string
            # Store the NIRA reference in reference_code field
            verification_id=None,
            reference_code=result.get("verification_id"),  # Store NIRA string here
            risk_score=watchlist.get("risk_score", 0),
            # Retain the effective canonical identity evidence with the KYC
            # decision. KycService's approval-time backfill uses this scope
            # as defense in depth if the submission-side profile write was
            # unavailable; do not duplicate the separately stored NIN.
            scope={
                "full_name": full_name,
                "date_of_birth": (
                    date_of_birth.isoformat()
                    if hasattr(date_of_birth, "isoformat")
                    else str(date_of_birth) if date_of_birth else None
                ),
                "nationality": (
                    (canonical.nationality or "").strip()
                    if canonical is not None and canonical.nationality else None
                ),
            },
            raw_response=result,
        )
        db.session.add(record)
        db.session.flush()  # get record.id before commit

        # ── 4. Generate compliance report ─────────────────────────────────────
        generate_nira_report(
            user_id=current_user.id,
            verification_data={**result, "watchlist": watchlist},
        )

        db.session.commit()

        if result.get("auto_verified"):
            flash("Your National ID has been verified successfully.", "success")
        else:
            flash(
                "Your National ID has been submitted for verification. "
                "A compliance officer will review it shortly.",
                "success",
            )
        return redirect(url_for("kyc.upgrade"))

    except Exception as exc:
        db.session.rollback()
        current_app.logger.error(f"KYC record creation failed for user {current_user.id}: {exc}")
        flash_form_error("An error occurred while saving your verification. Please try again.")
        return redirect(url_for("kyc.verify_national_id_page"))

# ── Additional KYC Routes ──────────────────────────────────────────────────

@kyc_bp.route('/pending', methods=['GET'])
@login_required
def pending_review():
    """Admin view of pending KYC records (requires admin privileges)."""
    # Check if user has admin or owner role
    if not (current_user.has_global_role('admin') or current_user.has_global_role('owner')):
        flash_form_error('Access denied. Admin privileges required.')
        return redirect(url_for('kyc.index'))

    pending_records = KycService.get_pending_kyc(limit=100)
    stats = KycService.get_kyc_stats()

    return render_template('kyc/pending_review.html',
                           records=pending_records,
                           stats=stats)

@kyc_bp.route('/admin/dashboard')
@login_required
def admin_dashboard():
    """Admin KYC dashboard with statistics and management tools."""
    if not (current_user.has_global_role('admin') or current_user.has_global_role('owner')):
        flash_form_error('Access denied. Admin privileges required.')
        return redirect(url_for('kyc.index'))

    stats = KycService.get_kyc_stats()
    recent_pending = KycService.get_pending_kyc(limit=10)
    recent_approved = KycService.get_approved_kyc(limit=10)

    return render_template('kyc/admin_dashboard.html',
                           stats=stats,
                           recent_pending=recent_pending,
                           recent_approved=recent_approved)

@kyc_bp.route('/admin/search', methods=['GET', 'POST'])
@login_required
def admin_search():
    """Admin search interface for KYC records."""
    if not (current_user.has_global_role('admin') or current_user.has_global_role('owner')):
        flash_form_error('Access denied. Admin privileges required.')
        return redirect(url_for('kyc.index'))

    records = []
    search_params = {}

    if request.method == 'POST':
        search_term = request.form.get('search_term', '').strip()
        status = request.form.get('status', '').strip()
        id_type = request.form.get('id_type', '').strip()
        start_date_str = request.form.get('start_date', '').strip()
        end_date_str = request.form.get('end_date', '').strip()

        # Parse dates
        start_date = None
        end_date = None
        try:
            if start_date_str:
                start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
            if end_date_str:
                end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
        except ValueError:
            flash_form_error('Invalid date format. Use YYYY-MM-DD.')

        records = KycService.search_kyc_records(
            search_term=search_term if search_term else None,
            status=status if status else None,
            id_type=id_type if id_type else None,
            start_date=start_date,
            end_date=end_date,
            limit=200
        )

        search_params = {
            'search_term': search_term,
            'status': status,
            'id_type': id_type,
            'start_date': start_date_str,
            'end_date': end_date_str
        }

    return render_template('kyc/admin_search.html',
                           records=records,
                           search_params=search_params)

@kyc_bp.route('/admin/bulk-action', methods=['POST'])
@login_required
def admin_bulk_action():
    """Handle bulk actions on KYC records."""
    if not (current_user.has_global_role('admin') or current_user.has_global_role('owner')):
        return jsonify({'success': False, 'error': 'Access denied'}), 403

    data = request.get_json()
    record_ids = data.get('record_ids', [])
    action = data.get('action', '')
    rejection_reason = data.get('rejection_reason', '')

    if not record_ids:
        return jsonify({'success': False, 'error': 'No records selected'}), 400

    if action not in ['approve', 'reject']:
        return jsonify({'success': False, 'error': 'Invalid action'}), 400

    status = 'approved' if action == 'approve' else 'rejected'
    updated_count, errors = KycService.bulk_update_status(
        record_ids, status, current_user.id, rejection_reason
    )

    if errors:
        return jsonify({
            'success': True,
            'updated': updated_count,
            'errors': errors,
            'message': f'Updated {updated_count} records with some errors'
        }), 207

    return jsonify({
        'success': True,
        'updated': updated_count,
        'message': f'Successfully updated {updated_count} records'
    })

@kyc_bp.route('/provider/dashboard')
@login_required
def provider_dashboard():
    """KYC provider dashboard (for hotels, drivers, etc.)."""
    # Check if user has provider role or is a hotel/driver
    # For now, allow any authenticated user to see their verification status
    user_id = current_user.id
    verification_status = KycService.get_user_verification_status(user_id)
    kyc_info = calculate_kyc_tier(user_id)

    # Get user's role to determine what to show
    is_hotel = current_user.has_global_role('hotel_owner') or current_user.has_global_role('hotel_manager')
    is_driver = current_user.has_global_role('driver') or current_user.has_global_role('transport_operator')
    is_tour_operator = current_user.has_global_role('tour_operator')

    return render_template('kyc/provider_dashboard.html',
                           verification_status=verification_status,
                           kyc_info=kyc_info,
                           is_hotel=is_hotel,
                           is_driver=is_driver,
                           is_tour_operator=is_tour_operator)

@kyc_bp.route('/hotel/guest-kyc')
@login_required
def hotel_guest_kyc():
    """Hotel view to check guest KYC status."""
    if not (current_user.has_global_role('hotel_owner') or
            current_user.has_global_role('hotel_manager') or
            current_user.has_global_role('admin')):
        flash_form_error('Access denied. Hotel privileges required.')
        return redirect(url_for('kyc.index'))

    # In a real implementation, this would fetch guests from hotel bookings
    # For now, show a search interface
    return render_template('kyc/hotel_guest_kyc.html')

@kyc_bp.route('/driver/kyc-status')
@login_required
def driver_kyc_status():
    """Driver's own KYC status page."""
    if not (current_user.has_global_role('driver') or
            current_user.has_global_role('transport_operator')):
        flash_form_error('Access denied. Driver privileges required.')
        return redirect(url_for('kyc.index'))

    user_id = current_user.id
    verification_status = KycService.get_user_verification_status(user_id)
    kyc_info = calculate_kyc_tier(user_id)
    records = KycService.get_user_kyc(user_id)

    return render_template('kyc/driver_kyc_status.html',
                           verification_status=verification_status,
                           kyc_info=kyc_info,
                           records=records)

@kyc_bp.route('/status', methods=['GET'])
@login_required
def status():
    """Check KYC verification status."""
    user_id = current_user.id
    records = KycRecord.query.filter_by(user_id=user_id).order_by(KycRecord.id.desc()).all()
    kyc_info = calculate_kyc_tier(user_id)
    verification_status = KycService.get_user_verification_status(user_id)
    user_orgs = _get_user_organisations()

    missing_keys = list(kyc_info.get("missing_requirements", []) or [])
    missing_labels = list(kyc_info.get("missing_requirements_labels", []) or [])
    from app.auth.kyc_compliance import REQUIREMENT_LABELS as _REQ_LABELS
    outstanding_requirements = [
        {
            "key": key,
            "label": (
                missing_labels[i]
                if i < len(missing_labels)
                else _REQ_LABELS.get(key, key.replace("_", " ").title())
            ),
            "url": _requirement_fill_url(key),
        }
        for i, key in enumerate(missing_keys)
    ]

    return render_template('kyc/status.html',
                           records=records,
                           kyc_info=kyc_info,
                           verification_status=verification_status,
                           outstanding_requirements=outstanding_requirements,
                           reupload_requests=_get_individual_reupload_requests(records),
                           organisation_reupload_requests=(
                               _get_organisation_reupload_requests(user_orgs)
                           ))


def _get_verified_id_types(user_id):
    """
    Return the set of ``id_type`` values the user has already verified.

    Used to gate the individual upload form so a document type that compliance
    has already approved is not re-prompted / re-submitted. Compliance-requested
    replacements bypass this gate via the dedicated reupload token flow.
    """
    from app.kyc.models import KycRecord

    VERIFIED = {"verified", "approved"}
    verified = set()
    for record in KycRecord.query.filter_by(user_id=user_id).all():
        if (record.status or "pending").lower() in VERIFIED and record.id_type:
            verified.add(record.id_type.lower())
    return verified


def _get_open_id_types(user_id):
    """
    Return the set of ``id_type`` values with a submission still under review.

    Used to gate the individual upload form so a document type that is already
    queued for review is not submitted a second time while the first is pending.
    Compliance-requested replacements bypass this gate via the dedicated
    reupload token flow (handled before this branch).
    """
    from app.kyc.models import KycRecord

    OPEN = {"pending", "manual_review", "under_review"}
    open_types = set()
    for record in KycRecord.query.filter_by(user_id=user_id).all():
        if (record.status or "").lower() in OPEN and record.id_type:
            open_types.add(record.id_type.lower())
    return open_types


def _get_user_organisations():
    """Return active organisations for the current user without detached objects."""
    from app.identity.models.organisation_member import OrganisationMember

    return [
        membership.organisation
        for membership in OrganisationMember.query.filter_by(
            user_id=current_user.id, is_active=True
        ).options(
            db.joinedload(OrganisationMember.organisation)
        ).all()
        if membership.organisation and membership.organisation.is_active
    ]


def _request_label(document_key):
    return {
        'document': 'Primary identity document',
        'selfie': 'Verification selfie',
    }.get(document_key, document_key.replace('_', ' ').title())


def _get_individual_reupload_requests(records):
    """Build user-facing replacement links without exposing KYC record IDs."""
    requests = []
    for record in records:
        request_data = get_individual_reupload_request(record.compliance_notes)
        if not request_data:
            continue
        document_key = request_data.get('document_key')
        try:
            token = make_reupload_token(
                kind='individual',
                entity_id=record.id,
                owner_public_id=current_user.public_id,
                document_key=document_key,
            )
        except (TypeError, ValueError):
            continue
        requests.append({
            'token': token,
            'document_key': document_key,
            'label': _request_label(document_key),
            'reason': request_data.get('reason', ''),
            'record_type': record.record_type or record.id_type or 'Identity verification',
        })
    return requests


def _get_organisation_reupload_requests(user_orgs):
    """Build replacement links for every requested KYB document the user can access."""
    requests = []
    for org in user_orgs:
        if not org:
            continue
        documents = OrganisationKYBDocument.query.filter_by(
            organisation_id=org.id,
            is_deleted=False,
        ).all()
        by_document_id = get_organisation_reupload_requests(org.compliance_notes)
        for document in documents:
            request_data = by_document_id.get(str(document.id))
            if not request_data:
                continue
            try:
                token = make_reupload_token(
                    kind='organisation',
                    entity_id=document.id,
                    owner_public_id=current_user.public_id,
                    document_key='document',
                    organisation_id=org.id,
                )
            except (TypeError, ValueError):
                continue
            requests.append({
                'token': token,
                'document_key': 'document',
                'label': request_data.get('document_type') or document.document_type,
                'reason': request_data.get('reason', ''),
                'organisation_name': getattr(org, 'legal_name', None) or getattr(org, 'name', 'Organisation'),
            })
    return requests


def _load_reupload_target(token):
    """Resolve and authorise a replacement token against live database state."""
    payload = load_reupload_token(token, current_user.public_id)
    if payload['kind'] == 'individual':
        record = db.session.get(KycRecord, payload['entity_id'])
        if not record or record.user_id != current_user.id:
            raise ValueError('The requested KYC record is not available')
        request_data = get_individual_reupload_request(record.compliance_notes)
        if not request_data or request_data.get('document_key') != payload.get('document_key'):
            raise ValueError('This KYC replacement request is no longer active')
        return payload, record, None, request_data

    organisation_id = payload.get('organisation_id')
    user_orgs = _get_user_organisations()
    if not any(org.id == organisation_id for org in user_orgs):
        raise ValueError('You are not authorised to replace this organisation document')
    document = db.session.get(OrganisationKYBDocument, payload['entity_id'])
    if not document or document.organisation_id != organisation_id:
        raise ValueError('The requested organisation document is not available')
    org = next(org for org in user_orgs if org.id == organisation_id)
    request_data = get_organisation_reupload_requests(org.compliance_notes).get(
        str(document.id)
    )
    if not request_data:
        raise ValueError('This organisation replacement request is no longer active')
    return payload, document, org, request_data


def _save_selfie_data_url(data_url, doc_key="selfie"):
    """
    Persist a client-captured camera selfie submitted as a base64 data URL.

    The in-browser camera produces a JPEG data URL. Modern browsers inject it
    into the form's ``selfie_file`` via DataTransfer; this path covers
    environments where that is not possible, so the captured selfie still
    reaches the server instead of being silently dropped.
    """
    if not data_url or not data_url.startswith("data:image/"):
        return None
    try:
        import base64 as _base64
        from io import BytesIO
        from werkzeug.datastructures import FileStorage

        header, _, b64 = data_url.partition(",")
        raw = _base64.b64decode(b64)
        content_type = (
            header[len("data:"):].split(";")[0]
            if header.startswith("data:") else "image/jpeg"
        )
        ext = "png" if "png" in content_type else "jpg"
        storage = FileStorage(
            stream=BytesIO(raw),
            filename=f"selfie-captured.{ext}",
            content_type=content_type,
        )
        return _save_uploaded_file(storage, doc_key)
    except Exception as exc:
        current_app.logger.warning(f"KYC selfie data URL failed ({doc_key}): {exc}")
        return None


def _save_uploaded_file(file_storage, doc_key, *, process_async: bool = True):
    """Use the canonical private media pipeline; never treat a filename as a saved file."""
    if not file_storage:
        return None
    filename = (getattr(file_storage, 'filename', '') or '').strip()
    if not filename:
        return None

    try:
        result = MediaService.upload_photo(
            file=file_storage,
            module='kyc',
            entity_id=current_user.public_id,
            uploader_user_id=current_user.id,
            category='other',
            process_async=process_async,
            is_public=False,
        )

        # Normal uploads return the original URL. Deduplicated uploads return
        # an existing media id, so resolve its original object URL explicitly.
        raw_url = result.get('raw_url')
        if not raw_url and result.get('media_id'):
            from app.media.models import Media

            media = db.session.query(Media).filter(
                Media.public_id == result['media_id'],
                Media.is_deleted == False,
            ).first()
            if media and media.storage_key:
                raw_url = MediaService.get_original_url(media)

        if not raw_url:
            current_app.logger.error(
                "KYC upload %s did not produce a durable media URL (filename=%s)",
                doc_key,
                filename,
            )
            return None
        return raw_url
    except Exception as exc:
        current_app.logger.exception("KYC file upload failed for %s: %s", doc_key, exc)
        return None


def _validate_organisation_kyb_media_reference(reference, user):
    """Require a private application Media reference owned by the submitter.

    External provider URLs are not accepted for new KYB submissions. Historical
    URL values remain unchanged on existing records pending separate inventory.
    """
    from urllib.parse import unquote, urlsplit
    import uuid as uuid_lib
    from app.media.models import Media

    raw = str(reference or "").strip()
    if not raw:
        raise ValueError("An organisation document reference is required.")

    parsed_reference = urlsplit(raw)
    if parsed_reference.scheme or parsed_reference.netloc:
        raise ValueError(
            "Organisation KYB documents must use an application-owned Media reference; external URLs are not accepted."
        )
    path = parsed_reference.path or raw
    parts = path.strip("/").split("/")
    media_public_id = None
    storage_key = None
    is_internal_media_reference = False

    if len(parts) >= 4 and parts[:3] == ["api", "media", "files"]:
        storage_key = unquote("/".join(parts[3:]))
        is_internal_media_reference = True
    elif (
        len(parts) >= 3
        and parts[:2] == ["api", "media"]
        and parts[2] not in {"files", "accommodation-photos"}
    ):
        media_public_id = parts[2]
        is_internal_media_reference = True
    elif "/" not in raw and "://" not in raw:
        try:
            media_public_id = str(uuid_lib.UUID(raw))
            is_internal_media_reference = True
        except (ValueError, TypeError, AttributeError):
            raise ValueError(
                "Organisation KYB documents must be uploaded through Pamoja; external URLs are not accepted."
            )

    if not is_internal_media_reference:
        raise ValueError(
            "Organisation KYB documents must be uploaded through Pamoja; external URLs are not accepted."
        )

    query = db.session.query(Media).filter(
        Media.module == "kyc",
        Media.is_deleted == False,
    )
    if media_public_id:
        query = query.filter(Media.public_id == media_public_id)
    else:
        query = query.filter(Media.storage_key == storage_key)
    media = query.first()

    if (
        not media
        or not user
        or media.uploaded_by != user.id
        or str(media.entity_id) != str(user.public_id)
    ):
        raise ValueError(
            "An application media reference for organisation KYB must belong "
            "to the account submitting the document."
        )

    return raw


@kyc_bp.route('/verify/upload', methods=['GET', 'POST'], endpoint='upload')
@login_required
@require_fresh_user
def verify_upload():
    """Upload KYC documents for individuals or organization KYB."""
    user_orgs = _get_user_organisations()
    records = KycRecord.query.filter_by(user_id=current_user.id).order_by(
        KycRecord.id.desc()
    ).all()
    individual_reupload_requests = _get_individual_reupload_requests(records)
    organisation_reupload_requests = _get_organisation_reupload_requests(user_orgs)

    preselect_id_type = request.args.get('preselect', '').strip().lower() if request.method == 'GET' else ''

    if request.method == 'POST':
        replacement_token = request.form.get('reupload_token', '').strip()
        if replacement_token:
            try:
                payload, target, organisation, request_data = _load_reupload_target(
                    replacement_token
                )
                replacement_file = request.files.get('replacement_file')
                replacement_ref = None
                if replacement_file and replacement_file.filename:
                    replacement_ref = _save_uploaded_file(
                        replacement_file, payload.get('document_key', 'document')
                    )
                if not replacement_ref:
                    raise ValueError('Please upload the requested replacement document through Pamoja.')

                if payload['kind'] == 'individual':
                    document_key = payload['document_key']
                    if document_key == 'document':
                        target.document_url = replacement_ref
                    else:
                        target.selfie_url = replacement_ref
                    target.status = 'pending'
                    target.compliance_status = 'pending'
                    target.compliance_notes = clear_individual_reupload_request(
                        target.compliance_notes
                    )
                    target.checked_by = None
                    target.compliance_reviewed_at = None
                    target.compliance_reviewed_by = None
                    target.rejection_reason = None
                else:
                    replacement_ref = _validate_organisation_kyb_media_reference(
                        replacement_ref, current_user
                    )
                    target.storage_key = replacement_ref
                    target.checksum = kyb_storage_reference_checksum(replacement_ref)
                    target.verification_status = 'pending'
                    organisation.compliance_notes = clear_organisation_reupload_request(
                        organisation.compliance_notes,
                        document_id=target.id,
                    )
                    organisation.compliance_status = 'pending'
                    organisation.compliance_reviewed_at = None
                    organisation.compliance_reviewed_by = None

                db.session.commit()
                flash(
                    'The requested replacement was submitted and is back in compliance review.',
                    'success',
                )
                return redirect(url_for('kyc.status'))
            except ValueError as exc:
                db.session.rollback()
                flash_form_error(str(exc))
                return redirect(url_for('kyc.upload', reupload=replacement_token))
            except Exception as exc:
                db.session.rollback()
                current_app.logger.exception('KYC replacement submission failed')
                flash_form_error(f'Could not submit the replacement document: {exc}')
                return redirect(url_for('kyc.upload', reupload=replacement_token))

        kyc_type = request.form.get('kyc_type', 'individual')
        pending_requests = (
            individual_reupload_requests
            if kyc_type == 'individual'
            else organisation_reupload_requests
        )
        if pending_requests:
            flash_form_error(
                'A compliance reviewer requested a specific replacement. '
                'Please use the replacement link shown below instead of starting a new submission.'
            )
            return redirect(url_for('kyc.upload', reupload=pending_requests[0]['token']))

        if kyc_type == 'organization':
            # ── Organization KYB ────────────────────────────────────────────
            org_id = request.form.get('org_id')
            org_doc_type = request.form.get('org_doc_type')
            org_doc_number = request.form.get('org_doc_number', '')

            if not all([org_id, org_doc_type]):
                flash_form_error('Organisation and document type are required.')
                return redirect(url_for('kyc.upload'))

            # Verify user belongs to the org BEFORE creating a Media object.
            # ``user_orgs`` is the authorized membership set; the selected
            # identifier is resolved only against that set so persistence uses
            # an internal ID derived from verified membership.
            selected_identifier = (org_id or '').strip()
            selected_org = next(
                (
                    o for o in user_orgs
                    if (o.slug and o.slug == selected_identifier)
                    or (o.org_id and o.org_id == selected_identifier)
                ),
                None,
            )
            if selected_org is None:
                flash_form_error('You are not authorized to submit documents for this organization.')
                return redirect(url_for('kyc.upload'))
            org_id_int = selected_org.id

            # Organisation KYB evidence must enter the unified private Media pipeline.
            org_doc_file = request.files.get('org_doc_file')
            if not org_doc_file or not (org_doc_file.filename or '').strip():
                flash_form_error('Upload the organisation document file through Pamoja.')
                return redirect(url_for('kyc.upload'))
            try:
                org_document_ref = _save_uploaded_file(org_doc_file, 'org_document')
            except ValueError as exc:
                db.session.rollback()
                flash_form_error(str(exc))
                return redirect(url_for('kyc.upload'))
            if not org_document_ref:
                flash_form_error('The organisation document could not be stored securely. Please try again.')
                return redirect(url_for('kyc.upload'))

            try:
                org_document_ref = _validate_organisation_kyb_media_reference(
                    org_document_ref, current_user
                )
            except ValueError as exc:
                flash_form_error(str(exc))
                return redirect(url_for('kyc.upload'))

            try:
                checksum = kyb_storage_reference_checksum(org_document_ref)
                kyb_doc = OrganisationKYBDocument(
                    organisation_id=org_id_int,
                    document_type=org_doc_type,
                    storage_key=org_document_ref,
                    checksum=checksum,
                    verification_status="pending"
                )
                db.session.add(kyb_doc)
                db.session.commit()
                flash('Organization KYB document submitted successfully! It will be reviewed shortly.', 'success')
                return redirect(url_for('kyc.status'))
            except Exception as e:
                db.session.rollback()
                flash_form_error(f'Error submitting organization document: {str(e)}')
                return redirect(url_for('kyc.upload'))

        else:
            # ── Individual KYC ──────────────────────────────────────────────
            id_type = request.form.get('id_type')
            id_number = request.form.get('id_number')

            # Special case: selfie-only submission (no document required)
            is_selfie_only = (id_type == "selfie")

            # Canonical identity (single entry): when the submitted document
            # type matches the identification already held in UserProfile, the
            # ID number is read from the canonical profile — never re-entered —
            # so the verification record cannot diverge from the identity bank.
            try:
                canonical_identity = get_canonical_identity(current_user)
            except Exception:
                canonical_identity = None
            if (
                canonical_identity is not None
                and canonical_identity.id_type
                and canonical_identity.id_type == id_type
                and canonical_identity.id_number
            ):
                id_number = canonical_identity.id_number

            # Reject document types the Owner/Super Admin have disabled.
            # Skip for selfie-only submissions.
            if not is_selfie_only:
                from app.kyc_config_schema import get_kyc_settings
                accepted_id_types = [
                    t.lower() for t in get_kyc_settings().get(
                        "kyc_accepted_id_types",
                        ["national_id", "passport", "driver_license", "voter_card"],
                    )
                ]
                if id_type and id_type.lower() not in accepted_id_types:
                    flash_form_error(
                        f'{id_type} verification is not currently accepted. '
                        'Please choose an accepted document type.'
                    )
                    return redirect(url_for('kyc.upload'))

            # Per-type gate: do not re-accept a document type compliance has
            # already verified. Users must use the compliance-issued replacement
            # link instead of starting a fresh submission for that type.
            # Skip for selfie-only submissions.
            if not is_selfie_only and id_type and id_type.lower() in _get_verified_id_types(current_user.id):
                flash_form_error(
                    f'You have already verified a {id_type} document. '
                    'If compliance requested a clearer copy, use the replacement '
                    'link shown on this page.'
                )
                return redirect(url_for('kyc.upload'))

            # Per-type gate: do not accept a duplicate submission while a
            # document type of the same kind is already queued for review. The
            # first submission stands; the user is told to wait for the outcome.
            # Skip for selfie-only submissions.
            if not is_selfie_only and id_type and id_type.lower() in _get_open_id_types(current_user.id):
                flash_form_error(
                    f'Your {id_type} document is already submitted and under '
                    'review. You will be notified once the review is complete — '
                    'please do not submit it again.'
                )
                return redirect(url_for('kyc.upload'))

            # New evidence must be uploaded through the private Media pipeline;
            # externally hosted URLs are retained only on historical KYC rows.
            document_url = None
            doc_file = request.files.get('kyc_doc_file')
            selfie_url = None
            selfie_file = request.files.get('selfie_file')
            try:
                if doc_file and doc_file.filename:
                    document_url = _save_uploaded_file(doc_file, 'document')
                if selfie_file and selfie_file.filename:
                    selfie_url = _save_uploaded_file(selfie_file, 'selfie')
            except ValueError as exc:
                db.session.rollback()
                flash_form_error(str(exc))
                return redirect(url_for('kyc.upload'))

            # Fallback: a camera-captured selfie sent as a base64 data URL (see
            # _save_selfie_data_url). Ensures the selfie reaches the server even
            # where the browser cannot inject a File into the form input.
            if not selfie_url:
                selfie_url = _save_selfie_data_url(
                    request.form.get('selfie_data_url', '').strip()
                )

            # Cross-device pairing: consume a selfie captured on a companion
            # phone via the sealed "scan & selfie" flow (see selfie_pair.py).
            # The cargo is consumed exactly once and is bound to this user.
            if not selfie_url:
                pair_nonce = request.form.get('selfie_pair_nonce', '').strip()
                if pair_nonce:
                    from app.kyc.selfie_pair import consume_pair
                    paired_url, pair_reason = consume_pair(pair_nonce, current_user.id)
                    if pair_reason == 'ok':
                        selfie_url = paired_url
                    else:
                        flash_form_error(
                            'The phone selfie is not ready yet, or this pairing '
                            'link has expired. Pair your phone again or use the '
                            'on-device camera instead.'
                        )
                        return redirect(url_for('kyc.upload'))

            if is_selfie_only:
                # Selfie-only submission: require selfie, not id_number or document_url
                if not selfie_url:
                    flash_form_error(
                        'A selfie is required. '
                        'Please capture a live selfie (camera, photo upload, or phone pairing).'
                    )
                    return redirect(url_for('kyc.upload'))
            else:
                # Regular submission requires a document stored through Media.
                if not all([id_type, id_number, document_url]):
                    flash_form_error('ID type, ID number, and an uploaded document are required.')
                    return redirect(url_for('kyc.upload'))

                # Selfie is mandatory for identity-bearing document types only.
                # Evidence-only types (address, TIN, income source, bank reference)
                # do not require it; a selfie stays optional for those.
                if id_type.lower() in _IDENTITY_ID_TYPES and not selfie_url:
                    flash_form_error(
                        'A selfie is required to verify an identity document. '
                        'Please capture a live selfie (camera, photo upload, or phone pairing).'
                    )
                    return redirect(url_for('kyc.upload'))

            # Create KYC record FIRST with raw selfie_url, so it's visible to moderators immediately
            # Media processing happens after, and any failure won't block KYC record creation
            try:
                if is_selfie_only:
                    record = KycService.submit_kyc(
                        user_id=current_user.id,
                        id_type="selfie",
                        id_number="",
                        document_url=None,
                        selfie_url=selfie_url,
                        record_type="selfie_verification",
                    )
                else:
                    record = KycService.submit_kyc(
                        user_id=current_user.id,
                        id_type=id_type,
                        id_number=id_number,
                        document_url=document_url,
                        selfie_url=selfie_url,
                        record_type=f"{id_type}_verification",
                        address_line1=request.form.get('address_line1'),
                        address_line2=request.form.get('address_line2'),
                        city=request.form.get('city'),
                        state=request.form.get('state'),
                        postal_code=request.form.get('postal_code'),
                        country=_normalize_country_iso2(request.form.get('country')),
                    )
                flash('Documents uploaded successfully! They will be reviewed shortly.', 'success')
                return redirect(url_for('kyc.status'))
            except Exception as e:
                # User-friendly error: hide SQL/psycopg2 internals
                msg = str(e)
                if 'psycopg2.OperationalError' in msg or 'server closed the connection' in msg:
                    user_msg = 'Upload processing hit a temporary database issue. Please try again in a moment.'
                elif 'Session' in msg and 'rollback' in msg:
                    user_msg = 'A temporary system error occurred. Please try uploading again.'
                elif 'Redis' in msg or 'Celery' in msg or 'redis' in msg.lower():
                    user_msg = 'Background processing is temporarily unavailable. Your upload was saved and will be processed shortly.'
                else:
                    user_msg = 'Error uploading documents. Please try again or contact support if it persists.'
                flash_form_error(user_msg)
                return redirect(url_for('kyc.upload'))

    requested_reupload = None
    replacement_token = request.args.get('reupload', '').strip()
    if replacement_token:
        try:
            payload, target, organisation, request_data = _load_reupload_target(
                replacement_token
            )
            requested_reupload = {
                'token': replacement_token,
                'kind': payload['kind'],
                'document_key': payload.get('document_key', 'document'),
                'label': (
                    _request_label(payload.get('document_key', 'document'))
                    if payload['kind'] == 'individual'
                    else request_data.get('document_type') or target.document_type
                ),
                'reason': request_data.get('reason', ''),
                'record': target if payload['kind'] == 'individual' else None,
                'organisation_name': (
                    getattr(organisation, 'legal_name', None)
                    or getattr(organisation, 'name', 'Organisation')
                    if organisation else None
                ),
            }
        except ValueError as exc:
            flash_form_error(str(exc))

    if not requested_reupload:
        all_requests = individual_reupload_requests + organisation_reupload_requests
        if len(all_requests) == 1:
            replacement_token = all_requests[0]['token']
            try:
                payload, target, organisation, request_data = _load_reupload_target(
                    replacement_token
                )
                requested_reupload = {
                    'token': replacement_token,
                    'kind': payload['kind'],
                    'document_key': payload.get('document_key', 'document'),
                    'label': all_requests[0]['label'],
                    'reason': request_data.get('reason', ''),
                    'record': target if payload['kind'] == 'individual' else None,
                    'organisation_name': all_requests[0].get('organisation_name'),
                }
            except ValueError:
                pass

    in_org_context = is_acting_as_organization()
    active_org_id = get_current_org_id() if in_org_context else None
    active_org_slug = None
    if active_org_id:
        from app.auth.context import _organisation_public_id_to_slug
        active_org_slug = _organisation_public_id_to_slug(active_org_id)
    # Show only the form relevant to the active context.
    # Org context  -> Organization KYB only (no individual form).
    # Individual   -> Individual KYC only (no organization form).
    show_individual = not in_org_context
    show_organization = in_org_context

    verified_id_types = _get_verified_id_types(current_user.id)

    from app.kyc_config_schema import get_kyc_settings
    accepted_id_types = get_kyc_settings().get(
        "kyc_accepted_id_types",
        ["national_id", "passport", "driver_license", "voter_card"],
    )

    # Canonical identity (single entry): personal identity lives in
    # UserProfile (set during onboarding / NIRA / profile completion). KYC
    # reads it here so the form never re-asks for identity details already
    # held. Any canonical-resolution failure degrades to the existing form.
    try:
        canonical_identity = get_canonical_identity(current_user)
    except Exception:
        canonical_identity = None

    canonical_id_type = None
    canonical_id_number = None
    canonical_country = None
    canonical_city = None
    canonical_full_name = ''
    if canonical_identity is not None:
        profile = getattr(canonical_identity, 'profile', None)
        canonical_id_type = canonical_identity.id_type
        canonical_id_number = canonical_identity.id_number
        canonical_country = _normalize_country_iso2(getattr(profile, 'country', None)) if profile is not None else None
        canonical_city = getattr(profile, 'city', None) if profile is not None else None
        canonical_full_name = (canonical_identity.full_name or '').strip()

    canonical_lock = bool(
        canonical_id_number
        and canonical_id_type
        and preselect_id_type
        and preselect_id_type == canonical_id_type
    )

    # Partial identity: a user may arrive at the evidence upload without a
    # canonical full name (no profile-first step). This form deliberately
    # collects ONLY the evidence document + id_type/id_number - never
    # full name / DOB. The canonical id_number/type are prefilled and locked
    # when available. Missing profile identity is not this form's concern.

    # ── Fillable options for the individual dropdown ─────────────────────────
    # Already-approved document types are immutable: they are removed entirely
    # rather than shown disabled, so the form can never re-present fields the
    # user has already provided. Identity-bearing types are also removed once
    # identity is verified (a second identity doc is not a fillable gap). The
    # dropdown therefore lists only what the user genuinely still needs.
    _option_label = dict(_KYC_ID_TYPE_OPTIONS)

    def _offered_options():
        _label = lambda _t: _option_label.get(_t, _t.replace("_", " ").title())
        remaining = [t for t in accepted_id_types if t not in verified_id_types]
        if _IDENTITY_ID_TYPES & verified_id_types:
            return [(_t, _label(_t)) for _t in remaining if _t not in _IDENTITY_ID_TYPES]
        return [(_t, _label(_t)) for _t in remaining]

    id_type_options = _offered_options()
    identity_verified = bool(_IDENTITY_ID_TYPES & verified_id_types)

    # Check if user needs a selfie (biometric scope missing but identity verified)
    scope = _aggregate_kyc_scope(current_user.id)
    needs_selfie = identity_verified and not scope.get("biometric", False)

    # Compute individual_immutable BEFORE adding selfie to options
    # If no other options exist, we want individual_immutable=True so the template
    # can show the dedicated selfie-only form via the 'elif individual_immutable and needs_selfie' branch.
    individual_immutable = not id_type_options

    # Only add selfie to dropdown options if there are already other fillable options.
    # If individual_immutable is True, the template will show the selfie-only form instead.
    if needs_selfie and not individual_immutable:
        id_type_options.append(("selfie", "Selfie / Biometric"))
    all_orgs_verified = bool(user_orgs) and all(
        getattr(org, "verification_status", None) == "verified" for org in user_orgs
    )

    return render_template('kyc/verify_upload.html',
                            user_orgs=user_orgs,
                            in_org_context=in_org_context,
                            active_org_id=active_org_id,
                            active_org_slug=active_org_slug,
                            show_individual=show_individual,
                            show_organization=show_organization,
                            verified_id_types=verified_id_types,
                            accepted_id_types=accepted_id_types,
                            id_type_options=id_type_options,
                            identity_verified=identity_verified,
                            individual_immutable=individual_immutable,
                            all_orgs_verified=all_orgs_verified,
                            identity_id_types=sorted(_IDENTITY_ID_TYPES),
                            reupload_requests=individual_reupload_requests,
                            organisation_reupload_requests=organisation_reupload_requests,
                            requested_reupload=requested_reupload,
                            preselect_id_type=preselect_id_type,
                            canonical_id_type=canonical_id_type,
                            canonical_id_number=canonical_id_number,
                            canonical_country=canonical_country,
                            canonical_city=canonical_city,
                            canonical_full_name=canonical_full_name,
                            canonical_lock=canonical_lock,
                            needs_selfie=needs_selfie)


# ============================================================================
# MODERATOR ROUTES (VIEW ONLY)
# ============================================================================

@kyc_bp.route("/moderate")
@login_required
@require_moderator
def moderate():
    """Show all KYC records for moderators (same data as admin view)"""
    
    # Show all records, not just pending
    all_records = KycRecord.query.order_by(KycRecord.created_at.desc()).all()
    
    # Audit log for moderator viewing
    from app.audit.comprehensive_audit import AuditService
    AuditService.security(
        event_type="moderator_view_kyc",
        severity="info",
        description=f"Moderator {current_user.id} viewed all KYC records",
        user_id=current_user.id,
        ip_address=request.remote_addr,
    )
    
    return render_template('kyc/moderate.html', records=all_records, is_moderator=True)


@kyc_bp.route("/moderate/document/<int:id>")
@login_required
@require_moderator
def moderate_document(id):
    """Show single KYC document for review (view-only for moderators)"""
    
    record = KycRecord.query.get_or_404(id)
    
    return render_template('kyc/moderate_document.html', record=record)


# Cross-device "scan & selfie" phone pairing routes. Registered last so the
# module can import the blueprint above without a circular import.
def _register_selfie_pair_routes():
    try:
        from app.kyc.selfie_pair import register_selfie_pair_routes
        register_selfie_pair_routes(kyc_bp)
    except Exception as exc:  # pragma: no cover - fail-safe
        import logging
        logging.getLogger(__name__).warning(
            f"KYC selfie pairing routes not registered: {exc}"
        )


_register_selfie_pair_routes()
