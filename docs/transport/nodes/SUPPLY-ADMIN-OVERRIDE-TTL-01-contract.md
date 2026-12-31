# SUPPLY-ADMIN-OVERRIDE-TTL-01 — Time-Bound Administrative Driver Online Override

**Status:** DRAFT — pending explicit human product-owner approval  
**Domain:** Transport / Driver Supply  
**Node:** SUPPLY-ADMIN-OVERRIDE-TTL-01  
**Prepared:** 31 December 2026  
**Baseline:** `main` at `f033d64de586fa618d85db5ae3ea843cb3936ca5`  
**Implementation status:** NOT AUTHORIZED — this document-only proposal does not authorize application code changes, database changes, production data changes, deployment, or release.

> **Approval boundary:** Until this contract is explicitly approved and merged by the human product owner, the existing approved contracts remain authoritative. This proposed node is intended to amend only the administrative override and its driver-review integration boundaries identified in §2. It does not reopen or replace the already-merged Driver Review implementation.

---

## 1. Outcome and policy decision requested

Replace the current indefinite administrative online override with a finite, explicitly authorized exception that is time-bounded, auditable, enforceable by every online/supply/claim path, and supported by durable notifications.

**Maximum grant validity is seven days (168 hours). Automatic renewal is prohibited.**

An authorized administrator must choose exactly one of these durations when granting or renewing an override:

| Duration | Intended use | Maximum validity |
|---|---|---:|
| 24 hours | Short exception | 24 hours |
| 72 hours | Standard exception | 72 hours |
| 7 days | Maximum exception | 168 hours |

The server calculates the expiry from its current UTC clock. The browser must not be trusted to supply an arbitrary expiry timestamp. A new grant or renewal must record a fresh reason and a new audit event. A weekly extension is a new administrative decision, not a background extension.

The override is an exception to specified driver go-live eligibility gates. It is **not** a driver-onboarding approval, KYC decision, compliance-status transition, vehicle assignment, dispatch entitlement, or replacement for reviewer authority.

## 2. Relationship to existing approved contracts

This node is deliberately narrow and has precedence only after human approval:

1. It amends the **Admin override expiry** exclusion in `docs/transport/nodes/SUPPLY-ELIGIBILITY-v1.md` §0.3 and §8.4. The present approved Supply contract explicitly excludes expiry; this node changes that boundary only when approved.
2. It qualifies the existing amendment in `docs/transport/nodes/DRIVER-REVIEW-WORKFLOW-01-contract.md`: review approval/reinstatement may honor only an override that is independently authorized, audited, enabled, unexpired, and attached to an active, non-blocked driver.
3. It does not change the already-approved review lifecycle, the `transport.driver_review` permission matrix, the decision to persist `APPROVED` / `PLATFORM_VERIFIED` after a valid reviewer decision under the existing approved exception, or the rule that review approval leaves the driver offline.
4. It does not authorize the override to make a `PENDING_REVIEW`, `UNDER_REVIEW`, clarification-requested, rejected, suspended, or otherwise unapproved driver matchable. The explicit reviewer approval remains mandatory. Rider supply and atomic claim continue to require `compliance_status == APPROVED`.
5. It does not change the absolute protection for deleted profiles or blocked states (`SUSPENDED`, `REVOKED`, `BLACKLISTED`).

**Until this node is approved, implementation must not infer that expiry is already part of the Supply or Driver Review contracts.**

## 3. Current defects this node authorizes fixing after approval

The baseline review identified these concrete gaps:

- The current metadata stores `enabled`, `by`, `at`, and `reason`, but no expiry.
- The API and administrator UI do not capture or display a finite duration/expiry.
- `set_admin_online_override()` does not independently enforce the caller's authorization; the current route is the effective authorization boundary.
- The server does not reject a blank reason.
- A delayed or absent expiry worker cannot currently revoke an override because expiry is not represented.
- The online-transition notification predicate checks the driver's already-updated `is_online` value, so it can miss the offline-to-online transition.
- Grant/online notifications use direct sends with best-effort exception logging rather than the durable driver-review notification delivery path.
- Manual disable, expiry, expiry reminders, and renewal notifications are absent.
- Current override notifications can include internal database identifiers in message text/data intended for user-facing delivery.

These are baseline findings, not a claim that implementation or live-production data has been changed.

## 4. Grant, renewal, and revocation policy

### 4.1 Grant

A grant must:

- Be requested by an authenticated actor who passes the service-level authorization rules in §5.
- Target an existing, non-deleted driver.
- Reject a driver whose compliance state is blocked.
- Include a normalized reason of **10–500 characters** after trimming whitespace. Empty, whitespace-only, or shorter reasons are invalid. The server must validate this even when called without the HTTP route.
- Include exactly one allowed `duration_hours` value: `24`, `72`, or `168`.
- Calculate `granted_at` and `expires_at` using the server's timezone-aware UTC clock; expiry is exclusive at the boundary.
- Persist the grant metadata and the required audit record in the same successful transaction.
- Keep the driver offline. Granting an override must not silently set `is_online=True`, approve onboarding, or change compliance status.
- Send the grant notifications specified in §9 only after the grant transaction has committed.

A second grant must not silently overwrite an active grant. The administrator must use the explicit renewal operation.

### 4.2 Renewal

Renewal is a fresh grant decision:

- It requires the same service authorization, active/non-blocked driver, duration choice, and fresh reason as a new grant.
- It creates a new unique `grant_id`, new `granted_at`, new `expires_at`, and a new audit event.
- It records a link to the prior grant for history.
- It is never automatic, scheduled, or silently extended by a worker.
- It may be performed before the current grant expires; the new grant becomes the current authorization at the renewal transaction's commit.
- A renewal after expiry is treated as a new grant, not as resurrection of the expired grant.
- The driver and the administrator granting the renewal receive the renewal notification.

No grant, renewal, or legacy transition may exceed 168 hours.

### 4.3 Manual revocation

Manual revocation:

- Requires an authorized actor and a fresh, non-empty reason meeting §4.1.
- Immediately makes the grant inactive and records the actor, UTC timestamp, reason, and audit event.
- Forces `is_online=False` and `is_available=False` in the same transaction. The driver must use the normal go-live path to become qualified/online again.
- Invalidates driver and available-supply caches after commit.
- Notifies the driver and the original grantor (and the revoking administrator when distinct) through §9.
- Must not delete the historical grant details or audit history.

### 4.4 Expiry semantics

An override is active only when **all** of these conditions are true:

1. The driver profile exists and is not deleted.
2. The driver is not in a blocked compliance state.
3. The current override metadata is a valid object with `enabled == true`.
4. It has a valid, timezone-aware UTC `expires_at`.
5. `now_utc < expires_at`.

At `now_utc >= expires_at`, the override is expired. There is no grace period after the recorded expiry.

When an override expires:

- The override immediately ceases to bypass any go-live requirement, whether or not the scheduled worker has run.
- The expiry worker sets `enabled=False`, records `expired_at`, and forces `is_online=False` and `is_available=False`.
- It writes one durable system-attributed audit event, invalidates relevant caches, and sends the expiry/offline notifications.
- It does **not** reverse an existing Driver Review approval, rewrite `verification_tier`, fabricate or delete KYC evidence, or change a review decision.
- A driver can become available/online again only through the normal go-live flow. That flow must re-evaluate the standard requirements and atomically re-establish qualification; it must not trust a client-supplied availability flag.
- If the driver does not pass normal go-live requirements, the driver remains offline and unavailable.

The worker must be idempotent. A delayed/retried worker must not create duplicate audit records, notifications, or state transitions.

### 4.5 Missing, malformed, and blocked records

After the controlled legacy transition in §11:

- A missing, malformed, naive/local-time, or unparseable `expires_at` is **not active** and must fail closed.
- A malformed metadata object must not be interpreted as an indefinite grant.
- Deleted and blocked drivers remain ineligible regardless of a future expiry timestamp or `enabled=True`.
- No API, service, worker, cache, or internal caller may use the raw `enabled` flag as the sole authority.

## 5. Authorization and actor identity

The current override endpoint's explicit global-role allowlist is:

- `owner`
- `super_admin`
- `admin`
- `transport_admin`

This contract preserves that allowlist. It does **not** add `moderator`, `wallet_admin`, a driver, or an ordinary user to override management. The separate `transport.driver_review` capability and its five-role matrix do not automatically grant override-management authority.

Authorization must be enforced at both:

1. The HTTP/API boundary; and
2. The authoritative service boundary, including direct/internal service callers.

The service must resolve and validate the authenticated actor's current roles and applicable server-side context. A caller-supplied `actor_user_id`, request payload, client-side role check, or route decorator alone is not sufficient authorization evidence. An internal caller must provide a trusted authenticated actor context that is revalidated by the service; no privileged bypass method may be exposed.

Every unauthorized grant, renewal, revoke, legacy transition, or direct service invocation must fail closed and produce no state or audit mutation.

The actor recorded in audit history must be the authenticated grantor/revoker. Scheduled expiry uses the established system-actor representation supported by the audit infrastructure; it must not impersonate an administrator or invent a user ID. If the current audit infrastructure cannot represent a system actor, stop and submit a contract amendment rather than fabricating identity.

## 6. Persistence and audit contract

### 6.1 Storage

Use the existing `DriverProfile.driver_metadata` JSONB object under `admin_online_override`. No new table, column, enum, or database migration is authorized for expiry.

The current grant projection must contain at least:

- `enabled`
- `grant_id` (unique per grant)
- `by` (grantor user identity)
- `at` / `granted_at` (UTC timestamp)
- `reason`
- `duration_hours` (24, 72, or 168)
- `expires_at` (UTC timestamp)
- `first_used_at` (UTC timestamp or null)
- `previous_grant_id` (null for a first grant; prior grant on renewal)
- `legacy_transition` (boolean)

After revocation/expiry, retain the grant information and add the appropriate terminal fields (for example `revoked_at`, `revoked_by`, `revocation_reason`, or `expired_at`). Do not erase the prior grant projection before its audit record is safely persisted.

The JSONB object is the **current-state projection**, not the complete historical ledger. The existing forensic audit mechanism is the authoritative history of each grant, first-use event, renewal, revocation, expiry, and legacy transition. The implementation must not depend on an unbounded JSON array as the only audit history.

### 6.2 Atomicity and audit

The following must be durably audited: grant, renewal, manual revocation, expiry, first successful online use under a grant, and legacy conversion. Each event records the driver public code, grant ID, actor/system actor, UTC timestamp, event type, reason where applicable, expiry, and relevant before/after operational state.

The state transition and required audit write must succeed as one transaction. A required audit failure must roll back the corresponding state change and must never be swallowed or reported as success. External notification delivery happens after commit and must not roll back a committed grant/revocation/expiry.

Do not expose internal database IDs in user-facing text, notification bodies, links, or client-visible payloads. Use the driver's public `driver_code` and authorized destination links.

## 7. One expiry authority across go-live, supply, and claim

### 7.1 Shared evaluator

Create one Transport-owned helper/service for determining whether an override is currently active. Every consumer must use that shared decision; duplicated checks against `metadata["enabled"]` are prohibited.

The evaluator must apply §4.4 and be safe when expiry data is missing or malformed. It must use timezone-aware UTC and the same injected/testable clock in unit tests.

### 7.2 Paths that must enforce expiry

At minimum, the shared active-override decision must govern:

- `can_go_live` and every driver go-live/status writer;
- The administrator grant/revoke service and any internal caller;
- The Driver Review approve and reinstate eligibility checks;
- The canonical Rider available-supply query and all vehicle-class/candidate projections;
- Matching/ranking and offer creation or refresh;
- Rider quote/confirmation revalidation where supply is rechecked;
- Atomic assignment/dispatch claim, including force-claim boundaries;
- Request-first offer acceptance and any later acceptance path that can assign the driver.

The final assignment claim must re-check the expiry inside the same transaction/locking boundary that establishes the assignment. A candidate selected before expiry must not be claimable after expiry. A worker delay must never allow an expired override to remain matchable.

### 7.3 Review approval is not dispatch permission

An active override may permit the existing Driver Review service to approve or reinstate a driver according to the already-approved Driver Review contract. It does not itself set `compliance_status=APPROVED`, `verification_tier`, or any review state.

A driver whose application remains pending, under review, awaiting clarification, rejected, suspended, revoked, or otherwise not `APPROVED` must remain excluded from Rider supply and assignment claim, even if an administrator has granted an override. The existing reviewer decision is mandatory.

The existing blocked-state, active-profile, assigned-vehicle, service-area, freshness, engagement, and other non-override dispatch invariants remain in force. This node does not weaken the Rider supply or claim contract.

### 7.4 Operational state and cache safety

At expiry or manual revocation, the driver is made offline and unavailable. The worker invalidates driver detail, driver availability, and available-supply caches after commit. All read paths still re-evaluate expiry; cache invalidation is not the security boundary.

When a driver later attempts to go online without an active override, the normal go-live path must evaluate the current eligibility checklist and restore qualification atomically only if all required checks pass. Neither an online flag nor an availability flag supplied by the client can restore an expired exception.

### 7.5 Worker and race handling

- A scheduled worker runs approximately once per minute.
- It queries only enabled overrides that are due for reminder or expiry; it processes records idempotently and safely under concurrent execution.
- It locks/guards the driver row or equivalent state so a concurrent go-live, renewal, revoke, and expiry cannot produce a stale active grant.
- It records `expired_at`, the system audit event, operational flags, and the expiry notification event once.
- If the worker is delayed or unavailable, request-time/supply-time/claim-time checks still reject the expired override.
- Worker failures, backlog, and last successful execution must be observable through the established operational monitoring. A silent or permanently stalled expiry worker is not acceptable.

## 8. API and administrator experience

### 8.1 Grant/renew API

The existing public-driver-code route remains compatible as the operational entry point. Its validated request contract must accept:

- `enabled=true` for a new grant, with `duration_hours` in `[24, 72, 168]` and a required reason; or
- An explicit renewal action with the same duration/reason requirements.

The server computes the expiry and returns the authoritative UTC `expires_at`, `grant_id`, and current state. The endpoint must reject arbitrary client-provided `expires_at`, zero/negative durations, values above 168, unsupported duration values, missing/blank/short reasons, and duplicate grant attempts against an already-active grant.

### 8.2 Revoke API

The revoke operation requires a meaningful reason and the same server-side authorization. It must not be possible to revoke using an unauthenticated or client-supplied actor identity.

### 8.3 Administrator UI

The driver operational detail UI must:

- Offer only 24 hours, 72 hours, or 7 days when granting/renewing.
- Require a reason and display validation errors returned by the server.
- Show active/expired/revoked state, grantor, grant time, reason, exact expiry in UTC and local display time, and remaining time while active.
- Show whether the driver has actually gone online under the current grant, including first-use time.
- Show renewal/revocation/expiry history from the audit history.
- Provide an explicit renewal and an explicit revoke action; no automatic renewal control.
- Make it clear that the override is an exception and does not replace onboarding review or blocked-state protections.

Driver-facing notices must explain that the exception is temporary and state its expiry; they must not imply that KYC or compliance has been permanently satisfied.

## 9. Durable notification lifecycle

### 9.1 Architecture

Reuse the existing Driver Review notification architecture and its durable in-app persistence, post-commit dispatch, user channel preferences, delivery tracking, retry and idempotency mechanisms. Do not create a second Transport-specific notification sender or an ad hoc best-effort `NotificationService.send()` path.

For each event:

- Persist the mandatory in-app notification for the correct recipient as part of the durable business-event/notification pattern.
- Dispatch optional email/push only after the state and audit event have committed, and honor user preferences.
- Track delivery independently per recipient and channel.
- Retry only failed/pending channels; do not resend a channel that already succeeded.
- Use recipient-scoped, channel-scoped idempotency keys. A retried worker, duplicate request, repeated page action, or repeated event emission must not duplicate a successful notification.
- Surface delivery failures and retry exhaustion to operations; a logged warning alone is not proof of delivery or retryability.
- Link only to an authorized driver or administrator destination. Use `driver_code`, not internal profile IDs, in visible copy and payloads.

If the existing notification pattern cannot meet per-channel retry/idempotency without a new schema object or notification contract, stop and submit a precise follow-up amendment before adding schema or a parallel mechanism.

### 9.2 Required events and recipients

| Event | Driver | Grantor / administrator | Required content |
|---|---:|---:|---|
| Override granted | In-app; email/push by preference | Grantor in-app; email/push by preference | Reason, duration, exact UTC expiry, temporary-exception meaning |
| First successful online transition under the grant | In-app; optional channels by preference | Original grantor in-app; optional channels by preference | Driver public code, reason, expiry, that the exception was actually used |
| 24-hour expiry reminder | In-app; optional channels by preference | Original grantor in-app; optional channels by preference | Upcoming expiry timestamp, remaining time, renewal/review action |
| Override renewed | In-app; optional channels by preference | Renewing administrator and original grantor where distinct | Fresh reason, new duration and expiry, prior grant linkage |
| Manually revoked | In-app; optional channels by preference | Original grantor and revoking administrator where distinct | Revocation reason, time, offline/unavailable result |
| Override expired / forced offline | In-app; optional channels by preference | Original grantor; responsible Transport administrator if grantor identity is unavailable | Expiry time, forced offline/unavailable result, normal eligibility path |

If the 24-hour reminder becomes due at the time a 24-hour grant is created, it may be dispatched with the grant notice; it must still be represented as one idempotent reminder event. A reminder must never be sent after expiry.

If the driver, grantor, and acting administrator resolve to the same user, recipients are deduplicated without dropping the required event.

### 9.3 First-online event correctness

The offline-to-online transition must be detected from the **pre-transition persisted state** and the validated post-transition state, before either field is mutated. The current regression in which the code checks `not driver.is_online` after setting it to true must be fixed.

Only a successful transition under an active, unexpired grant counts as first use. Record `first_used_at` and the audit/notification event exactly once for that grant. A failed go-live, a stale/expired grant, or a repeated request that does not create a new transition must not emit the event.

## 10. Driver Review closure and related proof obligations

This section is a verification/closure obligation for the already-approved `DRIVER-REVIEW-WORKFLOW-01` implementation. It does not reopen the review feature or authorize unrelated redesign. Corrections that are already within that approved contract may be made under its existing scope; any broader policy/schema change requires a new human-approved amendment.

Before the Driver Review node is marked closed, add or produce explicit evidence for:

1. **Override reinstatement:** a real active, authorized, unexpired override permits the approved reinstatement path, and the result remains offline/unavailable.
2. **No-override negative:** approval of an incomplete application without an active override is rejected with no partial compliance or audit mutation.
3. **Absolute profile protections:** deleted and blocked drivers are denied at the DriverReviewService action boundary for every relevant action, not merely in a lower-level go-live unit test.
4. **Real supply exclusion:** a suspended driver is excluded by the actual `availability_service.available_candidates()`/canonical Rider supply query, not only by checking persisted flags.
5. **Expiry supply boundary:** an override that has just expired is excluded from the real availability query, ranking/offer path, and atomic assignment claim **before the worker runs**; the worker subsequently forces offline/unavailable and records one expiry event.
6. **Reinstatement supply safety:** reinstating a suspended driver does not make the driver matchable or online automatically.
7. **Decision idempotency:** repeat approve/reject/clarification/suspend/reinstate/flag submissions cannot create duplicate decisions, audit history, or notifications. Invalid repeated transitions fail safely.
8. **Reviewer notification scoping:** application and decision notifications reach only the correct active reviewer/driver recipients in the appropriate tenant/organisation context.
9. **Delivery retry:** force email and push delivery failures independently; prove retry is observable and does not resend a channel that already succeeded.
10. **Queue/navigation behavior:** test the old numeric driver-review URL redirect, filter persistence through pagination, empty-state behavior, and the pending-driver Review/Manage destination.
11. **Browser acceptance:** complete the non-production browser walkthrough for each of the five Driver Review roles (`owner`, `super_admin`, `admin`, `transport_admin`, `moderator`) and one unauthorized role. Separately verify the four-role administrative override allowlist and denial for `moderator`, `wallet_admin`-only, driver, and ordinary user.
12. **Evidence record:** create/update the Driver Review evidence/record document with exact test commands, database target (`afcon360_test` only), totals, final CI links, browser walkthrough results, and remaining risks.

A green selected regression suite is not a substitute for these proofs. Do not claim the Driver Review node fully closed until every obligation above is evidenced or explicitly dispositioned by the product owner.

## 11. Existing indefinite overrides — safe one-time transition

No production inventory has been performed by this contract. The count, age, grantor validity, reasons, and current operating state of legacy enabled overrides are unknown.

The transition must have two distinct stages:

### 11.1 Read-only inventory

Before rollout of strict expiry enforcement, produce a read-only inventory of every enabled legacy override. For each record capture:

- Driver public code and current deleted/blocked/compliance state;
- Current online/available flags and current active assignment state;
- Stored grantor, original grant timestamp, reason, and whether each is missing/invalid;
- Current grant metadata and whether the record is malformed;
- Whether the driver has been online under the current override, if that can be established from existing audit evidence;
- The proposed one-time transition expiry.

The inventory must report counts and exceptions, but must not mutate production records, turn drivers offline, send notifications, or infer missing historical facts.

### 11.2 Audited transition grant

Only after an authorized administrator has reviewed the inventory and separately approved the rollout transition:

- Convert each eligible enabled legacy grant into a one-time transition grant with an expiry no later than **seven days after the recorded cutover time**.
- Preserve all known original `by`, `at`, and `reason` fields; never rewrite the historical grant date or pretend an unknown reason was supplied.
- Add `legacy_transition=true`, a new transition `grant_id`, explicit UTC `expires_at`, and an audit link to the original metadata.
- Notify the affected driver and original grantor. If the original grantor is absent/invalid, notify the affected driver and the designated authorized Transport administrator responsible for the transition; record why the grantor could not be notified.
- Do not automatically extend the grace period. An administrator may explicitly revoke sooner or issue a new ordinary grant with a fresh reason and audit event.
- Malformed, deleted, or blocked records are not silently grandfathered. They must be reported for explicit disposition and must fail closed under the new active-override evaluator.
- The transition operation must be idempotent and dry-run capable. A second execution must not reset `expires_at` or grant a fresh seven days.

The inventory and transition command/worker must run only against the explicitly authorized environment. This contract does not authorize production execution or production data mutation.

## 12. Scope boundaries and implementation constraints

### In scope after approval

- Time-bounded grant/renew/revoke behavior and service-level authorization.
- The shared active-override evaluator and expiry checks across go-live, Rider supply, offer/accept, matching and atomic claim.
- The one-minute expiry/reminder worker, state/cache enforcement, audit and notification lifecycle.
- API and administrator UI changes for duration, expiry, remaining time, use, renewal and revocation.
- Regression tests and evidence described in §§9–10.
- The read-only legacy inventory and separately approved one-time transition design.

### Explicitly out of scope

- Wallet, payouts, fare/payment, settlement, cash collection or financial ledgers.
- Native Driver, Native User, PWA/mobile app, APK/EAS/OTA changes.
- KYC policy, identity verification/correction, KYC evidence storage, or shared identity models.
- Changes to the Driver Review role matrix, onboarding decision semantics, or blocked-state vocabulary.
- Changes to vehicle onboarding, service-area policy, matching weights, route/fare policy, or unrelated supply behavior.
- New database tables/columns, enum changes, or migrations for expiry.
- Production inventory execution, production data mutation, production configuration changes, deployment, rollout, or live browser acceptance.
- Any unrelated fixes discovered while implementing this node.

No code implementation may begin until explicit human approval of this contract. Use a PR targeting `main`; do not push to protected `main`, force-push, broadly stage, or merge without approval. Production actions require their own explicit approval even after this contract is approved.

## 13. Proof of Done

This node is not PASS until evidence demonstrates all of the following:

1. **Duration and validation:** only 24/72/168 hours accepted; server UTC expiry is exact; invalid duration, expired timestamp, and invalid reason fail at API and service boundaries.
2. **Authorization:** all four permitted roles succeed where in context; `moderator`, `wallet_admin`-only, driver, ordinary user, unauthenticated, and direct unauthorized service calls fail closed. Actor identity comes from the authenticated server context.
3. **Lifecycle:** grant, first-use, renewal, manual revoke, reminder and expiry each create the correct state/audit/notification event once. Renewal is always explicit and never automatic.
4. **Expiry:** equality boundary is expired; malformed/missing expiry fails closed; worker expires due records at approximately one-minute cadence; worker retries are idempotent.
5. **Race safety:** concurrent expiry and go-live/renew/revoke/claim cannot leave an expired override active or assign a driver after expiry.
6. **Supply safety:** real candidate query, matching, offer and claim exclude expired overrides even when the worker is delayed; pending/unapproved and blocked drivers remain excluded; normal eligibility is required after expiry.
7. **Offline enforcement:** expiry and manual revocation force both driver flags offline/unavailable; a driver can restore qualification only by passing the normal go-live authority.
8. **Audit:** grantor, reason, duration, timestamps, expiry, first use, renewal linkage, revoke/expiry actor and before/after state are durable. Forced audit failures roll back the state mutation.
9. **Notifications:** every event/recipient/channel has correct content, scoped deep links, channel preferences, durable in-app persistence, recipient/channel idempotency, independent retry, and no re-send of successful channels. The missed online-transition bug is covered by a regression test.
10. **UI/API:** administrator UI shows duration, exact expiry, remaining time, actual use, and lifecycle history; all API responses use public driver codes and do not expose internal database identifiers.
11. **Legacy transition:** dry-run inventory is accurate and read-only; one-time conversion never grants more than seven days, never resets the expiry on replay, and produces the required audit/notifications after explicit approval.
12. **Driver Review closure:** all proof obligations in §10 are executed and recorded; the Driver Review evidence record is complete.
13. **Regression:** focused Transport supply/override/review/notification suites and the repository-required checks pass on the final PR head; no relevant test is skipped or left failing.
14. **Browser:** non-production role walkthroughs are completed for the review matrix and override matrix; production is not used for acceptance testing.
15. **Scope:** no Wallet/mobile/KYC schema/identity or unrelated changes; no database migration or production action is included.

The evidence record must state exactly what passed, what failed, test totals, CI run IDs/links, browser roles exercised, environment and database target, and every remaining limitation. Do not use “green” as a substitute for an evidence-backed closure decision.

## 14. Rollback and compatibility

The pre-change application treats `enabled=true` as sufficient and does not understand `expires_at`. A naive rollback to that code while any time-bound grant remains enabled could reactivate an otherwise expired override indefinitely.

Therefore:

- Do not roll back directly to a pre-TTL application version while any `enabled=true` grant remains in metadata.
- Before such rollback, either deploy a rollback-compatible guard that honors `expires_at`, or complete an explicitly approved, audited reconciliation that disables all active time-bound grants and forces affected drivers offline/unavailable.
- Confirm that no active grant can be interpreted as indefinite by the target rollback version.
- No production rollback, metadata mutation, or deployment is authorized by this contract; those remain separate product-owner approval gates.
- No schema migration is introduced, and older code may ignore additive metadata keys, but that compatibility fact does not make ignoring expiry safe.

## 15. Approval checklist

The human product owner should approve this node only after confirming:

- [ ] A maximum of seven days per explicit grant is correct.
- [ ] The only selectable durations are 24 hours, 72 hours, and seven days.
- [ ] No automatic renewal is permitted; every renewal is a new reasoned/audited decision.
- [ ] Expiry and manual revocation force the driver offline and unavailable.
- [ ] The override does not bypass Driver Review approval or the Rider supply/claim requirement that the driver be `APPROVED`.
- [ ] Deleted and blocked states remain absolute.
- [ ] The current four-role override allowlist is preserved; Driver Review's moderator role does not imply override-management authority.
- [ ] Durable notifications reuse the Driver Review architecture with channel-level retry/idempotency.
- [ ] The existing legacy grants receive a read-only inventory and, only after separate rollout approval, a one-time audited maximum seven-day transition.
- [ ] No expiry table/column or migration is authorized.
- [ ] Driver Review closure evidence in §10 is required before declaring that node complete.
- [ ] Implementation, production inventory/transition, deployment, and rollout each remain separately gated by the product owner's approval.
