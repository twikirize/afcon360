# transport-review-console — Evidence

Status:          PASS (node scope; see §6 deviations)
Date:            2026-12-09
Baseline commit: dbd31f92 (working tree not committed by this node)
Owner:           Agent (implementation + evidence) / human owns the register
Plan:            Transport_Review_Console_Gate_Merge (sections A–H)

Scope disclosure: `git diff` against dbd31f92 also contains the uncommitted
go-live-checklist node from the same conversation (`/transport/driver/go-live-checklist`,
`_go_live_rows`, `_driver_enforcement_history`, `templates/transport/driver/go_live_checklist.html`,
`verify_golive_checklist.py`). Line counts below are therefore for the whole
working tree, not this node alone. This node's own additions are named in §3.

## 1. The question that opened this node

The driver-facing list showed nine rows including **Valid driver licence** and
**Licence verified by support** as separate requirements, and **Compliance
approval** / **Driver certification** with no reachable way to grant them. The
transport admin could see a "Manage" button that opened a read-only page. The
owner asked whether those requirements are all real, source-proofed, and
non-repetitive, and for a way to guarantee only legitimately verified drivers
on verified vehicles go online.

Two owner decisions framed the work: **fix the Manage pages already in use**, and
**merge the duplicate gates in the model**.

## 2. Gate audit (each row traced to its authority)

| Displayed requirement | Authority | Operator who can set it | Verdict |
|---|---|---|---|
| Active driver profile | `DriverProfile.id` / `is_deleted` | automatic | keep |
| Identity verification (KYC) | `driver_go_live_kyc_qualified()` | KYC reviewer | keep |
| Not suspended or blocked | `compliance_status` ∈ suspended/revoked/blacklisted | moderator / compliance | keep |
| Compliance approval | `compliance_status == approved` | **no reachable UI before this node** | keep + wire |
| Valid driver licence | `license_number` + `license_expiry` | driver (self-service) | **duplicate → merged** |
| Licence verified by support | `license_verified` | transport admin / compliance / moderator | **duplicate → merged** |
| Driver certification | `verification_tier` (moderator already sets it, `app/admin/moderator/routes.py:3889`) | moderator | keep, granular on admin page |
| Assigned vehicle | `current_vehicle` | driver | **duplicate → merged** |
| Vehicle verification | `Vehicle.status` / `insurance_verified` / expiries | moderator | **duplicate → merged; not enforced by default** |

Source facts that changed the answer:

- The four admin approve/reject endpoints already existed in
  `app/transport/routes.py`, but **no template referenced any of them** — that is
  why "Manage" had no buttons.
- `admin_vehicle_detail` was deliberately read-only and `admin_driver_detail`
  offered only the **override**, so an admin's only lever was to bypass the rules.
- Role gates disagreed: driver routes used `transport_admin_required`
  (`app/transport/decorator.py:98-113`), vehicle routes used `role_required("admin")`
  (`:52-75`), `drivers_verification` used `@admin_required`
  (`app/auth/decorators.py:442-479`). `compliance_officer` and `moderator` were
  excluded from all three; `transport_admin` was excluded from the
  licence-verification page.
- `require_vehicle_verification_for_go_live` defaults **False**
  (`app/transport/services/go_live_service.py:143`), so "Vehicle verification"
  was displayed but not enforced. Left as-is: that is a policy decision (§8 F2).
- `audit_log()` writes a DB row only when `db_session=` is passed
  (`app/utils/audit.py:59-75`). All four admin endpoints omitted it, so approvals
  existed only in the log file and could never appear in the driver-facing
  "Decisions on your account" panel (`app/transport/routes.py:2879`).
- Correction recorded during planning: `ComplianceStatus(str, Enum)`
  (`app/utils/enums.py:73-79`) subclasses `str`, so string comparisons do work.
  `templates/transport/drivers/show.html:92` was dead because **there is no
  `pending` member** (values: `pending_review, under_review, approved, suspended,
  revoked, blacklisted`), not because of an enum/string mismatch. The moderator
  surface keyed on `verification_tier == 'pending'` was never broken.

## 3. What shipped

### 3.1 Merged gate model — `app/transport/services/go_live_service.py`
Nine rows become seven. `licence` absorbs `licence_verified`
(`ok = licence_present and licence_not_expired and license_verified`); `vehicle`
absorbs `vehicle_verification` (`ok = (not requires_vehicle) or (assigned and
(not require_vehicle_verification or docs_ok))`). Both removed keys are gone from
`to_dict()`. The document check was extracted to `_vehicle_documents()` so the
merged gate and the old `_check_vehicle_verification` share one implementation.
The override branch keeps the same row count and keys aligned to the normal
branch, so one UI renders both. The module docstring (which claimed tier and
document verification were "intentionally NOT hard requirements", contradicting
the code) was rewritten to state the actual composed gates, the two branches, the
settings flag, and that `to_dict()` is a published mobile contract.

### 3.2 One operator boundary — `app/transport/decorator.py`
`TRANSPORT_REVIEWER_ROLES` (`:125`) = owner, super_admin, admin, transport_admin,
compliance_officer, moderator. `can_review_transport(user)` (`:135`) for template
gating; `transport_reviewer_required(f)` (`:153`) enforcing on every request via
`app.auth.helpers.has_global_role`. Applied to both detail pages, the driver and
vehicle lists, approve/reject, and `drivers_verification`. Templates never decide
authorization; each POST re-checks server-side.

### 3.3 Driver review console — `app/transport/routes.py`
`POST /transport/admin/drivers/<int:driver_id>/review` →
`admin_driver_review` (`:4268`), delegating to `_apply_driver_review` (`:4114`):
`approve` (also certifies `platform_verified` + `verified_at`), `reject`
(reason required, resets tier to `pending`), `clarify` (`under_review`),
`verify_licence` (refuses when no licence number is on file; records operator and
timestamp), `unverify_licence`, `set_tier` (validated against
`VerificationTier.values()`). Shared helpers: `_record_review_decision` (`:4060`),
`_reconcile_online_after_review` (`:4099`), `_load_driver_for_review`,
`_review_redirect` (same-site only), `_review_reason`.

### 3.4 Vehicle review console — `app/transport/routes.py`
`POST /transport/admin/vehicles/<int:vehicle_id>/review` → `admin_vehicle_review`
(`:4658`) → `_apply_vehicle_review` (`:4485`): `approve`, `reactivate`, `reject`,
`clarify`, `suspend`, `verify_insurance`, `unverify_insurance`. Approval
preconditions are restated by `_vehicle_approval_blockers` (`:4407`) in the
service's own wording, so both consoles refuse for the same reason. Direct status
writes are followed by `_invalidate_vehicle_caches` (`:4469`).

### 3.5 Audit is now durable
Every decision calls `audit_log(..., db_session=db.session)` before commit, with
`details = {"reason": ...}`, so the driver-facing "why am I blocked" panel renders
a real explanation. Action strings: `driver_approved`, `driver_rejected`,
`driver_clarification_requested`, `driver_verify_license`,
`driver_unverify_license`, `driver_set_tier`, `vehicle_approved`,
`vehicle_rejected`, `vehicle_clarification_requested`, `vehicle_suspended`,
`vehicle_reactivated`, `vehicle_verify_insurance`.

### 3.6 Consumer updates
`_GO_LIVE_REVIEW_GATES` → `("blocked", "approval", "verification_tier")`;
`go_live_checklist.html` folds the vehicle-document action into the `vehicle` row;
`driver_dashboard.html` renders `_go_live_rows(go_live)` instead of raw
`go_live.checks`, so the Account panel, checklist page and outstanding badge
agree. `templates/transport/drivers/show.html` Verify link gate changed from the
never-true `compliance_status == 'pending'` to
`can_review and compliance_status != 'approved'`. No in-repo consumer referenced
the two removed keys (greps over `static/**`, `app/auth/**`, `app/transport/api/**`,
`tests/**` returned zero matches).

## 4. Proof

### 4.1 Readiness equivalence (the merge changed rows, never outcomes)
`verify_transport_review.py` §1 rebuilds the **pre-merge** gate model as an
oracle and compares `ready` for every combination of {tier, compliance, licence
present, licence expired, `license_verified`, KYC, blocked, requires_vehicle,
vehicle assigned, documents ok, setting on/off}, both branches:

```
MATRIX_ROWS_CHECKED 8192
READINESS_EQUIVALENCE_OK
```

Zero divergences. Also asserted: exactly one row per requirement concept, the
surviving hint contracts (`VEHICLE_HINT_CONTRACT_OK`, `LICENCE_HINT_CONTRACT_OK`),
and the literal substring `requires an assigned vehicle` still present
(`tests/transport/test_marketplace_operational_flow.py:367`).

### 4.2 Role matrix
For each role with an account — **owner, super_admin, admin, transport_admin,
compliance_officer, moderator** (6/6 present): detail GET 200, and every POST
302 with the expected column change **and** a matching `audit_logs` row whose
`details.reason` is the text the driver panel renders.

### 4.3 Negative isolation
A plain driver and an anonymous visitor are refused on GET and POST with **zero**
column mutation and **zero** audit rows. The negative account is *proven*
non-reviewer by a role query, not assumed: the original fixture (the probe
driver's own user) had been promoted to `transport_admin` during the live pass,
which silently turned the whole section into a passing no-op. The probe now hunts
for a driver-linked user holding no reviewer role and prints its choice:
`NEGATIVE_ACCOUNT user_id=86 reviewer=False`.

### 4.4 Refused writes
Empty-reason reject/clarify (driver and vehicle) redirect with a reason-required
message and change nothing; unknown action ignored; invented tier refused;
`verify_insurance` with no policy number changes nothing; malformed expiry date
changes nothing and names the format; `next=//evil.example.com` does not leave
the site.

### 4.5 Both render branches proven
§3b flips the admin online override on the live row and asserts each branch, then
restores `driver_metadata` byte-for-byte:

```
ok  normal branch: admin sees approval and certification as separate gates
ok  normal branch: driver is shown the KYC row
ok  override branch: bypassed approval is not shown as a requirement
ok  override branch: KYC row is bypassed
```

Without this, an assertion pass on a database where an operator left the override
on reads the same page forever and never renders the branch every real driver
sees.

### 4.6 Totals
```
verify_transport_review.py   CHECKS_RUN 413   TRANSPORT_REVIEW_CONSOLE_OK   EXIT 0
  JINJA_COMPILE_OK 7        STATE_RESTORED   AUDIT_ROWS_CREATED 72
verify_golive_checklist.py   GROUPING_OK gates=6 rows=5   EXIT 0
  DASHBOARD_BOTH_PANELS_PROVEN blocked->unblocked
  ADMIN_LICENCE_VERIFY_WORKS   ADMIN_BAD_ACTION_REJECTED
```
Both probes seed, restore via `restore()` and are additionally guarded by
`atexit` (`verify_transport_review.py:501-520`) — an early crash once left seeded
values in the local database, which is why the undo cannot depend on reaching the
end of the script.

## 5. Defects that only rendering exposed (all fixed in place)

1. **Half-applied write in this node's own code.** `insurance_verified = True` was
   assigned *before* the malformed-date bail-out, and the branch returned plainly
   rather than raising, so `except: db.session.rollback()` never ran. Correctness
   depended solely on request teardown. Rewritten validate-then-write
   (`app/transport/routes.py:4541+`); §4.4 now asserts **every** column is
   untouched, not just the flag.
2. **Overstated copy.** The vehicle page claimed approval requires a roadworthiness
   certificate. `provider_service.update_vehicle_status` (`:1871-1951`) checks
   `insurance_expiry` and `roadworthiness_expiry` only *when not None*, so a
   missing certificate never blocks. The card now states the real rule and tells
   the reviewer to treat "None on file" as unverified (§8 F11).
3. **Raw ISO timestamps** on three vehicle rows; now `.strftime('%d %b %Y')`,
   matching the driver card.
4. **Pre-existing backwards headline.** `templates/transport/driver/driver_dashboard.html:628`
   rendered `<h2>Ready to go live</h2>` inside the **not-ready** branch — the
   literal complaint. Confirmed unchanged context in `git diff`, i.e. inherited,
   then fixed to "Not ready to go live yet".

## 6. Deviations from plan

- **Plan C said route every status change through
  `get_provider_service().update_vehicle_status()`. Not achievable as written.**
  That service carries `@require_permission('vehicle:update_status')`; BL-16 holds
  and was re-checked against this database — the `permissions` table has no row
  matching `%vehicle%` or `%update_status%`, so the guard raises before the body
  for every non-owner. Removing the guard was tried and reverted
  (`docs/transport/fixes/T-10-record.md:39-42`). The console therefore writes the
  real columns, using exactly the status values the service accepts and restating
  its rules in its own words — the same compromise the moderator console made
  (`app/admin/moderator/routes.py:3898, :3951, :4000-4003`).
- **Plan C's vehicle `clarify` did not set `status='clarification_requested'`.**
  `transport_vehicles.status` is `VARCHAR(20)` (`app/transport/models.py:685`) and
  the canonical value is 23 characters, so it has never been storable — the
  moderator write at `:4000` and every template branch keyed on that value have
  never worked. The console records `clarification_reason` /
  `clarification_requested_at` / `clarification_requested_by`
  (`models.py:690-692`) and leaves lifecycle status intact. Follow-up F8.
- **Plan H.6 named Playwright MCP.** That server was unusable in this environment
  (requires its own browser extension / `PLAYWRIGHT_MCP_EXECETABLE_PATH`); the
  live pass ran through the browser-use MCP against the owner's real Chrome. Its
  `click` tool did not submit these forms — a `<button name="action">` shadows
  `form.action` — so submissions used `form.requestSubmit(button)`.
- **Additions beyond plan G**: the two-branch render section (§4.5), the
  self-hunting non-reviewer fixture (§4.3), and `_invalidate_vehicle_caches`,
  which the service used to call on our behalf and which a direct write must now
  do itself or a suspended vehicle stays bookable.
- `app/transport/api/driver_routes.py` `DriverVerificationResource`
  (`@admin_required`, `:365`) was **not** modified; it remains a third write path,
  recorded here rather than unified in this node.

## 7. Residual risk

- **R1 (access)**: `/transport/admin/*` is now reachable by `moderator` and
  `compliance_officer` by owner instruction. Mitigated by §4.2/§4.3; only
  `action` and `tier` are read from the client, both against allowlists, and
  operator identity always comes from the session.
- **R2 (mobile contract)**: `to_dict()` loses `licence_verified` and
  `vehicle_verification` (`app/auth/mobile_api.py:1460`). No in-repo consumer
  breaks; the shipped app could not be verified from here.
- **R3 (policy)**: with `require_vehicle_verification_for_go_live` False, a driver
  can go online with an unverified vehicle. The UI no longer implies otherwise,
  but the default is unchanged by design.
- **R4**: `is_fully_verified` (`app/transport/models.py:415-431`) is a second,
  stricter definition of "verified" (EVENT_CERTIFIED + approved +
  license_verified + police_clearance). Left untouched; two definitions of
  "verified" now coexist knowingly (F3).

## 8. Follow-ups (none actioned here)

- **F1** Reviewer-role consistency for `transport_admin.dashboard`
  (`app/transport/routes.py:4762`, inline `admin`/`is_super_admin` check) and
  `list_drivers`.
- **F2** Decide the `require_vehicle_verification_for_go_live` default.
- **F3** Reconcile `is_fully_verified` with `can_go_live()`.
- **F4** One audit trail: the moderator path writes `data_change_logs`, this path
  writes `audit_logs`; the moderator's `_audit_moderation_reason(..., action="rejected")`
  default (`moderator/routes.py:3997`) logs a clarification as a rejection.
- **F5** Existing `app/transport/routes.py` endpoints log audit to file only
  (missing `db_session`).
- **F6** `driver_dashboard_v2` (`routes.py:3310`) renders names not defined in
  its own body; needs a runtime proof before touching.
- **F7** `today_revenue` on the admin dashboard is hard-zero
  (`routes.py:4789`, `'today_revenue': 0`) — the "$0" in the report that opened
  this node.
- **F8** `transport_vehicles.status VARCHAR(20)` cannot hold
  `clarification_requested`; widen the column or pick a shorter canonical value,
  then repair the moderator path and the template branches keyed on it.
- **F9** `service_requires_own_vehicle` is defined twice, identically, in
  `go_live_service.py:93` and `:489` — pre-existing in HEAD.
- **F10** `templates/transport/drivers/show.html` renders phantom fields
  `license_number_last4` and `vehicle_class_restriction` that exist on no model.
- **F11** A missing roadworthiness certificate does not block vehicle approval and
  the console offers no "verify roadworthiness" control. Copy now discloses it;
  enforcement is a policy decision.
- **F12** Self-review is unrestricted: during the live pass user 189 approved their
  own driver profile (audit row 785). No operator/driver conflict-of-interest rule
  exists in either console.
- **F13** Same bug class as the line this node fixed, still live: `templates/transport/drivers/show.html:129`
  renders the green **Verified** badge only when
  `compliance_status == 'fully_compliant'`, and `ComplianceStatus`
  (`app/utils/enums.py:73-79`) has no such member — an approved driver never shows
  it. `templates/transport/drivers/_form.html:118` references the same phantom
  value. Found while re-verifying citations for this file; left unfixed because it
  is outside the approved plan scope.

## 9. Not run

- `pytest` remains **blocked** by the pre-existing Alembic mismatch at
  `tests/conftest.py:287` (`be6be82086a3` vs head `896134d073fb`). Running
  migrations requires owner approval, so proof comes from the two probes plus the
  live pass.
- The Flask server has no reloader (`app.py:160 use_reloader=False`); Python
  changes required the approved restart (the stale pid 5536 was killed on owner
  instruction). Templates reload without it, which was confirmed twice by editing
  `vehicle_detail.html` and seeing the change on a plain refresh.
- Probes must declare `mfa_verified` in the session or the owner-MFA guard
  (`app/__init__.py:1546-1607`) silently converts reviewer requests into
  anonymous ones.
- `docs/transport/nodes/SUPPLY-ELIGIBILITY-v1.md:211` still documents the
  pre-merge nine-row gate list and is now stale against this node.

## Gate

**PASS** — merged gate model proven readiness-equivalent across 8192
combinations; 413-check harness green including a six-role decision matrix,
negative isolation with a proven non-reviewer fixture and refused-write
zero-mutation assertions; both go-live branches rendered; live browser pass
completed end to end with console clean and screenshots captured. The §6
deviations and §8 follow-ups are recorded for human review; the register update
stays with the owner.
