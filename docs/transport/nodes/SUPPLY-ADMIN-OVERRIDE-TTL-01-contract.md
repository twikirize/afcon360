# SUPPLY-ADMIN-OVERRIDE-TTL-01 — Time-Bound Driver Administrative Online Override

**Status:** APPROVED — implementation in progress.
**Approval:** Product owner authorized implementation on 31 December 2026; the platform-verification / event-certification clarification is recorded in §2.2.  
**Domain:** Transport / Driver Supply  
**Node:** SUPPLY-ADMIN-OVERRIDE-TTL-01  
**Prepared:** 31 December 2026  
**Base:** `main` at `a710c9b3ca51c7ddd70fc8d1313653cfdcdddd34`  
**Revision:** Amendment to the initial proposal merged by PR #344; this revision adds moderator authorization and records the complete audited gap/closure matrix.  
**Related approved contracts:** [SUPPLY-ELIGIBILITY-v1](./SUPPLY-ELIGIBILITY-v1.md) and [DRIVER-REVIEW-WORKFLOW-01](./DRIVER-REVIEW-WORKFLOW-01-contract.md).

> **Approval boundary:** Product-owner approval authorizes implementation on the dedicated PR branch under this contract. It does not authorize production data changes, production inventory/transition, migrations, deployment, merge, or release. Any schema-backed event-organiser certification capability remains a separate Events-owned node and must not be smuggled into this Transport override change.

## 1. Guarantee and policy decision

An authorized administrator may grant a temporary, purpose-scoped operational exception for a Pamoja platform-verification system failure. It is not a general waiver of driver requirements. In live mode it may bypass only the Pamoja platform-verification tier check; KYC qualification, compliance approval, a valid unexpired licence, support licence verification, required vehicle assignment and mandatory vehicle-safety checks remain enforced. An override must never be indefinite, silently renewed, or usable after its exact expiry timestamp.

**Maximum validity is seven days (168 hours) per grant. Automatic renewal is prohibited.** The administrator must select one of these server-validated durations when granting or renewing an override:

| Duration | Intended use | Maximum validity |
|---|---|---:|
| 24 hours | Short exception | 24 hours |
| 72 hours | Standard exception | 72 hours |
| 7 days | Maximum exception | 168 hours |

Each grant must record an explicit purpose: `system_verification_failure` or `controlled_testing`. The former is the only live-system exception and bypasses only the platform-verification tier check. The latter is accepted only when the server is running with `TESTING=True`; it is not a production operating mode. The server computes and persists the exact UTC expiry from the grant's authoritative creation time. The UI must show that exact expiry and the remaining time. A renewal is a new, explicit authorization decision with a new purpose, reason, grant identity, audit history and notifications; it is not an in-place extension and never happens automatically.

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

DRIVER-REVIEW-WORKFLOW-01 remains the authority for reviewer access and review decisions. It must honor only an authorized, enabled, **unexpired**, purpose-valid override when evaluating approval/reinstatement and go-live. A live-system override can waive only the platform-verification tier check; KYC, compliance approval, licence validity and support verification, assigned vehicle and mandatory vehicle-safety checks remain required. The review decision itself remains mandatory: an override is not a substitute for explicit reviewer approval and must not make a pending, unreviewed driver dispatchable.

**Product-owner clarification (31 December 2026; safety amendment 1 January 2027): Pamoja platform verification and event-organiser certification are separate, cumulative qualifications.** `PLATFORM_VERIFIED` means Pamoja independently completed its platform verification requirements. It must never be set merely because an administrator granted an online override or a reviewer approved an override-assisted exception. Where a valid `system_verification_failure` override allows review to proceed, all non-tier requirements must still pass; the reviewer may persist `compliance_status=APPROVED`, but must preserve the existing verification tier. Only approval after the ordinary platform checks pass may promote the tier to `PLATFORM_VERIFIED`.

The legacy global `EVENT_CERTIFIED` enum value is not an organiser badge and must not substitute for `PLATFORM_VERIFIED` in go-live, event transport, workspace access, Marketplace eligibility, or any other platform-verification consumer. Event certification is an additional organiser decision scoped to one specific event. Event transport eligibility therefore requires independent Pamoja platform verification **and** an active organiser certification for that exact event, alongside compliance, operational and vehicle checks. Event certification does not alter the driver's platform verification and cannot be reused for another event.

The current codebase has only the global `VerificationTier.EVENT_CERTIFIED` enum value; it does not yet have an event-scoped certification record, organiser grant/revoke permission, API/UI, audit lifecycle, or event-bounded expiry. Do not infer event certification from that legacy tier or from an event booking alone. The organiser certification capability must be delivered as a separate Events-owned node with its own approved contract and persisted event-scoped evidence before Pamoja can claim that the organiser-only driver-selection rule is complete. This override node must enforce the platform-verification boundary and must not invent a global substitute for the missing event badge.

### 2.3 Audited baseline gaps that this contract must close

The following are the specific gaps observed in the merged baseline and the earlier Driver Review audit. They are recorded as implementation targets, not as claims that the fixes have already been made:

1. **Indefinite grant:** the current override snapshot stores `enabled`, `by`, `at` and `reason`, without a finite expiry. The API and administration UI do not collect or display an expiry.
2. **Service authorization gap:** the HTTP endpoint has route-level administrative checks, but the underlying `set_admin_online_override()` service does not independently enforce authorization. Direct service callers can therefore bypass the intended route boundary unless the service is hardened.
3. **Reason validation gap:** the route accepts a reason field but does not itself reject an empty/whitespace-only reason; client-side requirements do not satisfy server-side validation.
4. **No expiry enforcement:** there is no scheduled expiry/offline processor, and existing go-live logic treats the raw `enabled` metadata flag as sufficient without checking an expiry.
5. **First-online notification bug:** `set_driver_operational_status()` mutates `driver.is_online` before checking whether the prior state was offline. The later `not driver.is_online` condition therefore fails for the transition it is intended to detect, and the override first-online notification can be skipped.
6. **Best-effort grant notification:** the existing grant notification is sent after commit through a direct send path; errors are caught and logged rather than durably retried through the Driver Review dispatch pattern.
7. **Missing notification lifecycle:** manual disable/revocation has no corresponding notification call; 24-hour warning, renewal and expiry notifications are not implemented.
8. **Notification idempotency/privacy:** the existing override notification calls do not establish recipient-scoped idempotency for each event/channel, and the online notification context includes an internal driver database ID. User-facing notifications must instead use public driver codes and safe links.
9. **Supply boundary that must be preserved:** normal candidate/claim paths still require `compliance_status=APPROVED`. The override is not permission to dispatch a pending, unreviewed driver. Driver Review must explicitly approve/reinstate the driver before supply eligibility can be considered.
10. **Review proof gaps:** the earlier audit found missing end-to-end proof for active-override reinstatement, the incomplete-application/no-override rejection path, deleted/blocked action boundaries, real available-supply exclusion, and repeated submissions for every review action.
11. **Review notification proof gaps:** the earlier tests did not fully prove action-specific recipient/type/reason/deep-link correctness, organisation-scoped reviewer alerts, or retrying a failed email/push channel without duplicating a channel that already succeeded.
12. **Review UI proof gaps:** tests did not yet prove pagination retains filters/search, empty-state behavior, the pending driver's Review navigation, or the numeric legacy driver URL redirect.
13. **Browser acceptance gap:** the required non-production browser walkthrough across all five Driver Review roles and an unauthorized role had not been recorded as complete.
14. **Verification-tier semantic risk (policy clarified):** an override-assisted review approval must not promote the driver to `PLATFORM_VERIFIED`. The implementation must preserve the prior tier and must prove that go-live, event transport, workspace and Marketplace consumers reject the legacy global `EVENT_CERTIFIED` tier as a substitute for Pamoja platform verification.
15. **Missing event-scoped certification capability:** the baseline has no event-keyed driver certification record or organiser grant/revoke lifecycle. The global `EVENT_CERTIFIED` enum is not sufficient. This is a separately contracted Events-owned feature; until it exists, the implementation must not claim organiser-only certification/selection is complete.
16. **Legacy inventory unknown:** no live inventory has established the number, age, grantor, reason or online state of current indefinite overrides. This contract does not assume those records are absent.

Every item above is mapped to one or more required proofs in §11. The contract is not PASS while a relevant item remains untested, unexplained or silently waived.

## 3. Authorization and input contract

### 3.1 Authorized actors

The override grant, renew and revoke controls are restricted to these global roles:

- `owner`
- `super_admin`
- `admin`
- `transport_admin`
- `moderator`

**Moderator is explicitly included as an override-authorized role by this proposal.** This is an override-specific authorization decision; it does not grant moderators unrelated `transport.manage`, payout, Wallet, KYC, identity, platform administration or other privileged capabilities. The existing Driver Review permission `transport.driver_review` remains separate: possessing that capability by itself does not confer override authority unless the actor also holds one of the global roles listed above.

The following remain unauthorized unless they independently hold one of the five listed roles: `wallet_admin`-only users, drivers, ordinary users, and all other roles. A moderator must be authorized because the actor's current persisted global role is `moderator`; a client-supplied role claim or stale session claim is insufficient.

| Global role | Grant | Renew | Revoke |
|---|---:|---:|---:|
| `owner` | Yes | Yes | Yes |
| `super_admin` | Yes | Yes | Yes |
| `admin` | Yes | Yes | Yes |
| `transport_admin` | Yes | Yes | Yes |
| `moderator` | Yes | Yes | Yes |
| `wallet_admin` only | No | No | No |
| Driver / ordinary user / other role | No | No | No |

A role removal or permission change must take effect at the service boundary on the next request; authorization must not be based only on a role cached in the browser or session.

The route and the authoritative service must both enforce authorization. The service must independently resolve and validate the authenticated actor and their current role/capability; route decorators or UI visibility alone are insufficient. Organisation/tenant scope must be derived from trusted server context. Client-supplied organisation, tenant, actor or grantor identifiers must never be accepted as proof of authority.

Authorization failure must leave driver state, override metadata, audit and notifications unchanged.

### 3.2 Required inputs

Every grant and renewal requires:

- A valid driver resolved by the server.
- One allowed duration: exactly 24, 72 or 168 hours (or the equivalent explicit enumerated API value).
- A meaningful reason of **10–500 characters** after trimming, validated server-side. Empty, whitespace-only or shorter reasons fail; longer reasons fail. The same rule applies to manual revocation and renewal.
- An authenticated authorized actor.

Every manual revocation requires an authenticated authorized actor and a non-empty reason, trimmed and validated server-side. Missing, whitespace-only, unsupported, malformed or out-of-range values fail closed. Client-side validation is supplementary, never authoritative.

The API must not accept an arbitrary caller-supplied `expires_at` that can exceed the seven-day cap or backdate a grant. It must return the server-computed `grant_id`, `granted_at`, `duration_hours`, `expires_at` and current grant state in an unambiguous response. All persisted timestamps are timezone-aware UTC values in an unambiguous ISO-8601 representation.

## 4. Grant lifecycle and state model

### 4.1 Grant creation

A successful grant creates a distinct grant identity and records the following current-grant projection in `driver_metadata.admin_online_override`:

- `enabled`: current active-state projection.
- `grant_id`: opaque unique identifier for this grant.
- `by`: authenticated grantor identity.
- `at` / `granted_at`: authoritative UTC grant timestamp.
- `reason`: validated reason supplied by the administrator.
- `purpose`: `system_verification_failure` or test-environment-only `controlled_testing`; legacy conversion uses the internal `legacy_transition` value.
- `duration_hours`: exactly 24, 72 or 168.
- `expires_at`: server-computed UTC expiry.
- `first_used_at`: UTC timestamp of first successful online use, or null.
- `previous_grant_id`: prior grant identity for a renewal, or null for an initial grant.
- `legacy_transition`: true only for a separately approved one-time legacy conversion.

Retain terminal state fields after revocation/expiry (for example `revoked_at`, `revoked_by`, `revocation_reason`, `expired_at`). Do not overwrite the prior grant projection until its required audit record and the replacement grant are safely committed.

The JSONB object is the current-state projection, not an unbounded history ledger. The existing durable audit mechanism remains authoritative for all grant, first-use, renewal, revocation, expiry and legacy-transition history.

A successful grant records the driver public code, authenticated grantor, reason, selected duration, exact expiry and whether/when the driver actually went online under that specific grant.

Granting or renewing an override must not automatically bring the driver online or set `is_online=True`. Grant and renewal are administrative eligibility exceptions, not go-live commands. Any later online transition must pass through the ordinary operational status path and be audited as first use where applicable.

A grant becomes active only when its metadata, required audit record and mandatory in-app notifications have been durably persisted as one successful business operation. A failed required audit or notification persistence must roll back the grant and must not return success.

### 4.2 Active predicate — one authority

There must be one shared evaluator used by every relevant consumer. A grant is active only when all of the following are true:

1. The driver profile exists and is not deleted.
2. The override record is structurally valid and explicitly enabled.
3. The grant identity, grantor, reason, purpose and grant timestamp are present and valid.
4. `expires_at` is a valid timezone-aware UTC timestamp.
5. Current UTC time is strictly earlier than `expires_at`.
6. The driver is not in an absolute blocked state.

The expiry boundary is exclusive: when `now >= expires_at`, the override is expired. Missing, malformed, naive/unparseable, or otherwise invalid expiry/purpose data is **not active**. The rollout flag controls creation of new grants, not enforcement of already-issued finite expiries: disabling the flag must never reactivate an expired finite grant. Only genuinely pre-TTL records with no finite grant markers retain temporary compatibility until the separately approved inventory/transition; the expiry worker must continue processing finite grants while the flag is OFF.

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
- A renewal performed before expiry takes effect as one atomic replacement at commit. A renewal requested after expiry is treated as a new grant, never as resurrection or backdating of the expired grant.

A renewal cannot be scheduled automatically, inferred from continued driver activity, triggered by a notification click, or performed by a retry worker.

### 4.4 Manual revocation

An authorized administrator can revoke an active grant before expiry. Revocation must atomically mark the grant revoked, make the override inactive, enforce the same offline/unavailable safety outcome as expiry, invalidate relevant caches, write an audit event and persist notifications to the driver and grantor.

If the driver now qualifies through the ordinary go-live checks, revocation must not falsely mark the driver as compliance-rejected or undo an approved review decision. Operational availability must still be re-established through the normal driver flow.

### 4.5 Expiry outcome

At the expiry instant:

- The current grant is marked inactive (`enabled=false`) and records `expired_at` once; its original grant metadata remains available for audit/history.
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

The worker must lock or otherwise atomically claim the relevant driver/grant state, check the current grant identity and expiry again, then apply the offline/unavailable transition once. A stale worker must never expire a newer replacement grant. Worker backlog, repeated failures and last successful execution must be observable through the existing operational monitoring; a stalled expiry worker must raise an operational alert rather than silently leaving cleanup work pending.

### 5.2 Synchronous fail-closed enforcement

The worker is a cleanup and notification mechanism, not the security boundary. The same active-override evaluator and due-expiry guard must be applied before authorization-sensitive decisions in:

- `can_go_live` and every go-live/status writer.
- Admin override grant, renewal and revocation.
- Driver-review approval and reinstatement eligibility checks.
- Driver available-supply and availability queries.
- Matching/candidate generation and offer creation/refresh freshness checks.
- Rider quote/confirmation supply revalidation.
- Driver offer acceptance, including request-first offer acceptance where the offered driver/vehicle is recorded separately.
- Assignment/trip claim, including administrative/forced claim paths.

A delayed, stopped or failed worker must not leave an expired override usable. Matching and claim must independently revalidate the active grant at the decision boundary; a candidate that was valid when first offered must not remain claimable after its exception expires.

Administrative force/override flags in unrelated code must not bypass this expiry boundary. A force claim may retain its separately approved semantics, but it cannot resurrect, extend, or rely on an expired grant.

### 5.3 Blocked and deleted states remain absolute

The override itself never bypasses a blocked state:

- Deleted profiles cannot be granted, renewed, brought online, matched or claimed.
- `REVOKED` and `BLACKLISTED` remain absolute denials for grant, renewal, go-live, review approval, supply, matching and claim. This node does not authorize reinstatement from either state.
- `SUSPENDED` remains an absolute denial for override grant/renewal, go-live, supply, matching and claim while the driver remains suspended. The only permitted path out of `SUSPENDED` is the existing, explicit Driver Review `reinstate` action, under its own authorization, required reason, state-transition and audit rules. An override does not itself reinstate the driver and cannot bypass the suspended-state check. After a valid reinstate decision, the driver remains offline and unavailable until the ordinary operational activation flow permits otherwise.

Tests must distinguish a blocked driver attempting to go online from a reviewer explicitly performing the permitted `SUSPENDED -> APPROVED` reinstate transition.

### 5.4 State restoration

Expiry/revocation does not set compliance status to `REVOKED`, downgrade a completed review, delete KYC records, or manufacture a new review decision. It forces operational state offline/unavailable. A driver who later satisfies normal go-live requirements may return through the normal eligibility and availability flow; the expired grant itself provides no residual bypass.

### 5.5 Cache and race safety

Every grant, renewal, revocation and expiry must invalidate the driver's status/go-live cache and every relevant available-driver, candidate, search or supply cache. Cache failure cannot make an expired grant usable. State transitions must be safe against a go-live request racing the expiry worker or a renewal racing an old worker. The driver row and current grant identity must be rechecked within the transaction protecting the state write/claim.

## 6. Persistence, audit and schema boundary

### 6.1 Persistence

Prefer the existing `DriverProfile.driver_metadata` JSONB `admin_online_override` object for the current grant snapshot, with the exact projection fields in §4.1. Do not store an unbounded renewal history array in that JSON object; the existing durable audit mechanism is the history authority.

The grant snapshot must not contain secrets or private KYC evidence. User-facing references use the driver's public driver code, not internal database IDs. Never expose internal database IDs in client-visible response payloads, visible notification text or links.

The scheduled expiry worker must use the audit system's established system-actor representation. It must not impersonate the grantor, a platform owner or an arbitrary user ID. If the existing audit mechanism cannot represent a system actor reliably, implementation must stop and seek a separate contract amendment rather than fabricate an actor identity.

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

Recipients are the driver's account (`DriverProfile.user_id`) and the recorded original grantor. For a renewal or revocation, also notify the acting administrator when distinct from the original grantor. If the original grantor identity is missing or no longer deliverable, notify the designated authorized Transport administrator responsible for the event and record the reason the original grantor could not be notified. Deduplicate recipients when one account holds multiple roles in the same event. Do not broadcast these messages to unrelated organisations or all platform administrators. If an account is unavailable, record the undeliverable recipient/event visibly; do not silently discard it.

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
- Show whether the driver actually went online using the current grant, including its first-use timestamp where available.
- Show renewal, revocation and expiry history from the durable audit history.
- Preserve CSRF protection and POST-only mutation semantics.
- Never imply a successful grant, renewal or revocation until the server confirms the persisted result.

The interface may render timestamps in the administrator's local timezone, but must retain/display an unambiguous UTC value or timezone designation. UI restrictions do not replace backend validation.

## 9. Existing indefinite grants — controlled transition

Existing deployments may contain `admin_online_override` records with no expiry. Their live count, age and current driver states have **not** been established by this contract. They must not be silently assumed to be safe or immediately bulk-disabled.

Before enabling strict expiry enforcement in a live environment:

1. Run and preserve a **read-only, dry-run-capable** inventory of all enabled legacy overrides, including driver public code, original grantor, original timestamp, reason, online/available state, compliance state, current active-assignment state, current metadata validity, whether prior first-use can be established from audit history, and organisation/tenant context where applicable. Report totals and malformed/missing-field exceptions. Do not expose private evidence and do not mutate records, turn drivers offline or send notifications during inventory.
2. Review the inventory with the product owner and authorized Transport administrators. Resolve malformed, missing or unverifiable grant records explicitly.
3. Obtain explicit human approval for the one-time transition set and start time. No record may be silently converted by an unreviewed deploy hook.
4. For each approved legacy grant, preserve its original grant metadata and audit trail and assign one one-time grace expiry **no later than seven days after the approved transition start**. Record who authorized the conversion, when it happened, the selected expiry and the reason for the transition. Mark the projection with `legacy_transition=true`, assign a unique transition grant identity, link it to the preserved legacy metadata, and record the transition audit event. This is a migration of the old grant's expiry boundary, not a fabricated fresh grant or automatic renewal.
5. Notify each affected driver and original grantor of the transition and exact expiry. Give administrators a way to review and revoke a legacy grant before that date.
6. Make conversion idempotent: rerunning the inventory or transition job must never reset an existing grace `expires_at` or grant an additional seven days. Malformed, deleted or blocked records must be reported for explicit disposition and fail closed under the active-override evaluator.
7. At the grace expiry, apply the same offline/unavailable, audit, notification and fail-closed behavior as a newly granted override.

The inventory and transition process must support a dry-run mode. Replaying the inventory or transition operation must never reset an existing grace `expires_at` or grant an additional seven days. Malformed, deleted or blocked legacy records must be reported for explicit disposition and must fail closed under the new evaluator.

If there are no enabled legacy records, record that result and proceed without a conversion. If an original grantor or reason is missing, do not invent it; require explicit review and a documented decision. No production inventory, conversion, mass update or deployment is authorized by this contract-only PR.

## 10. Rollback and compatibility

The pre-expiry implementation treats `enabled=true` as sufficient and does not understand `expires_at`. Rolling back to that code while any time-bound grant remains enabled could reactivate an already-expired override indefinitely.

Therefore:

1. Do not roll back directly to a pre-TTL application version while any time-bound `enabled=true` grant remains in metadata.
2. Before such a rollback, either deploy a rollback-compatible guard that continues to honor `expires_at`, or complete a separately authorized and audited reconciliation that disables every active time-bound grant and forces affected drivers offline/unavailable.
3. Verify that the rollback target cannot interpret an expired grant as an indefinite exception.
4. Do not delete or rewrite grant history to make rollback appear safe.
5. This contract does not authorize production rollback, deployment or metadata mutation; each remains a separate approval gate.

## 11. Driver Review integration and closure evidence

The already-merged DRIVER-REVIEW-WORKFLOW-01 implementation remains the canonical review workflow. This node adds a dependency: every approval/reinstatement eligibility check must consult the shared active-override evaluator, including expiry. Do not reopen or redesign unrelated review functionality.

Before the combined override/review workstream is marked closed, the evidence record must cover the following outstanding edges:

### 11.1 Required service, state and supply proofs

1. **Override role matrix:** the service and every route/API mutation must allow `owner`, `super_admin`, `admin`, `transport_admin` and `moderator` to grant, renew and revoke. It must deny `wallet_admin`-only, drivers, ordinary users, unauthenticated actors, module-disabled contexts and any other role. Test the direct service boundary as well as HTTP routes; UI hiding alone is not proof.
2. **Scope and role freshness:** prove the actor and current global role are resolved server-side on each operation. Tenant/organisation context must not be spoofable by request parameters. A removed/revoked role must lose access without requiring a client-side refresh. Verify moderator access does not grant unrelated Transport, Wallet, payout, KYC or platform permissions.
3. **Input validation:** prove empty/whitespace-only grant, renewal and revocation reasons fail; unsupported duration, malformed timestamp, caller-supplied arbitrary expiry, backdated expiry, over-seven-day expiry and invalid driver reference all fail without partial mutation.
4. **Grant lifecycle:** prove 24-hour, 72-hour and seven-day grants persist the correct server-computed UTC `granted_at` and `expires_at`, unique grant identity, actor, reason and duration. Test the exact boundary at `now == expires_at`, timezone conversion, malformed/missing expiry and clock-skew handling. Missing expiry is never active.
5. **Approval without override:** an incomplete application without a current, valid override cannot be approved. An expired, revoked, malformed or legacy-unconverted override behaves exactly like no override.
6. **Approval with override:** a valid active override permits only the already-approved Driver Review eligibility exception. It does not make a pending/unreviewed driver dispatchable. Test the entire review action boundary and the availability, candidate and claim boundaries.
7. **Reinstatement:** a valid active override permits the existing approved reinstatement path from an allowed suspended lifecycle state only if the contract's absolute blocked-state rule permits that transition. Verify the state result and that `is_online=False` and `is_available=False` remain after reinstatement.
8. **Absolute boundaries:** deleted profiles are denied at all applicable action boundaries. `REVOKED` and `BLACKLISTED` cannot be overridden or reinstated by this node. A `SUSPENDED` driver cannot receive/renew an override, go online, enter supply or be claimed while suspended; separately test that only the authorized Driver Review `reinstate` action can make the permitted `SUSPENDED -> APPROVED` transition, after which the driver remains offline/unavailable. Do not write a test that accidentally treats the authorized reinstate action itself as a prohibited go-live bypass.
9. **Operational state invariant:** test `is_online => is_available` for grant, online, disable, renewal, expiry and revocation. Expiry/revocation must persist both `is_online=False` and `is_available=False` and must not set compliance to `REVOKED` or undo an approved review.
10. **Real supply query:** verify suspended/blocked drivers and expired-override drivers are absent from the actual availability query path (including `availability_service.available_by_class()`, `nearest_eta_minutes_for_class()` and the canonical provider/matching supply selector as applicable). Do not treat persisted flags alone as proof.
11. **Offer and claim freshness:** prove candidates are revalidated at matching, offer acceptance and assignment claim. A candidate/offer created before expiry cannot be claimed after expiry. Test ordinary and administrative/forced claim paths; no force flag may resurrect an expired override or bypass the approved-compliance requirement.
12. **First-online transition:** the first actual offline-to-online transition under a live grant records one first-use timestamp/event. Repeated online writes and already-online updates must not create a second event.
13. **Repeated review decisions:** prove approve, reject, clarification, suspend, reinstate and flag actions are idempotent or rejected safely on replay, concurrency and retry. They must not create duplicate state changes, review history, audits or notifications. Include the existing duplicate-flag case explicitly.
14. **Override replay:** duplicate grant/revoke requests, retried API calls and duplicate worker runs must return safe prior/current outcomes without extending expiry or duplicating audit/notifications.
15. **Worker/renewal races:** an old expiry/reminder worker must not revoke, offline or notify expiry for a newer grant created by renewal. Test worker restart, multiple concurrent worker instances, renewal-at-expiry and revoke-at-expiry races.
16. **Cache invalidation:** status, go-live, available-driver, candidate, search and supply caches must not continue to expose a driver after expiry/revocation. Simulate cache outage and prove fail-closed authorization/supply behavior.
17. **Verification-tier semantics:** verify that an explicit `system_verification_failure` override bypasses only the platform-verification tier check, preserves the existing tier during review approval, and that all consumers distinguish platform verification from the legacy global event tier. The legacy `EVENT_CERTIFIED` enum remains readable only for persisted-data compatibility; it must not grant platform-verification privileges. Record the downstream consumer trace, including review, go-live, event transport, auth/workspace, `is_fully_verified`, Marketplace and moderation/reporting.
18. **Schema and transaction safety:** prove grant, renew, revoke and expiry can use the existing metadata/audit/notification mechanisms transactionally and idempotently. If required uniqueness, query safety, or per-channel retries need schema/outbox changes, stop for a separate human-approved amendment.

### 11.2 Required notification proofs

1. **Grant:** persist an in-app event for the driver and the actual granting actor; include the reason, duration and exact expiry. Prove it is not only a best-effort post-commit send.
2. **First online:** notify the driver and original grantor once, on the actual offline-to-online transition under that exact active grant. Pin the existing prior-state mutation bug and prove the notification is no longer silently skipped.
3. **Reminder:** for 72-hour and seven-day grants, send one 24-hour warning to the driver and grantor. A 24-hour grant gets its exact expiry in the grant notice, not an immediate duplicate warning. Delayed workers must skip reminder after expiry and emit the expiry event instead.
4. **Renewal:** notify both parties with the new grant identity/reference, reason and exact new expiry; no notification retry may itself renew a grant.
5. **Manual revocation:** notify both parties; include the revocation reason and confirm the driver was taken offline/unavailable. This specifically covers the current missing manual-disable notification path.
6. **Automatic expiry:** notify both parties after expiry processing; include the prior reason, exact expiry and return-to-normal-eligibility explanation.
7. **Review decision messages:** driver notification type, title, message and reason must match the actual approve, reject, clarification, suspend or reinstate action. Clarification contains actionable instructions; rejection and suspension contain their reasons; reinstatement says the driver remains offline pending normal activation.
8. **Review submission/reviewer alerts:** notify only active reviewers who hold `transport.driver_review` in the relevant organisation/tenant context. Prove correct recipients, no cross-organisation or global broadcast, and correct queue/detail deep link.
9. **Persistence and transaction:** mandatory in-app notification rows are committed with the underlying business event and required audit. A failed mandatory notification persistence rolls back the corresponding transition; external delivery runs only after commit.
10. **Channel preferences and partial retry:** optional email/push follows each recipient's preferences. Force one channel to fail after another succeeds; retry only the failed channel and prove the successful channel is not resent. Also test transient errors, permanent errors, retry scheduling, restart and retry exhaustion.
11. **Recipient-scoped idempotency:** each event/recipient/channel has a stable idempotency identity. Duplicate requests, duplicate tasks, worker restarts and parallel dispatch cannot create duplicate in-app rows or duplicate successful external deliveries.
12. **Observability:** record attempts, last error, next retry, exhausted state and an operator-visible alert/failed-delivery record. A log warning alone is insufficient. Distinguish a committed business event from failed external delivery.
13. **Deep links and privacy:** links resolve to the correct authorized driver/reviewer screen; use public driver codes, never internal database IDs. Unauthorized recipients must not open another organisation's driver or private evidence.
14. **No silent missing channels:** if the driver/grantor account is unavailable or delivery is permanently impossible, record the undeliverable recipient/event in an operator-visible state rather than dropping it silently.

### 11.3 Required UI, navigation and browser proofs

1. The numeric legacy driver-review URL safely redirects to the canonical public driver-code route, preserves the intended destination, and does not reveal another driver's record.
2. `status=pending` and `status=pending_review` produce the same intended pending set; under-review and clarification-requested filters return their correct subsets.
3. Queue pagination preserves status, search text and other active filters when moving forward/backward. Verify first/last/empty-page boundaries.
4. Empty queue and empty search results render explicit useful states without broken controls or stale rows.
5. The dashboard **Pending Approval** entry opens the pending-review subset; the pending driver's **Review** action opens that driver's canonical review detail, not merely the operational override page.
6. Every review action shown in the UI is available only to an authorized reviewer, submits POST with CSRF protection, reports the actual server outcome, and cannot be made successful by client-side role or form manipulation.
7. Override UI shows active/expired/revoked state, grantor, reason, selected duration, granted timestamp, exact UTC expiry, remaining time and whether the driver used the override to go online. Grant offers only 24h/72h/7d; renew is a fresh decision; revoke requires a reason.
8. Complete a non-production Driver Review browser walkthrough for each allowed role (`owner`, `super_admin`, `admin`, `transport_admin`, `moderator`) and at least one unauthorized role. Verify queue, detail, history and all supported actions, then prove the unauthorized actor is denied server-side.
9. Complete a non-production override browser/API walkthrough for each override-authorized role (`owner`, `super_admin`, `admin`, `transport_admin`, `moderator`) covering grant, first-online notification, warning, renewal, manual revocation and expiry/offline. Include `wallet_admin`-only or ordinary-user denial.
10. Browser acceptance must run against a known non-production build whose deployed commit SHA is recorded. A generic error page, stale server, mocked route or hidden button is not a passing walkthrough.

### 11.4 Verification-tier boundary

The product-owner policy is resolved by the 31 December 2026 clarification recorded in §2.2 and the Driver Review contract amendment. It is not an open implementation-time choice. The implementation must preserve the existing tier when override-assisted review approval waives normal platform checks; only normal, independently successful platform verification may set `PLATFORM_VERIFIED`.

The trace must include go-live, event transport, auth/workspace, `DriverProfile.is_fully_verified`, Marketplace, and admin/moderator reporting and labels. The legacy `EVENT_CERTIFIED` database enum remains for compatibility but must never be interpreted as platform verification. Separately, the baseline lacks an event-scoped certification record and organiser grant/revoke workflow. Record that as a distinct Events-owned node; do not claim organiser-only driver selection is complete until that node is implemented and tested.

### 11.5 Evidence and closure rule

Keep evidence for the override node separate from the existing Driver Review evidence. Record exact commit SHA, commands, test database (`afcon360_test` only), test totals, workflow run links, browser environment and role walkthrough results, notification retry evidence, legacy inventory/transition evidence where applicable, the verification-tier consumer trace, and residual risks.

A green selected Transport suite alone does not close this node. The earlier successful Driver Review regression run is useful evidence for the merged baseline but does not prove these new TTL, expiry, notification, live-supply or browser acceptance requirements.

## 12. Implementation boundaries

- This proposal authorizes no change to Wallet, payments, payouts, bookings/fare policy, vehicle marketplace policy, KYC internals, identity correction, Native Driver, Native User, PWA/mobile, APK/EAS/OTA or moderator features outside the explicit override authorization and review closure scope above.
- No production database/configuration mutation, live legacy conversion, deployment, migration, merge or release is authorized before explicit human approval and the relevant later implementation gate.
- Prefer small PRs from the then-current `main`: first implement the time-bound override and focused tests; then complete only the Driver Review closure gaps that remain after verification. Do not branch from the historical review feature branch or reopen unrelated merged work.
- No implementation PR may claim this node is complete until every applicable proof in §11 and the override-specific proof in this contract passes.
- If a requested behavior conflicts with the approved Supply or Driver Review contracts, stop and obtain a human-approved contract amendment rather than silently changing semantics.

## 13. Proof of Done — override node

The override node is PASS only when all applicable items below are evidenced:

1. Exact duration choices, maximum and required purpose categories are enforced by the API and service.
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
16. **Rollback safety:** tests prove a finite grant stays expired and is synchronously excluded from supply after the TTL flag is disabled; the expiry worker also completes forced-offline cleanup while the flag is OFF. Only legacy indefinite records remain in the separately controlled compatibility window.
17. Reasons for grant, renewal and revocation enforce the 10–500 character server-side limit; grant leaves the driver offline.
18. Grantor/acting-administrator recipient resolution and fallback for an unavailable legacy grantor are tested without broad notification fan-out.
19. Renewal before expiry and renewal after expiry are tested as distinct, atomic outcomes.

## 14. Human approval record

**Decision:** APPROVED for scoped implementation.  
**Approver:** Product owner.  
**Approval date:** 31 December 2026.  
**Approval reference:** Explicit product-owner instruction in the conversation on 31 December 2026 to proceed after the contract PRs #344–#346 had merged, followed by the clarification that platform verification and event-specific organiser certification are separate gates. This records the implementation authorization; it is not represented as a separate GitHub review.

Approval is limited to implementation on the dedicated branch and reviewable PR. It does not authorize merge, production legacy inventory or transition, migration, deployment, release, or any change to production configuration/data. The event-scoped organiser certification capability remains a separate Events-owned node. This approval record confirms policy authorization only; it is not a claim that implementation, CI, browser acceptance, legacy inventory, or production readiness has passed.


## 15. Security hardening addendum — database-enforced expiry seal

This amendment records the database hardening implemented by the follow-up PR. It does not change the product authorization policy in §§1–3 and does not authorize a production migration, inventory, legacy transition, seal activation, merge or deployment.

### 15.1 Dedicated database policy

The implementation adds a dedicated singleton table, `transport_admin_override_policy`, rather than using the mutable `system_configs` key/value store. The seeded row starts unsealed. Its primary key and check constraint permit only singleton ID `1`; PostgreSQL triggers reject deleting, truncating, resetting or modifying the sealed policy row. The permitted state transition is one-way: `sealed=false` to `sealed=true`.

The seal operation requires a persisted global `owner` or `super_admin`, the grant-creation rollout flag, a deployment-managed high-entropy token, a clean read-only inventory, an approval reference and a documented reason. It obtains `FOR UPDATE` on the policy singleton before inventory. Every `driver_profiles` INSERT, UPDATE and DELETE obtains `FOR SHARE` on that same row. The seal therefore waits for earlier profile writes and blocks later writes until the inventory/seal transaction commits.

After the seal, PostgreSQL rejects driver-profile writes and TRUNCATE from connections that cannot prove possession of the deployment token. The DB stores only the token's SHA-256 hash. A public version string or arbitrary custom session setting is not accepted as proof.

### 15.2 Deployment secret and connection lifecycle

Generate a unique high-entropy token outside the source repository, for example:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Store the plaintext only in the deployment secret manager/environment as `TRANSPORT_OVERRIDE_POLICY_TOKEN`. Do not commit it, log it, include it in an audit payload, or store it in the policy table. The database stores only its SHA-256 hash. New PostgreSQL connections load the token into a session setting; therefore all application database pools must be recycled after first provisioning or any approved token change.

Before the seal can be applied, the service verifies that the current PostgreSQL connection carries the configured token. Missing, short, mismatched or unreadable token state fails closed. After sealing, a missing or mismatched token leaves reads available but rejects driver-profile writes and hides grant/renew controls. The independent TTL flag still controls grant creation; the permanent policy controls enforcement.

### 15.3 Rollback, rotation and disaster recovery

After activation, the minimum supported application rollback is a policy-aware release based on this implementation (PR #355) or newer, configured with the same token. Older builds do not establish the required secret proof and PostgreSQL rejects their driver-profile writes. This is deliberately fail-closed; an old build must not silently regain the indefinite-override path.

There is no application-level unlock or token-rotation endpoint. Token rotation requires a separately approved DBA-controlled procedure that preserves the sealed policy, installs the new token hash, provisions the new secret to all app instances, recycles every connection pool and verifies both old-token rejection and new-token success. Do not rotate the token by editing general system settings.

The migration downgrade refuses to remove the fence after the policy is sealed. Restoring a database backup from before the migration or seal can remove the policy and triggers; restore therefore requires a separately approved disaster-recovery procedure, migration replay, inventory reconciliation and policy re-validation before application traffic is admitted.

**Trust boundary:** PostgreSQL superusers, table owners and operators able to disable triggers or restore database backups can override database-level protections. A compromised application process or deployment token is also inside the trust boundary. This fence protects against ordinary application rollback and stale application connections; it is not a claim to defeat a database superuser, compromised deployment secret or arbitrary privileged SQL execution.

### 15.4 Malformed-state and audit projection handling

Only the literal JSON boolean `enabled=true` can be active. Strings such as `"false"`, numeric values, missing flags and non-object override projections are malformed and never authorize supply. They appear in the read-only inventory.

A dedicated `transport_admin_override_events` ledger is the durable source for this decision. It has no cascading FK to the driver or actor, and PostgreSQL rejects UPDATE, DELETE and TRUNCATE. Grant, renewal, legacy-transition, revocation, expiry, first-online and reminder events are written in the same transaction as the driver-state change. The migration backfills prior grant, renewal and legacy-transition events from `data_change_logs` before installing the immutable triggers; the original audit rows remain a secondary human-facing mirror.

A finite-grant event remains evidence that a grant was time-bound even if its finite fields are stripped from the current JSON projection or the corresponding generic `DataChangeLog` row is later deleted. Such a record is classified as a malformed projection, cannot be transitioned as an indefinite legacy grant, is not active under the compatibility window, and is eligible for fail-closed expiry cleanup. If the immutable event ledger cannot be read, the evaluator fails closed. Evidence already removed from the generic audit database before this migration cannot be reconstructed by backfill and remains part of the human-reviewed legacy inventory.

Manual revocation remains available for malformed, expired and blocked/deleted driver records. Grant and renewal remain unavailable for blocked/deleted drivers, and a new grant after an expired/revoked/malformed override requires ordinary go-live reactivation first.

### 15.5 Required security regression evidence

The new tests cover exact Kampala/UTC expiry display; hidden grant/renew controls while preserving revocation; dirty-inventory seal rejection and read-only preview; owner/super-admin authorization and minimum token entropy; immutable policy UPDATE/DELETE/TRUNCATE rejection; correct-token driver writes and old/misconfigured connection rejection; strict expiry while grant creation is disabled; malformed JSON supply rejection; immutable event UPDATE/DELETE/TRUNCATE rejection; deletion of the generic audit mirror without loss of the protected event; and expiry-worker offline cleanup for stripped finite projections.

The tests run only against disposable CI databases. No production token has been generated or provisioned, no production migration has been run, and no policy has been sealed in a live environment.
