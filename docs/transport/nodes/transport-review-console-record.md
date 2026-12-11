# transport-review-console — Record

Status:          PASS (node scope; see deviations)
Commit:          not committed by this node (working tree; baseline dbd31f92)
Date:            2026-12-09
Owner:           Agent (implementation, evidence, record) / human register
Plan:            Transport_Review_Console_Gate_Merge — sections A–H complete

Files changed (working tree vs dbd31f92; includes the uncommitted
go-live-checklist node from the same conversation):
  - app/transport/services/go_live_service.py                (+125 -132)
  - app/transport/routes.py                                  (+985  -87)
  - app/transport/decorator.py                               (+50   -0)
  - templates/transport/admin/driver_detail.html             (+148   -2)
  - templates/transport/admin/vehicle_detail.html            (+110   -3)
  - templates/transport/driver/driver_dashboard.html         (+24  -14)
  - templates/transport/driver/base.html                     (+27   -1)
  - templates/transport/drivers/show.html                    (+9    -4)
  - templates/transport/drivers/verification.html            (+24   -0)
  - templates/transport/driver/go_live_checklist.html        (new, 276 lines)
  - tests/test_driver_workspace_consolidation.py             (+6    -0)
  - verify_transport_review.py                               (new, 956 lines, dev-only)
  - verify_golive_checklist.py                               (new, 302 lines, dev-only)
  - DEVELOPMENT_ONLY.md                                      (both probe entries)
  - .dockerignore                                            (+7    -0)
  - docs/transport/nodes/transport-review-console-{evidence,record}.md (new)

Behavior:
  The nine-row go-live list collapses to seven by merging licence-present into
  licence-verified and vehicle-assigned into vehicle-verified; both admin Manage
  pages become write surfaces. A single reviewer boundary (owner, super_admin,
  admin, transport_admin, compliance_officer, moderator) now guards driver and
  vehicle detail, lists, approve/reject and the licence-verification page. One
  POST target per resource records approve, reject, clarify, licence or insurance
  verify/unverify, tier change, suspend and reactivate; every decision persists an
  `audit_logs` row carrying the reason the driver-facing panel renders, and a
  driver that no longer satisfies the gates is forced offline. The dead
  "Verify Driver" link (`compliance_status == 'pending'`, a member that never
  existed) is restored behind `can_review`.

Evidence:
  See docs/transport/nodes/transport-review-console-evidence.md

Runtime verification:
  python verify_transport_review.py   (from .venv)
    → CHECKS_RUN 413, TRANSPORT_REVIEW_CONSOLE_OK, EXIT 0
    → MATRIX_ROWS_CHECKED 8192, READINESS_EQUIVALENCE_OK (zero divergences)
    → JINJA_COMPILE_OK 7, NEGATIVE_ACCOUNT user_id=86 reviewer=False
    → 6/6 reviewer roles full decision matrix; both override branches rendered;
      STATE_RESTORED; AUDIT_ROWS_CREATED 72
  python verify_golive_checklist.py
    → EXIT 0, GROUPING_OK gates=6 rows=5,
      DASHBOARD_BOTH_PANELS_PROVEN blocked->unblocked,
      ADMIN_LICENCE_VERIFY_WORKS, ADMIN_BAD_ACTION_REJECTED
  pytest: NOT RUN — blocked by pre-existing tests/conftest.py:287 Alembic
    mismatch (be6be82086a3 vs head 896134d073fb); migrations need owner approval.

Browser verification (live app, port 5000, owner-admin session):
  - Restarted the server on owner approval (stale pid 5536 killed; app.py:160 has
    use_reloader=False).
  - /transport/admin → All Drivers → Manage → Verify licence → reload shows
    Verified → driver's /transport/driver/go-live-checklist shows the licence row
    green and "YOU CAN GO ONLINE 5 / 5".
  - Vehicles → Manage → Approve refused: "Vehicle insurance must be verified before
    approval." → policy fields entered → Approve → Status Active.
  - Empty-reason Reject refused live with zero column change. Console error-free.
  - Screenshots: docs/transport/nodes/live-{driver-review-console,
    driver-checklist-ready, vehicle-review-console, vehicle-detail-before-verify,
    vehicle-detail-approved}.png (gitignored by the global *.png rule).

Deviations / disclosures:
  - Plan C's "route every status change through update_vehicle_status()" is not
    reachable: `@require_permission('vehicle:update_status')` guards it and BL-16
    confirms no role holds that permission (re-checked against this database).
    The console writes real columns with the service's accepted status values and
    duplicates its approval rule in _vehicle_approval_blockers; direct writes now
    also flush the vehicle caches that call used to own.
  - Plan C's vehicle clarify cannot set status='clarification_requested':
    transport_vehicles.status is VARCHAR(20) and the value is 23 characters, so
    that path has never worked anywhere in the app. The clarification trail
    columns are written instead. Follow-up F8.
  - Plan H.6 named Playwright MCP; that server is unusable here, so the live pass
    used the browser-use MCP. Its click tool did not submit the forms (a
    name="action" button shadows form.action); submissions used
    form.requestSubmit(button).
  - Four defects found only by rendering, all fixed in place: a half-applied
    insurance write in this node's own code, overstated roadworthiness copy, raw
    ISO timestamps, and a pre-existing "Ready to go live" headline shown to
    NOT-ready drivers (driver_dashboard.html:628).
  - Driver 28's Approve and certification came from the owner's own clicks during
    the pass (audit row 785), not from probe leakage; the harness's restore
    assertion passed. Owner chose to leave live-pass data in place.

Residual risk:
  Reviewer access widened on instruction — the negative tests are the only gate.
  to_dict() drops two keys from a published mobile contract; the shipped app was
  not verifiable from here. With require_vehicle_verification_for_go_live False, a
  driver can still go online with an unverified vehicle, and a missing
  roadworthiness certificate never blocks approval; the UI now says so instead of
  implying otherwise. is_fully_verified remains a second, stricter definition of
  "verified". Neither console restricts an operator from reviewing their own
  profile.

Follow-ups:
  - F1 reviewer consistency for transport_admin.dashboard + list_drivers.
  - F2 decide require_vehicle_verification_for_go_live default.
  - F3 reconcile is_fully_verified with can_go_live().
  - F4 one audit trail (data_change_logs vs audit_logs) + moderator's
    rejected-default mislabel.
  - F5 file-only audit rows in existing transport endpoints.
  - F6 driver_dashboard_v2 undefined names.
  - F7 admin dashboard today_revenue hard-zero.
  - F8 widen transport_vehicles.status or shorten the canonical value.
  - F9 duplicate service_requires_own_vehicle (go_live_service.py:93, :489).
  - F10 phantom fields in drivers/show.html.
  - F11 enforce or drop the roadworthiness requirement; add the verify control.
  - F12 block self-review in both consoles.
  - F13 drivers/show.html:129 "Verified" badge keys on 'fully_compliant', a
    ComplianceStatus member that does not exist (also _form.html:118) — found
    while re-verifying this node's citations, deliberately left unfixed.

Gate reference:
  Owner directives "Fix the Manage pages you already use" and "Merge the duplicate
  gates in the model too"; plan instruction "Implement the plan as specified"; PASS
  confirmed by the owner in this conversation. Human owns the register update.

Gate: PASS (node scope) — with the §6 deviations and F1–F12 above recorded for
human review.
