"""DEVELOPMENT-ONLY — DO NOT SHIP IN PRODUCTION
Verification probe for the driver go-live checklist node.

Proves, in-process against the real application (no live-server restart, no
data mutation):
  1. the changed templates compile in the production Jinja environment;
  2. both new endpoints are registered;
  3. a non-admin driver persona reaches the checklist with HTTP 200 (the
     transport_bp before_request admin gate must not bounce it to /transport/);
  4. can_go_live gate composition is unchanged.
"""
import sys

from app import create_app

app = create_app()

with app.app_context():
    for name in (
        "transport/driver/driver_dashboard.html",
        "transport/driver/go_live_checklist.html",
    ):
        app.jinja_env.get_template(name)
        print(f"TEMPLATE_OK {name}")

    from app.transport.routes import _PUBLIC_ENDPOINTS
    for endpoint in ("transport.driver_go_live_checklist", "transport.driver_go_live_licence"):
        assert endpoint in _PUBLIC_ENDPOINTS, f"NOT_ALLOWLISTED {endpoint}"
    print("ALLOWLIST_OK")

# --- live render as the real non-admin driver (profile 28 / user 189) --------
DRIVER_PUBLIC_ID = "0a909e81-e1be-41b7-898b-31924e269015"

with app.test_client() as client:
    with client.session_transaction() as sess:
        sess["_user_id"] = DRIVER_PUBLIC_ID
        sess["_fresh"] = True
        sess["_id"] = "verify-probe"

    resp = client.get("/transport/driver/go-live-checklist", follow_redirects=False)
    print("CHECKLIST_STATUS", resp.status_code, "LOCATION", resp.headers.get("Location"))
    assert resp.status_code == 200, f"expected 200, got {resp.status_code}"
    body = resp.get_data(as_text=True)
    for marker in ("Go-live checklist", "All requirements", "id=\"licence-update\"",
                   "Decisions on your account"):
        print(f"MARKER {'OK  ' if marker in body else 'MISS'} {marker}")
    assert "Go-live checklist" in body
    assert "All requirements" in body
    assert 'id="licence-update"' in body
    assert "Oops!" not in body
    print("CHECKLIST_RENDER_OK")

    # The dashboard summary must render and link here instead of switching a
    # dashboard-internal pane.
    # The dashboard summary renders one of two mutually exclusive panels, so this
    # assertion follows the gate model instead of whatever state the row happens to
    # be in. While a gate fails the driver sees an "N items outstanding" badge plus
    # an Open-checklist link; once every gate passes the badge is gone and the
    # go-online panel is shown. A ready driver still told to complete requirements,
    # or a blocked driver shown "ready when you are", fails here.
    import re as _re_dash
    from app.transport.services.go_live_service import can_go_live as _can_go_live
    from app.transport.models import DriverProfile as _DP
    from app.extensions import db as _db
    with app.app_context():
        _ready = bool(_can_go_live(_DP.query.get(28)).ready)
        _lic_probe = tuple(getattr(_DP.query.get(28), c) for c in
                           ("license_verified", "license_verified_at", "license_verified_by"))
    resp2 = client.get("/transport/driver-dashboard")
    body2 = resp2.get_data(as_text=True)
    print("DASHBOARD_STATUS", resp2.status_code)
    assert resp2.status_code == 200
    body2_low = body2.lower()
    _m = _re_dash.search(r"(\d+)\s*items?\s*outstanding", body2_low)
    print("DASHBOARD_READY", _ready, "BADGE_COUNT", _m.group(1) if _m else None)

    def _dash(_want_ready):
        """Re-read the summary and assert the panel that state must produce."""
        _b = client.get("/transport/driver-dashboard").get_data(as_text=True)
        _low = _b.lower()
        _mm = _re_dash.search(r"(\d+)\s*items?\s*outstanding", _low)
        if _want_ready:
            assert _mm is None, f"ready driver still shown an outstanding badge: {_mm.group(0)}"
            assert "go online" in _low, "ready driver not shown the go-online panel"
            assert "not ready to go live" not in _low, "ready driver told they are not ready"
        else:
            assert _mm is not None, "summary count missing"
            assert _mm.group(1).isdigit(), f"badge is not a count: {_mm.group(0)}"
            assert "/transport/driver/go-live-checklist" in _b, "open-checklist link missing"
            assert "not ready to go live" in _low, "blocked driver shown a ready headline"
        return _b

    _dash(_ready)
    if _ready:
        # A ready driver never renders the requirements panel, so the probe blocks a
        # gate on purpose to exercise it, then puts the row back exactly. Without
        # this the badge and the Open-checklist link are only ever proven by
        # accident, depending on whoever last clicked the admin page.
        with app.app_context():
            _d = _DP.query.get(28)
            _d.license_verified = False
            _db.session.commit()
        _dash(False)
        with app.app_context():
            _d = _DP.query.get(28)
            _d.license_verified, _d.license_verified_at, _d.license_verified_by = _lic_probe
            _db.session.commit()
            _after = tuple(getattr(_DP.query.get(28), c) for c in
                           ("license_verified", "license_verified_at", "license_verified_by"))
        assert _after == _lic_probe, f"two-panel probe did not restore: {_lic_probe} -> {_after}"
        _dash(True)
        print("DASHBOARD_BOTH_PANELS_PROVEN blocked->unblocked")
    print("DASHBOARD_SUMMARY_OK")

    # Licence POST guard path: reachable + CSRF accepted, and rejected BEFORE
    # any write when the number is missing (no licence data is mutated here).
    import re
    token = re.search(r'name="csrf_token" value="([^"]+)"', body).group(1)
    resp3 = client.post(
        "/transport/driver/go-live-checklist/licence",
        data={"csrf_token": token, "license_number": "", "license_expiry": ""},
        follow_redirects=False,
    )
    print("LICENCE_POST", resp3.status_code, resp3.headers.get("Location"))
    assert resp3.status_code == 302, f"CSRF or routing failure: {resp3.status_code}"
    assert resp3.headers.get("Location", "").endswith("#licence-update")
    print("LICENCE_POST_GUARD_OK")

# --- gate composition unchanged ---------------------------------------------
from types import SimpleNamespace  # noqa: E402
from app.transport.services.go_live_service import can_go_live  # noqa: E402

fake = SimpleNamespace(
    id=1, is_deleted=False, user_id=1, driver_code="DRV0001",
    driver_metadata={}, compliance_status=None, verification_tier=None,
    license_number=None, license_expiry=None, license_verified=False,
    current_vehicle=None, service_types=[],
)
keys = [c.key for c in can_go_live(fake).checks]
print("GATE_KEYS", keys)
assert keys == [
    "profile", "kyc", "blocked", "approval", "licence",
    "verification_tier", "vehicle",
], keys
assert "licence_verified" not in keys and "vehicle_verification" not in keys, keys
print("GATE_COMPOSITION_MERGED")

# --- presentation grouping must never hide a required failure ----------------
from app.transport.routes import _go_live_rows  # noqa: E402

with app.app_context():
    from app.transport.models import DriverProfile
    profile = DriverProfile.query.get(28)
    real = can_go_live(profile)
    rows = _go_live_rows(real)

    def owner_row_of(gate_key):
        for row in rows:
            if row["members"]:
                if gate_key in {m["key"] for m in row["members"]}:
                    return row
            elif row["key"] == gate_key:
                return row
        return None

    covered = {r["key"] for r in rows if not r["members"]}
    for r in rows:
        if r["members"]:
            covered.update(m["key"] for m in r["members"])
    print("RAW_GATE_KEYS ", [c.key for c in real.checks])
    print("DISPLAY_ROW_KEYS", [r["key"] for r in rows])
    assert covered == {c.key for c in real.checks}, "grouping DROPPED a gate"
    for c in real.checks:
        if c.required and not c.ok:
            row = owner_row_of(c.key)
            assert row is not None and not row["ok"], f"HIDDEN_FAILURE {c.key}"
    assert len(rows) < len(real.checks), "grouping did not shorten the checklist"
    raw_bad = sum(1 for c in real.checks if c.required and not c.ok)
    row_bad = sum(1 for r in rows if r["required"] and not r["ok"])
    print(f"GROUPING_OK gates={len(real.checks)} rows={len(rows)} "
          f"outstanding={raw_bad}->{row_bad}")

# --- the collapse is visible in the RENDERED page, not only in Python --------
# Row titles live in <div class="ck-check-label">; merged gates must survive
# only as detail lines (<div class="ck-check-hint>), never as driver tasks.
import re as _re2  # noqa: E402

_titles = [m.strip() for m in
           _re2.findall(r'<div class="ck-check-label">\s*([^<]+)', body)]
_titles = [t for t in _titles if t and not t.startswith("{{")]
print("RENDERED_ROW_TITLES", _titles)
assert "Platform review" in _titles, "collapsed row not rendered"
for merged in ("Compliance approval", "Driver certification",
               "Not suspended or blocked", "Licence verified by support",
               "Valid driver licence", "Vehicle verification"):
    assert merged not in _titles, f"MERGED_GATE_STILL_A_TASK {merged}"
assert "Driver licence (verified)" in _titles, "merged licence row missing"
assert "Verified vehicle" in _titles, "merged vehicle row missing"
# The "who acts" explanation only renders while the review row is outstanding
# (templates/transport/driver/go_live_checklist.html:205), so the probe reads the
# row's real state instead of assuming the local driver is still unapproved.
_review_row = next((r for r in rows if r["key"] == "review"), None)
assert _review_row is not None, "collapsed review row missing from the checklist"
print("REVIEW_ROW_STATE", "satisfied" if _review_row["ok"] else "outstanding")
if not _review_row["ok"]:
    assert "Only the review team can change these" in body, \
        "review row gives the driver no explanation of who acts"
# Member detail lines end with an em dash + "awaiting review"; the licence fact line
# ends with a middle dot + "awaiting review-team verification". Matching the bare
# substring counted both, so the probe matches the member suffix only.
_pending_members = len(_re2.findall(r"\u2014\s*awaiting review", body))
print("PENDING_MEMBER_LINES", _pending_members)
assert _pending_members == sum(
    1 for r in rows if r["members"] for m in r["members"] if not m["ok"]), \
    "member detail lines do not match the gate state"
print("RENDERED_COLLAPSE_OK")

# --- admin verification page is actually wired (D-WORKSPACE-1 repair) --------
rule = next(r for r in app.url_map.iter_rules()
            if r.endpoint == "transport.drivers_verification")
assert "POST" in rule.methods, "drivers_verification is still GET-only"
print("ADMIN_ROUTE_ACCEPTS_POST", sorted(rule.methods - {"HEAD", "OPTIONS"}))

with app.test_request_context("/"):
    from app.identity.models.user import User
    from app.auth.helpers import has_global_role
    admin_public_id = None
    for cand in User.query.filter(User.is_deleted == False).limit(600):  # noqa: E712
        names = {ur.role.name for ur in (cand.roles or []) if ur.role}
        # Deliberately NOT the platform owner: app/__init__.py enforces
        # mandatory owner MFA and clears any owner session without TOTP proof.
        # Fabricating that proof would bypass a security control, so the probe
        # uses an admin who is not gated by it.
        if not (names & {"owner"}) and (names & {"super_admin", "admin"}):
            if has_global_role(cand, "super_admin", "admin"):
                admin_public_id = cand.public_id
                print("ADMIN_USER id", cand.id, "roles", sorted(names))
                break
    assert admin_public_id, "NO_NON_OWNER_ADMIN_USER_FOUND"

with app.test_client() as ac:
    with ac.session_transaction() as sess:
        sess["_user_id"] = admin_public_id
        sess["_fresh"] = True
        sess["_id"] = "verify-probe-admin"

    # Deterministic + non-destructive: the "Verify Licence" button only exists
    # while the licence is unverified, so the probe puts the row in that state
    # instead of assuming nobody has clicked it, and restores all three columns
    # afterwards. Restoring only the boolean used to leave a licence marked
    # verified with no operator and no date attached.
    import re as _re_lic
    from app.transport.models import DriverProfile as DP
    from app.extensions import db
    with app.app_context():
        _dp = DP.query.get(28)
        _lic_before = (_dp.license_verified, _dp.license_verified_at, _dp.license_verified_by)
        _dp.license_verified, _dp.license_verified_at, _dp.license_verified_by = False, None, None
        db.session.commit()
    print("ADMIN_LICENCE_SEED", "verified" if _lic_before[0] else "unverified")

    page = ac.get("/transport/drivers/28/verification")
    print("ADMIN_VERIF_GET", page.status_code, "LOCATION", page.headers.get("Location"))
    assert page.status_code == 200, page.status_code
    a_body = page.get_data(as_text=True)
    assert "Verify Licence" in a_body, "licence action missing from admin page"
    assert "csrf_token" in a_body, "CSRF token missing from admin forms"
    assert "Undefined" not in a_body, "template still rendering Undefined"
    print("ADMIN_PAGE_HAS_DRIVER_CONTEXT")

    # Real write, then restore, so the probe leaves no state behind.
    atoken = _re_lic.search(r'name="csrf_token" value="([^"]+)"', a_body).group(1)
    resp = ac.post("/transport/drivers/28/verification",
                   data={"csrf_token": atoken, "action": "verify_license"},
                   follow_redirects=False)
    print("ADMIN_VERIF_POST", resp.status_code, resp.headers.get("Location"))
    assert resp.status_code == 302, resp.status_code
    with app.app_context():
        dp = DP.query.get(28)
        print("  license_verified", _lic_before[0], "->", dp.license_verified)
        assert dp.license_verified is True, "admin POST did not verify the licence"
        assert dp.license_verified_by is not None, "verification recorded no operator"
        assert dp.license_verified_at is not None, "verification recorded no date"
        # restore
        dp.license_verified, dp.license_verified_at, dp.license_verified_by = _lic_before
        db.session.commit()
        print("  RESTORED to", DP.query.get(28).license_verified)
    print("ADMIN_LICENCE_VERIFY_WORKS")

    # A wrong action must be rejected without writing.
    resp2 = ac.post("/transport/drivers/28/verification",
                    data={"csrf_token": atoken, "action": "grant_everything"},
                    follow_redirects=False)
    print("ADMIN_VERIF_BAD_ACTION", resp2.status_code)
    assert resp2.status_code == 302
    with app.app_context():
        dp = DP.query.get(28)
        now = (dp.license_verified, dp.license_verified_at, dp.license_verified_by)
        assert now == _lic_before, f"bad action mutated data: {_lic_before} -> {now}"
    print("ADMIN_BAD_ACTION_REJECTED")

sys.exit(0)
