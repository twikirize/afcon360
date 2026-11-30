# AFCON360 — Rider & Driver Road-Distance Closure Register

## Reconciliation snapshot — 30 November 2026

**Overall status: partially implemented. Backend/API contracts and a Native Rider quote-to-request journey passed on code head `6f866c4`; a later Rider source change on `877b206` is being retested. The four-client release closure is not complete.**

### Proven on the last fully passed code revision (`6f866c4`)

- Backend road routing and quote/booking tests: **476 passed / 0 failed on PostgreSQL 15 and 476 passed / 0 failed on PostgreSQL 18** — [run #46363590639](https://github.com/twikirize/afcon360/actions/runs/46363590639).
- Signed quote v3, bounded route geometry and route identity; direct Booking/RideRequest persistence and request-to-Booking conversion; tampered quote and invalid geometry rejection.
- Assignment-authorized Driver passenger-route API and separate Driver-to-pickup road ETA API; authorization, stale location, corrupt snapshot and fail-closed tests.
- GEO/service-area and matching-proximity tests, including unsupported area rejection, stale/invalid Driver location exclusion and route-provider failure handling.
- Native Rider authenticated Android path on `6f866c4`: Valhalla road quote → fare review → Cash → request confirmation → public request reference. Server evidence confirms exact route identity persisted, no Booking before Driver acceptance, pending invoice only/no Wallet transaction and session revocation — [run #46363590627](https://github.com/twikirize/afcon360/actions/runs/46363590627). This is the prior passing run; retest after the newer Rider source change is in progress.
- Native auth/row-lock regression and workflow validation passed — [#46363590621](https://github.com/twikirize/afcon360/actions/runs/46363590621), [#46363590640](https://github.com/twikirize/afcon360/actions/runs/46363590640).

### Newer Rider source change awaiting retest

Commit `877b2064a619a3e84519517723ac00c1a59d7c52` changes `RideScreen.tsx` to remove a duplicate client-side service-area preflight and rely on the backend ride-options endpoint as the authoritative service-area check. It also maps `OUTSIDE_SERVICE_AREA` and `ROUTING_UNAVAILABLE` to clear Rider messages. The static contract now asserts backend service-area enforcement occurs before route measurement. The earlier PG15/18 and Android results predate this change; latest-head validation is running in [Transport #46373685474](https://github.com/twikirize/afcon360/actions/runs/46373685474), [Native auth #46373685417](https://github.com/twikirize/afcon360/actions/runs/46373685417), and [Mobile workspace #46373685398](https://github.com/twikirize/afcon360/actions/runs/46373685398). Workflow validation [#46373685372](https://github.com/twikirize/afcon360/actions/runs/46373685372) passed.

### Implemented, but client acceptance is still open

- Rider website route-preview UI exists and frontend/API contracts pass; a browser-driven Rider journey and failure-state screenshots remain.
- Driver PWA passenger-route and separate pickup ETA panels exist in draft PR #168; contract/PostgreSQL tests pass, but browser login → offer → accept → active-trip proof remains.
- Native Driver passenger-route and pickup ETA UI exists in draft PR #170; contract, TypeScript and Android JS export pass, but no APK build/install or authenticated assigned-trip device journey has been run.

### Still open / not proven

- Native Rider pickup/destination change, stale-quote, unsupported-service-area, provider-failure and map-tile-failure UI scenarios.
- Rider website and Driver PWA browser E2E; Native Driver APK/device E2E and offer road-fact UI.
- Production Valhalla endpoint/configuration/health and live owner-managed service-area policy/polygons.
- Dedicated route-provider timeout proof, and long-term route-snapshot retention policy.
- Product decision on actual travelled kilometres/GPS trace-map matching and Driver turn-by-turn navigation handoff.
- Owner review/approval and merge of PRs #167/#168/#170/#172; no merge or release is implied here.

**Important build/release qualification:** Current Native Rider E2E reused a fingerprint-matched cached APK. It did not build a fresh APK. The isolated E2E JavaScript update passed, but the public User Preview OTA step and Android compatibility matrix were skipped. No public OTA or APK release occurred.

---

> **Purpose:** This is the single working checklist for closing the road-distance, route display, fare, and driver journey across AFCON360. Every change, test, review, and deployment proof should be checked against this register. Do not mark an item complete without evidence.
>
> **Reconciled:** 30 November 2026, EAT<br>
> **Backend canonical branch:** `main` at `d0a1f76b59bb4aa191a72e5f6c82b764b4b1859e` (unchanged)<br>
> **Native User target:** `feat/native-user-app-integration-20261108` at `a715b8881dfb093b31f53d165984df47a1752a0c` (unchanged)<br>
> **Current Native Rider integration:** [PR #172](https://github.com/twikirize/afcon360/pull/172), branch `fix/native-rider-road-backend-alignment-20261129`, latest code-bearing commit `877b2064a619a3e84519517723ac00c1a59d7c52`; the reconciliation document itself is an additional docs-only commit on that branch. PR remains open, draft, mergeable and unmerged.<br>
> **Related client workstreams:** [Driver PWA PR #168](https://github.com/twikirize/afcon360/pull/168) and [Native Driver PR #170](https://github.com/twikirize/afcon360/pull/170), both draft/unmerged. Backend quote/route API work remains in draft [PR #167](https://github.com/twikirize/afcon360/pull/167).<br>
> **Latest fully passed code-head CI (`6f866c4`):** [Transport PostgreSQL #46363590639](https://github.com/twikirize/afcon360/actions/runs/46363590639), [Native auth #46363590621](https://github.com/twikirize/afcon360/actions/runs/46363590621), [workflow validation #46363590640](https://github.com/twikirize/afcon360/actions/runs/46363590640), [Mobile workspace/E2E #46363590627](https://github.com/twikirize/afcon360/actions/runs/46363590627).<br>
> **Retest after code commit `877b206`:** [Transport #46373685474](https://github.com/twikirize/afcon360/actions/runs/46373685474), [Native auth #46373685417](https://github.com/twikirize/afcon360/actions/runs/46373685417), [Mobile workspace #46373685398](https://github.com/twikirize/afcon360/actions/runs/46373685398) in progress/queued; [workflow validation #46373685372](https://github.com/twikirize/afcon360/actions/runs/46373685372) passed.<br>
> **Document status:** Reconciled on the PR #172 work branch only. Backend `main` and the protected Native User target remain unchanged; no merge, production change, public OTA, APK publication or deployment was performed.

---

## 1. How to use this register

This file is intended to remain in the repository and be updated throughout implementation. Use it at the start and end of each work session.

### Status key

- `[x]` **Done and evidenced** — implementation and the required verification are complete; record the commit, PR, test, or runtime evidence.
- `[ ]` **Not done** — work remains.
- `[/]` **In progress** — work has started but its acceptance criteria are not yet met.
- `[?]` **Needs investigation / proof** — code or configuration may exist, but its behavior or live state has not been verified.
- `[!]` **Blocked** — work cannot proceed until the stated dependency is resolved.
- `[-]` **Not applicable / intentionally excluded** — explain why; do not use this to hide unfinished work.

### Rules for checking items off

1. **Code present is not the same as behavior proven.** Mark an implementation item done only after its acceptance criteria and relevant tests pass.
2. **Keep each client separate.** Rider website, native User APK, Driver PWA, and native Driver APK each need their own proof.
3. **Do not infer production readiness from CI.** Production routing configuration, service-area policy, and provider health need runtime verification.
4. **Do not hide failures.** For CI failures, record the first failing command and its original log. Do not change tests or increase timeouts just to make a run green without identifying the cause.
5. **No fallback to straight-line distance for fare or navigation.** A routing failure must be explicit and fail safely. Straight-line distance remains valid for intended proximity/matching calculations.
6. **No production writes, configuration changes, migrations, deployment, OTA publication, PR merge, or destructive operation without the owner's explicit approval.**
7. At the end of each work session, update **Work log**, **Current blockers**, and the affected checkboxes below.

### Completion standard

A section is not closed because its code was written. It is closed when the acceptance criteria pass, the evidence is recorded, the relevant clients are covered, and the associated closure gate is satisfied.

---

## 2. Scope: the four experiences that must agree

| Experience | What must be proven | Baseline status |
|---|---|---|
| Rider website | Road distance, duration, and route geometry are used consistently for ride options, displayed fare, and commitment | **Backend/frontend contracts pass; browser-driven successful and failure-state proof remains open** |
| Native User / Rider APK | Native Rider requests the canonical GEO road route, shows the same route and quote facts, and fails safely | **Authenticated Android Valhalla quote → fare review → Cash → RideRequest journey passed on PR #172's tested merge revision; negative/stale-state cases and release approval remain open** |
| Driver PWA / web dashboard | Driver offer shows passenger-trip road facts; active trip provides route and pickup-ETA experience | **Offer facts and separate passenger/pickup route panels implemented in draft PR #168; route/API tests pass; browser journey remains open** |
| Native Driver APK | Driver offers and active trips show road facts and route/navigation information | **Passenger-route and pickup-ETA UI implemented in draft PR #170; static contract, TypeScript and Android JS export pass; APK/device proof remains open** |

**Important:** A successful Rider login test is not a successful route-quote test. A successful Rider test does not close Driver work. A route displayed on a fare-options screen does not by itself prove the driver receives and follows the same route.

---

## 3. The four distance concepts — preserve the distinction

These measurements serve different purposes and must never be presented as if they were interchangeable.

| Measurement | Meaning | Correct use | Must not be used as |
|---|---|---|---|
| **Passenger trip road distance** | GEO driving-route distance from pickup to destination | Fare calculation, Rider quote, Driver offer, passenger-trip overview | Driver-to-pickup distance or actual odometer distance |
| **Passenger trip road duration** | GEO driving-route estimate from pickup to destination | Rider estimate, Driver offer, trip overview | Live driver pickup ETA or guaranteed completion time |
| **Driver-to-pickup distance / ETA** | Route or live estimate from the driver's current valid location to the pickup | Driver approach/pickup experience; refresh as location changes | Passenger trip distance or fare distance |
| **Actual distance travelled** | Distance derived from the real trip trace, with appropriate validation/map matching | Post-trip operational reporting, mileage, analytics, or agreed billing rules | The pre-trip quoted route estimate |
| **Straight-line proximity** | Haversine/geodesic distance between coordinates | Driver matching, candidate ranking, spatial radius checks, bounding-box/proximity logic where intended | Fare distance, route display, driving ETA, or navigation |

### Distance-model acceptance checklist

- [x] Backend ride-options path is designed to request GEO road routing and return road distance, duration, provider, basis, and geometry on the reviewed `main` baseline.
- [x] Fare quote v2 signs core road-route fare facts: distance basis, trip coordinates, road distance, route duration, provider, quote time, fare amount/version, and currency/service/vehicle facts.
- [x] Straight-line proximity in driver matching is intentionally retained; it is not a fare/navigation fallback.
- [ ] Add and prove a distinct driver-to-pickup ETA/route flow; do not reuse the passenger trip duration for this.
- [ ] Decide and implement actual travelled-distance telemetry/map-matching separately if actual kilometres are required by the product.
- [ ] Ensure product labels identify whether a displayed duration is **passenger trip estimate** or **driver pickup ETA**.

---

## 4. Shared backend and GEO checklist

**Current reviewed source baseline:** backend `main` at `d0a1f76b59bb4aa191a72e5f6c82b764b4b1859e` (supersedes the initial `414ca37...` snapshot).

### 4.1 Road routing and ride-options contract

- [x] `app/transport/api/ride_options_routes.py` checks the service-area policy before requesting the driving route.
- [x] Ride-options uses the shared `measure_road_route` service and returns road distance, `distance_basis`, duration, route provider, and route geometry.
- [x] `app/transport/services/road_distance_service.py` validates route resolution, distance/duration, provider, and geometry.
- [x] Routing errors are explicit (`ROUTING_UNAVAILABLE`); the reviewed service does not silently replace an unavailable driving route with Haversine distance.
- [x] Focused backend route/quote tests passed on PR #172 head: PostgreSQL 15 and PostgreSQL 18 each reported 476 passed / 0 failed. Coverage includes valid routes, provider exception/unavailability, malformed geometry/results, fail-closed ride-options, GEO service-area and matching contracts — [run #46363590639](https://github.com/twikirize/afcon360/actions/runs/46363590639).
- [ ] Add or record a dedicated route-provider timeout assertion; provider exception/unavailable and malformed-result behavior are tested, but I did not find a separately named timeout test.
- [x] Native ride-options and authenticated Android quote-to-request journey were run against the PR merge revision containing the integrated backend — [run #46363590627](https://github.com/twikirize/afcon360/actions/runs/46363590627).

**Source files:**
- `app/transport/api/ride_options_routes.py`
- `app/transport/services/road_distance_service.py`
- `docs/transport/nodes/ROAD-DISTANCE-FARE-02-contract.md`
- `docs/geo/nodes/ROUTING-01-contract.md`

### 4.2 Fare quote integrity and booking persistence

- [x] Native Rider integration PR #172 carries signed fare quote v3: the token binds endpoints, service/vehicle/currency/fare version, road distance, duration, provider, bounded encoded route geometry and SHA-256 route identity.
- [x] `BookingService` and `RideRequestService` validate and consume signed quote facts rather than trusting client-supplied fare metrics.
- [x] Booking/RideRequest persistence and request-to-Booking conversion preserve road distance, basis, duration, provider, encoded geometry and route identity in existing JSONB metadata.
- [x] Encoded route bounds are enforced: precision six, 2–4,096 points and no more than 65,536 encoded characters.
- [x] Quote round-trip, changed geometry, invalid geometry, point-limit overflow, mismatched identity, direct Booking, RideRequest-first and request conversion tests passed in the current PG15/18 run.
- [x] Native Rider API quote-to-request parity passed; the current Android E2E separately confirmed the persisted RideRequest identity exactly matched the selected quote.
- [ ] Confirm long-term route-snapshot archive/retention policy and cleanup requirements.

**Evidence:** [PR #172](https://github.com/twikirize/afcon360/pull/172), [PostgreSQL 15/18 regression #46363590639](https://github.com/twikirize/afcon360/actions/runs/46363590639), and [authenticated Native Rider journey #46363590627](https://github.com/twikirize/afcon360/actions/runs/46363590627). The request-first flow did not create a Booking before Driver acceptance. The Cash path created a pending Wallet invoice only, with no Wallet transaction.

**Storage:** Existing Booking/RideRequest JSONB metadata is used; no model/schema alteration or Alembic migration was added on this workstream. The PR remains draft/unmerged.

**Important architecture decision:** The Driver should ideally see the same route geometry that informed the accepted Rider fare. Recalculating later may produce a different path after the routing provider's road graph changes.

**Source files:**
- `app/transport/services/fare_quote_service.py`
- `app/transport/services/booking_service.py`
- `app/transport/services/ride_request_service.py`
- `docs/transport/nodes/ROAD-DISTANCE-FARE-02-contract.md`

### 4.3 Service-area enforcement

- [x] Shared service-area assessment code exists in `app/geo/service_areas.py`.
- [x] Reviewed code paths include service-area checks for transport geocoding, ride options, mobile service-area check, route preview, booking/request creation, and driver matching.
- [x] Driver matching has an area assessment path intended to exclude drivers whose fresh canonical location is outside the permitted pickup service area when the policy is enabled.
- [ ] Verify the active owner-managed service-area policy and configured polygons in the target runtime/database.
- [ ] Confirm whether the legacy `SystemConfig` fallback or owner-managed configuration is authoritative in each environment.
- [ ] Confirm service-area policy is enabled for the intended operating area; the reviewed default configuration has `enabled=False`.
- [x] PG15/18 tests prove server-side rejection for unsupported pickup/destination and route checks against active transport areas — [run #46363590639](https://github.com/twikirize/afcon360/actions/runs/46363590639).
- [ ] Add a dedicated test for a service-area policy change between initial search and final commitment.
- [ ] Verify in browser/device E2E that displayed service-area results never override the server's final decision.

**Not yet proven:** The existence of service-area code does not prove that the live production geofence is enabled or configured correctly.

**Source files:**
- `app/geo/service_areas.py`
- `docs/geo/nodes/SERVICE-AREAS-01-contract.md`
- `docs/transport/nodes/RIDER-ROAD-ROUTE-PREVIEW-01-contract.md`

### 4.4 Straight-line matching — retain intentionally

- [x] Reviewed `matching_service.py` uses `straight_line_distance_m` from GEO for driver proximity/ranking.
- [x] GEO routing contract distinguishes route distance from straight-line proximity helpers; proximity/radius/bounding-box use is not to be converted indiscriminately to road distance.
- [x] Matching regression confirms straight-line proximity ranking stays distinct from road-route fare distance; includes close-vs-far ranking and canonical GEO delegation — [run #46363590639](https://github.com/twikirize/afcon360/actions/runs/46363590639).
- [x] Matching regression excludes stale/invalid driver locations and applies service-area filtering before candidate selection — [run #46363590639](https://github.com/twikirize/afcon360/actions/runs/46363590639).

**Source:** `app/transport/services/matching_service.py` and `docs/geo/nodes/ROUTING-01-contract.md`.

### 4.5 Route preview and secure Driver route access

- [x] Public Rider route-preview endpoint exists at `POST /api/transport/route-preview`, with rate limiting, service-area checks and fail-closed route serialization.
- [x] Separate authenticated assigned-Driver route APIs are implemented on the PR #172 integration branch; public Rider preview is not used for Driver route retrieval.
- [x] Shared `DriverRouteService` scopes retrieval to the authenticated DriverProfile, booking reference, active assignment and non-deleted row.
- [x] PWA session and native bearer endpoints use the same assigned-route service boundary.
- [x] Client submits only a public booking reference; Driver identity is derived from authentication and route geometry comes from verified server metadata.
- [x] Unassigned/other-Driver requests are denied without disclosing the trip; missing/corrupt snapshots and stale/invalid pickup locations fail closed. Current PG15/18 assignment, bearer/session and freshness tests passed — [run #46363590639](https://github.com/twikirize/afcon360/actions/runs/46363590639).

**Limit:** Backend authorization/API contracts pass; no live Driver PWA or Native Driver authenticated journey has yet proven the complete client experience.

**Source:** `app/transport/api/route_preview_routes.py` and `app/transport/services/driver_route_service.py`.

### 4.6 Supply-aware vehicle options and confirmation contract (2026-11-30)

- [x] Ride-options obtains candidates from the canonical availability pool and runs the same pickup-area, GPS freshness, exact assigned-vehicle class, service-type, passenger-capacity and match-score rules as dispatch. A profile-class or online flag alone is not enough.
- [x] Backend-owned groups are Ordinary (Economy/Comfort), VIP (Premium/Luxury), Group (Van) and Bus. Only classes with at least one matchable candidate receive a signed fare; no-supply returns typed `NO_SUPPLY` instead of quoting unavailable categories.
- [x] Options include aggregated eligible-driver counts and capacity/luggage ranges, without disclosing driver/vehicle IDs. Native `VehicleCard` shows the group label, eligible driver count, capacity and luggage; VIP selection uses the backend `vehicle_group` field.
- [x] One authoritative GEO road route is calculated for the eligible options. If no eligible class exists, the endpoint returns before route calculation; no straight-line fare fallback is used.
- [x] Discovery remains read-only: no RideRequest, SearchCycle, Booking, invoice, offer, notification, reservation or matching is created by ride-options.
- [x] RideRequest-first and Booking-first confirmation recheck the exact selected class before persistence. A disappeared class returns `NO_SUPPLY`/HTTP 409 with no new request/booking/invoice/search cycle.
- [x] Matching/dispatch begins only after successful explicit Rider confirmation; dispatch rechecks eligibility and claims the actual assigned Driver/Vehicle.
- [/] Scheduled options are a current supply snapshot, not a promise/reservation of future supply; scheduled dispatch must recheck near the pickup window and client language must not imply guaranteed future availability.
- [/] Backend PR #167 transport workflow [#46415337183](https://github.com/twikirize/afcon360/actions/runs/46415337183) passed 505/505 on PostgreSQL 15 and 505/505 on PostgreSQL 18; Native-auth [#46415337218](https://github.com/twikirize/afcon360/actions/runs/46415337218) passed all three jobs. Native Rider PR #172 current head `f130cdb0275f79138f67c820d06a24db501dd437` has Transport workflow [#46415595162](https://github.com/twikirize/afcon360/actions/runs/46415595162) passed 480/480 on PostgreSQL 15 and 480/480 on PostgreSQL 18, and workflow lint [#46415595019](https://github.com/twikirize/afcon360/actions/runs/46415595019) passed. Native-auth [#46415595029](https://github.com/twikirize/afcon360/actions/runs/46415595029) remains in progress; Mobile workspace/E2E [#46415595159](https://github.com/twikirize/afcon360/actions/runs/46415595159) is pending with no jobs started.
- [ ] Complete the Native Android route → options → class selection → payment review → confirmation → request journey using the new synthetic eligible-supply seed on the exact current PR #172 head.
- [ ] Complete Rider website browser E2E for available categories, zero supply, supply disappearing at confirmation, class mismatch, service-area rejection and routing failure.

**Source files:** `app/transport/api/ride_options_routes.py`, `app/transport/services/availability_service.py`, `app/transport/services/matching_service.py`, `app/transport/services/ride_request_service.py`, `app/transport/services/booking_service.py`, `app/transport/services/ride_request_dispatch_service.py`, and `mobile/apps/user/src/components/ride/VehicleCard.tsx`.

---

## 5. Rider website checklist

**Baseline finding:** Reviewed `main` backend supports road-based ride options and fare facts. The website Rider flow was assessed as implemented in the previous review, but this register requires a fresh end-to-end proof before the website gate is closed.

- [x] Backend ride-options contract supplies road route facts and geometry for the Rider journey on the reviewed `main` revision.
- [ ] Verify the website Ride Options UI displays road distance and the corresponding estimated duration from the same response used for the fare.
- [ ] Verify the website map draws the returned road geometry, not a straight line between pickup and destination.
- [ ] Verify fare selection and confirmation preserve the same quote facts; no client recalculation or straight-line substitution.
- [ ] Verify editing pickup/destination invalidates the old route and old fare quote.
- [ ] Verify a failed or stale route cannot leave an old route/fare looking current.
- [ ] Verify route/provider failure gives a clear safe error and does not allow commitment with a fabricated straight-line fare.
- [ ] Verify service-area errors are clear and prevent ride commitment.
- [ ] Capture browser screenshots or E2E evidence for a successful ride-options journey and the important failure states.

**Gate status:** `[/]` Backend ride-options and Rider website frontend/API route-preview contract tests pass in the selected PG15/18 suite. No browser-driven Rider website journey or screenshot evidence was recorded in this reconciliation; G2 remains open.

---

## 6. Native User / Rider APK checklist — PR #165

**PR:** [#165 — feat(mobile): show GEO road routes in native ride flow](https://github.com/twikirize/afcon360/pull/165)<br>
**Head:** `3c88d52b9818f965631d0a473e9f59f4e4bb40ff`<br>
**Base:** `feat/native-user-app-integration-20261108` at `a8aa1fb32ebe74879861ed4b1ad6cc9714884509`<br>
**Current state:** PR #165 remains merged into the canonical Native User base at `a715b8881dfb093b31f53d165984df47a1752a0c`. The additional backend GEO/road-route integration is on draft PR #172, head `6f866c4b0b18cdd5e10e2a2b1908ac0e09d75efa`, 37 commits ahead / 0 behind its Native User target. PR #172 is not merged; the canonical target remains unchanged.

### 6.1 Implementation reviewed in PR #165

- [x] Added route-geometry and service-area result types in `mobile/apps/user/src/components/ride/types.ts`.
- [x] Added validation for route geometry finite values, coordinate range, and shape in `utils.ts`.
- [x] `PlaceSearchField.tsx` uses transport-scoped geocoding (`service=transport`) and requires a fresh service-area verdict before accepting a candidate.
- [x] Removed the client-side place-search cache so current service-area policy is not bypassed by stale cached candidates.
- [x] `RideScreen.tsx` clears stale route/quote state when location or service changes or a request fails.
- [x] GPS and map-pin locations are rechecked through `/api/geo/service-area/check` before ride options are requested.
- [x] Native Rider calls `/api/mobile/v1/transport/ride-options` and requires `distance_basis === "road_network"`, finite distance/duration, and valid route geometry; it does not fall back to straight-line distance.
- [x] Passes the received route geometry through the Rider selection/confirmation experience.
- [x] `MapProvider.tsx` renders the supplied road geometry in its Leaflet WebView and removes the false dashed pickup-to-destination connector.
- [x] If route geometry is not available, the map shows locations without drawing a misleading straight connector.
- [x] `RideChoose.tsx` shows road distance/duration and handles map tile failure; corrected `StyleSheet.absoluteFillObject` to `StyleSheet.absoluteFill`.
- [x] `RideConfirm.tsx` shows road distance and duration.
- [x] `RideWhere.tsx` no longer tells the Rider that the fare distance is straight-line; it explains that route information appears with ride options.
- [x] Added mobile road-route contract check script and workflow integration.

### 6.2 CI evidence reviewed

- [x] Workflow validation run #72 (`46231855073`) succeeded.
- [x] Main workflow run #856 (`46231855076`) succeeded for the checks described in the review.
- [x] User-focused Expo dependency and TypeScript checks passed.
- [x] Strict `pnpm user:typecheck` passed.
- [x] Android and iOS Expo bundle exports passed.
- [x] Prebuild integration session-security tests passed.
- [x] Earlier authenticated Android login/protected-flow/session-restore/logout journey passed using a cached APK and isolated test OTA channel.
- [x] On current PR #172 head `6f866c4`, authenticated Android E2E obtained GEO pickup/destination suggestions in Kampala, displayed a Valhalla road-network quote, opened fare review, selected Wallet-certified Cash, confirmed the ride request and reached the public request-reference screen.
- [x] Server evidence from that same run proves the signed-in Rider's RideRequest persisted in PostgreSQL with the exact selected quote route identity; no Booking was created before Driver acceptance; Cash created a pending Wallet invoice only, with no Wallet transaction.
- [x] Logout evidence confirms server session, device session, Redis mobile session and exact access token were revoked.

**Limit of this proof:** This proves the Native Rider quote-to-request flow, not a Driver-accepted Booking journey or all negative scenarios. The workflow reused a cached native-fingerprint APK; no fresh Gradle/APK build was performed. Its JavaScript bundle was sent only to an isolated E2E channel; public User Preview OTA publication and new APK build steps were skipped. The Android compatibility matrix was skipped. This does not prove website, Driver PWA, Native Driver or production readiness.

### 6.3 Reconciled Native Rider integration and remaining proof

- [x] Prepare a separate Native Rider alignment branch from the canonical Native User baseline and port reviewed backend GEO/transport changes without importing the Native User branch's unrelated history.
- [x] Review/reconcile the four overlapping files: `AGENTS_BRANCH_RULES.md`, `HANDOVER.md`, `app/auth/mobile_api.py` and `app/geo/routes.py`; retain Native-only tile proxy and paid-ticket purchase behavior.
- [x] Confirm the PR #172 merge revision contains GEO road routing, service-area checks, signed quote v3, route snapshot persistence and assigned-Driver route APIs.
- [x] Run backend/client checks against the same PR merge revision; mobile E2E explicitly checks out the PR merge revision rather than only the head SHA.
- [/] Authenticated Android journey passed on code head `6f866c4`; latest rerun after `877b206` is in progress in [Mobile workspace #46373685398](https://github.com/twikirize/afcon360/actions/runs/46373685398).
- [x] Backend proof confirms the persisted RideRequest uses the exact quoted route identity; request-first flow creates no Booking before Driver acceptance; Cash generates a pending invoice only and no Wallet transaction.
- [ ] Exercise pickup/destination edits after quote load on-device and verify stale route/quote is cleared and fresh server validation is required.
- [ ] Exercise unsupported service-area and routing-provider failure states in the Native Rider UI; backend failure tests alone do not close this.
- [ ] Exercise map-tile failure in the Native Rider app and confirm it does not invalidate fare facts or draw a fabricated route.
- [x] Current workspace run passed User TypeScript and Android/iOS bundle exports; these are bundle checks, not iOS device/simulator proof.
- [ ] Review the skipped Android compatibility matrix and decide whether additional Android-version coverage is required before release.
- [ ] Obtain owner approval before PR #172 merge or any User Preview/production OTA publication.

**Current evidence:** [Mobile workspace / authenticated Android E2E #46363590627](https://github.com/twikirize/afcon360/actions/runs/46363590627). The APK was reused from cache; public Preview OTA and fresh APK build steps were skipped.

### 6.4 Branch topology and integration status

The canonical Native User branch remains at `a715b8881dfb093b31f53d165984df47a1752a0c`; backend `main` remains at `d0a1f76b59bb4aa191a72e5f6c82b764b4b1859e`. Their historical divergence is 445 Native User commits ahead / 15 backend-main commits ahead from common base `2f6f05d6e5c80c7a172ec90232bdc120b97fca11`.

That history is not being merged directly. PR #172 is a separate Native User-targeted integration branch carrying reviewed backend-main GEO/transport changes as normal commits and reconciling the four overlapping paths. Current head `6f866c4b0b18cdd5e10e2a2b1908ac0e09d75efa` compares 37 commits ahead / 0 behind the target. It remains open, draft, mergeable and unmerged.

**Important:** Passing CI proves the proposed branch and PR merge revision only. It does not move backend `main` or the protected Native User target. PR #172 still requires owner review and explicit merge approval. PR #169 remains review-only/non-mergeable by design; PR #170 remains a separate Native Driver workstream.

---

## 7. Driver PWA / web dashboard checklist

**Current workstream:** Draft [PR #168](https://github.com/twikirize/afcon360/pull/168), head `7e8235b311e0e4b5ed96dd2a783e68fbfec5b686`. It adds accepted passenger-route and separate Driver-to-pickup route/ETA panels using the existing Leaflet/GeoMap renderer. PWA route-panel contract and PostgreSQL route/API regressions passed; no live browser journey has been recorded.

### 7.1 Offer summary — partial implementation already present

- [x] `OfferService.enrich_offer()` includes road distance, distance basis, estimated passenger-trip duration, route duration seconds, and route provider when those facts are available on the booking.
- [x] Driver PWA offer summary displays road-route distance and approximate driving minutes when the booking has road-network facts.
- [x] Offer UI labels the road-route fare/distance context.
- [x] Existing comments distinguish full passenger-trip driving duration from live driver pickup ETA.
- [x] Driver offer API contract verifies enriched passenger road distance, basis, duration/provider and route-identity fields on the current backend regression — [run #46363590639](https://github.com/twikirize/afcon360/actions/runs/46363590639).
- [ ] Verify the live PWA browser consumes and renders those fields for an actual road-based booking.
- [ ] Verify the PWA renders sensible behavior for older bookings that lack road-route facts; do not mislabel missing data as road distance.
- [ ] Verify a driver cannot accept an offer using stale or altered client-side fare/distance facts.

**Source files:** `app/transport/services/offer_service.py`, `templates/transport/driver/driver_dashboard.html`.

### 7.2 Active trip — outstanding

- [x] Active Trip focus card currently displays an estimated distance field.
- [/] PR #168 implements a separate passenger-route panel with road-distance/duration context; browser rendering evidence remains open.
- [/] PR #168 implements explicit unavailable/legacy route handling rather than fabricating a route; browser failure-state proof remains open.
- [/] PR #168 adds the active-trip route panel using the authorized route snapshot API; backend assignment tests pass, but browser E2E remains open.
- [ ] Prove phase transitions across Driver-to-pickup and passenger pickup-to-destination route views in a live browser journey.
- [/] A distinct Driver-to-pickup route/ETA panel is implemented; live refresh and stale-location behavior in browser remain unproven.
- [/] Explicit route/provider/map error states are implemented; browser network/tile-failure evidence remains open.
- [x] Backend route access is assignment-authorized; session and bearer authorization tests passed on PG15/18 — [run #46363590639](https://github.com/twikirize/afcon360/actions/runs/46363590639).

### 7.3 Driver map distinction

- [x] Existing `static/js/modules/transport/driver-dashboard-map.js` is a driver-location/demand map, not a passenger active-trip navigation map.
- [x] Demand map is recorded separately and is not used as proof of active-trip route support.
- [/] PR #168 adds a separate assignment-authorized active-trip route workspace; browser E2E remains open.

---

## 8. Native Driver APK checklist

**Current workstream:** Draft [PR #170](https://github.com/twikirize/afcon360/pull/170), head `5b899d9ccd7d6cb5cb30853453dbafb0dbd5f64a`. It adds accepted passenger-route and separate pre-pickup route/ETA panels, foreground location refresh, and WebView top-level navigation restrictions. Route contract, TypeScript and Android JavaScript bundle/export passed. No Native Driver APK build/install or authenticated assigned-trip device journey is evidenced.

**Baseline finding:** The reviewed native Driver app does not yet display road-route facts or route geometry. This work is separate from PR #165, which concerns the native User/Rider app.

### 8.1 Offers

- [ ] Extend the native Driver offer type to include road distance, distance basis, passenger-trip estimated duration, and route provider where available.
- [ ] Confirm `/api/mobile/v1/driver/offers` returns the server-enriched offer facts on the current backend.
- [ ] Render the passenger trip road distance and estimated duration in the native offer UI.
- [ ] Clearly distinguish passenger trip distance/duration from the driver's distance/ETA to pickup.
- [ ] Ensure missing legacy route facts show a neutral “route estimate unavailable” state rather than a straight-line estimate.
- [ ] Ensure offer state changes, expiry, and acceptance do not leave stale route facts on screen.

### 8.2 Active trips

- [/] PR #172 adds authorized session/bearer passenger-route and pickup-route APIs; PR #170 consumes these endpoint contracts, but the two PRs are not yet integrated on one merged target.
- [/] PR #170 adds a passenger route view and separate pre-pickup Driver-to-pickup route/ETA panel; authenticated device proof remains open.
- [/] Native UI distinguishes passenger-trip road facts from pickup ETA in its route panel contract; device proof remains open.
- [/] Pickup ETA uses a GEO road route from the assigned Driver's server-recorded location; PG tests enforce the 300-second freshness boundary.
- [ ] Complete native UI proof for missing/corrupt snapshots, tile/network failure, revoked assignment, cancellation and trip completion.
- [x] Backend route APIs restrict access to the assigned Driver; native bearer/session authorization contracts passed on PG15/18 — [run #46363590639](https://github.com/twikirize/afcon360/actions/runs/46363590639).

### 8.3 Native implementation / build impact

- [x] Existing `mobile/apps/driver` workspace dependencies and User WebView conventions were inspected.
- [x] WebView/Leaflet was selected; User already uses `react-native-webview@14.0.1`, and the Driver map restricts top-level navigation.
- [ ] If a native dependency or native configuration changes, update the correct build profile and verify the resulting APK; a JavaScript bundle check alone is insufficient.
- [x] Native Driver route contract, TypeScript check and Android JavaScript bundle/export passed — [workflow #46285627704](https://github.com/twikirize/afcon360/actions/runs/46285627704).
- [ ] Build/install the Native Driver APK and run an authenticated assigned-trip journey against the integrated backend/API revision.
- [ ] Add iOS checks if/when the Driver iOS target is supported and part of the release scope.

### 8.4 Known reviewed baseline details

- Native Driver home: `mobile/apps/driver/app/(tabs)/index.tsx` fetches driver profile, offers, and active trips, but its offer model/UI omits road distance, basis, duration, and provider.
- Native Driver trips: `mobile/apps/driver/app/(tabs)/trips.tsx` shows pickup/dropoff and trip state but no road-route information or route map.
- Driver mobile API: `app/auth/mobile_api.py` proxies `/api/mobile/v1/driver/offers` to the shared offer resource. The active-trip response currently does not include passenger road distance, basis, duration, provider, or route geometry.
- Native Driver location permissions reviewed are foreground-only; the driver can request/publish location. Background tracking was not established by the review and should not be assumed.

---

## 9. Routing provider and production readiness checklist

**Important distinction:** CI and isolated Android E2E prove that the test environment can obtain a Valhalla route and that route failures are handled safely. They do not prove production endpoint configuration, provider health or active service-area policy.

### CI / integration behavior proven

- [x] Current Native Rider merge-revision E2E obtained a Valhalla road-network quote with provider identity — [run #46363590627](https://github.com/twikirize/afcon360/actions/runs/46363590627).
- [x] PG15/18 tests prove unavailable/provider-exception and malformed route results do not produce fabricated route measurements or Haversine fare fallback — [run #46363590639](https://github.com/twikirize/afcon360/actions/runs/46363590639).
- [x] Route/quote/service-area suite passed 476 tests on PostgreSQL 15 and 476 tests on PostgreSQL 18.

### Production/runtime proof still open

- [ ] Identify the actual routing provider and endpoint configured for each production runtime serving Transport requests.
- [ ] Confirm secure production configuration, including `GEO_VALHALLA_ENABLED=true` and `GEO_VALHALLA_URL=...` where Valhalla is intended; verify secrets remain outside source/logs.
- [ ] Confirm provider health from every relevant production runtime/network location (web, mobile API/backend and any worker that performs routing).
- [ ] Confirm production timeout, retry, connection-failure and bounded-response behavior; add a dedicated provider-timeout test if not already covered.
- [ ] Confirm provider health monitoring, alerts, sanitized operational logs and incident response.
- [ ] Confirm the live owner-managed service-area policy, polygons, operating areas and provider readiness before opening rides.
- [ ] Record production proof (timestamp, environment, provider health, sanitized response evidence and approval).

**No production configuration has been inspected or changed as part of this reconciliation. Do not assume road routing or service-area enforcement is enabled in production.**

## 10. End-to-end scenario test matrix

Use these scenarios as the shared test suite across clients. Record which client(s) each test covers. A scenario is not globally complete until every applicable client is checked.

| ID | Scenario | Expected result | Rider web | User APK | Driver PWA | Driver APK | Backend/API |
|---|---|---|---|---|---|---|---|
| S01 | Normal supported-area ride | Road distance, passenger-trip duration, route geometry, fare, and provider are consistent | [ ] | [/] | [ ] | [ ] | [x] |
| S02 | Route is materially longer than straight line | Fare/UI use road distance, not Haversine | [ ] | [ ] | [ ] | [ ] | [ ] |
| S03 | Routing provider unavailable | Clear failure; no straight-line fare/navigation fallback | [ ] | [ ] | [ ] | [ ] | [x] |
| S04 | Provider returns malformed geometry or invalid metrics | Response rejected; no misleading route or quote | [ ] | [ ] | [ ] | [ ] | [x] |
| S05 | Rider changes pickup or destination after route loads | Old geometry and old quote are cleared; new server validation required | [ ] | [ ] | N/A | N/A | [ ] |
| S06 | Quote expires or client tampers with route/fare facts | Server rejects invalid quote/claims; client cannot set fare distance | [ ] | [ ] | [ ] | [ ] | [x] |
| S07 | Pickup/destination outside configured service area | Server rejects request/commitment with clear reason | [ ] | [ ] | [ ] | [ ] | [x] |
| S08 | Service-area policy changes between search and commitment | Server rechecks current policy and rejects if now unsupported | [ ] | [ ] | [ ] | [ ] | [ ] |
| S09 | Driver matching with nearby/far-away drivers | Straight-line proximity remains a matching signal; valid area/location rules apply | N/A | N/A | [ ] | [ ] | [x] |
| S10 | Driver receives a road-based offer | Passenger trip road distance/duration/basis are correct and clearly labelled | N/A | N/A | [ ] | [ ] | [x] |
| S11 | Driver approaches pickup | Driver-to-pickup ETA is separate and refreshes; it is not passenger trip duration | N/A | N/A | [ ] | [ ] | [x] |
| S12 | Driver starts passenger trip | Driver sees the accepted passenger route snapshot or its verified equivalent | N/A | N/A | [ ] | [ ] | [x] |
| S13 | Map tiles/network fail while route facts are valid | Route/fare facts remain accurate; UI does not invent a straight line | [ ] | [ ] | [ ] | [ ] | [ ] |
| S14 | Trip completes | Quoted road estimate remains distinct from actual travelled distance; actual km only shown if separately measured | [ ] | [ ] | [ ] | [ ] | [ ] |
| S15 | Cross-client parity | Same accepted quote facts and route identity are represented consistently across Rider and assigned Driver clients | [ ] | [ ] | [ ] | [ ] | [ ] |

**Scenario evidence format:** Test ID, client/platform, environment, backend SHA, app/client SHA, test command or E2E run URL, expected result, actual result, log/screenshot reference, and date.

---

## 11. CI and release verification checklist

- [x] Mobile workspace workflow checks out the PR merge revision for E2E rather than testing only `head.sha`; current evidence is [run #46363590627](https://github.com/twikirize/afcon360/actions/runs/46363590627).
- [x] Focused route/quote/booking/service-area regression passed: 476 passed / 0 failed on PostgreSQL 15 and 476 passed / 0 failed on PostgreSQL 18 — [run #46363590639](https://github.com/twikirize/afcon360/actions/runs/46363590639).
- [x] Focused Rider website frontend/API route-preview contracts ran in the selected regression suite; this is not a browser-driven website journey.
- [x] Native auth/bearer/session/row-lock jobs passed — [run #46363590621](https://github.com/twikirize/afcon360/actions/runs/46363590621).
- [x] User TypeScript, Android/iOS bundle exports, mobile GEO route contracts and offline/session checks passed — [Mobile workspace #46363590627](https://github.com/twikirize/afcon360/actions/runs/46363590627).
- [/] Authenticated Native Rider Android journey and server persistence assertions passed on prior code head `6f866c4` — [run #46363590627](https://github.com/twikirize/afcon360/actions/runs/46363590627); latest Rider source change `877b206` is being retested in [run #46373685398](https://github.com/twikirize/afcon360/actions/runs/46373685398).
- [x] Driver PWA route-panel contract and PostgreSQL route/API regression passed in PR #168 — [contract #46302283268](https://github.com/twikirize/afcon360/actions/runs/46302283268), [PostgreSQL #46302283324](https://github.com/twikirize/afcon360/actions/runs/46302283324). Browser E2E remains open.
- [x] Native Driver route contract, TypeScript and Android JavaScript bundle/export passed — [workflow #46285627704](https://github.com/twikirize/afcon360/actions/runs/46285627704). APK build/install and assigned-trip journey remain open.
- [x] Workflow syntax validation passed — [run #46363590640](https://github.com/twikirize/afcon360/actions/runs/46363590640).
- [x] Redis-backed sessions, cross-instance Socket.IO fan-out and Celery broker smoke checks passed on both PostgreSQL matrix jobs.
- [ ] Build/install a Native Driver APK and run an authenticated assigned-trip journey against the integrated backend/API revision.
- [ ] Run iOS simulator/device proof if required by the supported release target; User iOS bundle export alone is not a device test.
- [ ] Run Rider website and Driver PWA browser journeys, including service-area, stale-selection, provider and map/tile failure cases.
- [ ] Review skipped Android compatibility coverage and decide whether extra Android-version proof is required before release.
- [x] Record exact tested PR head and current workflow URLs in the Evidence register.

**APK/OTA qualification:** Current User Android E2E reused a fingerprint-matched cached APK. Fresh APK build steps and public User Preview OTA publication were skipped. Only the isolated E2E JavaScript update step ran; it is not a public release.

## 12. Recommended implementation order and current status

1. [x] **Prepare isolated Native Rider/backend integration branch.** PR #172 targets the canonical Native User branch and carries reviewed backend work without importing unrelated Native User history into backend `main`.
2. [/] **Prove Native Rider quote journey on latest source.** The journey passed on `6f866c4`; re-run after the `877b206` service-area/error-handling change is currently in progress.
3. [x] **Implement/test route snapshot integrity.** Quote v3, bounded geometry/hash, Booking/RideRequest persistence and request conversion passed PostgreSQL regression tests.
4. [x] **Implement/test assignment-authorized Driver route APIs.** Shared session/bearer service, assignment isolation, invalid snapshots, stale location and separate pickup ETA contracts passed backend tests.
5. [/] **Complete Driver PWA offer and active-trip experience.** PR #168 presentation and route-panel contracts are present; browser-driven journey remains.
6. [/] **Complete Native Driver route experience.** PR #170 route/ETA UI, contract, TypeScript and Android JS export pass; Native Driver offer facts, APK build/install and authenticated assigned-trip journey remain.
7. [/] **Prove distinct Driver-to-pickup ETA refresh.** API/freshness behavior passes; PWA and Native Driver live client refresh proof remains.
8. [ ] **Verify production service-area policy and routing provider.** No production configuration or runtime inspection was performed.
9. [ ] **Run/close cross-client scenarios S01–S15 and gates G1–G6.** Website and Driver browser/device journeys remain open.
10. [ ] **Only after explicit approval, merge/release/deploy.** No merge, production config change, deployment, public OTA or APK publication is implied by this register update.

## 13. Closure gates

All six gates must be satisfied before calling the Rider–Driver road-route experience complete.

### Gate G1 — Shared backend / fare integrity

- [x] GEO road-route service is the server authority for passenger fare distance and duration in the integrated PR #172 path.
- [x] Quote is signed, validated and consumed without trusting client metrics; tampered-token and malformed-snapshot tests pass.
- [x] Route identity/geometry is preserved through quote, RideRequest/Booking persistence and request conversion; current Android E2E verified exact identity on persisted RideRequest.
- [x] Provider failure is fail-closed; tests cover unresolved/malformed results and ride-options issues no Haversine fare fallback.
- [x] Matching proximity remains separately straight-line and is covered by matching tests, including ordering, stale/invalid location exclusion and service-area filtering.

**Gate status:** `[/]` All five implementation/test checks are evidenced on current draft PR #172. Backend review and merge into the canonical release path remain required before production acceptance.

### Gate G2 — Rider website

- [ ] Website shows the road route, road distance and passenger-trip duration associated with the current fare quote in a browser-driven journey.
- [ ] Route/quote invalidation, service-area and routing-failure states pass in browser.
- [ ] End-to-end screenshots/evidence are recorded.

**Gate status:** `[ ]` Backend/frontend contracts pass, but browser acceptance is not yet proven.

### Gate G3 — Native User / Rider APK

- [x] Native Rider integration branch includes current GEO/backend route implementation and the PR merge revision is what the E2E workflow tests.
- [/] Native road-route quote → fare review → Cash selection → RideRequest confirmation passed on `6f866c4`; rerun after `877b206` is required and in progress.
- [ ] Native failure, changed-pickup/stale-selection, unsupported-area, provider-failure and map-tile-failure scenarios pass on-device.
- [ ] Fresh APK/native compatibility requirements and owner release approval are satisfied; current E2E reused a cached APK and skipped Android compatibility matrix.

**Gate status:** `[/]` Primary authenticated quote-to-request journey is proven. Negative/stale-state cases, fresh build/compatibility decision and owner approval remain.

### Gate G4 — Driver PWA

- [/] Offer API provides passenger-trip road distance/duration/provider/route identity and backend offer regression passes; live PWA browser rendering remains open.
- [/] Active-trip passenger route panel and authorized route API are implemented; contract/API checks pass, browser E2E remains open.
- [/] Separate Driver-to-pickup route/ETA is implemented and freshness tests pass; live browser refresh remains open.
- [x] Backend route access is assignment-authorized for authenticated Driver; session/bearer authorization tests pass.

**Gate status:** `[/]` Implementation and API/contract checks exist in draft PRs #167/#168/#172. Browser E2E, live provider behavior and phase-transition proof remain.

### Gate G5 — Native Driver APK

- [ ] Native Driver offer model/UI shows the expected passenger-trip road facts; this work is not yet complete.
- [/] Passenger-route and separate pickup-ETA panels are implemented in PR #170; static route contract, TypeScript and Android JS export pass, but no Driver APK/device journey is proven.
- [/] Pickup ETA has a separate API contract and freshness enforcement; live on-device refresh remains open.
- [ ] Native APK build/install, route rendering, assignment/revocation, map failure and authenticated assigned-trip E2E pass.

**Gate status:** `[/]` UI work and static validation exist. Native runtime/device acceptance is outstanding.

### Gate G6 — Production/runtime proof

- [ ] Routing provider is enabled/configured and healthy in the target production runtime.
- [ ] Service-area policy is active and correct for the intended operating area.
- [ ] Production route success and safe failure are proven.
- [ ] Monitoring, logs and operational response are adequate.
- [ ] Release is approved and evidence is recorded.

**Gate status:** `[ ]` Not inspected or proven. CI/isolated Valhalla evidence does not satisfy production gate.

## 14. Evidence register

Add a row whenever a meaningful implementation or test is completed. Do not leave the evidence as “passed” without a link, SHA, or reproducible command.

| Date | Item / scenario | Client / layer | Commit SHA / PR | Test command or workflow URL | Result | Evidence / notes |
|---|---|---|---|---|---|---|
| 2026-11-29 | Baseline code and architecture review | Shared backend + all four clients | `main` `d0a1f76b59bb4aa191a72e5f6c82b764b4b1859e` | Review record summarized into this register | Reviewed | Rider backend road routing exists; geometry-to-Driver continuity, Driver client parity, and production runtime proof remain |
| 2026-11-29 | Native Rider implementation | User APK | PR #165 merged at `a715b8881dfb093b31f53d165984df47a1752a0c` | [PR #165](https://github.com/twikirize/afcon360/pull/165) | Merged / journey proof open | Rider route UI and static contract checks were merged; current native branch still lacks backend road-distance/service-area files until the 15-commit backend alignment is resolved |
| 2026-11-29 | Workflow validation #72 | Mobile CI | Run `46231855073` | `https://github.com/twikirize/afcon360/actions/runs/46231855073` | Passed | Workflow validation |
| 2026-11-29 | Main workflow #856 | Mobile CI / authenticated User journey | Run `46231855076` | `https://github.com/twikirize/afcon360/actions/runs/46231855076` | Passed with stated scope | Does not prove full road-route ride journey; Android native compatibility matrix skipped |
| 2026-11-29 | PR #160 service-area enforcement | Backend | Merged at `414ca37cbb27fd8dbeca7e5b472f72d94c479220` | [PR #160](https://github.com/twikirize/afcon360/pull/160) | Merged | Owner-managed service-area code and ride geofence enforcement are on backend `main`; live production policy remains unverified |
| 2026-11-29 | PR #161 road-distance fare and booking integration | Backend | Merged at `05d65a76719d72da8f587504f7dff5049762693b` | [PR #161](https://github.com/twikirize/afcon360/pull/161) | Merged | GEO road measurements used for fare quotes/bookings; does not close route-geometry snapshot or Driver API gaps |
| 2026-11-29 | PR #166 document merge | Backend | Merged at `d0a1f76b59bb4aa191a72e5f6c82b764b4b1859e` | [PR #166](https://github.com/twikirize/afcon360/pull/166) | Merged | Closure register and implementation handoff are on backend `main` |
| 2026-11-29 | PR #163 Native Rider E2E workflow alignment | Native User branch | Merged at `a8aa1fb32ebe74879861ed4b1ad6cc9714884509` | [PR #163](https://github.com/twikirize/afcon360/pull/163) | Merged | E2E workflow corrected to use PR merge revision; current backend alignment still needs proof |
| 2026-11-29 | PR #164 Native Rider integration | Native User branch | Merged at `64be41041dd4097f0bdc4850eb6cac477ae8681f` | [PR #164](https://github.com/twikirize/afcon360/pull/164) | Merged | Native integration changes are present on the Native User branch |
| 2026-11-29 | PR #161 selected CI evidence | Backend regression | Merge SHA `05d65a76719d72da8f587504f7dff5049762693b` | [PostgreSQL regression run](https://github.com/twikirize/afcon360/actions/runs/46161594122) | Passed, limited scope | PostgreSQL 15/18 row-lock regression and PostgreSQL 15 native login/registration API contract jobs succeeded; this was not the complete road-route E2E suite |
| 2026-11-29 | Current Native User checks | Native User APK / CI | Head `a715b8881dfb093b31f53d165984df47a1752a0c` | [Workflow run](https://github.com/twikirize/afcon360/actions/runs/46264207241) | Passed, limited scope | Expo dependency/TypeScript, pre-build backend/session-security, and APK login/protected journey/restore/logout jobs succeeded; authenticated-journey/Metro qualification jobs and OTA publication were skipped |
| 2026-11-29 | Current backend main analysis | Backend CI | Head `d0a1f76b59bb4aa191a72e5f6c82b764b4b1859e` | [CodeQL run](https://github.com/twikirize/afcon360/actions/runs/46269774398) | Passed, static analysis only | Python, JavaScript/TypeScript and Actions analysis succeeded; this is not a transport E2E test |
| 2026-11-29 | PR #167 quote-bound passenger route, authorized Driver routes and separate pickup ETA | Backend | Latest draft head `b14baf97e4a94eaa0d4655edf48284354aa715ce` | [Draft PR #167](https://github.com/twikirize/afcon360/pull/167); [current Transport PostgreSQL #46278603045](https://github.com/twikirize/afcon360/actions/runs/46278603045); [current Native auth #46278603044](https://github.com/twikirize/afcon360/actions/runs/46278603044); [previous tested run #46277416117](https://github.com/twikirize/afcon360/actions/runs/46277416117) | Current CI in progress; previous tested head 473 passed / 2 baseline failures on PG15/18 and native auth passed | Quote-v3 route geometry identity, Booking/RideRequest persistence, assigned Driver passenger-route API, and separate pre-pickup road ETA API. New route-specific SQLAlchemy, malformed GPS and invalid geometry tests passed on previous tested head. The only prior transport failures were baseline mismatches: `pickup_schedule` omitted from test allowlist and `Fare estimate:` expected while current copy is `Rider fare estimate:`. Current runs include latest documentation/register changes; PR remains draft/unmerged.
| 2026-11-29 | PR #168 Driver PWA accepted passenger route and pickup ETA panels | Driver PWA | Head `28124d4123a8db6d10c4b1985aae6a3e1fb9fead` | [Draft PR #168](https://github.com/twikirize/afcon360/pull/168); [PWA route contract #9841](https://github.com/twikirize/afcon360/actions/runs/46274519731); [PostgreSQL 15/18 #987](https://github.com/twikirize/afcon360/actions/runs/46274519727); [CodeQL #168](https://github.com/twikirize/afcon360/actions/runs/46274513805) | Passed, limited contract/regression scope | Both passenger pickup-to-destination route and Driver-to-pickup route/ETA panels use existing Leaflet/GeoMap; no new mapping dependency. PWA Node contract, PostgreSQL 15/18 request-lifecycle regression and CodeQL passed. Browser-driven journey against a running app and live routing provider remains open |
| 2026-11-29 | PR #167 latest backend regression and native auth checks | Backend / PostgreSQL 15 & 18 + native bearer API | Head `71f3c13f2254037de1a7cffb72a600c8c7e74840` | [Transport PostgreSQL run #46276197473](https://github.com/twikirize/afcon360/actions/runs/46276197473); [Native auth run #46276197483](https://github.com/twikirize/afcon360/actions/runs/46276197483); [draft PR #167](https://github.com/twikirize/afcon360/pull/167) | 473 passed / 2 baseline failures on both PG15 and PG18; native auth passed | New Driver-route tests, including fresh-location, malformed stored GPS, invalid provider geometry, and SQLAlchemy status-filter assertion, passed. The only remaining PostgreSQL failures are the pre-existing `pickup_schedule` response allowlist mismatch and `Fare estimate:` vs current `Rider fare estimate:` copy mismatch. Neither was changed as a drive-by fix. PR remains draft/unmerged. |
| 2026-11-29 | Native Rider road-route UI/backend contract inspection | Native User APK + backend PR #167 | Native branch `a715b8881dfb093b31f53d165984df47a1752a0c`; backend PR #167 head `71f3c13f2254037de1a7cffb72a600c8c7e74840` | Source inspection: `mobile/apps/user/src/components/ride/RideScreen.tsx`, `RideChoose.tsx`, `RideConfirm.tsx`, `MapProvider.tsx`; [draft PR #167](https://github.com/twikirize/afcon360/pull/167) | Contract fields align; runtime proof open | Rider UI requires `distance_basis=road_network`, finite distance/duration, valid route geometry; draws provider polyline; displays distance/duration; submits selected `quote_token` and confirmed fare amount. Backend PR #167 returns the expected fields plus route identity. This is source inspection only; no native device or authenticated ride journey was run in this session. |
| 2026-11-29 | Native User/backend alignment review | Native User integration staging | Staging branch `chore/native-user-backend-main-alignment-20261129`, latest known commit `e66f32917b4a6bc52ee36ab0e8a797278578b129`; [draft PR #169](https://github.com/twikirize/afcon360/pull/169) | Four-file source reconciliation and invariant checks | Partially reconciled; GitHub reports non-mergeable | Staging keeps backend-main GEO/service-area behavior and mobile auth/quote contract while preserving native-only `/geo/api/tiles/...` and paid-ticket purchase route; it also contains the Native Driver route panel work now isolated for review in PR #170. The original Native User integration branch is unchanged. PR #169 remains draft/non-mergeable; no merge or integrated backend/native CI proof. |
| 2026-11-29 | PR #168 Driver PWA route panels | Driver PWA | Head `28124d4123a8db6d10c4b1985aae6a3e1fb9fead` | [PWA route contract #46274519731](https://github.com/twikirize/afcon360/actions/runs/46274519731); [PostgreSQL 15/18 #46274519727](https://github.com/twikirize/afcon360/actions/runs/46274519727); [draft PR #168](https://github.com/twikirize/afcon360/pull/168) | Passed, limited scope | Session endpoints are rendered separately for accepted passenger route and driver-to-pickup route/ETA. Node route contract and PostgreSQL lifecycle regression passed. Browser-driven journey and live provider test remain open. |
| 2026-11-29 | PR #170 Native Driver road-route panel | Native Driver app | Tested head `4c9746d5bec6db85e2afb40cfc1860c642a4a814` | [Draft PR #170](https://github.com/twikirize/afcon360/pull/170); [Native Driver workflow #46278457274](https://github.com/twikirize/afcon360/actions/runs/46278457274) | Passed: contract, TypeScript and Android JS bundle | Trips screen renders accepted passenger geometry and separate pre-pickup Driver road ETA; foreground location refresh is explicit. No APK or OTA was produced; authenticated device E2E remains open. |
| 2026-11-30 | PR #172 transport route/quote regression on current head | Backend/API + PostgreSQL 15/18 | Head `6f866c4b0b18cdd5e10e2a2b1908ac0e09d75efa` | [Run #46363590639](https://github.com/twikirize/afcon360/actions/runs/46363590639) | **476 passed / 0 failed on PG15 and 476 passed / 0 failed on PG18** | Quote-v3 snapshot/hash, Booking/RideRequest paths, tamper handling, Driver offer projection, assignment authorization, pickup ETA freshness, GEO/service-area and Rider frontend contracts. Redis session, Socket.IO cross-instance and Celery broker smoke checks passed. |
| 2026-11-30 | PR #172 native auth and row-lock regression | Native auth / PostgreSQL | Head `6f866c4b0b18cdd5e10e2a2b1908ac0e09d75efa` | [Run #46363590621](https://github.com/twikirize/afcon360/actions/runs/46363590621) | Passed | 163 native auth tests; focused bearer lifecycle 1 passed / 26 deselected; row-lock checks passed, including 12 on PostgreSQL 15 and 12 on PostgreSQL 18. |
| 2026-11-30 | PR #172 authenticated Native Rider quote-to-request Android journey | Native User APK + matching PR merge-revision API | Head `6f866c4b0b18cdd5e10e2a2b1908ac0e09d75efa` | [Mobile workspace / E2E #46363590627](https://github.com/twikirize/afcon360/actions/runs/46363590627); evidence artifact `afcon360-user-android-e2e-evidence` ID `15352678820` | **Passed** | UI reached Valhalla road quote → fare review → Cash → request confirmation → public request reference. Backend proved RideRequest persisted with exact quote route identity, no Booking before Driver acceptance, pending Cash invoice only/no Wallet transaction, and session/device/Redis revocation on logout. Cached APK reused; no fresh APK build or public Preview OTA. |
| 2026-11-30 | PR #172 mobile workflow validation | GitHub Actions | Head `6f866c4b0b18cdd5e10e2a2b1908ac0e09d75efa` | [Run #46363590640](https://github.com/twikirize/afcon360/actions/runs/46363590640) | Passed | Mobile workflow syntax and job graph validated. |
| 2026-11-30 | Driver PWA route-panel contract and PostgreSQL regression | Driver PWA | Head `7e8235b311e0e4b5ed96dd2a783e68fbfec5b686` | [PWA contract #46302283268](https://github.com/twikirize/afcon360/actions/runs/46302283268); [PostgreSQL #46302283324](https://github.com/twikirize/afcon360/actions/runs/46302283324); [PR #168](https://github.com/twikirize/afcon360/pull/168) | Passed, limited contract/regression scope | Passenger route and separate pickup ETA panels use existing Leaflet/GeoMap; browser-driven journey remains open. |
| 2026-11-30 | Native Driver route UI contract/typecheck/Android JS bundle | Native Driver app | Head `5b899d9ccd7d6cb5cb30853453dbafb0dbd5f64a` | [Native Driver workflow #46285627704](https://github.com/twikirize/afcon360/actions/runs/46285627704); [PR #170](https://github.com/twikirize/afcon360/pull/170) | Passed, limited scope | UI contract, TypeScript and Android JS export passed. No Gradle APK build/install or authenticated assigned-trip device test. |

---

## 15. Current blockers and decisions

Keep blockers open until the listed client/runtime acceptance proof exists.

| ID | Blocker / decision | Impact | Resolution required | Status |
|---|---|---|---|---|
| B01 | Native User and backend `main` retain divergent histories (445 Native User commits / 15 backend-main commits from common base `2f6f05d6e5c80c7a172ec90232bdc120b97fca11`); do not directly merge histories | Direct history merge risks importing unrelated native-only commits into backend `main` | Resolved implementation strategy: dedicated PR #172 branches from Native User target and ports reviewed backend changes as normal commits. Current head `6f866c4...` is 37 ahead / 0 behind its Native User base. PR #169 remains review-only. Owner review/merge pending | [/] Integration branch validated; canonical merge pending |
| B02 | Quote geometry/identity continuity was missing from backend main | Driver could not reproduce exact route associated with accepted Rider fare | Quote v3 and bounded route snapshot are implemented/tested in PR #167 and ported to #172; current PG15/18 snapshot, persistence, conversion and Native Rider API tests pass. PRs remain draft/unmerged; retention policy remains open | [/] Code/tests pass; owner review/merge pending |
| B03 | Assignment-authorized Driver route API was missing from backend main | Driver route must not rely on public Rider preview | Shared service and session/native-bearer adapters are implemented in #167 and ported to #172; assignment isolation, corrupt snapshots, fresh/stale location and authorization contracts pass current PG15/18 tests. Driver client journeys remain open | [/] Backend/API tests pass; client E2E pending |
| B04 | Driver PWA live route journey remains unproven | Route panels alone do not prove a working browser journey | PR #168 adds passenger route and separate pickup ETA panels with passing contract/PostgreSQL checks. Complete browser login → offer → accept → active trip → route → pickup ETA journey and error states remain | [/] In progress |
| B05 | Native Driver runtime/device acceptance remains open | Static bundle checks do not prove native map behavior on an installed Driver APK | PR #170 implements route/ETA UI and passes contract, TypeScript and Android JS export. Native Driver offer facts, APK build/install and authenticated assigned-trip device journey remain | [/] In progress |
| B06 | Driver pickup ETA client refresh is not end-to-end proven | Driver may see stale or misleading pickup estimate | Backend uses assigned Driver stored location with 300-second freshness and separate route; API tests pass. PWA/Native Driver live refresh journey remains open | [/] In progress |
| B07 | Production GEO provider endpoint, enabled state and health are unknown | CI Valhalla does not prove production routing is live | Verify production runtime/provider health with explicit owner approval; do not change production config under this register task | [?] Needs production proof |
| B08 | Production owner-managed service-area policy/polygons are unknown | Backend defaults do not prove an active operating geofence | Inspect live policy and test supported/unsupported operating areas with owner approval | [?] Needs production proof |
| B09 | Actual travelled distance is outside current route-estimate implementation | Do not present quote estimate as odometer distance | Product decision required on validated GPS trace/map matching and actual-km reporting | [?] Product decision |
| B10 | Legacy `feat/native-driver-app-integration-20261108` branch is divergent | Direct merge would import unrelated history | Intentionally excluded; Native Driver route work is isolated in PR #170 on selected Native User base | [x] Resolved by workstream selection |
| B11 | Required branch/ruleset protection could not be confirmed by available GitHub metadata | Merge governance requirements may not be enforced as expected | Owner to verify repository branch/ruleset settings before merge; no merge is performed by this work | [?] Needs owner verification |
| B12 | Earlier selected backend tests reported two legacy assertion mismatches | Could create false regression signal on older PR #167 snapshots | Both tests passed on current PR #172 head within the 476-test PG15/18 suite; old mismatches do not reproduce on this tested revision. Reopen only if they recur | [x] Resolved on current tested head |

### Decisions to record

- **Route snapshot format:** Precision-six encoded polyline, 2–4,096 points, maximum 65,536 encoded characters; signed quote v3 with SHA-256 route identity.
- **Snapshot storage / retention approach:** Existing Booking/RideRequest JSONB metadata, no model/schema/migration change. Long-term retention/cleanup period still needs agreement.
- **Driver navigation approach (embedded map vs handoff):** PWA uses existing Leaflet/GeoMap; Native Driver PR #170 uses an embedded Leaflet WebView. Turn-by-turn navigation/handoff remains a product decision.
- **Pickup ETA source and refresh rule:** GEO road route from assigned Driver's latest server-recorded location to pickup; reject location older than 300 seconds. Client refresh cadence/live lifecycle remains unproven.
- **Actual travelled-distance scope (yes/no/later):** Not implemented in this route-estimate scope; product decision required before GPS trace/map matching or actual-km reporting is added.
- **Production route provider and owner:** Valhalla is observed in CI/integrated test only; production endpoint, enabled state, health and accountable owner remain unverified.
- **Release approval reference:** Pending owner review/approval of PRs #167/#168/#170/#172; no merge or release approval is implied by this register update.

## 16. Work log — append an entry after each work session

Use this template for each new session. Keep older entries; this gives us a traceable history of what changed and why.

### Work session template

```text
Date:
Objective:
Branch / PR:
Starting commit SHA:
Files inspected or changed:
Findings:
Changes made:
Tests run:
First failing command (if any):
Test / CI evidence:
Scenarios checked (S01–S15):
Gates affected (G1–G6):
Items checked off in this register:
Outstanding items / blockers:
Next smallest safe action:
Production/merge/OTA action? (must state “No” unless explicitly approved):
```

### Work-session history

#### 2026-11-29 — Current baseline refresh and implementation map

- Refreshed backend `main`: `d0a1f76b59bb4aa191a72e5f6c82b764b4b1859e`; the supplied baseline SHA is still current.
- Refreshed Native User integration: `a715b8881dfb093b31f53d165984df47a1752a0c`; PR #165 is merged, not open.
- Confirmed backend PR #160, #161 and #166 merged; confirmed native PR #163, #164 and #165 merged.
- Compared Native User integration with backend `main`: 445 commits ahead / 15 behind; merge base `2f6f05d6e5c80c7a172ec90232bdc120b97fca11`. Four overlapping paths require manual review: `AGENTS_BRANCH_RULES.md`, `HANDOVER.md`, `app/auth/mobile_api.py`, and `app/geo/routes.py`.
- Confirmed the Native User branch still has the old straight-line ride-options route and lacks `app/transport/services/road_distance_service.py` and `app/geo/service_areas.py`.
- Reviewed the separate Native Driver branch at `0dc9172d87879efaf1f331c7829e1faea3058645`; it is substantially divergent and is retained as a reference only.
- Confirmed current backend path: GEO road route and service-area checks feed ride-options; quote v2 signs route measurements but not geometry; Booking/request metadata preserves measurements but not geometry; offer projection returns passenger-trip road metrics; no assignment-authorized active-trip road-route API exists.
- Confirmed website fare-options code replaces the preliminary route with the exact route geometry from ride-options; signed quote/booking route identity remains the backend continuity gap.
- Confirmed Driver PWA active-trip presentation has no route view; Native Driver active-trip/offer contracts lack route geometry and road metrics.
- Current CI evidence reviewed: PR #161 selected PostgreSQL 15/18 and native login/registration jobs passed; Native User Expo/typecheck, pre-build integration/session-security and APK login/protected-flow tests passed; native authenticated-journey and Metro qualification jobs were skipped; OTA publication was skipped. Backend main CodeQL analysis passed.
- Test commands executed in this audit: none. Attempted `git ls-remote https://github.com/twikirize/afcon360.git refs/heads/main`; the command failed before repository access with `Could not resolve host: github.com`. This is an environment DNS/network blocker, not an application test failure.
- Scenarios S01–S15 newly passed: **none**. All scenario matrix checkboxes remain unchecked; no scenario evidence was generated in this audit.
- Gates G1–G6 newly satisfied: **none**. No closure-gate checkbox was advanced.
- New implementation branch created from backend `main`: `feat/road-route-driver-api-closure-20261129`; this register-only baseline refresh is the first branch commit. No application source changes have been made yet.
- No PR was opened, merged or force-pushed. No production DB/configuration, migration, deployment or OTA action was performed.
- Next smallest safe action: inspect quote payload/metadata size and retention constraints, implement signed route snapshot identity and persistence with focused tests, then add the assigned-driver route service/API.

#### 2026-11-29 — Backend route-continuity and Driver API implementation checkpoint

- Created backend work branch `feat/road-route-driver-api-closure-20261129` from verified `main` `d0a1f76b59bb4aa191a72e5f6c82b764b4b1859e`; latest submitted implementation head at this checkpoint: `2ecc273d382b62c1b615cb2771aca2f6b4740c19`.
- Added quote v3 route snapshot encoding/decoding and route identity digest; ride-options returns canonical quote-bound geometry and identity; Booking-first and RideRequest-first metadata retain the encoded snapshot; request-to-Booking conversion copies the same geometry/identity.
- Driver offer projection includes route identity in addition to existing passenger-trip road distance and estimated trip duration. No Driver-to-pickup ETA is added or conflated with passenger-trip duration.
- Added `DriverRouteService` with assignment-scoped query (authenticated DriverProfile + booking reference + active status + non-deleted row), snapshot integrity validation, and 404/503 fail-closed behavior. Session PWA and bearer native endpoints share the same response/service boundary.
- Added focused tests for v3 quote round-trip, geometry tampering, point/payload bounds, Rider response/quote parity, direct Booking persistence, RideRequest persistence, request conversion, offer identity, assigned-driver query scoping, corrupt/legacy snapshot failures, and mobile/session auth boundaries.
- Updated `docs/transport/nodes/ROAD-DISTANCE-FARE-02-contract.md` to reflect the draft v3 route snapshot and the two Driver endpoints.
- Opened draft [PR #167](https://github.com/twikirize/afcon360/pull/167), targeting backend `main`; 23 files changed. No merge performed.
- Current head checks started: [CodeQL #157](https://github.com/twikirize/afcon360/actions/runs/46272506409), [Transport PostgreSQL #970](https://github.com/twikirize/afcon360/actions/runs/46272509047), [Native auth #314](https://github.com/twikirize/afcon360/actions/runs/46272508987), and [branch boundary #591](https://github.com/twikirize/afcon360/actions/runs/46272509066). At latest inspection they were queued/running; no final conclusion or test pass recorded.
- Local test commands executed: none. The shell Git remote attempt remains blocked by DNS (`Could not resolve host: github.com`); this is not a product test failure.
- S01–S15 remain unpassed; no scenario is checked off. G1–G6 remain unsatisfied; no closure gate is checked off.
- No schema or migration file/model changes, database writes, production configuration updates, deployment, OTA publication, branch rewrite or merge were performed.
- Remaining blockers: observe new CI outcomes and fix the first actual failing command; complete PWA route UI, web Rider integration, native branch alignment, Native Rider E2E, Native Driver APK UI/build validation, separate driver-to-pickup road ETA, production GEO/service-area runtime proof and senior architect review.
- Next smallest safe action: inspect the first completed PR #167 check and its logs; do not alter tests until the original failing command and first error are understood.

#### 2026-11-29 — Driver pickup-route and PWA route panels checkpoint

- Backend PR #167 now contains three distinct route surfaces: (1) signed passenger pickup-to-destination route snapshot in quote v3, (2) authorized assigned-driver passenger route retrieval, and (3) separate driver-to-pickup road route/ETA retrieval.
- Driver-to-pickup uses only the authenticated assigned Driver's latest persisted `DriverProfile.last_location`/`location_updated_at`; `TrackingService.LOCATION_TTL_SECONDS` is 300 seconds. The endpoint is available only in `ASSIGNED` and `DRIVER_EN_ROUTE`, and calls GEO from Driver location to server-stored pickup. It returns `pickup_eta_minutes` and `driver_to_pickup_road_network`; no passenger trip duration or straight-line matching distance is reused.
- Passenger-route retrieval uses canonical `ACTIVE_ASSIGNMENT_STATUSES`, with route identity re-computation and 404 for no active assignment / other Driver; missing/corrupt snapshot fails closed with 503.
- Updated `docs/transport/nodes/ROAD-DISTANCE-FARE-02-contract.md` with both Driver API families and the separate pickup-ETA rules.
- PR #167 latest branch head is `ac0ca8dc2bb5c554c978ca48991ea0f65072fd48`; draft, targets backend `main`, GitHub reports mergeable. Current PostgreSQL 15/18 and native-auth runs are pending/in progress; latest CodeQL and boundary checks are in progress/success as separately recorded by CI.
- Earlier PR #167 test run on head `d3c83257af1e0b41e5c8f8c4f4976153a52fd250`: Transport PostgreSQL 15/18 selected suite reported 465 passed / 3 failed; native auth reported 159 passed / 1 failed. First new failure was missing `pytest` import in the added quote parity test; fixed in a later commit. Two remaining assertions were traced to unchanged baseline code/tests: `pickup_schedule` exists in request response but is omitted from the old allowlist; Driver dashboard copy is `Rider fare estimate:` while old test expects `Fare estimate:`. Those tests and copy were not changed.
- Created PR #168 from `feat/road-distance-web-clients-closure-20261129` to backend `main`; latest head `28124d4123a8db6d10c4b1985aae6a3e1fb9fead`. It adds distinct PWA maps for the accepted passenger trip route and Driver-to-pickup road route/ETA, reusing existing Leaflet/GeoMap. Controller context has `active_trip.booking_reference` and `map_config`; dashboard loads Leaflet and `static/js/geo/geo-map.js` already.
- PR #168 PWA route-contract workflow passed on the corrected head (`node --check` plus the frontend contract); latest broader PostgreSQL workflow remains in progress. Its first run failed on a stale copy assertion that was corrected; no browser journey proof is claimed.
- PR #167 and #168 remain draft and unmerged. PR #168 depends on PR #167's backend route API.
- S01–S15 remain unpassed; G1–G6 remain open. No end-to-end cross-client journey has yet been demonstrated. Native User branch alignment and both Native APK implementations remain pending.
- No schema/model changes or migrations, production DB/configuration changes, deployment, OTA publication, force push or merge performed.
- Next smallest safe action: inspect the first completed latest PR #167 PostgreSQL job; then prepare the controlled native alignment branch only after the 15 backend-only commits and four overlap patches are reviewed.

#### 2026-11-29 — Initial findings consolidated

- Reviewed baseline: `main` at `414ca37cbb27fd8dbeca7e5b472f72d94c479220`.
- Reviewed Rider native PR #165 and CI evidence #72 / #856.
- Confirmed core backend road-route/fare facts exist on current `main`.
- Confirmed straight-line matching proximity is intentional and must not be indiscriminately replaced.
- Identified route-geometry binding/snapshot as the key Rider-to-Driver continuity gap.
- Identified Driver PWA active-trip and native Driver parity gaps.
- Production routing-provider configuration and live service-area policy remain unverified.
- No PR merge, production configuration change, deployment, or OTA publication was performed as part of this review.

---

#### 2026-11-29 — Latest CI, Native Rider contract, and isolated alignment checkpoint

- Latest backend draft PR #167 head: `71f3c13f2254037de1a7cffb72a600c8c7e74840`. Transport PostgreSQL run [#46276197473](https://github.com/twikirize/afcon360/actions/runs/46276197473) completed on PostgreSQL 15 and 18 with 473 passed and 2 failed in each job. The failures are baseline expectation mismatches only: `tests/transport/test_ride_request_create.py` omits existing `pickup_schedule` from its response allowlist; `tests/transport/test_driver_offer_contract.py` expects `Fare estimate:` while current unchanged dashboard copy is `Rider fare estimate:`. No unrelated test or copy changes were made.
- The new route-specific tests passed on that same head, including the repaired SQLAlchemy `IN`-bind assertion and fail-closed handling for malformed persisted Driver GPS and invalid route geometry. Native bearer/session route contract workflow [#46276197483](https://github.com/twikirize/afcon360/actions/runs/46276197483) passed. PR #167 remains draft and unmerged.
- Native Rider source inspection confirms `RideScreen.tsx` calls `/geo/api/service-area/check` and `/api/mobile/v1/transport/ride-options`, rejects anything except `distance_basis=road_network` with finite distance/duration and valid geometry, and submits the selected signed `quote_token` plus confirmed amount. `RideChoose.tsx` and `MapProvider.tsx` display the provider geometry and `/geo/api/tiles/...` map. Backend PR #167 response contains the required fields plus route identity. This is source inspection, not device/browser end-to-end evidence.
- The current Native User branch backend still implements `straight_line_planner` ride-options and lacks `road_distance_service.py` and `geo/service_areas.py`; therefore its checked-in UI contract and server-side behavior do not yet agree on the same branch revision.
- Created isolated staging branch `chore/native-user-backend-main-alignment-20261129` and draft [PR #169](https://github.com/twikirize/afcon360/pull/169) from backend `main` into the staging branch. Reconciled the four overlapping files only on staging: current backend-main archive notices for `AGENTS_BRANCH_RULES.md`/`HANDOVER.md`; backend GEO/service-area routes while retaining native `/api/tiles/...`; backend mobile auth/quote contract and `with_for_update(of=User)` while retaining the native-only bearer-protected paid-ticket purchase route. The Native User integration branch itself was not changed.
- GitHub still reports PR #169 as non-mergeable. The four file reconciliations are not a completed Git merge and have not passed integrated CI. Keep PR #169 draft; refresh mergeability, check all remaining changed paths and run the native/backend suites on one revision before any owner-approved merge.
- PR #168 remains draft at `28124d4123a8db6d10c4b1985aae6a3e1fb9fead`; Driver PWA route contract [#46274519731](https://github.com/twikirize/afcon360/actions/runs/46274519731) and PostgreSQL lifecycle regression [#46274519727](https://github.com/twikirize/afcon360/actions/runs/46274519727) passed. No browser-driven live app or routing-provider journey has been run.
- S01–S15 remain unchecked and G1–G6 remain open. No cross-client ride scenario is marked passed. No production DB/configuration changes, migrations, deployment, OTA publication, force-push, or PR merge were performed.
- Next smallest safe action: establish a genuinely mergeable integrated native staging revision and run the Native User road-route contract plus backend road-route quote/booking tests against that exact revision; then proceed to Native Driver client work and live/runtime proof.

---

#### 2026-11-29 — Native Driver road-route UI and focused CI

- Added `mobile/apps/driver/src/map/DriverTripRoutePanel.tsx` and mounted it from `mobile/apps/driver/app/(tabs)/trips.tsx` on branch `feat/native-driver-road-route-ui-20261129`.
- The passenger route is fetched by booking reference from the authenticated `/api/mobile/v1/driver/trips/<booking_reference>/route` endpoint and validated as `distance_basis=road_network`, including finite distance/duration, bounded coordinate geometry and a 64-character SHA-256 route identity. Only server-provided geometry is drawn; unavailable or malformed data clears the route and displays an error.
- Driver-to-pickup navigation is a separate authenticated `/pickup-route` request, expects `distance_basis=driver_to_pickup_road_network` and server ETA, and is rendered only in `ASSIGNED` / `DRIVER_EN_ROUTE`. Refresh explicitly requests foreground location using the existing Driver permission/publisher path; no background tracking was added.
- Declared `react-native-webview` 14.0.1 in the Driver package and pnpm lock importer. Added `mobile/scripts/check-driver-road-route-contract.mjs` and `.github/workflows/native-driver-road-route.yml` for locked dependency installation, UI contract assertions, Driver type-check and Android JS bundle.
- The first focused CI run exposed one too-strict static assertion for escaped HTML labels; after correction, [Native Driver workflow #46278457274](https://github.com/twikirize/afcon360/actions/runs/46278457274) passed its contract, TypeScript and Android bundle steps on head `4c9746d5bec6db85e2afb40cfc1860c642a4a814`.
- Opened draft [PR #170](https://github.com/twikirize/afcon360/pull/170) against `feat/native-user-app-integration-20261108`. It is mergeable and remains draft/unmerged. This follows the selected Native User lineage and does not wholesale merge the separate divergent Native Driver branch.
- PR #170 depends on the backend route API adapters/service in draft PR #167. The Native Driver UI has not yet been authenticated against a running backend and real assigned booking. No APK, OTA, deployment, migration or production change was made.
- B05 and B06 remain in progress; S01–S15 remain unchecked and G1–G6 remain open. Passing Android JS bundle is not an APK installation or real-device journey.

---

#### 2026-11-29 — Session resumption: final backend CI, security audit, and Native Rider merge boundary

- Re-read the authoritative Implementation Handoff and Closure Register before continuing. This entry supersedes older CI snapshots below where their SHAs/statuses differ.
- Live PR state at this register update: Native Rider PR #165 is merged into feat/native-user-app-integration-20261108 at a715b8881dfb093b31f53d165984df47a1752a0c; backend PR #167 remains draft, mergeable, at documentation-only head f2ed31acf95b9139d9f9372d7dc713482f28a422 (verified application/test source revision 03847d53001850fd3794379811b3893b90225135); Driver PWA PR #168 remains draft at 28124d4123a8db6d10c4b1985aae6a3e1fb9fead; Native Rider alignment PR #169 remains draft/non-mergeable; Native Driver PR #170 remains draft at 4c9746d5bec6db85e2afb40cfc1860c642a4a814.
- On the final restored PR #167 head, Transport PostgreSQL run #46283649630 completed on PostgreSQL 15 and 18 with 473 passed / 2 failed on each version. The only failures are the B12 baseline mismatches: tests/transport/test_ride_request_create.py::TestRequestCreate::test_valid_request_creates_one_request_and_one_cycle (the response includes existing pickup_schedule, omitted by its fixed allowlist) and tests/transport/test_driver_offer_contract.py::TestOfferCardRenders::test_card_shows_contract_fields (the test expects Fare estimate:, while the unchanged dashboard label is Rider fare estimate:). Route-specific tests passed in the same selected run. Neither baseline assertion nor dashboard copy is changed in the final tree.
- Scope correction recorded: two temporary test-only edits were made during investigation (commits ad68af7 and 9c0a167), then restored after B12 was rechecked. Restore commits 082d6b3 and 03847d5 put both test files back to their original contents. The verified source/test revision for PostgreSQL run #1006 was 03847d53001850fd3794379811b3893b90225135; the subsequent PR #167 heads 3905e7184995f87111c6a66acf9aa70f74b04f6c and f2ed31acf95b9139d9f9372d7dc713482f28a422 contain documentation-only closure-register updates; neither changes the verified application or test source. The temporary test edits are not present in the effective tree. Keep B12 as separate owner decision/baseline debt.
- Native-auth workflow #46283649613 completed successfully: PostgreSQL 15 native login/registration and bearer-token lifecycle job passed, and PostgreSQL 15/18 row-lock regression jobs passed. This is contract/regression evidence, not a complete Native Rider journey.
- Backend source audit: quote v3 signs road distance, route duration, provider, geometry and route identity; Booking-first creation persists the exact signed snapshot; RideRequest-first creation persists the same facts and request-to-Booking conversion copies them; the assigned-Driver route query scopes by authenticated DriverProfile, booking reference, active assignment state and non-deleted booking; Driver-to-pickup routing is separate and uses only a server-stored Driver location no older than the 300-second tracking TTL. This is source/test review, not live provider or device proof.
- Focused PWA route-contract and PostgreSQL checks on PR #168 remain green at the recorded head. Native Driver route-contract, TypeScript and Android JS bundle checks on PR #170 remain green at the recorded head. Neither passing bundle is an APK build or authenticated real-device trip.
- Native branch alignment review: common merge base is 2f6f05d6e5c80c7a172ec90232bdc120b97fca11; backend main has 15 commits not on Native User, while Native User has 445 commits not on backend main. Backend main does not contain the Native User raster tile proxy or bearer-protected paid-ticket purchase route. Its read-only ride-options endpoint is public by contract; private booking/payment operations remain bearer protected. PR #169 still cannot be treated as a merged or testable integrated revision.
- No PR was merged; no production database/configuration change, migration, deployment, APK publication, OTA, branch rewrite or force-push was performed.
- Next smallest safe action: resolve PR #169 on an isolated staging commit while preserving the two Native User-only routes and reviewing auth behavior; then run Native Rider quote/service-area/booking contract tests against that exact integrated revision before attempting a device journey.

#### 2026-11-29 — Handoff re-read, branch-flow correction, and Rider website trace

- Re-read all of `AFCON360_Road_Distance_Implementation_Handoff.md` (297 lines) and the full master Closure Register before continuing. The handoff confirms: review-only inspection first, separate canonical targets, PR workstreams kept separate, no force-push/rewrite/production work, and no PR merge without owner approval.
- Re-verified merged foundation: backend PRs #160, #161 and #166 are in backend main; Native User PRs #163, #164 and #165 are in `feat/native-user-app-integration-20261108`; PR #165's merge landed in the Native User branch at `a715b8881dfb093b31f53d165984df47a1752a0c`. Current backend main remains `d0a1f76b59bb4aa191a72e5f6c82b764b4b1859e`.
- Branch topology: native/main common merge base `2f6f05d6e5c80c7a172ec90232bdc120b97fca11`; backend main has 15 commits not on Native User; Native User has 445 commits not on backend main. The 15 main-side commits were reviewed by subject, including scoped PostgreSQL row-lock work, Valhalla activation, Rider web road-route preview, road-distance fare integration, service-area enforcement and the merged closure documents.
- Important correction to the prior session note: isolated branch `chore/native-user-backend-main-alignment-20261129` is currently at `e66f32917b4a6bc52ee36ab0e8a797278578b129`, 12 commits ahead and 0 behind the Native User base `a715b888...`. It does contain the four-file staging reconciliation (archived `AGENTS_BRANCH_RULES.md`/`HANDOVER.md`, current backend GEO routes while retaining Native raster tile proxy, current mobile API/auth while retaining paid-ticket purchase) plus separate Native Driver experiment commits. Its current content was verified directly; the earlier statement that the staged reconciliation was absent was incorrect and is superseded by this entry.
- PR #169's own description explicitly says it is a **review-only comparison** from backend `main` into the isolated `chore/...` staging branch. It does not modify the protected Native User branch. GitHub's non-mergeable report is expected for this divergent review comparison; do not try to make PR #169 a merge candidate and do not merge it. The canonical Native User branch remains unchanged at `a715b888...`.
- Native Rider source mismatch is confirmed: on `feat/native-user-app-integration-20261108`, `app/transport/api/ride_options_routes.py` calls `_straight_line_km` and returns `straight_line_planner`; that branch lacks `app/transport/services/road_distance_service.py` and `app/geo/service_areas.py`. Backend main's corresponding ride-options path rechecks service area, calls `measure_road_route`, and returns road distance, duration, provider and geometry. The four-file staging reconciliation alone does not import those missing backend modules or the complete 15-commit main-side change set.
- Native Driver work remains separate: PR #170 targets the canonical Native User branch from `feat/native-driver-road-route-ui-20261129`. Do not duplicate its client changes onto the Rider alignment branch. The review staging branch has its own Native Driver experiment commits, but PR #170 is the separately reviewable Native Driver workstream.
- Rider website source trace on backend main: the page's ride-options handler validates `distance_basis`, finite distance/duration and route geometry, then emits `afcon360:fare-route-resolved` with the actual ride-options response. `road-route-preview.js` cancels its preliminary preview request and renders that exact returned geometry/distance/duration. The preliminary `/route-preview` call is informational; the fare-options response replaces it before presenting the fare. This is a source-contract finding, not browser E2E proof. The existing website frontend/API tests passed within the selected PostgreSQL run; no live browser journey was run.
- Latest backend PR #167 source/test revision remains `03847d53001850fd3794379811b3893b90225135`; subsequent branch commits are register-only documentation updates. Transport PostgreSQL workflow [#46284520469](https://github.com/twikirize/afcon360/actions/runs/46284520469) completed on PostgreSQL 15 and 18 with **473 passed / 2 failed** on each. The exact failures remain B12: `tests/transport/test_ride_request_create.py::TestRequestCreate::test_valid_request_creates_one_request_and_one_cycle` (response contains `pickup_schedule`, omitted from the old allowlist) and `tests/transport/test_driver_offer_contract.py::TestOfferCardRenders::test_card_shows_contract_fields` (assertion expects `Fare estimate:` while dashboard copy is `Rider fare estimate:`). Route-specific tests passed. Neither test assertion nor dashboard copy was changed.
- Native-auth workflow [#46284520461](https://github.com/twikirize/afcon360/actions/runs/46284520461) passed all three jobs: PostgreSQL 15 native login/registration + bearer lifecycle, and PostgreSQL 15/18 row-lock regression. Driver PWA PR #168 contract [#46274519731](https://github.com/twikirize/afcon360/actions/runs/46274519731) and PostgreSQL regression [#46274519727](https://github.com/twikirize/afcon360/actions/runs/46274519727) passed. Native Driver PR #170 contract [#46278457274](https://github.com/twikirize/afcon360/actions/runs/46278457274) and mobile workspace CI [#46278457285](https://github.com/twikirize/afcon360/actions/runs/46278457285) passed its contract, TypeScript and Android JS bundle checks. None is an authenticated live ride or installed APK proof.
- All S01–S15 remain unchecked; G1–G6 remain open. No PR was merged, no canonical branch was updated, no force-push/branch rewrite/deletion was performed, and no production database/configuration, migration, deployment or OTA action was taken.
- Next controlled step: create/use only the dedicated Native Rider alignment workstream targeting `feat/native-user-app-integration-20261108`, with a normal, reviewable integration of the current backend main changes into that work branch and explicit resolution of the four overlapping files. Keep PR #169 review-only, keep Native Driver PR #170 separate, and leave all PR merges to the owner. After the integrated branch is prepared, run Native Rider ride-options → quote → confirmation → booking contracts on that exact revision.

#### 2026-11-29 — Native Driver WebView security hardening and latest focused validation

- Continued PR #170 only on `feat/native-driver-road-route-ui-20261129`, which is based on the protected Native User baseline `a715b8881dfb093b31f53d165984df47a1752a0c` and targets that branch. Latest head: `5b899d9ccd7d6cb5cb30853453dbafb0dbd5f64a`. No other workstream branch or canonical branch was changed.
- Reviewed Native Driver `react-native-webview` dependency and Expo workspace: User app already declares `react-native-webview@14.0.1`; Driver declares the same exact version; both use React Native `0.88.1`. The locked pnpm workspace resolves `14.0.1` for both app importers. Expo SDK 58 documentation recommends `14.0.1` and documents Android/iOS support; therefore this PR does not introduce a new mapping package, but remains a native-module change requiring APK build/device validation.
- Inspected the Driver map config adapter: it uses the shared `build_public_map_config` allowlist, emits only public tile settings/default map center/zoom and attribution, resolves the OSM `{s}` token server-side, and does not return API keys or credentials. Route geometry is inserted into inline HTML using JSON escaping for `<`, `>` and `&`; Leaflet uses the configured tile URL only as a raster subresource.
- Security improvement: `DriverTripRoutePanel.tsx` retains `originWhitelist={['*']}` because React Native WebView requires this for static inline HTML, but adds `onShouldStartLoadWithRequest` that only permits the initial `about:blank` document. Subsequent top-level navigations are blocked. Removed `domStorageEnabled`; the map does not need WebView DOM storage. Extended `mobile/scripts/check-driver-road-route-contract.mjs` with assertions for the navigation guard and disabled DOM storage.
- Latest PR workflow [#46285627704](https://github.com/twikirize/afcon360/actions/runs/46285627704) passed all steps on `5b899d9...`: frozen pnpm install, all route UI contract checks, Native Driver TypeScript and Android JavaScript export. This is not an APK/Gradle native build or device installation.
- The separate mobile workspace PR workflow [#46285627674](https://github.com/twikirize/afcon360/actions/runs/46285627674) is still in progress at this log entry; User TypeScript and the change-classification job passed, while User Android/iOS exports and native config-plugin checks remain in progress. Do not mark it passed until its final conclusion.
- PR #170 remains draft, open and mergeable to `feat/native-user-app-integration-20261108`; do not merge. Backend PR #167 APIs remain a dependency, and no authenticated live assigned trip or foreground pickup-ETA refresh has been proven against an integrated backend.
- No native APK was built or installed, no OTA published, no PR merged, no branch rewritten, and no production/runtime configuration or database changed.
- Next smallest safe action: finish observing the broader mobile workspace CI; then prepare the separate Native Rider alignment workstream against the Native User base only after the owner-controlled branch integration step is available. Keep PR #169 review-only and keep PR #170 separate.

#### 2026-11-29 — Native Rider backend alignment branch and PR #172

- Created dedicated Native Rider work branch `fix/native-rider-road-backend-alignment-20261129` directly from verified Native User baseline `a715b8881dfb093b31f53d165984df47a1752a0c`; canonical Native User branch remains unchanged.
- Compared both sides from common merge base `2f6f05d6e5c80c7a172ec90232bdc120b97fca11`. Backend `main` side: 15 commits / 81 changed paths. Native User side: 445 commits / 240 changed paths. Intersection is exactly four paths: `AGENTS_BRANCH_RULES.md`, `HANDOVER.md`, `app/auth/mobile_api.py`, `app/geo/routes.py`.
- Applied reviewed backend-main file delta to the Native User-based work branch using a single-parent commit `abe79c97d0aa076c507a911127607023553b6cde` (not a merge commit); 81 changed paths. The four overlapping files use their reconciled versions from review-only staging branch `chore/native-user-backend-main-alignment-20261129` at `e66f32917b4a6bc52ee36ab0e8a797278578b129`. No force update; ref update used expected base SHA and fast-forward only.
- Opened draft Native Rider [PR #172](https://github.com/twikirize/afcon360/pull/172), base/target `feat/native-user-app-integration-20261108`. The PR is one normal integration commit ahead, zero behind its Native User base, 81 paths changed, and GitHub reports mergeable. Latest head at this checkpoint: `8c9179147df60ca233ae6635627d5d9b8b59ecfa`. Owner review/merge remains required; do not merge.
- Verified integrated source on the work branch: `app/geo/service_areas.py` and `app/transport/services/road_distance_service.py` now exist; native `app/transport/api/ride_options_routes.py` calls `measure_road_route` and has no `straight_line_planner`; current GEO routes preserve the Native raster tile proxy and service-area endpoints; the reconciled mobile API retains Native paid-ticket purchase/auth behavior. Model registry includes GEO models. Source check only, pending runtime test evidence.
- CI trigger gap was discovered: the existing transport PostgreSQL workflow only targeted backend-main PRs; mobile auth workflow only targeted main; mobile workspace push list omitted this work branch. Added this branch to the transport PostgreSQL push triggers, Native User branch to its PR targets, this branch to mobile-auth push triggers, Native User branch to its PR targets, Native Rider mobile transport booking parity test to mobile-auth PR path filters, and this branch to mobile-workspace push triggers. Test commands and assertions were not changed.
- Latest CI runs on current head `8c917914...`: Transport request-first PostgreSQL (PG15/18) run [#46286541421](https://github.com/twikirize/afcon360/actions/runs/46286541421) running; Native mobile auth PostgreSQL run [#46286541394](https://github.com/twikirize/afcon360/actions/runs/46286541394) running; Mobile workspace CI [#46286541441](https://github.com/twikirize/afcon360/actions/runs/46286541441) running; mobile workflow syntax validation [#46286541442](https://github.com/twikirize/afcon360/actions/runs/46286541442) running. The workspace change-classification job passed; other jobs are not yet final. Older push attempts were cancelled by the workflow's concurrency policy when newer commits arrived; these are not test failures.
- Historical PR #167 revision `03847d53001850fd3794379811b3893b90225135` had 473 passed / 2 unchanged B12 baseline failures on PostgreSQL 15 and 18. This result is superseded by PR #167 head `2a298bc7757205dca4c70b80e43964de87750c41`, which subsequently passed 475 / 0 on both versions; see the 2026-11-29 route-snapshot integration entry below.
- PR #169 remains review-only and non-mergeable by design; PR #170 remains a separate Native Driver branch/PR. No PR merged; no protected branch moved; no production configuration/database change, migration, APK build, OTA, deployment, force push or history rewrite performed.
- Next smallest safe action: observe final PR #172 CI results, investigate the first actual failure if any, then run native Rider quote → select → confirm → booking contract and authenticated journey on this exact integrated head. Only update S01–S15/G1–G6 when supporting evidence exists.

#### 2026-11-29 — Route snapshot identity and Driver route APIs carried into Native Rider branch

- Rechecked the previous session checkpoint: S01–S15 are scenario acceptance tests, G1–G6 are release/closure gates. All remain open because the complete cross-client Rider fare → accepted booking → assigned Driver route journeys have not been demonstrated. The prior statement that no PR was merged and no production DB/configuration, migration, deployment, APK publication or OTA action occurred remains true.
- Refreshed backend PR #167: latest head `2a298bc7757205dca4c70b80e43964de87750c41`, still draft, mergeable and unmerged. Transport workflow [#46290554561](https://github.com/twikirize/afcon360/actions/runs/46290554561) passed both PostgreSQL 15 and 18; each job reported **475 passed, 0 failed**. Both Redis/session/rate-limit/Celery/Socket.IO runtime smoke steps passed. Native-auth workflow [#46290554457](https://github.com/twikirize/afcon360/actions/runs/46290554457) passed native login/registration and bearer-token lifecycle on PostgreSQL 15, plus row-lock tests on PostgreSQL 15 and 18. These results supersede the earlier 473 passed / 2 baseline failures on a prior PR #167 revision.
- Ported the reviewed PR #167 implementation onto Native Rider work branch `fix/native-rider-road-backend-alignment-20261129` in normal single-parent commit `4781b01af7c8996f0d22dc851af7f55aa11908a0`, parent `ef906f1ee173bc7f6ac4ea1c50653308a2310c1e`. No merge commit, force update, branch rewrite or change to protected Native User branch. Ported 22 non-conflicting files from PR #167 and reconciled two files: `app/auth/mobile_api.py` and `.github/workflows/transport-request-first-tests.yml`; master register is intentionally maintained separately. PR #172 now reports 6 commits ahead / 0 behind Native User, 87 changed paths, mergeable, draft, head `4781b01...`.
- Route quote v3 is now present on the Native Rider work branch: signed fare token binds endpoint coordinates, service/vehicle/currency/fare version, road distance, duration, provider, bounded precision-six encoded route geometry (maximum 4,096 points / 65,536 encoded characters) and SHA-256 route identity. Ride-options returns the same canonical geometry/identity and issues no straight-line fallback quote.
- Booking-first and RideRequest-first creation consume the verified signed quote and persist the exact encoded route snapshot and identity in existing JSONB metadata. Request-to-Booking conversion carries those same values. Driver offer facts preserve quote precision and route identity rather than relying on rounded summary columns. No model/schema alteration or Alembic migration was added.
- Assignment-authorized Driver route service and API are now included: PWA session routes and Native Driver bearer routes return only the assigned Driver's accepted passenger route; a separate pre-pickup Driver-to-pickup road route/ETA uses the latest server-recorded Driver location subject to the existing `TrackingService.LOCATION_TTL_SECONDS` (300 seconds). Unassigned references return not-found; corrupt snapshots, stale/invalid location and GEO failures fail closed.
- Added Native bearer endpoints `GET /api/mobile/v1/driver/trips/<booking_reference>/route` and `GET /api/mobile/v1/driver/trips/<booking_reference>/pickup-route` to the reconciled Native `mobile_api.py`, retaining the Native-only paid-ticket purchase endpoint. Session endpoints are registered in `app/transport/api/routes.py` and share the same service logic.
- Extended the Native Rider branch's PostgreSQL selected regression target list with route snapshot, booking geocoding/path, RideRequest persistence, Driver offer, Driver route authorization and Native transport/Driver auth contracts. Existing PR #167 tests and source were ported without changing assertions to mask failures.
- Fresh PR #172 checks on exact head `4781b01...`: Transport request-first PG15/18 runs [#46292829824](https://github.com/twikirize/afcon360/actions/runs/46292829824) and push duplicate [#46292822183](https://github.com/twikirize/afcon360/actions/runs/46292822183) running; Native auth/row-lock [#46292829799](https://github.com/twikirize/afcon360/actions/runs/46292829799) and push duplicate [#46292822229](https://github.com/twikirize/afcon360/actions/runs/46292822229) running; Mobile workflow lint [#46292829831](https://github.com/twikirize/afcon360/actions/runs/46292829831) passed; Mobile workspace [#46292829836](https://github.com/twikirize/afcon360/actions/runs/46292829836) is running. Do not mark the substantive suites as passed until these latest-head jobs conclude.
- Previous PR #172 Mobile workspace run [#46286541441](https://github.com/twikirize/afcon360/actions/runs/46286541441) passed Native User TypeScript, Android/iOS export, config-plugin and pre-build backend/session checks, plus an authenticated User APK journey covering login, protected services, Ride screen, GEO search, restore and logout. It did not cover quote selection, fare confirmation or RideRequest/Booking creation; it is not S01 completion. No fresh APK was built, published or released.
- PR #168 Driver PWA remains draft with its focused UI contract and PostgreSQL regression checks previously passed. PR #170 Native Driver remains draft; focused route contract, TypeScript and Android JS export passed on head `5b899d9...`, but no native APK installation or assigned-trip device journey is proven. PR #169 remains review-only/non-mergeable by design.
- No PR merged. No protected branch changed. No production DB/configuration write, migration generation/execution, routing configuration change, deployment, OTA or APK publication. All S01–S15 checkboxes remain unchecked and all G1–G6 gates remain open.
- Next smallest safe action: wait for current PR #172 PG15/18, Native auth/row-lock and mobile-workspace checks to conclude; fix only the first real application/test failure, if any. Then add/run a Native Rider authenticated quote → select → confirm → request/booking journey against this exact PR merge revision and prove the same route identity on the assigned Driver API/client. Keep all PR merges under owner control.

#### 2026-11-30 — Register reconciled against current PR heads and completed CI

- Re-read the working register and compared its statuses with current PR metadata, exact tested commit, individual workflow job conclusions, PostgreSQL logs and Android journey/server evidence.
- Current Native Rider integration PR #172 has latest code-bearing commit `877b2064a619a3e84519517723ac00c1a59d7c52`, on the Native User target `feat/native-user-app-integration-20261108` at `a715b8881dfb093b31f53d165984df47a1752a0c`. The register update is documentation-only. PR remains open, draft, mergeable and unmerged. Backend `main` remains at `d0a1f76b59bb4aa191a72e5f6c82b764b4b1859e`.
- Transport route/quote/booking regression [#46363590639](https://github.com/twikirize/afcon360/actions/runs/46363590639) passed: 476 passed / 0 failed on PostgreSQL 15 and 476 passed / 0 failed on PostgreSQL 18. Route snapshot/hash, Booking/RideRequest persistence, conversion, tamper handling, Driver offer, assigned-Driver route API, fresh/stale pickup ETA, service-area, matching proximity and Rider frontend route-preview tests passed. Redis session, Socket.IO cross-instance and Celery broker smoke checks passed.
- Native auth/row-lock workflow [#46363590621](https://github.com/twikirize/afcon360/actions/runs/46363590621) passed: 163 native auth tests; bearer lifecycle passed; row-lock tests passed, including 12 on PG15 and 12 on PG18. Workflow validation [#46363590640](https://github.com/twikirize/afcon360/actions/runs/46363590640) passed.
- Mobile workspace [#46363590627](https://github.com/twikirize/afcon360/actions/runs/46363590627) passed User TypeScript, Android/iOS bundle exports, road-route/offline/session contracts, disposable backend integration and authenticated Android E2E on the PR merge revision. Android reached Valhalla road quote → fare review → Cash → request confirmation → public reference. Server evidence proves exact quote route identity on the persisted RideRequest, no Booking before Driver acceptance, pending Cash invoice only/no Wallet transaction, and server/device/Redis session plus token revocation on logout.
- Native Rider E2E reused a fingerprint-matched cached APK; no fresh APK/Gradle build was run. The isolated E2E JavaScript update step passed, but public User Preview OTA and new APK build steps were skipped. Android compatibility matrix was skipped. Transient ADB/UI hierarchy retries recovered and final journey assertions passed.
- Driver PWA PR #168 remains draft; PWA contract [#46302283268](https://github.com/twikirize/afcon360/actions/runs/46302283268) and PostgreSQL regression [#46302283324](https://github.com/twikirize/afcon360/actions/runs/46302283324) passed; no browser-driven journey is evidenced.
- Native Driver PR #170 remains draft; route UI contract, TypeScript and Android JS export [#46285627704](https://github.com/twikirize/afcon360/actions/runs/46285627704) passed; no APK build/install or authenticated assigned-trip device journey is evidenced.
- Previous B12 `pickup_schedule` and offer-label assertion failures passed on the exact current PR #172 regression matrix; they are not blockers on this tested head. Historical failures remain in previous work-log entries for traceability.
- Website browser E2E, Driver PWA browser E2E, Native Driver APK/device journey, Native Rider negative/stale-state UI tests, production provider/service-area proof, actual-distance product decision, long-term snapshot retention and owner review/merge/release remain open.
- No PR was merged; backend `main` and the protected Native User base were not changed. No production database/configuration write, migration, deployment, public OTA, fresh APK publication, force push or branch rewrite was performed.
- Next smallest safe action: complete the Driver PWA browser journey against an integrated backend revision, then complete Native Driver APK/device proof. Keep production and merge/release actions under explicit owner approval.

---

#### 2026-11-30 — Supply-aware Rider options and confirmation revalidation

- Corrected the backend and Native Rider contract so a fare is returned only for a vehicle class with at least one candidate that passes the exact dispatch candidate pipeline for the pickup, requested service and passenger count. The source pool includes an active assigned physical vehicle, approved/online/available Driver, fresh canonical GPS, non-engagement, service opt-in and class permission; the shared matcher additionally applies pickup-area, exact class, capacity and ranking eligibility.
- The backend's single group map is authoritative: Economy/Comfort → Ordinary; Premium/Luxury → VIP; Van → Group; Bus → Bus. Option metadata includes aggregate eligible-driver counts and capacities; Rider UI does not reveal candidate identities.
- Quote/options discovery is read-only. It creates no request, SearchCycle, Booking, invoice, offer, notification, reservation or matching activity. One road route serves the eligible option set; zero supply returns `NO_SUPPLY` before route measurement.
- Booking-first and RideRequest-first confirmation both recheck the selected class before persistence. The shared session RideRequest endpoint now preserves the typed code and returns 409; the Native bearer endpoint uses the matching no-supply conflict. Dispatch begins only after explicit successful confirmation and then performs a fresh match/claim.
- PR #167 corrective source/test head `f4833d06218a1ed14fa97d84f8f52db2c998e7c4` passed Transport PostgreSQL 15/18: 505 passed / 0 failed on each DB; Native auth and row-lock workflow passed all three jobs. Its current PR head `1a8de8b38436d547497f16201a72fc1256870cd2` is documentation-only after that tested code revision.
- Ported the same API/test corrections to Native Rider PR #172. The isolated mobile E2E database now seeds a synthetic approved/online Driver, fresh location, active assigned Comfort Vehicle and assignment so it can no longer expect a fare when no supply exists. Native Rider head `f130cdb0275f79138f67c820d06a24db501dd437` Transport passed 480/480 on PG15 and 480/480 on PG18; workflow lint passed. Native-auth and Mobile workspace/E2E are still outstanding at this entry; no updated Android fare-to-request journey is claimed.
- Reviewed current UI source: Rider website consumes backend group/count/capacity fields; Native `VehicleCard` displays the backend group, eligible-driver count, passenger capacity and luggage. Both use backend vehicle-group metadata for VIP presentation.
- Scheduled quotes remain current-supply snapshots only; a snapshot is not a reservation or guarantee of supply at a later time. Scheduled dispatch rechecks near the pickup window.
- Both PRs remain draft/open/unmerged. No production DB/configuration write, migration, deployment, APK release/build, OTA, force-push or branch rewrite occurred.

---

## 17. Final definition of done

AFCON360's Rider–Driver road-distance work is complete only when all the following are true:

- [x] The integrated, tested passenger fare path uses a valid GEO driving route and fails closed rather than substituting straight-line fare/navigation distance.
- [/] Native Rider receives and presents a Valhalla road-network quote and the quote-to-request journey passes; complete proof for all route metrics, stale-selection and failure states remains.
- [x] Signed route identity/geometry is preserved through tested Booking/RideRequest persistence and request-to-Booking conversion; current Android E2E independently verified the exact RideRequest identity.
- [ ] The assigned Driver client has not yet passed an authenticated journey proving it displays the same accepted passenger-trip route identity.
- [ ] Driver-to-pickup ETA is separated in API/UI implementations and stale-location tests pass, but live client refresh/phase behavior is not yet proven.
- [x] Straight-line distance remains separately used for proximity/matching; tests cover ordering, invalid/stale locations and service-area filtering. It is not a fare/navigation fallback.
- [ ] Service-area code and backend rejection tests pass, but the active production owner-managed policy/polygons have not been inspected or proven.
- [ ] Rider website browser E2E, Driver PWA browser E2E and Native Driver APK/device E2E have not all passed.
- [ ] Routing provider health and production behavior are not proven in the actual target runtime.
- [ ] All six closure gates are not yet closed; PR review/merge and release actions still require explicit owner approval.

**Until these criteria are met, describe the work as “partially implemented / in progress,” not “fully complete.”**
