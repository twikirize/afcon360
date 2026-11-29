# AFCON360 — Implementation Handoff: Rider & Driver Road-Distance Closure

> **Use together with:** `AFCON360_Rider_Driver_Road_Distance_Closure_Register.md`<br>
> **Purpose:** Give the implementation session a disciplined, end-to-end assignment. The implementation session owns investigation, coding, tests, branch preparation and PRs. A separate reviewer session independently checks the evidence and approves or rejects each closure claim.

---

## 1. Assignment

Implement the closure register in full across the AFCON360 transport/GEO backend, Rider website, native User/Rider app, Driver PWA, and native Driver app.

The goal is not merely to replace a straight-line number with a road-distance number. The complete experience must preserve one trustworthy passenger-trip route and fare from Rider quote through Driver offer and active trip, while keeping driver-to-pickup ETA, actual distance travelled, and straight-line matching proximity as separate concepts.

Work in small, reviewable branches/PRs. Integrate each change only into the correct canonical target branch/repository. Do not merge all work into a branch called `main` by assumption: first map the actual repository and branch topology.

**Definition of done:** every applicable checklist item in the closure register has passed its acceptance criteria, has recorded evidence, and has the relevant closure gate satisfied. Code existing, a green lint run, or a successful login test is not sufficient evidence of a completed ride journey.

## 2. Mandatory operating rules

1. Start with read-only inspection. Do not edit code until the current Git state, branch ancestry, PR status, test baseline, repository layout, and relevant contracts are understood.
2. Treat the closure register as the living source of truth. Read it first; update the checkboxes, current blockers, evidence register, and work log as work progresses. Never mark an item `[x]` without evidence.
3. Re-verify every SHA, PR status, workflow run, branch relationship, and baseline finding in GitHub before acting. The register reflects a review dated 29 November 2026; it may become stale.
4. Do not force-push, reset destructively, rewrite shared history, delete branches, or use `git push --force` / `--force-with-lease`.
5. Do not write to production databases, alter production routing or service-area configuration, deploy, publish OTA, run migrations against a live database, or merge PRs without the owner's explicit approval.
6. Do not hand-write or manually edit Alembic migration files. If the model genuinely needs a schema change, explain why, update the model only, and ask the owner to generate/review the migration with `flask db migrate` and run it through the approved process.
7. Do not hide or weaken tests to obtain a green CI run. For failures, identify the first failing command and preserve the original log/test report. Emulator termination, disabled snapshots, and shutdown messages alone do not establish the root cause.
8. Never silently fall back to Haversine/straight-line distance for fare calculation, passenger navigation, or driving ETA. A missing/invalid route must fail safely and clearly.
9. Preserve straight-line proximity where it is intentionally used for matching/radius/bounding-box work. Do not convert every GEO distance helper to road distance.
10. Keep credentials, tokens, private URLs, precise user data, and production configuration values out of commits, logs, screenshots, and this register. Redact sensitive values in evidence.
11. Avoid unnecessary branches and duplicated work. One branch should have one clear purpose and one target. Do not create competing implementations of the same contract.
12. Do not claim production readiness based solely on local tests or CI. Production provider health and active service-area policy require separate, read-only proof and later owner-approved changes if needed.

## 3. Phase 0 — Establish the true repository and branch map (read-only)

Before creating a branch, report:

- Repository URL(s), working directories, and whether backend and mobile are one repository or separate repositories.
- The canonical target branch for the Flask/backend + Rider website + Driver PWA code.
- The canonical target branch for the native apps. Establish whether User and Driver apps share one mobile integration branch or have separate repositories/targets.
- Current local branch, `git status`, untracked/staged changes, `git log`, and ahead/behind relationship to each remote target.
- Current PR #165 status, head/base SHA, checks, review comments, and whether it is still the intended Rider native workstream.
- Whether any other PR or local branch already contains part of the closure register's work.
- Existing route, fare, service-area, booking, driver offer, active-trip and native app contracts.

Useful read-only commands (adapt paths/remote names to the actual repository):

```powershell
git status --short --branch
git remote -v
git branch -vv
git fetch origin
git log --oneline --decorate -15
git diff --stat
git diff --cached --stat
git branch --remotes
```

Do not discard the owner's staged register file or any unrelated working-tree change. Do not run `git clean`, `git reset --hard`, or checkout over local changes.

**Phase 0 deliverable:** a short branch/repository map and a proposed PR sequence. If the topology is ambiguous, do not guess; report the evidence and select the safest non-destructive path.

## 4. Branch and integration strategy

Use the actual branch topology discovered in Phase 0. The following is the recommended work split, not permission to invent target branches.

### Workstream A — Backend/GEO contract and persistence

Suggested branch name: `feat/road-distance-backend-closure-20261129`

- Create from the latest fetched canonical backend target branch only after confirming the worktree is clean and the owner has no conflicting staged changes.
- Own shared routing, ride-options contract, signed quote facts, booking/request persistence, route snapshot continuity, authenticated Driver route endpoint, service-area enforcement, matching invariants, and focused backend tests.
- Backend and server-rendered website/PWA code may reside in the same repo. Keep this branch focused on shared API/data/auth behavior. If web UI scope is substantial, make Workstream B depend on this branch and submit it only after the shared backend contract has landed in the backend target.
- Submit a PR to the canonical backend target branch. Do not merge it yourself.

### Workstream B — Rider website and Driver PWA

Suggested branch name: `feat/road-distance-web-clients-closure-20261129`

- Use only if the website/PWA UI changes are substantial enough to warrant a separate PR. If the changes are small and inseparable from backend work, they may be included in Workstream A with clear file-level scope and tests.
- Base this branch on the backend branch while developing so the UI uses the intended contract. Clearly identify the backend PR dependency in the description.
- After the backend PR is approved and merged, update this branch from the canonical backend target using a normal merge/rebase process that does not rewrite shared history; resolve conflicts carefully and rerun tests.
- Submit a PR to the canonical backend/web target branch, not to a mobile-only branch.
- Prove Rider website ride-options, road geometry, fare continuity, stale-quote invalidation and failure states; prove Driver PWA offer and active-trip behavior separately.

### Workstream C — Native User / Rider app

Suggested branch name: continue the verified PR #165 branch if it remains the correct workstream; otherwise use `feat/native-user-road-route-closure-20261129`.

- Do not create a duplicate implementation until PR #165 has been inspected. Reuse and complete it if safe.
- Confirm the native work is based on the correct mobile integration target and that its tested PR merge revision includes the required backend contract. The previously reviewed base was behind backend `main`; re-check the current state rather than assuming it has been corrected.
- Keep this branch limited to native User/Rider app code and its mobile workflow/tests, unless the repository's architecture requires a shared contract change.
- Make the backend PR dependency explicit. Run an integrated ride-options → quote → confirmation journey against the same backend API revision.
- Submit the PR to the actual canonical native-app integration target discovered in Phase 0. Do not target backend `main` merely because the mobile folder happens to live in a monorepo.

### Workstream D — Native Driver app

Suggested branch name: `feat/native-driver-road-route-closure-20261129`

- Create from the same verified canonical native-app base as the current Driver app, not from a stale Rider feature branch.
- Keep scope to the native Driver app, its API types/client, screens, permissions/location behavior, and driver-specific tests/workflow.
- Use the backend Driver API contract from Workstream A. Develop against a documented contract or controlled test fixture until the backend change is integrated; do not invent a parallel endpoint.
- Inspect existing packages and native dependencies before adding map libraries. Any dependency that changes native code/configuration may require a new APK build and device compatibility proof. Do not assume an OTA-only update is sufficient.
- Submit to the canonical native-app integration target, separate from the backend PR.

### Integration rules

- Backend/API contract is the dependency root. Rider and Driver clients must consume the same canonical API facts; do not calculate fare distance independently in either app.
- If backend and native code are separate repositories, merge each PR only into its own repository's target branch after owner approval. Coordinate releases by recording compatible backend/API and mobile commit SHAs.
- If they are in one monorepo, keep the PRs scoped and target the correct integration branch identified in Phase 0. A monorepo does not automatically mean every feature PR belongs directly on `main`.
- Do not merge Workstream B/C/D before their backend/API dependency is available in their integration test environment. PRs may be reviewed in parallel, but dependent E2E evidence must use compatible revisions.
- After approved merges, pull/fetch the updated target branch and verify it is clean and contains the expected commits. Record exact merge commit SHAs in the register.
- Never merge a feature branch into multiple `main` branches by cherry-picking blindly. Use the repository's agreed PR flow and preserve a traceable dependency chain.

## 5. Phase 1 — Implement and prove the shared backend

### 5.1 Canonical road route and fare

Inspect the current `ride_options` and shared `road_distance_service` implementation. Confirm the server obtains a driving route from the configured GEO provider and returns, from one response:

- `distance_basis = road_network`;
- validated road distance;
- passenger-trip estimated duration;
- provider identity;
- validated route geometry (or the documented encoded form);
- fare quote bound to the exact relevant trip and service facts.

Add/confirm focused tests for: success; provider unavailable/timeout; no route; invalid/non-finite/negative distance or duration; malformed/out-of-range geometry; wrong geometry shape; service-area rejection; and no straight-line fallback. Preserve existing API compatibility where required.

### 5.2 Exact route continuity from quote to booking

Resolve the identified gap: the existing quote v2 signs core fare route facts, but the reviewed baseline does not bind the route geometry or a geometry identity.

First inspect current quote storage, quote token size/expiry, booking/request metadata schema and data retention. Compare safe options. Prefer an existing server-controlled persistence mechanism if available. A bounded encoded polyline or geometry snapshot in existing JSONB metadata may avoid a migration, but only use it after validating maximum points/bytes, payload size, serialization, privacy and retention. Do not trust a client to supply or replace the accepted route.

The selected approach must prove that the booking/request retains the exact route identity associated with the accepted quote. Tests must cover tampering, stale/expired quote, changed coordinates, changed geometry/hash, repeated confirmation, and route-provider graph changes after quote issuance. Avoid schema change unless necessary.

### 5.3 Authenticated Driver route retrieval

Add a shared business service and an assignment-authorized route API for Driver active trips. Provide the correct auth wrappers for Driver PWA session auth and native Driver bearer auth. Authorize from the authenticated principal and server-side assignment state; never rely on client-provided driver/booking identifiers as proof.

Test assigned driver allowed; unrelated/unassigned driver denied; another driver's booking denied; cancelled/expired/unassigned trip denied; malformed reference denied; both auth modes; and no private route facts leaked in errors.

The public Rider route-preview endpoint is not a replacement for this endpoint.

### 5.4 Service-area and matching

Verify all relevant server paths re-check the service-area policy at commitment and matching time. Tests must cover pickup/destination outside area, owner policy changes between search and booking, disabled/unconfigured policy behavior, candidate driver outside permitted pickup area, and stale/missing/invalid driver locations.

Do not turn the review baseline's default `enabled=False` into a production configuration change. Establish the expected owner configuration and provide a secure, read-only production verification checklist. Any real production policy/config update requires approval.

Keep straight-line proximity for matching/radius logic where specified. Add a regression proving it remains separate from fare route distance.

## 6. Phase 2 — Implement Rider website and native Rider

### Rider website

Prove all of the following on the canonical website:

- Ride options show the same road distance and passenger-trip duration tied to the fare quote.
- The map draws the returned route geometry; it does not draw a straight pickup/dropoff connector and label it as a road route.
- Confirmation consumes the same valid signed quote; client changes cannot alter road distance/fare facts.
- Changing pickup/dropoff, service or vehicle invalidates the old quote/route and requests fresh facts.
- Route failure, invalid geometry, stale quote, unsupported area, and map tile failure are handled correctly. Tile failure may degrade the visual map but must not invent geometry or alter fare facts.
- Capture meaningful successful and failure-state E2E evidence.

### Native User/Rider app

Inspect and complete PR #165 if it is still the intended branch. Reconcile with the current backend integration target using a safe normal process. Ensure the CI/E2E test checks out the actual PR merge revision and that the merge revision includes the current road-routing/service-area backend—not just the mobile head against a stale base.

Prove a logged-in Rider can select valid pickup/dropoff, obtain a road-based quote, see the actual road geometry and distance/duration, confirm using the same quote, and handle service-area/provider/stale-state errors. Test GPS and map-pin selection. Confirm no silent straight-line fallback. Verify route and quote are cleared after edits or failures.

Separate proof types: TypeScript, Expo export, Android/iOS bundle export, emulator login/session journey, and complete road-route ride journey. One does not stand in for another. Record skipped device/compatibility matrices as outstanding or explicitly justified.

## 7. Phase 3 — Implement Driver PWA and native Driver

### Shared Driver semantics

Driver offer and active trip must distinguish:

1. Passenger pickup-to-destination road distance and duration — the exact route facts used by the accepted Rider fare.
2. Driver-current-location-to-pickup route and ETA — a separate dynamic value, refreshed from a fresh canonical driver location.
3. Actual travelled distance — separate post-trip telemetry/map-matching work, only if the product requires it.

Never label passenger-trip duration as pickup ETA.

### Driver PWA

The review baseline already enriches offers with road distance/basis/duration/provider, and the offer UI partly displays them. Complete active-trip parity: show the correct road facts and route overview using the assignment-authorized Driver endpoint and exact accepted route snapshot. Add the separate driver-to-pickup ETA state/refresh behavior if it is part of the product scope. Preserve existing dispatch, accept/decline, cancellation, and trip-state flows.

### Native Driver app

The review baseline's native Driver offer and active-trip types/screens do not yet expose the road facts. Extend the API models and UI to show offer road distance/duration and the accepted trip's route information. Use the authenticated route API. Before pickup, show a separately labelled pickup ETA/route when available; after pickup, show the passenger trip route. Handle stale/no GPS, permission denial, route unavailable, offline, map tile failure, and trip state changes.

Inspect current app dependencies before choosing map UI. A static route overview or clearly labelled external navigation handoff may be safer initially than an unreviewed native map dependency. Never say an external navigation app follows the exact fare route unless the route geometry is actually handed off and verified.

## 8. Phase 4 — Production-readiness proof (read-only until approved)

The review baseline found Valhalla disabled by default and service-area policy defaulting to disabled. These are code defaults, not proof of live production state.

Prepare a production proof checklist covering:

- Exact GEO provider/runtime endpoints and feature flags (redact secrets).
- Provider health from every runtime serving Transport, including web/API and relevant worker/Server 2 processes.
- Routing timeout, retry, rate limit, failure and alert behavior.
- Owner-managed service-area policy, active status, polygon coverage, and configuration source of truth.
- Driver location freshness and matching/geofence enforcement.
- A safe end-to-end smoke test in an approved non-production environment.
- Production rollback and monitoring plan.

Do not change production flags, networks, secrets, polygons, database state or deployment during implementation. Present the findings and exact proposed changes for owner approval.

## 9. Required test scenarios

Execute and record applicable cases from the register. At minimum, the end-to-end matrix must include:

1. Normal supported-area pickup-to-destination route and fare.
2. A route whose driving distance materially differs from straight-line distance.
3. Routing provider unavailable/timeout — no fare based on straight-line distance.
4. Invalid route response/geometry — reject safely.
5. Rider edits pickup/dropoff after obtaining options — old route and quote invalidated.
6. Expired, replayed or tampered quote — rejected.
7. Pickup or destination outside the active service area — rejected server-side.
8. Service-area policy changes between search and commitment — commitment rechecked.
9. Driver matching still uses intended straight-line proximity and valid location freshness.
10. Driver offer presents the same passenger-trip road facts as the accepted quote.
11. Driver pickup ETA is separate from passenger-trip duration.
12. Assigned Driver retrieves the accepted trip's route; unauthorized Driver is denied.
13. Map tile outage does not fabricate a route or corrupt quote/booking.
14. Completed-trip actual distance is not confused with the estimate (or explicitly deferred as out of scope).
15. Rider website, native Rider, Driver PWA and native Driver present consistent route semantics and compatible facts.

For each case record: environment, backend SHA, client SHA, command/workflow URL, result, test evidence, and any limitation.

## 10. Verification gates before requesting review

A PR is ready for independent review only when:

- Its intended target branch and dependency are explicit.
- The diff is limited to its declared workstream; no unrelated changes or generated secrets.
- Focused tests and relevant type/lint/build checks pass.
- Relevant end-to-end scenarios pass against compatible backend/client revisions.
- All failures are explained using first-failure evidence; nothing was suppressed or weakened to make CI green.
- API compatibility, authorization, quote integrity, and fail-closed behavior are covered.
- The closure register is updated, but only evidence-backed items are checked `[x]`.
- PR description includes scope, architecture decisions, files changed, tests, known gaps, dependency PRs, rollback considerations, and exact target branch.
- No production change, migration, deployment, OTA publish, or merge has been performed without approval.

## 11. Independent reviewer handoff

When a workstream is ready, give the reviewer:

1. Closure register path and latest diff.
2. PR URL, head SHA, base branch and base SHA.
3. Backend/client dependency SHAs.
4. Exact files changed and architecture decisions.
5. Focused test commands and raw results.
6. CI workflow/run links and first-failure diagnostics for any failed run.
7. E2E evidence for the relevant user journey, not only static checks.
8. Updated checklist lines and evidence register entries.
9. Outstanding risks and items intentionally deferred.

The reviewer must independently inspect the diff and tests, verify that a green CI run tests the intended commit/merge revision, challenge any `[x]` item without evidence, check that no straight-line fare/navigation fallback was introduced, and reject over-broad scope or unauthorized changes. The reviewer should not simply rely on the implementation session's summary.

Review outcomes must be one of:

- **Approve workstream:** acceptance criteria met; PR may be presented to owner for merge approval.
- **Request changes:** list exact blocking files/tests/scenarios and the evidence required.
- **Blocked:** dependency, environment, or owner decision is missing; record it without pretending the work is complete.

The reviewer does not merge, deploy, publish OTA or modify production on the owner's behalf.

## 12. Final completion report

At the end, provide a non-technical summary and an evidence table with one row per workstream:

| Workstream | Target repository/branch | PR | Merged commit (only if owner-approved) | Tests/E2E evidence | Gate status | Remaining gaps |
|---|---|---|---|---|---|---|
| Backend/GEO | | | | | | |
| Rider website | | | | | | |
| Native User/Rider | | | | | | |
| Driver PWA | | | | | | |
| Native Driver | | | | | | |
| Production proof | | | | | | |

State clearly what is implemented, what has been tested, what is merged, what is deployed, and what remains unproven. These are separate statuses.

---

## 13. Copy/paste instruction for the implementation session

You are the implementation engineer for AFCON360's Rider & Driver road-distance closure. Read `AFCON360_Rider_Driver_Road_Distance_Closure_Register.md` and this handoff file in full before changing code. Follow the EGGE sequence: **UNDERSTAND → MAP → TRACE → PROVE → MINIMAL CHANGE → VERIFY → GATE → RECORD → NEXT**.

Start with Phase 0 read-only repository/branch/PR mapping. Do not assume backend and mobile share a target `main`, do not overwrite owner changes, and do not create duplicate work for PR #165. Then implement the workstreams in dependency order with separate, purpose-specific branches/PRs as defined above. Backend shared contracts come first; Rider website/Driver PWA and native apps consume those contracts and are tested against compatible revisions. Keep the Rider native and Driver native work separate. Integrate each PR only into its verified canonical target branch, and never merge without owner approval.

Work through every applicable checklist item and all required scenarios. Do not mark anything complete without test/runtime evidence recorded in the register. No force-push, destructive reset, hand-written migration, production DB/config write, deployment, OTA publication, or PR merge without explicit approval. If a material architectural choice is unresolved—especially route-geometry snapshot/persistence, Driver route authorization, production routing provider, or enabled service-area policy—investigate and present options with evidence before committing to an irreversible design.

At each checkpoint, report: what you inspected; what changed; branch/PR and base/head SHAs; tests actually run and results; first failing command if any; register items updated; what remains; and any owner decision needed. Do not claim full closure until all relevant Rider website, User APK, Driver PWA and Driver APK gates have independently passed.
