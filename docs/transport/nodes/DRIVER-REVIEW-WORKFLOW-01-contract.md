# DRIVER-REVIEW-WORKFLOW-01 — Driver Onboarding Review Workflow

**Status:** APPROVED — implementation in progress  
**Domain:** Transport  
**Node:** DRIVER-REVIEW-WORKFLOW-01  
**Prepared:** 31 December 2026  
**Approval:** Product owner approval recorded through PR #335, merged to `main` at `bf45340380e9d097c852785b5677440aba26077c`.  
**Amendment (31 December 2026):** The product owner clarified that an already-active, independently authorized and audited `admin_online_override` may waive only the platform-verification tier signal. All other required go-live checks remain enforced, and review approval/reinstatement may proceed only when those other checks pass. The review workflow must honor the existing override; it must not create, revoke or rewrite it. Deleted profiles and blocked compliance states remain absolute protections.

**Policy clarification (31 December 2026):** An active admin online override may waive only the temporary `verification_tier` platform-verification signal. KYC, compliance approval, valid/support-verified licence, required vehicle assignment and vehicle-safety checks remain mandatory. Override-assisted review approval may persist `compliance_status=APPROVED`, but it must preserve the driver's prior verification tier. `PLATFORM_VERIFIED` is earned only when Pamoja's independent platform checks have passed. The legacy global `EVENT_CERTIFIED` tier is not a substitute for platform verification and is not an event-specific organiser badge. An event organiser's certification is an additional authorisation scoped to one event; event transport requires both platform verification and that event's active certification.

> This approved contract is the implementation baseline. Human-approved changes recorded in the contract and its approval PR remain authoritative.

## 1. Guarantee

Pamoja Transport has one coherent, actionable driver-onboarding review workflow.

A signed-in reviewer may view a driver application or perform a review decision only when the reviewer has the dedicated `transport.driver_review` capability in the applicable server-resolved context. The capability is granted to these global reviewer roles: `owner`, `super_admin`, `admin`, `transport_admin`, and `moderator`. Each role can independently perform the actions listed below; this node does not add a two-person or quorum requirement.

The workflow must use one authoritative Transport service for state transitions. Every successful decision must persist the correct driver lifecycle state, actor, timestamp, any required reason/message, an auditable history entry, and the corresponding in-app notification. A failed authorization, invalid transition, failed required audit write, or invalid required input must not be presented as a successful action.

Driver onboarding approval and go-live remain subject to KYC, identity, compliance approval, licence and vehicle-safety requirements. Product-owner amendment: when an already-active, authorized and audited `admin_online_override` exists, it may waive only the `verification_tier` platform-verification signal during review approval/reinstatement and go-live. It does not waive KYC, compliance approval, valid/support-verified licence, required vehicle assignment, vehicle approval, insurance or roadworthiness. Deleted profiles and blocked compliance states (`SUSPENDED`, `REVOKED`, `BLACKLISTED`) are never overridden. The review action itself still leaves the driver offline and unavailable; it does not grant or modify the override.

## 2. Current Behavior and Verified Gaps

The current source tree has several overlapping review surfaces and inconsistent behavior:

1. `app/transport/routes.py` exposes the Transport driver roster and approve/reject endpoints under `@transport_admin_required`. The roster route does not forward its status query to the provider service. The roster's **Manage** link opens the operational driver detail page, which is primarily profile, online-override, and payout-policy management rather than a complete onboarding review.
2. `app/admin/route_modules/transport_admin.py` contains a second driver-management route family. Its verify/reject actions call `ProviderService.verify_driver()` and `ProviderService.reject_driver()`; those methods are not present in the current provider service implementation.
3. `app/admin/moderator/routes.py` contains a separate driver moderation path guarded by the moderator role set. That role set includes `moderator`, `admin`, `super_admin`, and `owner`, but omits `transport_admin`. The Transport permission seed currently grants `transport.view` and `transport.manage` to `owner`, `super_admin`, `admin`, and `transport_admin`, but not `moderator`.
4. The moderator driver view renders a **Flag** form that submits `action='flag'`, but the current action handler has no corresponding flag branch.
5. The current driver clarification path invokes the rejected status operation. That operation sets compliance to `REVOKED`, so asking for clarification is incorrectly treated as rejection.
6. The current driver suspension path does not consistently persist `ComplianceStatus.SUSPENDED` and does not reliably enforce both `is_online=False` and `is_available=False`. The provider status operation's `'suspended'` shorthand also does not itself enforce those two supply flags.
7. Driver decision notification types already exist in `app/notifications/models.py` (`DRIVER_APPROVED`, `DRIVER_REJECTED`, `DRIVER_CLARIFICATION_REQUESTED`, `DRIVER_SUSPENDED`, and `DRIVER_REINSTATED`), but the Transport application/decision lifecycle is not wired through the Transport notification signal/listener path.
8. The current moderation reason helper treats forensic audit failure as best-effort and suppresses exceptions. Review decisions in this node require a durable audit result; a failed audit write must not be silently reported as a successful decision.

The canonical compliance values already include `PENDING_REVIEW`, `UNDER_REVIEW`, `APPROVED`, `SUSPENDED`, `REVOKED`, and `BLACKLISTED`. This node must use those existing values consistently and must not invent a competing compliance lifecycle.

## 3. Scope-In

### 3.1 One review capability and consistent access

- Add the dedicated `transport.driver_review` permission.
- Seed that permission for exactly `owner`, `super_admin`, `admin`, `transport_admin`, and `moderator`.
- Enforce it on every driver-review queue, detail, history, and mutation route. The server must also enforce the capability at the authoritative service boundary or through an equivalent non-bypassable service contract.
- Do not grant `transport.manage` to moderators merely to make driver review work. Do not broaden unrelated Transport permissions.
- Do not grant this capability to `wallet_admin`, drivers, or unrelated roles.
- Resolve the current user, tenant, organisation, role, and permission context through existing server-side authorization/context services. A client-supplied tenant or organisation identifier is never authorization evidence.

### 3.2 One coherent queue and review detail

- Provide a single review experience reachable from the Transport admin area and the existing moderator Transport area. Existing route names and useful entry points should remain compatible and delegate to the same review implementation.
- Show pending review, under-review, and clarification-requested applications with clear status labels and usable filters.
- Make the Transport dashboard's **Pending Approval** entry open the correct pending-review subset. Preserve `?status=pending` as a supported legacy alias for `pending_review`; also support the canonical status value.
- A pending driver's **Manage** action must take an authorized reviewer into onboarding review. Keep the existing operational driver detail capabilities (including online override and payout-policy controls) separate and preserve their existing authorization rules.
- The review detail must make the existing application, identity/KYC result, submitted driver information, relevant documents/verifications, and review history available through their existing authorized services. Do not duplicate or weaken KYC rules.

### 3.3 Supported decisions and lifecycle semantics

All mutations are POST-only, CSRF-protected, permission-checked, tenant-scoped, validated server-side, and executed through one canonical Transport review/state-transition service.

- **Approve:** allowed only from a pending/review state. Without an active authorized override, existing independent Pamoja platform eligibility checks must pass; only then persist `compliance_status=APPROVED` and `verification_tier=PLATFORM_VERIFIED`. With an active `admin_online_override`, only the platform-verification tier signal may be waived for the review decision; KYC, compliance, licence and vehicle-safety requirements remain mandatory. `compliance_status=APPROVED` may be persisted only when those other required checks pass, and the driver's existing verification tier must be preserved. Never promote an override-assisted approval to `PLATFORM_VERIFIED`. Do not automatically set the driver online or available, and do not create or modify the override.
- **Reject:** require a non-empty, meaningful reason. Persist the existing rejected/revoked compliance outcome (`compliance_status=REVOKED`) and leave the driver unverified. The reason must be available to the driver and in review history.
- **Request clarification:** require a non-empty message that tells the driver what is missing or must be corrected. Keep the application in a pending-review lifecycle; do not call the rejection operation and do not set `REVOKED`. Persist the open clarification request in existing supported storage and show it in the review queue/detail. A subsequent driver response must not silently approve the application.
- **Suspend:** require a non-empty reason. Persist `compliance_status=SUSPENDED` and atomically force `is_online=False` and `is_available=False`. A suspended driver must not be selectable as available supply.
- **Reinstate:** require a non-empty reason and permit reinstatement only from the suspended state. Without an active authorized override, existing driver eligibility checks must pass; with an active override, only the platform-verification tier signal may be waived; KYC, compliance, licence and vehicle-safety requirements remain mandatory. Persist `compliance_status=APPROVED`, but do not upgrade the verification tier merely because an override is active; retain the driver's existing platform-verification state. Leave `is_online=False` and `is_available=False` until the driver's normal availability flow. Do not create or modify the override.
- **Flag for follow-up:** repair the existing Flag affordance so it creates a durable, visible review/audit entry with its supplied reason/priority using the existing moderation/flag infrastructure. A flag is not approval, rejection, suspension, or a compliance-state transition.

Invalid transitions must fail clearly and leave the persisted driver state unchanged. Repeated submissions must be idempotent or rejected safely; they must not create duplicate decisions or notifications.

### 3.4 Review history and audit

- Show a chronological, driver-scoped review history on the review detail.
- Record the actor, action, timestamp, previous and resulting lifecycle state, and required reason/message. Use the existing authoritative forensic/moderation audit mechanism.
- The domain transition and required audit write must be treated as one successful operation. Do not swallow an audit exception or return a success result if the durable audit record was not written.
- Do not expose internal database identifiers in user-facing pages or notifications.

### 3.5 Notifications

- When a new driver application is submitted for review, create an idempotent in-app notification for active reviewers who hold `transport.driver_review` in the relevant Transport tenant/organisation context. Do not fan out to unrelated tenants or every platform user.
- Notify the driver account (`DriverProfile.user_id`) in-app after each successful approve, reject, clarification request, suspend, and reinstate decision. Use the existing Transport notification types where applicable.
- Clarification notifications must include the actionable message. Rejection and suspension notifications must include the relevant reason. Notifications must link to the appropriate authorized destination without exposing another user's application or private evidence.
- Use the existing NotificationService/signal/listener/dispatch pattern, with recipient-scoped idempotency. Honor configured user channel preferences for optional email/push delivery; in-app notification persistence is required.
- Dispatch external delivery only after the underlying state and audit transaction succeeds. Delivery failures must be observable and retryable; do not claim delivery merely because an event was emitted.

### 3.6 Regression repair

Repair the defects listed in Section 2 that fall within this driver's review workflow, including the missing service calls, the missing Flag action branch, the status-filter wiring, and the inconsistent role access. Do not remove an existing route or screen as a shortcut; retain compatibility or provide a tested redirect/delegation to the canonical review flow.

## 4. Scope-Out

This node does not authorize:

- Changes to Wallet, payout calculations, settlement, payment methods, cash collection, or financial ledgers.
- Changes to Native Driver, Native User, PWA/mobile applications, APK/EAS/OTA releases, or mobile authentication.
- Changes inside KYC document storage, KYC decision rules, identity correction, identity verification, or shared identity models. The review UI may read existing authoritative KYC/compliance results through their established interfaces only.
- Changes to vehicle onboarding/approval, bookings, dispatch, fare, routing, transport service areas, or driver supply policy beyond enforcing the suspension/offline invariant above.
- Changes to organisation onboarding, global tenant architecture, unrelated moderator actions, or unrelated role permissions.
- Production database/configuration changes, deployment, data backfills, or production testing.
- New database tables/columns, altered persisted enum values, or database migrations in this node. If implementation cannot meet the accepted behavior with existing schema/storage and existing notification types, stop and submit a precise contract amendment for human approval before introducing schema or migration work.
- Deletion or wholesale consolidation of existing Transport or moderator routes/templates.

## 5. Interface Contract

### 5.1 Authorization contract

`transport.driver_review` is the only capability used to authorize driver-onboarding review actions. The role-to-capability matrix is:

| Global role | View queue/detail/history | Approve | Reject | Request clarification | Suspend | Reinstate | Flag |
|---|---:|---:|---:|---:|---:|---:|---:|
| owner | Yes | Yes | Yes | Yes | Yes | Yes | Yes |
| super_admin | Yes | Yes | Yes | Yes | Yes | Yes | Yes |
| admin | Yes | Yes | Yes | Yes | Yes | Yes | Yes |
| transport_admin | Yes | Yes | Yes | Yes | Yes | Yes | Yes |
| moderator | Yes | Yes | Yes | Yes | Yes | Yes | Yes |
| wallet_admin only | No | No | No | No | No | No | No |
| driver / ordinary user | No | No | No | No | No | No | No |

The matrix is capability-specific. It does not grant these roles additional permission to operate unrelated Transport, Wallet, KYC, or platform functions.

### 5.2 Canonical authority

- There is exactly one authoritative server-side implementation for driver review transitions. Existing Transport and moderator route families must delegate to it; they must not each mutate `DriverProfile` independently.
- The provider/review service must validate the current persisted state, required fields, actor capability, tenant context, and transition invariants before committing.
- Approval and reinstatement must consult the existing go-live authority. It must honor an already-active, authorized `admin_online_override` as an exception to the platform-verification tier signal only; KYC, compliance approval, valid/support-verified licence, required vehicle assignment, vehicle approval, insurance and roadworthiness remain mandatory. A review decision must never manufacture KYC evidence or create, revoke, or rewrite the override.
- Use existing `DriverProfile` fields, `driver_metadata` JSON storage where suitable, and existing audit/notification infrastructure. Do not create a second source of truth for compliance status.

### 5.3 Lifecycle mapping

| Decision | Required resulting compliance status | Additional invariant |
|---|---|---|
| Submitted / awaiting review | `PENDING_REVIEW` | Not approved or dispatchable by this status alone |
| Request clarification | `PENDING_REVIEW` | Persist an open clarification request and message; never `REVOKED` |
| Approve | `APPROVED` | Set `PLATFORM_VERIFIED` only after normal Pamoja verification passes; when approval relies on an active override, preserve the existing tier; no automatic online/available state |
| Reject | `REVOKED` | Reason required; remains unverified |
| Suspend | `SUSPENDED` | `is_online=False` and `is_available=False` |
| Reinstate | `APPROVED` | Reason required; remains offline/unavailable pending normal activation |

The review UI may present a more specific display label such as “Awaiting driver clarification”, but it must derive that label from the persisted open request and authoritative lifecycle state rather than introducing a duplicate compliance-status source.

### 5.4 Compatibility and response behavior

- Preserve current endpoint names where practical; old entry points must call the canonical implementation or return a safe redirect.
- Return or display clear success/failure feedback tied to the actual transaction result.
- Missing/invalid reasons, unauthorized roles, cross-tenant access, missing drivers, invalid lifecycle transitions, and required audit failures must fail closed.
- Existing operational online override and payout-policy interfaces remain separate and must not be presented as onboarding approval controls.

## 6. Proof of Done

The node is not PASS until all of the following evidence exists:

1. **Role matrix:** automated route/service tests prove every allowed action for all five authorized roles and prove denial for `wallet_admin`-only, driver, ordinary user, unauthenticated, module-disabled, and cross-tenant contexts. Test both queue/detail reads and every mutation.
2. **Queue and navigation:** pending, under-review, and clarification-requested records display correctly; `status=pending` and `status=pending_review` return the intended pending set; pagination and empty states work; dashboard Pending Approval and pending-driver Manage links reach the review workflow.
3. **State transitions:** tests verify approve, reject, clarification, suspend, reinstate, and flag behavior, including required reason/message validation, invalid transitions, repeat submissions, rollback on failure, and persistence after a fresh database read.
4. **Eligibility boundary:** without an active authorized override, an incomplete or non-compliant application cannot be approved merely by invoking the review endpoint. With an active override, tests prove only the platform-verification tier signal is waived while KYC, compliance approval, licence and vehicle-safety checks remain mandatory; deleted profiles and blocked compliance states remain denied. Approval/reinstatement still leave the driver offline and unavailable.
5. **Supply safety:** suspended drivers are persisted offline and unavailable and are excluded from the relevant available-driver/supply path; reinstatement does not silently turn them online or available.
6. **Audit:** each successful lifecycle decision and flag has a durable actor/action/time/reason record visible in review history. A forced audit-write failure does not leave a successful state transition or success response.
7. **Notifications:** tests prove correct reviewer and driver recipients, module attribution, actionable reason/message, correct deep links, recipient scoping, idempotency, and observable handling of delivery failures. No duplicate notification is created by a repeated request.
8. **UI behavior:** reviewer pages render all available actions for the authorized roles, show the correct current state and history, and contain no broken endpoint references. Verify the workflow in a browser against a non-production environment using each of the five reviewer roles; verify an unauthorized role is denied.
9. **Regression:** existing Transport admin permission, moderator action, provider service integrity, and notification schema tests pass, together with all new targeted tests. Run the repository's required backend CI checks on the final PR head; no relevant check may be skipped or left failing.
10. **Scope and schema:** changed files remain within this node; no Wallet, mobile, KYC internals, production configuration, or shared test fixtures are changed; no migration/schema change is introduced.
11. **Evidence quality:** record exact commands, environment/database target (`afcon360_test` only), test totals, CI run links, browser role walkthrough results, and any residual risk. A green isolated unit test is not sufficient evidence of end-to-end completion.

Required targeted regression areas include the existing driver moderation tests, Transport admin permission-authority tests, Transport provider-service integrity tests, and notification type/schema contract tests, plus new driver-review workflow coverage. Do not modify shared test fixtures to make these tests pass.

## 7. Rollback

- Revert the implementation changes in the PR; do not make direct production edits.
- Preserve existing endpoint compatibility and operational driver controls so rollback does not strand existing admin links.
- The node introduces no database migration or destructive data transformation. Any additive `driver_metadata` entries created by the feature must be safe for older code to ignore; rollback must not require a cleanup migration.
- Do not merge, deploy, publish, or apply any production change as part of rollback or implementation without the product owner's separate approval.

## 8. Constraints

- Follow the repository operating sequence: UNDERSTAND → MAP → TRACE → PROVE → MINIMAL CHANGE → VERIFY → GATE → RECORD → NEXT.
- Work on one node only. Use a PR targeting `main`; do not push directly to protected `main`, force-push, or use broad staging.
- No code implementation before this contract is explicitly approved by the human product owner.
- Tests must target `afcon360_test` only. Never run this work against production.
- Do not change `tests/conftest.py`, `tests/setup_owner.py`, `app/models/base.py`, Wallet code, KYC internals, mobile apps, or production configuration.
- Do not generate or run migrations. If existing persistence/notification contracts prove insufficient, stop and request a human-approved amendment before scope or schema expands.
- Keep the existing driver online override separately authorized and audited. Review approval/reinstatement must honor an already-active override but must never create, revoke, or rewrite it, or alter payout settings.
- Any unrelated issue discovered during implementation belongs in Follow-ups and must not be fixed under this node.

## 9. Acceptance Criteria

The product owner may approve this contract only when the following intended outcome is clear and accepted:

- [ ] One driver-review workflow is accessible from both Transport admin and moderator entry points.
- [ ] `owner`, `super_admin`, `admin`, `transport_admin`, and `moderator` can independently review drivers through `transport.driver_review`; unrelated roles and `wallet_admin`-only users cannot.
- [ ] Pending Approval filtering and pending-driver Manage navigation work correctly.
- [ ] Approve, reject, request clarification, suspend, reinstate, and flag are all actionable and have distinct, correct semantics.
- [ ] Clarification does not reject/revoke the driver; suspension persists the suspended state and forces offline/unavailable; reinstatement does not automatically activate supply.
- [ ] Reasons/messages, review history, audit, and driver/reviewer notifications are durable and correctly scoped.
- [ ] Existing KYC/go-live requirements remain enforced; an already-active, independently authorized and audited override may waive only the platform-verification tier signal. KYC, compliance approval, licence and vehicle-safety requirements remain mandatory, while deleted/blocked protections remain absolute.
- [ ] Existing operational driver detail, online override, and payout-policy behavior remains intact.
- [ ] The no-migration/no-schema-change constraint is accepted; any future schema requirement needs a separate amendment.
- [ ] Implementation remains blocked until this draft receives explicit human approval.
