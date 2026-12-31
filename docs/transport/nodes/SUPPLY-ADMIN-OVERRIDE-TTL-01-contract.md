# SUPPLY-ADMIN-OVERRIDE-TTL-01 — Time-Bound Driver Administrative Online Override

**Status:** PROPOSED — awaiting explicit human / product-owner approval.  
**Domain:** Transport / Driver Supply  
**Node:** SUPPLY-ADMIN-OVERRIDE-TTL-01  
**Prepared:** 31 December 2026  
**Base:** `main` at `f033d64de586fa618d85db5ae3ea843cb3936ca5`  
**Related approved contracts:** [SUPPLY-ELIGIBILITY-v1](./SUPPLY-ELIGIBILITY-v1.md) and [DRIVER-REVIEW-WORKFLOW-01](./DRIVER-REVIEW-WORKFLOW-01-contract.md).

> **Approval boundary:** This is a contract proposal only. It does not authorize implementation, production data changes, migrations, deployment, or changes to the already-merged Driver Review workflow. No runtime code or tests are changed by this proposal. Implementation may begin only after explicit human approval of this contract.

## 1. Guarantee and policy decision

An administrator may grant a driver a temporary exception to normal go-live eligibility requirements. An override must never be indefinite, silently renewed, or usable after its exact expiry timestamp.

**Maximum validity is seven days (168 hours) per grant. Automatic renewal is prohibited.** The administrator must select one of these server-validated durations when granting or renewing an override:

| Duration | Intended use | Maximum validity |
|---|---|---:|
| 24 hours | Short exception | 24 hours |
| 72 hours | Standard exception | 72 hours |
| 7 days | Maximum exception | 168 hours |

The server computes and persists the exact UTC expiry from the grant's authoritative creation time. The UI must show that exact expiry and the remaining time. A renewal is a new, explicit authorization decision with a new reason, grant identity, audit history and notifications; it is not an in-place extension and never happens automatically.

At expiry, the override becomes invalid at once. The driver is forced offline and unavailable, and all go-live, supply, matching and claim decisions must treat the override as inactive even if the scheduled expiry worker has not run yet.

Expiry does **not** silently reverse a completed driver-review approval or rewrite KYC evidence. It removes only the temporary eligibility exception. The driver can return online only through the ordinary go-live process after satisfying the normal requirements.

## 2. Scope

### 2.1 Included

- Time-limited grant, explicit renewal and manual revocation of `admin_online_override`.
- Exact UTC expiry and one shared server-side active-override evaluator.
- Service-boundary authorization and server-side reason/duration validation.
- Expiry processing, forced offline/unavailable state, cache invalidation and race-safe supply/claim enforcement.
- Grant, first-online, warning, renewal, revocation and expiry notifications.
- Audit history, idempotency, retryability and observability.
- Safe transition of pre-existing indefinite grants.
- Focused regression and closure evidence that joins this lifecycle to the existing Driver Review workflow.

### 2.2 Relationship to existing contracts

This is the specific, later policy amendment for administrative override lifecycle. It takes override expiry and override-notification reliability out of the non-goals of SUPPLY-ELIGIBILITY-v1 and gives them this node as their authority. It does not replace the approved supply predicate or change unrelated supply policy.

DRIVER-REVIEW-WORKFLOW-01 remains the authority for reviewer access and review decisions. It must honor only an authorized, enabled, **unexpired** override when evaluating approval/reinstatement and go-live. The review decision itself remains mandatory: an override is not a substitute for explicit reviewer approval and must not make a pending, unreviewed driver dispatchable.

The approved Driver Review lifecycle mapping (including its approved `APPROVED` / `PLATFORM_VERIFIED` result for approval and reinstatement) is not changed here. This contract does not manufacture identity or KYC documents, alter KYC evidence, or reinterpret the existing verification-tier policy. Any change to that policy requires a separate human-approved amendment.

## 3. Authorization and input contract

### 3.1 Authorized actors

The override grant, renew and revoke controls are restricted to the existing global administrative roles:

- `owner`
- `super_admin`
- `admin`
- `transport_admin`

This node does not grant override authority to `moderator`, `wallet_admin`, drivers, ordinary users, or any role merely because it can perform Driver Review actions. The existing Driver Review permission `transport.driver_review` is not override authorization.

The route and the authoritative service must both enforce authorization. The service must independently resolve and validate the authenticated actor and their current role/capability; route decorators or UI visibility alone are insufficient. Organisation/tenant scope must be derived from trusted server context. Client-supplied organisation, tenant, actor or grantor identifiers must never be accepted as proof of authority.

Authorization failure must leave driver state, override metadata, audit and notifications unchanged.

### 3.2 Required inputs

Every grant and renewal requires:

- A valid driver resolved by the server.
- One allowed duration: exactly 24, 72 or 168 hours (or the equivalent explicit enumerated API value).
- A non-empty, meaningful reason, trimmed and validated server-side; maximum 500 characters.
- An authenticated authorized actor.

Every manual revocation requires an authenticated authorized actor and a non-empty reason, trimmed and validated server-side. Missing, whitespace-only, unsupported, malformed or out-of-range values fail closed. Client-side validation is supplementary, never authoritative.

The API must not accept an arbitrary caller-supplied `expires_at` that can exceed the seven-day cap or backdate a grant. It may return the server-computed timestamp. All persisted timestamps are timezone-aware UTC values in an unambiguous ISO-8601 representation.

## 4. Grant lifecycle and state model

### 4.1 Grant creation

A successful grant creates a distinct grant identity and records:

- Grant identity (opaque unique identifier).
- Driver public code.
- Granting actor identity and grant timestamp.
- Required reason.
- Selected duration.
- Exact `expires_at` in UTC.
- Current state (active, manually revoked, or expired).
- Whether and when the driver first actually went online while this grant was active.

A grant becomes active only when its metadata, required audit record and mandatory in-app notifications have been durably persisted as one successful business operation. A failed required audit or notification persistence must roll back the grant and must not return success.

### 4.2 Active predicate — one authority

There must be one shared evaluator used by every relevant consumer. A grant is active only when all of the following are true:

1. The driver profile exists and is not deleted.
2. The override record is structurally valid and explicitly enabled.
3. The grant identity, grantor, reason and grant timestamp are present and valid.
4. `expires_at` is a valid timezone-aware UTC timestamp.
5. Current UTC time is strictly earlier than `expires_at`.
6. The driver is not in an absolute blocked state.

The expiry boundary is exclusive: when `now >= expires_at`, the override is expired. Missing, malformed, naive/unparseable, or otherwise invalid expiry data is **not active**. Legacy metadata with only `enabled=true` must never be treated as an indefinitely active grant after this contract is implemented.

No call site may independently interpret the JSON metadata's `enabled` flag as sufficient proof that an override is active.

### 4.3 Renewal

Renewal is a fresh grant decision. It must:

- Require the same authorization and reason checks as an initial grant.
- Select a new allowed duration.
- Create a new grant identity and expiry calculated from the renewal time.
- Preserve the prior grant's full grant/renew/revoke/expiry audit history.
- Link the new grant to the prior grant in audit metadata.
- Notify the driver and the new grantor of the new expiry.
- Avoid overlapping, duplicate active grants; the renewal operation must atomically supersede the prior grant and activate the new one.

A renewal cannot be scheduled automatically, inferred from continued driver activity, triggered by a notification click, or performed by a retry worker.

### 4.4 Manual revocation

An authorized administrator can revoke an active grant before expiry. Revocation must atomically mark the grant revoked, make the override inactive, enforce the same offline/unavailable safety outcome as expiry, invalidate relevant caches, write an audit event and persist notifications to the driver and grantor.

If the driver now qualifies through the ordinary go-live checks, revocation must not falsely mark the driver as compliance-rejected or undo an approved review decision. Operational availability must still be re-established through the normal driver flow.

### 4.5 Expiry outcome

At the expiry instant:

- The override is no longer an eligibility exception.
- The driver is set to `is_online=false` and `is_available=false`.
- The driver is excluded from every available-supply and matchable-candidate result.
- New trip claims must reject a driver whose only basis for passing the relevant go-live/qualification gate was the expired override.
- Driver/vehicle assignment, booking history, compliance approval and verification history are not rewritten merely because the override expired.
- The expiry is audited and the driver and grantor receive notifications.
- Driver and available-supply caches are invalidated.

An expired grant cannot be reactivated by changing `enabled` back to true. Any later exception requires a new grant identity, reason, duration, audit and notifications.

## 5. Enforcement and concurrency

### 5.1 Scheduled expiry processor

A scheduled worker should scan due grants at approximately one-minute cadence. Processing must be idempotent and safe under duplicate execution, worker restart, retry, and concurrent renewal/revocation.

The worker must lock or otherwise atomically claim the relevant driver/grant state, check the current grant identity and expiry again, then apply the offline/unavailable transition once. A stale worker must never expire a newer replacement grant.

### 5.2 Synchronous fail-closed enforcement

The worker is a cleanup and notification mechanism, not the security boundary. The same active-override evaluator and due-expiry guard must be applied before authorization-sensitive decisions in:

- `can_go_live` and every go-live/status writer.
- Admin override grant, renewal and revocation.
- Driver-review approval and reinstatement eligibility checks.
- Driver available-supply and availability queries.
- Matching/candidate generation and offer freshness checks.
- Assignment/trip claim, including administrative/forced claim paths.

A delayed, stopped or failed worker must not leave an expired override usable. Matching and claim must independently revalidate the active grant at the decision boundary; a candidate that was valid when first offered must not remain claimable after its exception expires.

Administrative force/override flags in unrelated code must not bypass this expiry boundary. A force claim may retain its separately approved semantics, but it cannot resurrect, extend, or rely on an expired grant.

### 5.3 Blocked and deleted states remain absolute

Deleted profiles and blocked compliance states (`SUSPENDED`, `REVOKED`, `BLACKLISTED`) remain non-overridable. Grant, renewal, go-live, review approval/reinstatement, matching and claim must fail closed for those states as required by their existing contracts.

### 5.4 State restoration

Expiry/revocation does not set compliance status to `REVOKED`, downgrade a completed review, delete KYC records, or manufacture a new review decision. It forces operational state offline/unavailable. A driver who later satisfies normal go-live requirements may return through the normal eligibility and availability flow; the expired grant itself provides no residual bypass.

### 5.5 Cache and race safety

Every grant, renewal, revocation and expiry must invalidate the driver's status/go-live cache and every relevant available-driver, candidate, search or supply cache. Cache failure cannot make an expired grant usable. State transitions must be safe against a go-live request racing the expiry worker or a renewal racing an old worker. The driver row and current grant identity must be rechecked within the transaction protecting the state write/claim.

## 6. Persistence, audit and schema boundary

### 6.1 Persistence

Prefer the existing `DriverProfile.driver_metadata` JSONB `admin_online_override` object for the current grant snapshot, with an explicit `expires_at` and grant identity. Do not store an unbounded renewal history array in that JSON object; the existing durable audit mechanism is the history authority.

The grant snapshot must not contain secrets or private KYC evidence. User-facing references use the driver's public driver code, not internal database IDs.

### 6.2 Audit events

Durably record each successful:

- Grant.
- First online transition under that grant.
- Renewal (including prior and new grant identities).
- Manual revocation.
- Automatic expiry/offline enforcement.
- Failed delivery/retry exhaustion as an operational delivery event, without misrepresenting it as a failed business transition.

Each business audit event records driver public code, grant identity, actor (or system worker identity), UTC timestamp, prior and resulting grant state, reason, duration and expiry where applicable, plus whether the driver had actually used the exception to go online. Audit-write failure for a grant, renewal, revocation or required state transition must not be silently swallowed or reported as success.

### 6.3 Schema rule

The preferred implementation uses the existing JSONB metadata, audit, notification and dispatch/outbox infrastructure. **No new database table, column, enum or migration is approved by this proposal.** If the implementation proves that the existing infrastructure cannot provide the required uniqueness, transactionality, retryability or query performance safely, stop and return a precise schema/design amendment for human approval before adding any migration.

## 7. Notification contract

Override notifications must use the same durable, preference-aware Transport notification architecture as DRIVER-REVIEW-WORKFLOW-01. Do not create a parallel best-effort `NotificationService.send` path for these lifecycle events.

### 7.1 Required events and recipients

| Event | Driver | Granting / acting administrator | Requirement |
|---|---:|---:|---|
| Grant enabled | Yes | Yes | Persist after grant succeeds; include reason and exact expiry. |
| First actual online transition using grant | Yes | Yes | Send once per grant, only on the real offline-to-online transition. |
| 24-hour expiry warning | Yes | Yes | Send once when 24 hours remain for grants longer than 24 hours; include exact expiry and next steps. |
| Renewal | Yes | Yes | Identify the new expiry and reason; tie it to the new grant. |
| Manual revocation | Yes | Yes | Explain that the exception ended and the driver is offline/unavailable. |
| Automatic expiry | Yes | Yes | Explain that the exception expired and normal eligibility checks now apply. |

For a 24-hour grant there is no meaningful 24-hour advance-warning window; the grant notification itself must show its expiry. A 24-hour warning is therefore required for 72-hour and seven-day grants, not immediately on creation of a 24-hour grant. If a delayed reminder worker reaches a still-active grant with less than 24 hours remaining, it may send the single overdue warning; if the grant has expired, it skips the reminder and sends the expiry event instead.

Recipients are the driver's account (`DriverProfile.user_id`) and the recorded grantor/acting administrator. Do not broadcast these messages to unrelated organisations or all platform administrators. If an account is unavailable, record the undeliverable recipient/event visibly; do not silently discard it.

### 7.2 Persistence and delivery guarantees

- Mandatory in-app notification rows are persisted with the corresponding grant/revoke/expiry/first-online business event and its required audit record.
- External email/push delivery is dispatched only after the business transaction commits and follows each recipient's notification preferences.
- Delivery state is tracked per recipient and channel. A failed channel is retryable without resending a channel that already succeeded.
- Each event has a stable event identity and recipient-scoped idempotency key. Retries, duplicate worker runs, request replay and concurrent transitions must not create duplicate in-app notifications or repeat successful channel deliveries.
- Delivery attempts, last error, next retry and terminal failure are observable to operators. Exhausted retries must surface an alert/failed-delivery record; they must not roll back a valid grant or falsify the business audit.
- Notification dispatch failure after commit must not be hidden in a log-only warning.

### 7.3 Message and privacy rules

Messages include the event, reason and exact UTC expiry when relevant, rendered in a clear user-facing format. The first-online notification must say that the driver went online using the temporary exception and must state its expiry. Revocation/expiry messages must make clear that the exception no longer applies and normal go-live requirements apply.

Use the public driver code and safe deep links. Never expose internal database IDs, private KYC evidence, document URLs, tokens or another organisation's driver record in notification text or links.

### 7.4 First-online event correctness

The transition detector must capture the previous operational state before mutating it. The event is created only when the persisted prior state was offline and the accepted transition makes the driver online while this exact grant is still active. Repeated `is_online=true` updates are not a new first-online event.

This directly covers the currently identified defect in `ProviderService.set_driver_operational_status()`, where the online state is changed before the code tests whether the driver was previously offline. Regression coverage must prove that the first-online notification now occurs and is not silently skipped.

## 8. API and administration UI

The grant API must require the selected duration and reason; the renewal and revoke APIs must enforce the same server-side authorization and validation. The API must return the server-computed `granted_at`, `expires_at`, duration and current state. Empty or unsupported values must return a clear validation error without changing state.

The admin UI must:

- Offer only 24h, 72h and 7-day choices.
- Show current status, reason, grantor, grant time, exact expiry and remaining time.
- Clearly distinguish active, expired and manually revoked states.
- Offer renewal only as a new explicit grant and manual revocation with a required reason.
- Show whether the driver actually went online using the current grant.
- Preserve CSRF protection and POST-only mutation semantics.
- Never imply a successful grant, renewal or revocation until the server confirms the persisted result.

The interface may render timestamps in the administrator's local timezone, but must retain/display an unambiguous UTC value or timezone designation. UI restrictions do not replace backend validation.

## 9. Existing indefinite grants — controlled transition

Existing deployments may contain `admin_online_override` records with no expiry. Their live count, age and current driver states have **not** been established by this contract. They must not be silently assumed to be safe or immediately bulk-disabled.

Before enabling strict expiry enforcement in a live environment:

1. Run and preserve a **read-only** inventory of all enabled legacy overrides, including driver public code, original grantor, original timestamp, reason, online/available state, compliance state and organisation/tenant context where applicable. Do not expose private evidence.
2. Review the inventory with the product owner and authorized Transport administrators. Resolve malformed, missing or unverifiable grant records explicitly.
3. Obtain explicit human approval for the one-time transition set and start time. No record may be silently converted by an unreviewed deploy hook.
4. For each approved legacy grant, preserve its original grant metadata and audit trail and assign one one-time grace expiry **no later than seven days after the approved transition start**. Record who authorized the conversion, when it happened, the selected expiry and the reason for the transition. This is a migration of the old grant's expiry boundary, not a fabricated fresh grant or automatic renewal.
5. Notify each affected driver and original grantor of the transition and exact expiry. Give administrators a way to review and revoke a legacy grant before that date.
6. At the grace expiry, apply the same offline/unavailable, audit, notification and fail-closed behavior as a newly granted override.

If there are no enabled legacy records, record that result and proceed without a conversion. If an original grantor or reason is missing, do not invent it; require explicit review and a documented decision. No production inventory, conversion, mass update or deployment is authorized by this contract-only PR.

## 10. Driver Review integration and closure evidence

The already-merged DRIVER-REVIEW-WORKFLOW-01 implementation remains the canonical review workflow. This node adds a dependency: every approval/reinstatement eligibility check must consult the shared active-override evaluator, including expiry. Do not reopen or redesign unrelated review functionality.

Before the combined override/review workstream is marked closed, the evidence record must cover the following outstanding edges:

### 10.1 Required service and supply proofs

1. Active, valid override permits the already-approved review flow to reinstate a suspended driver only when the driver is otherwise in a reinstatable lifecycle state; after reinstatement the driver remains offline and unavailable.
2. An incomplete application without an active valid override cannot be approved; an expired or malformed grant behaves as no override.
3. Deleted profiles and blocked compliance states are denied at the DriverReview service action boundary, not just by a separate go-live unit test.
4. A suspended driver is excluded by the real `availability_service.available_candidates()` / canonical supply query, not merely by checking stored flags.
5. Reinstatement does not make a driver online or available automatically. Expiry/revocation forces offline/unavailable, and expired drivers are absent from supply even before the worker runs.
6. Matching and claim revalidate expiry; a stale offer cannot be claimed after expiry. Test ordinary and administrative/forced claim paths.
7. Repeated lifecycle actions are idempotent or rejected safely and cannot create duplicate state changes, audit entries or notifications.
8. An expired/old worker cannot revoke a newer grant created by a concurrent renewal.

### 10.2 Required notification proofs

1. Grant, first-online, reminder, renewal, revocation, expiry and Driver Review notifications reach the correct driver and authorized grantor/reviewer recipients.
2. Reviewer notifications are scoped to the correct organisation/tenant; unrelated reviewers receive none.
3. Recipient-scoped idempotency prevents duplicate events.
4. Failed email or push delivery can be retried without duplicating already-successful channels.
5. Delivery failure and retry exhaustion are observable.
6. Deep links resolve to the correct authorized destination and use public driver codes, never internal database IDs.
7. First-online detection is tested against the exact prior-state mutation bug described in §7.4.

### 10.3 Required UI and browser proofs

1. The numeric legacy driver-review URL safely redirects to the canonical public driver code route.
2. Queue pagination retains status/search filters; empty states render correctly; the pending-driver Review action opens the correct review record.
3. Complete a non-production browser walkthrough for each authorized Driver Review role (`owner`, `super_admin`, `admin`, `transport_admin`, `moderator`) and one unauthorized role. Prove server denial as well as hidden/absent controls.
4. Complete an override administrator walkthrough for grant, first-online, reminder visibility, renewal, manual revocation, expiry and forced offline state.

### 10.4 Evidence and closure rule

Keep evidence for the override node separate from the existing Driver Review evidence. Record exact commit SHA, commands, test database (`afcon360_test` only), test totals, workflow run links, browser environment and role walkthrough results, notification retry evidence, legacy inventory/transition evidence where applicable, and residual risks.

A green selected Transport suite alone does not close this node. The earlier successful Driver Review regression run is useful evidence for the merged baseline but does not prove these new TTL, expiry, notification, live-supply or browser acceptance requirements.

## 11. Implementation boundaries

- This proposal authorizes no change to Wallet, payments, payouts, bookings/fare policy, vehicle marketplace policy, KYC internals, identity correction, Native Driver, Native User, PWA/mobile, APK/EAS/OTA or unrelated moderator features.
- No production database/configuration mutation, live legacy conversion, deployment, migration, merge or release is authorized before explicit human approval and the relevant later implementation gate.
- Prefer small PRs from the then-current `main`: first implement the time-bound override and focused tests; then complete only the Driver Review closure gaps that remain after verification. Do not branch from the historical review feature branch or reopen unrelated merged work.
- No implementation PR may claim this node is complete until every applicable proof in §10 and the override-specific proof in this contract passes.
- If a requested behavior conflicts with the approved Supply or Driver Review contracts, stop and obtain a human-approved contract amendment rather than silently changing semantics.

## 12. Proof of Done — override node

The override node is PASS only when all applicable items below are evidenced:

1. Exact duration choices and maximum are enforced by the API and service.
2. Service-boundary authorization denies every unauthorized role and every invalid tenant/organisation scope.
3. Empty reason, invalid duration, malformed expiry and arbitrary caller-supplied expiry fail closed.
4. Every grant has a unique identity, exact UTC expiry, grantor, timestamp and reason.
5. Renewal is a fresh grant with fresh audit and notifications; no automatic renewal exists.
6. Manual revocation and automatic expiry safely force offline/unavailable without changing compliance approval or KYC evidence.
7. The scheduled worker processes due grants idempotently at approximately one-minute cadence.
8. Go-live, Driver Review, availability, matching and claim all reject expired grants synchronously, including when the worker is delayed.
9. Blocked/deleted drivers remain absolute denials.
10. Every lifecycle notification is durably persisted, correctly scoped, idempotent and retryable per channel; successful channels are not resent after another channel fails.
11. First-online notification is emitted once for the actual offline-to-online transition.
12. Admin UI/API expose duration, current state, reason, grantor, exact expiry, remaining time, renewal and revocation safely.
13. Caches are invalidated and concurrency tests cover expiry/renewal/claim races.
14. Legacy inventory and any one-time grace conversion follow §9 with explicit human authorization; no unreviewed bulk change occurs.
15. Focused tests, full required Transport CI, non-production browser walkthrough and evidence record pass. No unrelated scope is introduced.

## 13. Human approval record

**Decision:** PENDING.  
**Approver:** Product owner / authorized human approver.  
**Approval date:** Not yet recorded.  
**Approval reference:** To be recorded on the approving PR review and merged contract commit.

Approval of this contract confirms the policy and acceptance criteria above. It is not a claim that implementation, CI, browser acceptance, legacy inventory, production readiness or deployment has already happened.
