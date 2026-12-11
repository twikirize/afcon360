"""DEVELOPMENT-ONLY — DO NOT SHIP IN PRODUCTION

Verification harness for the transport review-console node.

Proves, in-process against the real application and the real local database:
  1. the merged ``can_go_live()`` gate model is READY-EQUIVALENT to the pre-merge
     two-pair model across the full input space (nothing silently unblocks or
     blocks a driver), and emits one row per requirement concept;
  2. the merged rows still explain themselves (hint integrity);
  3. every touched template compiles;
  4. the operator review console is reachable and writable for reviewer roles and
     refused for everyone else, with each decision persisted in ``audit_logs``
     (not only in the log file) and with the reason the driver panel renders;
  5. empty-reason and unknown actions mutate nothing, an invented tier is
     refused, and ``next`` cannot point off-site;
  6. driver surfaces show the collapsed rows while the admin page shows the
     granular gates, and BOTH gate branches (normal and admin-override) are
     rendered by temporarily flipping the override on the live row;
  7. every rendered form carries a CSRF field.

SIDE EFFECTS, by design: it writes to the local driver/vehicle rows named below
and restores them exactly afterwards (``restore()``), including the
``driver_metadata`` blob whose admin-override flag the two-branch test flips, and it
appends immutable rows to ``audit_logs`` -- that table is a trail, so those probe rows
are left in place and their count is printed. It never creates users, roles or schema.
The restore is registered with ``atexit`` because an early crash once left the
seeded values in the local database: a probe that mutates real rows must undo
them even when it dies mid-run.
"""
import atexit
import copy
import itertools
import re
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app import create_app
from app.extensions import db

app = create_app()

NOW = datetime.now(timezone.utc)
FUTURE = NOW + timedelta(days=365)
PAST = NOW - timedelta(days=30)

# Probe targets in the local development database. Driver 28 is the profile the
# review console was built around; vehicle 24 is the one assigned to it, so a
# vehicle decision here reconciles a driver this harness already restores.
DRIVER_ID = 28
VEHICLE_ID = 24
REVIEWER_ROLES = ("owner", "super_admin", "admin", "transport_admin",
                  "compliance_officer", "moderator")

# Only real columns (see DriverProfile). ``license_number`` is a hybrid property
# over ``license_number_encrypted`` and is deliberately not touched.
DRIVER_COLUMNS = (
    "compliance_status", "verification_tier", "license_verified",
    "license_verified_at", "license_verified_by", "license_expiry",
    "is_online", "is_available",
)
VEHICLE_COLUMNS = (
    "status", "insurance_verified", "insurance_policy_number",
    "insurance_provider", "insurance_expiry", "clarification_reason",
    "clarification_requested_at", "clarification_requested_by",
)

# ---------------------------------------------------------------------------
# 1. Readiness equivalence: merged gates vs the pre-merge gate pairs
# ---------------------------------------------------------------------------
# The reference below is a literal transcription of the composition that
# ``can_go_live`` performed BEFORE the merge (``licence`` + ``licence_verified``
# and ``vehicle`` + ``vehicle_verification`` as separate required gates), so a
# behavioural drift shows up as a probe failure instead of a silent policy
# change in production.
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
    """Build the fake DriverProfile the gate reads (no DB rows involved)."""
    vehicle = None
    if d["vehicle_assigned"]:
        vehicle = SimpleNamespace(
            id=1, license_plate="UBQ-001", status="active" if d["docs_ok"] else "pending",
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


AXIS = (
    "profile_ok", "blocked_ok", "approved_ok", "kyc_ok", "tier_ok",
    "licence_present", "licence_not_expired", "license_verified",
    "requires_vehicle", "vehicle_assigned", "docs_ok",
    "override_active", "setting_on",
)

from app.transport.services import go_live_service  # noqa: E402


def merged_ready(combo):
    """Run the real merged gate model with KYC + the DB setting pinned.

    Both authorities are imported *inside* ``can_go_live`` from their modules, so
    patching the module attribute is what the function actually observes.
    """
    import app.auth.kyc_compliance as kyc_mod
    import app.transport.models as models_mod

    kyc_backup = kyc_mod.driver_go_live_kyc_qualified
    setting_backup = models_mod.get_setting

    def fake_kyc_qualified(_user_id):
        return combo["kyc_ok"]

    def fake_get_setting(key, default=None):
        if key == "require_vehicle_verification_for_go_live":
            return combo["setting_on"]
        return setting_backup(key, default)

    kyc_mod.driver_go_live_kyc_qualified = fake_kyc_qualified
    models_mod.get_setting = fake_get_setting
    try:
        return go_live_service.can_go_live(make_driver(combo))
    finally:
        kyc_mod.driver_go_live_kyc_qualified = kyc_backup
        models_mod.get_setting = setting_backup


with app.app_context():
    mismatches = []
    key_drift = set()
    hint_contract_breaks = []
    rows_checked = 0
    for values in itertools.product([False, True], repeat=len(AXIS)):
        combo = dict(zip(AXIS, values))
        checklist = merged_ready(combo)
        keys = [c.key for c in checklist.checks]
        key_drift.add(tuple(keys))
        expected = legacy_ready(**combo)
        rows_checked += 1
        if checklist.ready != expected:
            mismatches.append((combo, checklist.ready, expected, keys))
        # The merged ``vehicle`` row inherits the exact hint substring that
        # tests/transport/test_marketplace_operational_flow.py:367 asserts for an
        # unassigned on-demand driver.  Checking it across the whole matrix (not
        # on one live row) proves the contract survives the merge deterministically.
        # The override branch is deliberately excluded: there the vehicle row keeps
        # its pre-merge formula and reports ok whenever the setting is off.
        if (not combo["override_active"] and combo["requires_vehicle"]
                and not combo["vehicle_assigned"]):
            row = next((c for c in checklist.checks if c.key == "vehicle"), None)
            if row is None or row.ok or "requires an assigned vehicle" not in row.hint:
                hint_contract_breaks.append(
                    (combo, None if row is None else (row.ok, row.hint)))

    print(f"MATRIX_ROWS_CHECKED {rows_checked}")
    print("DISTINCT_GATE_KEY_SETS", len(key_drift))
    for ks in sorted(key_drift):
        print("  KEYS", list(ks))
    assert not mismatches, f"READINESS_DRIFT {len(mismatches)} combos, first={mismatches[0]}"
    assert not hint_contract_breaks, (
        f"VEHICLE_HINT_CONTRACT_BROKEN {len(hint_contract_breaks)} combos, "
        f"first={hint_contract_breaks[0]}")
    assert len(key_drift) <= 2, "unexpected gate composition branches"
    for ks in key_drift:
        assert "licence_verified" not in ks, "duplicate licence gate still emitted"
        assert "vehicle_verification" not in ks, "duplicate vehicle gate still emitted"
        assert "driver_certification" not in ks, "duplicate certification key still emitted"
    print("READINESS_EQUIVALENCE_OK")
    print("VEHICLE_HINT_CONTRACT_OK")

# ---------------------------------------------------------------------------
# 2. Hint integrity: the merged rows still explain themselves
# ---------------------------------------------------------------------------
from app.transport.models import DriverProfile, Vehicle  # noqa: E402

with app.app_context():
    profile = db.session.get(DriverProfile, DRIVER_ID)
    assert profile is not None, f"probe expects local driver profile {DRIVER_ID}"
    checklist = go_live_service.can_go_live(profile)
    by_key = {c.key: c for c in checklist.checks}
    print("LIVE_DRIVER_KEYS", list(by_key))
    lic = by_key["licence"]
    assert lic.label == "Driver licence (verified)", lic.label
    assert lic.hint == "" or any(
        phrase in lic.hint
        for phrase in ("Add your driver licence", "no expiry date on file",
                       "has expired", "reviewed and verified")
    ), f"licence row gives no usable reason: {lic.hint!r}"
    veh = by_key["vehicle"]
    assert veh.label == "Verified vehicle", veh.label
    if not veh.ok:
        # The unassigned case is proven across the whole matrix above; here the
        # live row may be failing on documents, which must still be explained.
        assert veh.hint, "vehicle row fails without explaining why"
    print("HINT_INTEGRITY_OK")

# ---------------------------------------------------------------------------
# 2b. Licence hint contract: the merged row names the ACTUAL missing fact
# ---------------------------------------------------------------------------
# The live browser pass caught the merged gate telling a driver with no expiry
# date on file that their licence "has expired".  Readiness is unchanged in that
# case, so the 8192-row equivalence matrix cannot see it -- these rows pin the
# wording AND the ok flag for every licence situation the gate can meet.
LICENCE_CASES = (
    ("no number at all", None, None, False, False,
     "Add your driver licence number"),
    ("number, no expiry recorded", "L1234567", None, False, False,
     "no expiry date on file"),
    ("number, expired", "L1234567", PAST, False, False,
     "has expired"),
    ("number, valid, unverified", "L1234567", FUTURE, False, False,
     "reviewed and verified"),
    ("number, expired, verified", "L1234567", PAST, True, False,
     "has expired"),
    ("complete", "L1234567", FUTURE, True, True, ""),
)

for label, number, expiry, verified, expect_ok, expect_phrase in LICENCE_CASES:
    case_driver = SimpleNamespace(
        id=1, is_deleted=False, user_id=1, driver_code="DRV0001",
        driver_metadata={}, compliance_status="approved",
        verification_tier="platform_verified", license_number=number,
        license_expiry=expiry, license_verified=verified,
        current_vehicle=None, service_types=["city_tour"],
    )
    item = next(c for c in go_live_service.can_go_live(case_driver).checks
                if c.key == "licence")
    assert item.ok is expect_ok, f"licence case {label!r} readiness: {item.ok}"
    if expect_phrase:
        assert expect_phrase in item.hint, (
            f"licence case {label!r} does not name the missing fact: {item.hint!r}")
    else:
        assert item.hint == "", f"satisfied licence row still hints: {item.hint!r}"
print("LICENCE_HINT_CONTRACT_OK")

# ---------------------------------------------------------------------------
# 3. Every touched template compiles
# ---------------------------------------------------------------------------
TOUCHED_TEMPLATES = (
    "transport/admin/driver_detail.html",
    "transport/admin/vehicle_detail.html",
    "transport/drivers/show.html",
    "transport/drivers/verification.html",
    "transport/driver/base.html",
    "transport/driver/driver_dashboard.html",
    "transport/driver/go_live_checklist.html",
)

with app.app_context():
    for name in TOUCHED_TEMPLATES:
        app.jinja_env.get_template(name)          # raises on a syntax error
    print("JINJA_COMPILE_OK", len(TOUCHED_TEMPLATES))

# ---------------------------------------------------------------------------
# 4. Operator console: roles, writes, refusal, persisted audit
# ---------------------------------------------------------------------------
from app.identity.models.user import User  # noqa: E402
from sqlalchemy import text as _sql  # noqa: E402

failures = []
stats = {"run": 0}


def expect(condition, label, detail=""):
    stats["run"] += 1
    if condition:
        print(f"  ok   {label}")
    else:
        failures.append(f"{label} :: {detail}")
        print(f"  FAIL {label} :: {detail}")


with app.app_context():
    # One account per reviewer role. Picking the pair together matters: an id and
    # a public_id aggregated separately can name two different users.
    role_users = {}
    pairs = db.session.execute(_sql(
        "select r.name, u.id, u.public_id::text from roles r "
        "join user_roles ur on ur.role_id = r.id "
        "join users u on u.id = ur.user_id "
        "where r.name = any(:roles) order by r.name, u.id"
    ), {"roles": list(REVIEWER_ROLES)}).fetchall()
    for role_name, uid, pub in pairs:
        role_users.setdefault(role_name, (uid, pub))

    driver = db.session.get(DriverProfile, DRIVER_ID)
    vehicle = db.session.get(Vehicle, VEHICLE_ID)
    assert vehicle is not None, f"probe expects local vehicle {VEHICLE_ID}"
    DRIVER_CODE = driver.driver_code
    DRIVER_USER_PUB = getattr(db.session.get(User, driver.user_id), "public_id", None)

    # The negative test needs an account that provably holds NO reviewer role.
    # Profile 28's own user used to qualify, but a demo driver who gets promoted
    # (which is exactly what happened on this database during the live pass)
    # silently converts the whole section into a passing no-op.  So the probe
    # checks, and if the profile owner is now a reviewer it hunts for a plain one
    # and prints which account it settled on.
    def _is_reviewer(user_id):
        return bool(db.session.execute(_sql(
            "select 1 from user_roles ur join roles r on r.id = ur.role_id "
            "where ur.user_id = :u and r.name = any(:roles) limit 1"),
            {"u": user_id, "roles": list(REVIEWER_ROLES)}).first())

    if not _is_reviewer(driver.user_id):
        NEGATIVE_USER_ID, NEGATIVE_USER_PUB = driver.user_id, DRIVER_USER_PUB
    else:
        row = db.session.execute(_sql(
            "select u.id, u.public_id::text from users u "
            "join driver_profiles dp on dp.user_id = u.id "
            "where dp.is_deleted = false and not exists ("
            "  select 1 from user_roles ur join roles r on r.id = ur.role_id "
            "  where ur.user_id = u.id and r.name = any(:roles)) "
            "order by dp.id limit 1"),
            {"roles": list(REVIEWER_ROLES)}).first()
        NEGATIVE_USER_ID, NEGATIVE_USER_PUB = (row[0], row[1]) if row else (None, None)
    print(f"NEGATIVE_ACCOUNT user_id={NEGATIVE_USER_ID} "
          f"reviewer={_is_reviewer(NEGATIVE_USER_ID) if NEGATIVE_USER_ID else None}")

    SNAPSHOT = {
        "driver": {k: getattr(driver, k) for k in DRIVER_COLUMNS},
        "vehicle": {k: getattr(vehicle, k) for k in VEHICLE_COLUMNS},
        "driver_metadata": copy.deepcopy(driver.driver_metadata),
    }
    AUDIT_BASE = db.session.execute(_sql("select coalesce(max(id),0) from audit_logs")).scalar()

    print(f"PROBE_TARGETS driver={DRIVER_ID}/{DRIVER_CODE} vehicle={VEHICLE_ID} "
          f"licence_on_file={bool(driver.license_number)} audit_max={AUDIT_BASE}")
    print("ROLE_USERS", {r: v[0] for r, v in sorted(role_users.items())})
    missing = [r for r in REVIEWER_ROLES if r not in role_users]
    print("ROLE_USERS_MISSING", missing)

DRIVER_URL = f"/transport/admin/drivers/{DRIVER_ID}/review"
VEHICLE_URL = f"/transport/admin/vehicles/{VEHICLE_ID}/review"
DETAIL_URL = f"/transport/admin/drivers/{DRIVER_CODE}/detail"


def login_as(client, public_id):
    """Establish a session the way Flask-Login stores one (public_id, not PK).

    The owner-MFA guard (``app/__init__.py:1546``) clears any session belonging
    to an app owner that has not passed a second factor, which would silently
    turn every reviewer request into an anonymous one.  The probe declares the
    factor as verified: it is emulating an already-authenticated operator
    session, never bypassing the policy for a real browser.
    """
    with client.session_transaction() as sess:
        sess["_user_id"] = str(public_id)
        sess["_fresh"] = True
        sess["mfa_verified"] = True
        sess["mfa_verified_method"] = "totp"


def _v(value):
    """Enum-or-string agnostic value, so an assertion never crashes on a str."""
    return value.value if hasattr(value, "value") else str(value)


def override_active():
    """Whether the live probe row currently carries an admin online override.

    ``can_go_live()`` renders a different gate set for an overridden driver: KYC and
    compliance approval are bypassed and an ``admin_override`` row appears. Assertions
    about which rows a page shows must therefore follow the branch the row is really
    in. Assuming the default branch meant an operator clicking the override card
    between runs read as six lost controls at once.
    """
    with app.app_context():
        meta = getattr(db.session.get(DriverProfile, DRIVER_ID), "driver_metadata", None) or {}
    gate = meta.get("admin_online_override") if isinstance(meta, dict) else None
    return bool(isinstance(gate, dict) and gate.get("enabled"))


NORMAL_DRIVER_ROWS = ["profile", "kyc", "review", "licence", "vehicle"]
OVERRIDE_DRIVER_ROWS = ["profile", "review", "licence", "vehicle", "admin_override"]


def _driver_grouped():
    """The grouped driver rows for the current state, as the templates receive them."""
    from app.transport.routes import _go_live_rows
    with app.app_context():
        return _go_live_rows(go_live_service.can_go_live(
            db.session.get(DriverProfile, DRIVER_ID)))


def seed_state():
    """Deterministic starting state so every assertion tests the decision and not
    whatever the previous role's pass left behind. ``restore()`` puts the real
    values back at the end."""
    with app.app_context():
        driver = db.session.get(DriverProfile, DRIVER_ID)
        vehicle = db.session.get(Vehicle, VEHICLE_ID)
        driver.license_expiry = FUTURE
        driver.compliance_status = "approved"
        driver.verification_tier = "platform_verified"
        driver.license_verified = False
        driver.license_verified_at = None
        driver.license_verified_by = None
        driver.is_online = False
        vehicle.status = "pending"
        vehicle.insurance_verified = False
        vehicle.insurance_policy_number = None
        vehicle.insurance_provider = None
        vehicle.insurance_expiry = None
        db.session.commit()


def cols(kind):
    table, row_id, columns = (
        (DriverProfile, DRIVER_ID, DRIVER_COLUMNS) if kind == "driver"
        else (Vehicle, VEHICLE_ID, VEHICLE_COLUMNS)
    )
    with app.app_context():
        row = db.session.get(table, row_id)
        return {k: getattr(row, k) for k in columns}


def audit_count(action):
    """How many rows this probe wrote for *action* (baseline excluded)."""
    with app.app_context():
        return db.session.execute(_sql(
            "select count(*) from audit_logs where action = :a and id > :b"
        ), {"a": action, "b": AUDIT_BASE}).scalar()


def audit_reason(action):
    """The reason text of the newest probe row for *action*."""
    with app.app_context():
        return db.session.execute(_sql(
            "select meta->'details'->>'reason' from audit_logs "
            "where action = :a and id > :b order by id desc limit 1"
        ), {"a": action, "b": AUDIT_BASE}).scalar()


def gate_state():
    with app.app_context():
        row = db.session.get(DriverProfile, DRIVER_ID)
        return {c.key: c.ok for c in go_live_service.can_go_live(row).checks}


_RESTORED = False


def restore():
    """Put both rows back exactly as found, so the probe leaves no state."""
    global _RESTORED
    if _RESTORED:
        return
    with app.app_context():
        driver = db.session.get(DriverProfile, DRIVER_ID)
        for key, value in SNAPSHOT["driver"].items():
            setattr(driver, key, value)
        # ``driver_metadata`` is a JSON blob the override test flips; reassigned so
        # SQLAlchemy sees it, and deep-copied back so no probe key survives.
        driver.driver_metadata = copy.deepcopy(SNAPSHOT["driver_metadata"])
        vehicle = db.session.get(Vehicle, VEHICLE_ID)
        for key, value in SNAPSHOT["vehicle"].items():
            setattr(vehicle, key, value)
        db.session.commit()
    _RESTORED = True
    print("STATE_RESTORED")


def _emergency_restore():
    """Crash net for every write below.

    ``seed_state()`` puts real values in the local rows, so an exception raised
    between a seed and the final ``restore()`` would leave the development
    database holding probe values (that is exactly what the first run of this
    harness did: it died in a Jinja compile after seeding).  ``atexit`` also runs
    when an unhandled exception propagates, so the undo happens either way.
    """
    if _RESTORED or "SNAPSHOT" not in globals():
        return
    print("EMERGENCY_RESTORE_ON_EXIT (probe aborted before restore())")
    try:
        restore()
    except Exception as exc:            # best effort: never mask the real error
        print(f"EMERGENCY_RESTORE_FAILED {type(exc).__name__}: {exc}")


# Registered BEFORE any write happens (the section above only reads).
atexit.register(_emergency_restore)


def post(client, url, token, data):
    payload = dict(data)
    if token:
        payload["csrf_token"] = token
    return client.post(url, data=payload, follow_redirects=False)


def csrf_token_from(client, path="/login"):
    page = client.get(path)
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"',
                      page.get_data(as_text=True)) or \
        re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    return match.group(1) if match else None


def follow_message(client, response):
    """The flashed text of a redirect, lower-cased and whitespace-normalised."""
    if response.status_code not in (302, 303):
        return ""
    page = client.get(response.headers.get("Location", "/"), follow_redirects=True)
    return " ".join(page.get_data(as_text=True).split()).lower()


def says_reason_required(message):
    """Reject says 'A rejection reason is required.'; clarify says 'A reason is
    required when requesting clarification.' -- both name the missing reason."""
    return "reason" in message and "required" in message


# Each reviewer role that has an account in this database gets the full pass.
# Roles with no account are reported as a dataset gap, never as a silent pass.
for role_name in REVIEWER_ROLES:
    account = role_users.get(role_name)
    if account is None:
        print(f"ROLE_SKIPPED_NO_ACCOUNT {role_name}")
        continue

    print(f"--- role {role_name} (user {account[0]}) ---")
    seed_state()
    with app.test_client() as client:
        login_as(client, account[1])

        # -- reachability + CSRF + granular gates --------------------------
        detail = client.get(DETAIL_URL)
        expect(detail.status_code == 200, f"[{role_name}] driver detail GET 200",
               detail.status_code)
        html = detail.get_data(as_text=True)
        expect("Review decisions" in html, f"[{role_name}] review panel rendered")
        expect("Platform review" not in html,
               f"[{role_name}] admin sees granular gates, not the collapsed row")
        _ov = override_active()
        print(f"[{role_name}] branch={'override' if _ov else 'normal'}")
        if _ov:
            # The override deliberately bypasses compliance approval, so the admin
            # must see the certification gate without an approval row nobody can act
            # on from this branch.
            expect("Driver certification" in html and "Compliance approval" not in html,
                   f"[{role_name}] override branch states certification, not approval",
                   "Compliance approval" in html)
        else:
            expect("Driver certification" in html and "Compliance approval" in html,
                   f"[{role_name}] admin sees certification and approval separately")
        forms = re.findall(r"<form\b.*?</form>", html, re.S)
        expect(len(forms) >= 3, f"[{role_name}] review panel renders its forms", len(forms))
        expect(all('name="csrf_token"' in f for f in forms),
               f"[{role_name}] every driver form carries a csrf field")
        token = csrf_token_from(client, DETAIL_URL)
        expect(bool(token), f"[{role_name}] csrf token present in page")

        vref = None
        with app.app_context():
            row = db.session.get(Vehicle, VEHICLE_ID)
            vref = row.qr_code_hash or row.license_plate
        vdetail = client.get(f"/transport/admin/vehicles/{vref}/detail")
        expect(vdetail.status_code == 200, f"[{role_name}] vehicle detail GET 200",
               vdetail.status_code)
        vhtml = vdetail.get_data(as_text=True)
        expect("Verification and decisions" in vhtml,
               f"[{role_name}] vehicle review panel rendered")
        vtext = " ".join(re.sub(r"<[^>]+>", " ", vhtml).split())
        for claim, why in (("Approval requires verified insurance",
                            "the approval precondition is stated"),
                           ("does not block approval today",
                            "the missing-roadworthiness gap is stated rather than hidden"),
                           ("take an online driver offline",
                            "the downstream consequence is stated")):
            expect(claim in vtext,
                   f"[{role_name}] vehicle page states {why}", claim)
        vforms = re.findall(r"<form\b.*?</form>", vhtml, re.S)
        expect(bool(vforms) and all('name="csrf_token"' in f for f in vforms),
               f"[{role_name}] every vehicle form carries a csrf field")

        # -- adverse decisions require a reason ----------------------------
        before = (cols("driver"), cols("vehicle"))
        r_clarify = post(client, DRIVER_URL, token, {"action": "clarify", "reason": ""})
        r_reject = post(client, DRIVER_URL, token, {"action": "reject", "reason": ""})
        r_vreject = post(client, VEHICLE_URL, token, {"action": "reject", "reason": ""})
        r_vclarify = post(client, VEHICLE_URL, token, {"action": "clarify", "reason": ""})
        after = (cols("driver"), cols("vehicle"))
        expect(before == after, f"[{role_name}] empty-reason decisions mutate nothing",
               f"{before[0]['compliance_status']} -> {after[0]['compliance_status']}")
        for label, resp in (("clarify", r_clarify), ("driver reject", r_reject),
                            ("vehicle reject", r_vreject), ("vehicle clarify", r_vclarify)):
            expect(resp.status_code in (302, 303),
                   f"[{role_name}] {label} without reason still redirects", resp.status_code)
            expect(says_reason_required(follow_message(client, resp)),
                   f"[{role_name}] {label} without reason says why",
                   follow_message(client, resp)[:160])

        # -- unknown action is ignored, not applied ------------------------
        before = cols("driver")
        post(client, DRIVER_URL, token, {"action": "drop_table", "reason": "x"})
        expect(cols("driver") == before, f"[{role_name}] unknown action writes nothing")

        # -- licence verify / unverify flips the merged gate ---------------
        expect(gate_state()["licence"] is False,
               f"[{role_name}] licence gate fails before verification", gate_state())
        resp = post(client, DRIVER_URL, token,
                    {"action": "verify_licence", "reason": "matched against uploaded card"})
        state = cols("driver")
        expect(resp.status_code in (302, 303), f"[{role_name}] verify_licence redirects",
               resp.status_code)
        expect(state["license_verified"] is True, f"[{role_name}] verify_licence sets the flag",
               state["license_verified"])
        expect(state["license_verified_by"] == account[0],
               f"[{role_name}] verify_licence records the operator",
               state["license_verified_by"])
        expect(state["license_verified_at"] is not None,
               f"[{role_name}] verify_licence timestamps")
        expect(audit_count("driver_verify_license") >= 1,
               f"[{role_name}] verify_licence persisted an audit row")
        expect(gate_state()["licence"] is True,
               f"[{role_name}] licence gate passes after verification", gate_state())

        post(client, DRIVER_URL, token, {"action": "unverify_licence", "reason": "undo"})
        state = cols("driver")
        expect(state["license_verified"] is False, f"[{role_name}] unverify_licence revokes",
               state["license_verified"])
        expect(state["license_verified_at"] is None and state["license_verified_by"] is None,
               f"[{role_name}] unverify_licence clears timestamp and operator",
               (state["license_verified_at"], state["license_verified_by"]))
        expect(gate_state()["licence"] is False, f"[{role_name}] licence gate fails again")
        expect(audit_count("driver_unverify_license") >= 1,
               f"[{role_name}] unverify_licence persisted an audit row")

        # -- tier allowlist -------------------------------------------------
        tier_before = cols("driver")["verification_tier"]
        post(client, DRIVER_URL, token, {"action": "set_tier", "tier": "not_a_real_tier"})
        expect(cols("driver")["verification_tier"] == tier_before,
               f"[{role_name}] invented tier refused",
               cols("driver")["verification_tier"])
        post(client, DRIVER_URL, token, {"action": "set_tier", "tier": "basic_verified",
                                         "reason": "probe"})
        expect(_v(cols("driver")["verification_tier"]) == "basic_verified",
               f"[{role_name}] valid tier applied", cols("driver")["verification_tier"])
        expect(audit_count("driver_set_tier") >= 1,
               f"[{role_name}] set_tier persisted an audit row")

        # -- clarification writes the trail the driver reads ----------------
        post(client, DRIVER_URL, token, {"action": "clarify", "reason": f"probe {role_name}"})
        expect(_v(cols("driver")["compliance_status"]) == "under_review",
               f"[{role_name}] clarify sets under_review",
               cols("driver")["compliance_status"])
        expect(audit_reason("driver_clarification_requested") == f"probe {role_name}",
               f"[{role_name}] audit row carries the reason the driver panel renders",
               audit_reason("driver_clarification_requested"))

        # -- reject then approve -------------------------------------------
        post(client, DRIVER_URL, token, {"action": "reject", "reason": "probe rejected"})
        state = cols("driver")
        expect(_v(state["compliance_status"]) == "revoked",
               f"[{role_name}] reject revokes compliance", state["compliance_status"])
        expect(_v(state["verification_tier"]) == "pending",
               f"[{role_name}] reject resets certification", state["verification_tier"])
        expect(audit_count("driver_rejected") >= 1, f"[{role_name}] reject persisted audit row")
        expect(gate_state()["blocked"] is False,
               f"[{role_name}] a revoked driver is blocked by the gate", gate_state())

        post(client, DRIVER_URL, token, {"action": "approve", "reason": "probe approved"})
        state = cols("driver")
        expect(_v(state["compliance_status"]) == "approved",
               f"[{role_name}] approve sets compliance approved", state["compliance_status"])
        expect(_v(state["verification_tier"]) == "platform_verified",
               f"[{role_name}] approve certifies the driver", state["verification_tier"])
        expect(audit_count("driver_approved") >= 1, f"[{role_name}] approve persisted audit row")

        # -- vehicle chain: blocked, verify insurance, approve -------------
        before = cols("vehicle")
        resp = post(client, VEHICLE_URL, token, {"action": "approve", "reason": ""})
        expect(cols("vehicle")["status"] == before["status"],
               f"[{role_name}] unverified insurance blocks approval",
               cols("vehicle")["status"])
        expect("vehicle insurance must be verified before approval"
               in follow_message(client, resp),
               f"[{role_name}] approval failure is explained to the operator",
               follow_message(client, resp)[:160])

        post(client, VEHICLE_URL, token, {"action": "verify_insurance",
                                          "insurance_provider": "Probe Underwriter"})
        expect(cols("vehicle") == before,
               f"[{role_name}] verifying without a policy number mutates nothing",
               cols("vehicle"))

        bad_date = post(client, VEHICLE_URL, token, {"action": "verify_insurance",
                                          "insurance_policy_number": "PROBE-POLICY-1",
                                          "insurance_provider": "Probe Underwriter",
                                          "insurance_expiry": "not-a-date"})
        # A refused write must leave every column alone, not merely the flag: the
        # branch validates before it assigns, so it cannot depend on the request
        # teardown rolling a half-applied change back.
        expect(cols("vehicle") == before,
               f"[{role_name}] malformed expiry aborts the write",
               cols("vehicle"))
        expect("formatted yyyy-mm-dd" in follow_message(client, bad_date),
               f"[{role_name}] the bad date is named to the operator",
               follow_message(client, bad_date)[:160])

        post(client, VEHICLE_URL, token, {"action": "verify_insurance",
                                          "insurance_policy_number": "PROBE-POLICY-1",
                                          "insurance_provider": "Probe Underwriter"})
        state = cols("vehicle")
        expect(state["insurance_verified"] is True, f"[{role_name}] verify_insurance sets flag",
               state["insurance_verified"])
        expect(state["insurance_policy_number"] == "PROBE-POLICY-1",
               f"[{role_name}] verify_insurance records the policy",
               state["insurance_policy_number"])
        expect(audit_count("vehicle_verify_insurance") >= 1,
               f"[{role_name}] verify_insurance persisted an audit row")

        post(client, VEHICLE_URL, token, {"action": "approve", "reason": "probe approved vehicle"})
        expect(cols("vehicle")["status"] == "active",
               f"[{role_name}] approve succeeds once documents pass",
               cols("vehicle")["status"])
        expect(audit_count("vehicle_approved") >= 1,
               f"[{role_name}] vehicle approve persisted an audit row")

        clarify_resp = post(client, VEHICLE_URL, token,
                            {"action": "clarify", "reason": "probe vehicle clarification"})
        state = cols("vehicle")
        expect(state["clarification_reason"] == "probe vehicle clarification",
               f"[{role_name}] vehicle clarify persists the reason on the row",
               state["clarification_reason"])
        expect(state["clarification_requested_at"] is not None,
               f"[{role_name}] vehicle clarify timestamps")
        expect(state["clarification_requested_by"] == account[0],
               f"[{role_name}] vehicle clarify records the operator",
               state["clarification_requested_by"])
        # transport_vehicles.status is VARCHAR(20); the canonical
        # 'clarification_requested' is 23 characters, so the console must not try
        # to write it (see the F8 comment in _apply_vehicle_review).  This proves
        # the decision is recorded WITHOUT the lifecycle status being corrupted.
        expect(state["status"] == "active",
               f"[{role_name}] clarify leaves status within the schema",
               state["status"])
        expect("clarification requested from the vehicle owner" in
               follow_message(client, clarify_resp),
               f"[{role_name}] clarify explains what it did",
               follow_message(client, clarify_resp)[:160])
        expect(audit_count("vehicle_clarification_requested") >= 1,
               f"[{role_name}] vehicle clarify persisted an audit row")

        post(client, VEHICLE_URL, token, {"action": "suspend", "reason": "probe suspension"})
        expect(cols("vehicle")["status"] == "suspended", f"[{role_name}] vehicle suspend works",
               cols("vehicle")["status"])
        post(client, VEHICLE_URL, token, {"action": "reactivate", "reason": ""})
        expect(cols("vehicle")["status"] == "active",
               f"[{role_name}] reactivate passes the same document rule",
               cols("vehicle")["status"])

        # -- open redirect in next is refused ------------------------------
        resp = post(client, DRIVER_URL, token,
                    {"action": "set_tier", "tier": "basic_verified",
                     "next": "//evil.example.com"})
        location = resp.headers.get("Location", "")
        expect("evil.example.com" not in location,
               f"[{role_name}] host-relative next is refused", location)

# ---------------------------------------------------------------------------
# 3b. Both render branches are exercised, not just the one the row sits in
# ---------------------------------------------------------------------------
# Section 3 asserts against whatever branch the live row currently produces, which
# on a database where an operator left the admin override switched on means the
# normal branch (the one every real driver sees) is never rendered at all. This
# pass forces each branch in turn and asserts both the admin gate list and the
# driver's collapsed rows, then puts the metadata blob back byte-for-byte.
def set_override(enabled):
    """Force the admin online override on the live row to *enabled*.

    The prior blob is not read here: it is already held in ``SNAPSHOT`` and
    ``restore()`` puts it back, so this stays inside the probe's single undo path.
    """
    with app.app_context():
        row = db.session.get(DriverProfile, DRIVER_ID)
        meta = dict(row.driver_metadata or {})
        gate = dict(meta.get("admin_online_override") or {})
        gate["enabled"] = bool(enabled)
        meta["admin_online_override"] = gate
        # Reassigned rather than mutated: SQLAlchemy does not notice an in-place
        # change to a JSON column, so the flip would silently never reach the row.
        row.driver_metadata = meta
        db.session.commit()


OV_ROLE = next((r for r in ("super_admin", "admin", "owner") if r in role_users), None)
expect(OV_ROLE is not None, "a reviewer account exists for the two-branch render test")
if OV_ROLE:
    _ov_pub = role_users[OV_ROLE][1]
    set_override(False)
    with app.test_client() as c:
        login_as(c, _ov_pub)
        _html = c.get(DETAIL_URL).get_data(as_text=True)
    expect("Compliance approval" in _html and "Driver certification" in _html,
           "normal branch: admin sees approval and certification as separate gates",
           ("Compliance approval" in _html, "Driver certification" in _html))
    _keys = [r["key"] for r in _driver_grouped()]
    expect(_keys == NORMAL_DRIVER_ROWS, "normal branch: driver is shown the KYC row",
           _keys)

    set_override(True)
    with app.test_client() as c:
        login_as(c, _ov_pub)
        _html = c.get(DETAIL_URL).get_data(as_text=True)
    expect("Admin online override" in _html and "Compliance approval" not in _html,
           "override branch: bypassed approval is not shown as a requirement",
           ("Admin online override" in _html, "Compliance approval" in _html))
    _keys = [r["key"] for r in _driver_grouped()]
    expect(_keys == OVERRIDE_DRIVER_ROWS, "override branch: KYC row is bypassed", _keys)

    # Undo the flip inline (the full restore() runs at the end, and sections 4b
    # and 5 still seed afterwards, so this must not consume its once-flag).
    with app.app_context():
        _row = db.session.get(DriverProfile, DRIVER_ID)
        _row.driver_metadata = copy.deepcopy(SNAPSHOT["driver_metadata"])
        db.session.commit()
    print("OVERRIDE_RESTORED", override_active())

# ---------------------------------------------------------------------------
# 4b. Non-reviewers: refused, and nothing changes
# ---------------------------------------------------------------------------
with app.test_client() as driver_client:
    expect(NEGATIVE_USER_PUB is not None,
           "a non-reviewer account exists for the negative test")
    login_as(driver_client, NEGATIVE_USER_PUB)
    token = csrf_token_from(driver_client)
    seed_state()
    before = (cols("driver"), cols("vehicle"))
    with app.app_context():
        audit_before = db.session.execute(
            _sql("select coalesce(max(id),0) from audit_logs")).scalar()
    got = driver_client.get(DETAIL_URL)
    pu = post(driver_client, DRIVER_URL, token, {"action": "set_tier", "tier": "event_certified"})
    pv = post(driver_client, VEHICLE_URL, token, {"action": "approve", "reason": "should not apply"})
    after = (cols("driver"), cols("vehicle"))
    with app.app_context():
        audit_now = db.session.execute(_sql("select coalesce(max(id),0) from audit_logs")).scalar()
    expect(got.status_code in (302, 303, 403), "non-reviewer detail GET is refused",
           got.status_code)
    expect(pu.status_code in (302, 303, 403), "non-reviewer driver POST is refused",
           pu.status_code)
    expect(pv.status_code in (302, 303, 403), "non-reviewer vehicle POST is refused",
           pv.status_code)
    expect(before == after, "non-reviewer changed no driver or vehicle column",
           f"{before} -> {after}")
    expect(audit_now == audit_before, "non-reviewer wrote no audit row",
           (audit_before, audit_now))

with app.test_client() as anon:
    token = csrf_token_from(anon)
    before = (cols("driver"), cols("vehicle"))
    got = anon.get(DETAIL_URL)
    pu = post(anon, DRIVER_URL, token, {"action": "set_tier", "tier": "event_certified"})
    expect((cols("driver"), cols("vehicle")) == before, "anonymous changed no column",
           {k: (before[0][k], cols("driver")[k]) for k in DRIVER_COLUMNS
            if before[0][k] != cols("driver")[k]})
    expect(got.status_code in (302, 303) and "/login" in got.headers.get("Location", ""),
           "anonymous detail GET goes to login",
           (got.status_code, got.headers.get("Location")))
    expect(pu.status_code in (302, 303, 403), "anonymous POST is refused", pu.status_code)

# ---------------------------------------------------------------------------
# 5. The collapse keeps every member gate behind one row
# ---------------------------------------------------------------------------
_OV_ACTIVE = override_active()
EXPECTED_DRIVER_ROWS = OVERRIDE_DRIVER_ROWS if _OV_ACTIVE else NORMAL_DRIVER_ROWS
print("CHECKLIST_BRANCH", "override" if _OV_ACTIVE else "normal")

row_objects = _driver_grouped()
keys = [r["key"] for r in row_objects]
print("GROUPED_DRIVER_ROWS", keys)
expect(keys == EXPECTED_DRIVER_ROWS, "driver checklist shows the grouped rows", keys)
expect(sum(1 for r in row_objects if r["key"] == "review") == 1,
       "the operator gates collapse into exactly one row", keys)
review_row = next(r for r in row_objects if r["key"] == "review")
expect(bool(review_row["members"]), "the collapsed row still carries its members",
       review_row["members"])
expect(all(m["ok"] for m in review_row["members"]) is review_row["ok"],
       "collapsed row is satisfied only when every member is")

with app.test_client() as client:
    login_as(client, DRIVER_USER_PUB)
    page = client.get("/transport/driver/go-live-checklist")
    expect(page.status_code == 200, "driver checklist GET 200", page.status_code)
    phtml = page.get_data(as_text=True)
    expect("Platform review" in phtml, "driver sees the collapsed review row")
    for removed in ("Licence verified by support", "Vehicle verification"):
        expect(removed not in phtml, f"driver no longer shown the duplicate '{removed}' row")

restore()

with app.app_context():
    created = db.session.execute(_sql(
        "select count(*) from audit_logs where id > :b"
    ), {"b": AUDIT_BASE}).scalar()
    final = db.session.get(DriverProfile, DRIVER_ID)
    settled = {k: getattr(final, k) for k in DRIVER_COLUMNS}
    settled_meta = copy.deepcopy(final.driver_metadata)
print(f"AUDIT_ROWS_CREATED {created}")
expect(settled == SNAPSHOT["driver"] and cols("vehicle") == SNAPSHOT["vehicle"]
       and settled_meta == SNAPSHOT["driver_metadata"],
       "probe restored every mutated column",
       {k: v for k, v in settled.items() if SNAPSHOT["driver"][k] != v}
       if settled != SNAPSHOT["driver"] else
       ({"driver_metadata": (SNAPSHOT["driver_metadata"], settled_meta)}
        if settled_meta != SNAPSHOT["driver_metadata"] else {}))

print(f"CHECKS_RUN {stats['run']}")
if failures:
    print(f"PROBE_FAIL {len(failures)}")
    for line in failures:
        print("  -", line)
    sys.exit(1)

print("TRANSPORT_REVIEW_CONSOLE_OK")
sys.exit(0)
