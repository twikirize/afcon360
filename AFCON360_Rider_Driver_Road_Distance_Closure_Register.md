
e me the # AFCON360 — Rider & Driver Road-Distance Closure Register

> **Purpose:** This is the single working checklist for closing the road-distance, route display, fare, and driver journey across AFCON360. Every change, test, review, and deployment proof should be checked against this register. Do not mark an item complete without evidence.
>
> **Baseline refreshed:** 29 November 2026, 17:00 EAT<br>
> **Backend canonical branch:** `main` at `d0a1f76b59bb4aa191a72e5f6c82b764b4b1859e`<br>
> **Merged backend PRs:** [#160](https://github.com/twikirize/afcon360/pull/160), [#161](https://github.com/twikirize/afcon360/pull/161), and [#166](https://github.com/twikirize/afcon360/pull/166)<br>
> **Native User/Rider branch:** `feat/native-user-app-integration-20261108` at `a715b8881dfb093b31f53d165984df47a1752a0c`<br>
> **Merged native PRs:** [#163](https://github.com/twikirize/afcon360/pull/163), [#164](https://github.com/twikirize/afcon360/pull/164), and [#165](https://github.com/twikirize/afcon360/pull/165)<br>
> **Separate Native Driver reference branch:** `feat/native-driver-app-integration-20261108` at `0dc9172d87879efaf1f331c7829e1faea3058645` (divergent; not selected as the implementation base)<br>
> **Native User vs backend divergence:** 445 commits ahead / 15 behind; merge base `2f6f05d6e5c80c7a172ec90232bdc120b97fca11`<br>
> **Latest observed checks:** [backend main CodeQL run](https://github.com/twikirize/afcon360/actions/runs/46269774398), [Native User checks](https://github.com/twikirize/afcon360/actions/runs/46264207241)<br>
> **Document status:** Current baseline refresh is recorded below. Earlier work-session entries remain historical; do not rely on their old PR states or SHAs.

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
| Rider website | Road distance, duration, and route geometry are used consistently for ride options, displayed fare, and commitment | **Implemented on reviewed `main`; runtime proof still required** |
| Native User / Rider APK | Native Rider requests the canonical GEO road route, shows the same route and quote facts, and fails safely | **PR #165 is merged; the integration branch is still 15 backend commits behind and the full ride-journey proof remains** |
| Driver PWA / web dashboard | Driver offer shows the passenger trip's road distance and duration; active trip provides a useful route experience | **Offer summary partly implemented; active-trip route experience remains incomplete** |
| Native Driver APK | Driver offers and active trips show the relevant road facts and route/navigation information | **Not yet implemented/proven in the reviewed native Driver app** |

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
- [x] Focused Transport road-measurement boundary tests passed: 24 cases in `tests/transport/test_road_distance_service.py` (normalization, invalid distance/duration, invalid provider/geometry, timeout/offline and invalid input) in PR #167 run 46301683760 on PostgreSQL 15 and 18.
- [x] Signed quote/route snapshot, RideRequest/Booking persistence and route identity tests passed in PR #167; the matching PR #172 merge-revision backend regression also passed on PostgreSQL 15/18 (476 tests each). The complete Android UI journey remains open.

**Source files:**
- `app/transport/api/ride_options_routes.py`
- `app/transport/services/road_distance_service.py`
- `docs/transport/nodes/ROAD-DISTANCE-FARE-02-contract.md`
- `docs/geo/nodes/ROUTING-01-contract.md`

### 4.2 Fare quote integrity and booking persistence

- [/] Draft PR #167 upgrades the signed quote to v3 and binds route geometry plus a SHA-256 route identity; focused CI passed (499 tests on each of PostgreSQL 15/18), but the PR remains draft/unmerged.
- [x] `BookingService` and `RideRequestService` validate and consume signed quote facts rather than trusting client-supplied fare metrics.
- [x] Reviewed booking/request persistence carries road distance, distance basis, duration, and provider facts.
- [/] Route geometry and identity are bound to quote v3 on PR #167; snapshot round-trip and changed-geometry identity tests passed on PostgreSQL 15/18. Review/merge acceptance remains open.
- [/] Implemented bounded precision-six encoded polyline (max 4,096 points / 65,536 encoded characters); long-term archive/retention policy still needs confirmation.
- [/] Quote signature and recomputed route identity bind endpoints, provider, distance, duration and encoded geometry; focused CI passed. Long-term archive/retention policy remains open.
- [/] Direct Booking/RideRequest snapshot, conversion, Rider response/quote parity and tamper tests passed in the selected PR #167 PostgreSQL 15/18 suite. PR remains draft/unmerged.
- [/] Snapshot is compact and bounded; existing Booking/RideRequest JSONB fields are used; no model/schema/migration changes. Retention review remains open.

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
- [ ] Prove server-side rejection for pickup outside service area, destination outside service area, and a policy change between search and commitment.
- [ ] Confirm the frontend's displayed service-area result never overrides the server's final decision.

**Not yet proven:** The existence of service-area code does not prove that the live production geofence is enabled or configured correctly.

**Source files:**
- `app/geo/service_areas.py`
- `docs/geo/nodes/SERVICE-AREAS-01-contract.md`
- `docs/transport/nodes/RIDER-ROAD-ROUTE-PREVIEW-01-contract.md`

### 4.4 Straight-line matching — retain intentionally

- [x] Reviewed `matching_service.py` uses `straight_line_distance_m` from GEO for driver proximity/ranking.
- [x] GEO routing contract distinguishes route distance from straight-line proximity helpers; proximity/radius/bounding-box use is not to be converted indiscriminately to road distance.
- [ ] Add/confirm tests that matching proximity remains correct and is not accidentally coupled to fare-route distance.
- [ ] Add/confirm tests that a driver with stale/missing/invalid canonical location is not treated as a valid nearby candidate.

**Source:** `app/transport/services/matching_service.py` and `docs/geo/nodes/ROUTING-01-contract.md`.

### 4.5 Route preview and secure Driver route access

- [x] Public rider route-preview endpoint exists at `POST /api/transport/route-preview`, with rate limiting, service-area checks, and fail-closed route serialization.
- [x] A separate authenticated API has been added in draft PR #167; the public preview is not used for Driver route retrieval.
- [x] Shared `DriverRouteService` filters by authenticated DriverProfile, booking reference, active status and non-deleted row; focused regression tests passed on PostgreSQL 15/18 in PR #167.
- [x] Session and native bearer endpoints call the same assigned-route response/service boundary; Native-auth PostgreSQL contract workflow 46301683827 passed.
- [x] API accepts a public booking reference only; driver identity comes from the authenticated profile; geometry is read from verified server metadata.
- [x] Active status and assignment are part of the database query; other/unassigned references return 404; cancelled/expired statuses are excluded.
- [x] Native bearer allow/deny/error and unauthenticated session checks passed in PR #167 Native-auth workflow 46301683827.

**Source:** `app/transport/api/route_preview_routes.py`.

### 4.6 Supply-aware vehicle options and confirmation contract (2026-11-30)

- [x] Ride-options reads the canonical available Driver + physical Vehicle pool and applies the same pickup-area, fresh-location, exact vehicle-class, service-type, passenger-capacity and dispatch-rank eligibility used by matching. It does not treat a profile-only class or an online flag as sufficient supply.
- [x] Fare options are grouped by the backend tier mapping (Economy/Comfort → Ordinary; Premium/Luxury → VIP; Van → Group; Bus → Bus) and returned only for classes with at least one currently matchable candidate. No eligible supply returns typed `NO_SUPPLY`; no fare is manufactured for an unavailable class.
- [x] The options response includes aggregated eligible-driver count and capacity/luggage ranges, without exposing Driver or Vehicle identifiers.
- [x] One authoritative road route is measured for the quote response. If no eligible class exists, the request fails before road measurement; no straight-line fare fallback is permitted.
- [x] Quote discovery is read-only: it creates no RideRequest, SearchCycle, Booking, invoice, Driver offer, notification, reservation or matching activity.
- [x] Both RideRequest-first and Booking-first confirmation recheck the exact selected class before persistence. A vanished class produces a typed `NO_SUPPLY` conflict (HTTP 409) and no new request/booking/invoice/search cycle.
- [x] Dispatch starts only after successful explicit Rider confirmation. The dispatch service re-runs the matching pipeline and atomically claims the actual Driver/Vehicle; quote-time supply is a snapshot, not a reservation.
- [x] Website and Native Rider source render backend-returned group labels and eligible-driver counts/capacities. VIP presentation filters by backend `vehicle_group`, not a separate client-side class-to-tier rule.
- [/] Scheduled quotes currently expose a current supply snapshot; future supply is not guaranteed by that snapshot. Scheduled dispatch must recheck supply in its lead window and the Rider copy must continue to avoid implying an actual future reservation.
- [/] Backend regression on PR #167 corrective head `f4833d06218a1ed14fa97d84f8f52db2c998e7c4`: PostgreSQL 15 and 18 each passed **505 tests, 0 failures**; Native login/registration and row-lock workflow passed all three jobs. The same implementation and test repairs have been ported to Native Rider PR #172 head `f130cdb0275f79138f67c820d06a24db501dd437`; its own PostgreSQL, auth and mobile-workspace runs are still pending/in progress.
- [ ] Complete the Native Android route → class/fare selection → review/payment → confirmation → request journey with synthetic eligible supply on PR #172's exact latest head.
- [ ] Complete the Rider website browser journey and failure-state proof for zero supply, stale supply at confirmation, class mismatch, service-area rejection and routing failure.

**Source files:**
- `app/transport/api/ride_options_routes.py`
- `app/transport/services/availability_service.py`
- `app/transport/services/matching_service.py`
- `app/transport/services/ride_request_service.py`
- `app/transport/services/booking_service.py`
- `app/transport/services/ride_request_dispatch_service.py`
- `mobile/apps/user/src/components/ride/VehicleCard.tsx`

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

**Gate status:** `[/]` Backend capability reviewed; current website UI/runtime proof should be recorded before declaring full Rider website closure.

---

## 6. Native User / Rider APK checklist — PR #165

**PR:** [#165 — feat(mobile): show GEO road routes in native ride flow](https://github.com/twikirize/afcon360/pull/165)<br>
**Head:** `3c88d52b9818f965631d0a473e9f59f4e4bb40ff`<br>
**Base:** `feat/native-user-app-integration-20261108` at `a8aa1fb32ebe74879861ed4b1ad6cc9714884509`<br>
**Current state:** Merged into `feat/native-user-app-integration-20261108`; merge/head SHA `a715b8881dfb093b31f53d165984df47a1752a0c`. The merge does not establish full road-route journey completion. No OTA publication or release action is authorized.

### 6.1 Implementation reviewed in PR #165

- [x] Added route-geometry and service-area result types in `mobile/apps/user/src/components/ride/types.ts`.
- [x] Added validation for route geometry finite values, coordinate range, and shape in `utils.ts`.
- [x] `PlaceSearchField.tsx` uses transport-scoped geocoding (`service=transport`) and requires a fresh service-area verdict before accepting a candidate.
- [x] Removed the client-side place-search cache so current service-area policy is not bypassed by stale cached candidates.
- [x] `RideScreen.tsx` clears stale route/quote state when location or service changes or a request fails.
- [x] GPS and map-pin coordinates are submitted directly to ride-options; the backend enforces the active Transport service-area policy before routing, without a duplicate client preflight.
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
- [x] Authenticated Android journey passed for login, protected flows, session restore/logout, and application of an updated JS bundle on an isolated preview OTA channel using a cached APK.

**Limit of this proof:** The successful Android journey was not a complete road-route ride-options → quote → confirmation → booking journey. The Android native compatibility matrix was skipped. No OTA was published.

### 6.3 Alignment completed; authenticated road-route journey still outstanding

- [x] Created a separate reviewable Native Rider alignment branch on the protected Native User base; backend GEO/service-area, road fare, quote-v3 snapshot and Driver route API changes are ported without rewriting the protected branch.
- [x] Confirmed PR #172's workflow checks out the actual PR merge revision (`github.sha`) for backend migrations, API startup and Android E2E; the Android compatibility matrix uses the same revision.
- [x] Matching-merge-revision backend regression passed on PostgreSQL 15 and 18 (476 tests each) and Native-auth checks passed on the PR #172 head `cccbfe37`.
- [ ] Complete authenticated Android Rider journey through road ride options, confirming road distance/duration/provider/basis/geometry and submitting the signed quote.
- [ ] Verify fare selection and confirmation preserve the exact route facts returned by the server and that the request persists the same route identity.
- [ ] Verify changing pickup/destination clears route and quote and forces fresh server validation.
- [ ] Verify unsupported service area and route-provider failure are handled safely in the native app.
- [ ] Verify map tile failure does not invalidate the quote and does not draw an invented straight route.
- [ ] Record iOS bundle proof as required; distinguish bundle export from runtime device/simulator proof.
- [ ] Review the Android native compatibility matrix and decide whether additional device/OS proof is required before release.
- [ ] Obtain explicit approval before PR merge or OTA publication.

**Latest Android E2E status:** Previous attempts selected both synthetic place suggestions, but the first stopped on clipped destination bounds and the second stopped on the sticky “See Ride Options” CTA. The latest head `cccbfe37` adds inner-panel suggestion scrolling and a tightly allowlisted bottom-action tap mode that still blocks Android system navigation. Its Mobile workspace run is pending; no quote or RideRequest has yet been proven by the emulator.

### 6.4 Important base-branch mismatch

The protected Native User integration branch remains a separate product branch; its unique native history must not be imported into backend `main`. Dedicated alignment branch `fix/native-rider-road-backend-alignment-20261129` and draft PR #172 now carry the reviewed backend GEO road-routing/service-area, quote-v3 route snapshot, Booking/RideRequest and authenticated Driver API work. The workflow uses the PR merge revision (`github.sha`) for backend setup and native E2E, rather than a stale `main` checkout. Current PR #172 head is `cccbfe37bcaa3f0392729b3f584b7e62b5398355`, still draft/unmerged. The full authenticated road-route UI journey and subsequent fare/request persistence proof remain open.

**CI failure diagnostic note:** Earlier Android emulator logs showed a shell exit code around emulator termination, a disabled-snapshot notice, and shutdown wait/kill messages. Those cleanup messages alone do not identify the first failing command. For any recurrence, inspect the first non-zero command, test report, and logcat before changing code, tests, or timeout settings.

---

## 7. Driver PWA / web dashboard checklist

### 7.1 Offer summary — partial implementation already present

- [x] `OfferService.enrich_offer()` includes road distance, distance basis, estimated passenger-trip duration, route duration seconds, and route provider when those facts are available on the booking.
- [x] Driver PWA offer summary displays road-route distance and approximate driving minutes when the booking has road-network facts.
- [x] Offer UI labels the road-route fare/distance context.
- [x] Existing comments distinguish full passenger-trip driving duration from live driver pickup ETA.
- [ ] Verify the actual offer JSON delivered to the PWA contains the expected route facts for a real road-based booking.
- [ ] Verify the PWA renders sensible behavior for older bookings that lack road-route facts; do not mislabel missing data as road distance.
- [ ] Verify a driver cannot accept an offer using stale or altered client-side fare/distance facts.

**Source files:** `app/transport/services/offer_service.py`, `templates/transport/driver/driver_dashboard.html`.

### 7.2 Active trip — implementation added in draft PR #168; browser E2E outstanding

- [x] Active-trip workspace uses the authorized passenger-route snapshot/API and renders passenger-leg road geometry separately from the existing demand map.
- [x] Passenger road distance and estimated passenger-trip duration have distinct labels.
- [x] Driver-to-pickup route/ETA is a separate panel and appears only for `assigned` / `driver_en_route`; it is hidden after pickup arrival or passenger-trip start.
- [x] Phase-specific focus labels distinguish Driver to pickup, At passenger pickup and Passenger trip in progress.
- [x] Removed the unlabelled legacy `estimated_distance_km` field from the focus card so it cannot be mistaken for road-route distance.
- [x] PWA contract passed in run 46302283268; PostgreSQL 15 and 18 regression suites passed 371 tests each in run 46302283324.
- [ ] Browser-driven journey must still prove assigned, en-route, arrived, in-progress, cancelled/completed and legacy-booking behavior against a running app/provider.
- [ ] Verify safe map/provider errors and an appropriate navigation handoff if in-app navigation is unavailable.

### 7.3 Driver map distinction

- [x] Existing `static/js/modules/transport/driver-dashboard-map.js` remains a driver-location/demand map, not an active-trip navigation map.
- [x] Added separate passenger-trip and pre-pickup route/ETA panels in draft PR #168, using existing Leaflet/GeoMap and the assignment-authorized API.
- [x] Both route scripts are included in workflow path filters and syntax checks; PWA contract and PostgreSQL 15/18 regression passed.
- [ ] Browser-driven runtime journey and live-provider behavior remain open.

---

## 8. Native Driver APK checklist

**Current status:** Draft PR #170 adds a native active-trip passenger route and distinct pre-pickup ETA panel on the Native User integration base. Its contract, TypeScript and Android JS export checks passed. Native offer UI, APK build/install and authenticated assigned-trip/device proof remain open. This work is separate from Rider PR #165/#172.

### 8.1 Offers

- [ ] Extend the native Driver offer type to include road distance, distance basis, passenger-trip estimated duration, and route provider where available.
- [ ] Confirm `/api/mobile/v1/driver/offers` returns the server-enriched offer facts on the current backend.
- [ ] Render the passenger trip road distance and estimated duration in the native offer UI.
- [ ] Clearly distinguish passenger trip distance/duration from the driver's distance/ETA to pickup.
- [ ] Ensure missing legacy route facts show a neutral “route estimate unavailable” state rather than a straight-line estimate.
- [ ] Ensure offer state changes, expiry, and acceptance do not leave stale route facts on screen.

### 8.2 Active trips

- [x] Draft PR #167 adds authenticated, assignment-authorized active-trip route APIs and server-side route facts; PR #170 consumes the assigned passenger route.
- [x] `DriverTripRoutePanel` switches route phase: Driver → pickup before pickup; pickup → destination after pickup.
- [x] Passenger road distance/duration are displayed only as passenger-leg estimates.
- [x] Separate pickup route/ETA uses fresh foreground Driver location and is limited to assigned / driver_en_route with a bounded location age.
- [/] Route identity/provider/duration/geometry are validated fail-closed; device proof for revoked assignment, cancellation, tile/network failure and trip completion remains open.
- [x] Only the assigned Driver can retrieve the route through the shared authenticated API boundary; backend regression and Native-auth tests passed.

### 8.3 Native implementation / build impact

- [x] Inspected `mobile/apps/driver` dependencies and workspace conventions before selecting the map implementation.
- [x] Reused the existing React Native WebView/Leaflet approach already used by Native User; no new mapping dependency was added.
- [ ] Real APK build/install and an authenticated Driver journey remain required; JS bundle export alone is not APK proof.
- [x] Native Driver contract, TypeScript and Android JS export checks passed in workflows 46285627704 and 46285627674.
- [ ] Add iOS checks if/when the Driver iOS target is supported and in release scope.

### 8.4 Known reviewed baseline details

- Native Driver Trips: PR #170 adds `DriverTripRoutePanel` to `mobile/apps/driver/app/(tabs)/trips.tsx`; it consumes the authenticated route APIs and draws passenger and pre-pickup routes separately.
- Passenger route identity is checked against a SHA-256 digest and route geometry is validated before rendering; missing/invalid data does not fall back to a straight line.
- Pickup ETA refresh uses foreground location permission and the existing authenticated Driver-location endpoint; background tracking is not added or assumed.
- Native offer model/UI remains a separate outstanding item in section 8.1.

---

## 9. Routing provider and production readiness checklist

**Critical:** GEO Valhalla was disabled by default in the reviewed configuration. Code support does not mean production route requests are currently being served by a healthy routing provider.

- [ ] Identify the actual routing provider and endpoint configured for each runtime serving Transport requests.
- [ ] Confirm the required secure configuration, including `GEO_VALHALLA_ENABLED=true` and `GEO_VALHALLA_URL=...` where Valhalla is the intended provider.
- [ ] Confirm credentials/secrets are not committed or exposed in logs.
- [ ] Confirm routing provider health from every relevant runtime/network location (web app, mobile API/backend, worker if it performs routing).
- [ ] Confirm timeouts, retry policy, connection failure behavior, and bounded response sizes.
- [ ] Prove a successful route returns valid distance, duration, provider identity, and geometry.
- [ ] Prove provider unavailable/timeout/invalid response fails closed and does not fall back to Haversine for fare or navigation.
- [ ] Confirm provider health monitoring/alerts and useful operational logs exist.
- [ ] Confirm service-area policy and provider availability are checked in the actual production environment before opening ride booking.
- [ ] Record production proof (timestamp, environment, provider health result, sanitized response evidence, and responsible approval).

**No production configuration has been inspected or changed as part of the baseline review recorded here.** Do not assume production routing is enabled.

---

## 10. End-to-end scenario test matrix

Use these scenarios as the shared test suite across clients. Record which client(s) each test covers. A scenario is not globally complete until every applicable client is checked.

| ID | Scenario | Expected result | Rider web | User APK | Driver PWA | Driver APK | Backend/API |
|---|---|---|---|---|---|---|---|
| S01 | Normal supported-area ride | Road distance, passenger-trip duration, route geometry, fare, and provider are consistent | [ ] | [ ] | [ ] | [ ] | [ ] |
| S02 | Route is materially longer than straight line | Fare/UI use road distance, not Haversine | [ ] | [ ] | [ ] | [ ] | [ ] |
| S03 | Routing provider unavailable | Clear failure; no straight-line fare/navigation fallback | [ ] | [ ] | [ ] | [ ] | [ ] |
| S04 | Provider returns malformed geometry or invalid metrics | Response rejected; no misleading route or quote | [ ] | [ ] | [ ] | [ ] | [ ] |
| S05 | Rider changes pickup or destination after route loads | Old geometry and old quote are cleared; new server validation required | [ ] | [ ] | N/A | N/A | [ ] |
| S06 | Quote expires or client tampers with route/fare facts | Server rejects invalid quote/claims; client cannot set fare distance | [ ] | [ ] | [ ] | [ ] | [ ] |
| S07 | Pickup/destination outside configured service area | Server rejects request/commitment with clear reason | [ ] | [ ] | [ ] | [ ] | [ ] |
| S08 | Service-area policy changes between search and commitment | Server rechecks current policy and rejects if now unsupported | [ ] | [ ] | [ ] | [ ] | [ ] |
| S09 | Driver matching with nearby/far-away drivers | Straight-line proximity remains a matching signal; valid area/location rules apply | N/A | N/A | [ ] | [ ] | [ ] |
| S10 | Driver receives a road-based offer | Passenger trip road distance/duration/basis are correct and clearly labelled | N/A | N/A | [ ] | [ ] | [ ] |
| S11 | Driver approaches pickup | Driver-to-pickup ETA is separate and refreshes; it is not passenger trip duration | N/A | N/A | [ ] | [ ] | [ ] |
| S12 | Driver starts passenger trip | Driver sees the accepted passenger route snapshot or its verified equivalent | N/A | N/A | [ ] | [ ] | [ ] |
| S13 | Map tiles/network fail while route facts are valid | Route/fare facts remain accurate; UI does not invent a straight line | [ ] | [ ] | [ ] | [ ] | [ ] |
| S14 | Trip completes | Quoted road estimate remains distinct from actual travelled distance; actual km only shown if separately measured | [ ] | [ ] | [ ] | [ ] | [ ] |
| S15 | Cross-client parity | Same accepted quote facts and route identity are represented consistently across Rider and assigned Driver clients | [ ] | [ ] | [ ] | [ ] | [ ] |

**Scenario evidence format:** Test ID, client/platform, environment, backend SHA, app/client SHA, test command or E2E run URL, expected result, actual result, log/screenshot reference, and date.

---

## 11. CI and release verification checklist

- [x] Mobile workspace workflow was corrected to check out the PR merge revision for E2E rather than testing only `head.sha`.
- [x] Main workflow run #856 succeeded for the checks described in the previous review.
- [ ] Keep merge-revision checkout for PR E2E and verify the tested merge revision includes backend commits required by the client.
- [ ] Run focused backend routing/quote/booking/service-area tests.
- [ ] Run focused Rider website tests for route display, quote integrity, and failure states.
- [ ] Run Rider native typecheck/contract/unit tests and complete ride journey on a matching backend.
- [ ] Run Driver PWA tests for offer facts, active trip, pickup ETA separation, and route authorization.
- [ ] Run native Driver typecheck/contract/unit tests and authenticated journey.
- [ ] Run required Android build/device/emulator compatibility tests for each app whose native code/dependencies changed.
- [ ] Run iOS bundle/build or simulator proof where included in the supported release target.
- [ ] For any emulator failure, record the first non-zero command, test report, and logcat; do not diagnose from emulator cleanup text alone.
- [ ] Verify CI does not rely on a missing Redis/Socket.IO service if the test actually requires those services; classify environment failures separately from product failures.
- [ ] Record exact commit SHAs and workflow URLs in the evidence register.

**Existing CI links:**
- Workflow validation #72: `https://github.com/twikirize/afcon360/actions/runs/46231855073`
- Main workflow #856: `https://github.com/twikirize/afcon360/actions/runs/46231855076`

---

## 12. Recommended implementation order

Use this order to avoid polishing a client against an outdated API or implementing duplicate route logic.

1. [ ] **Synchronize native Rider PR #165 with current `main`.** Preserve the PR merge-revision E2E behavior; no force push.
2. [ ] **Prove the Rider quote journey end to end.** Use the same backend revision as the mobile merge revision; prove road facts, route geometry, quote, confirmation, and failure behavior.
3. [ ] **Close route snapshot integrity.** Bind the accepted route geometry/identity to the signed quote and persist a bounded snapshot or equivalent server-owned reference.
4. [ ] **Add an assignment-authorized Driver route API.** Share business logic across PWA session auth and native bearer auth; prove authorization boundaries.
5. [ ] **Complete Driver PWA offer and active-trip experience.** Add road facts to active trip and correct phase-specific route/ETA behavior.
6. [ ] **Complete native Driver offer and active-trip experience.** Inspect map dependencies first; identify APK rebuild implications.
7. [ ] **Add distinct driver-to-pickup ETA.** Do not repurpose passenger-trip duration.
8. [ ] **Verify service-area policy and routing provider in runtime.** Code defaults are not production proof.
9. [ ] **Run the cross-client scenario matrix and close all gates.** Record all evidence against this register.
10. [ ] **Only after approval, merge/release/deploy.** No merge, production config change, deployment, or OTA publication is implied by this checklist.

---

## 13. Closure gates

All six gates must be satisfied before calling the Rider–Driver road-route experience complete.

### Gate G1 — Shared backend / fare integrity

- [ ] GEO route service is the single authority for passenger fare distance and duration.
- [ ] Quote is signed, validated, and consumed without trusting client metrics.
- [ ] Route identity/geometry is preserved for the accepted booking.
- [ ] Routing/provider failure is fail-closed; no Haversine fallback for fare/navigation.
- [ ] Matching proximity remains separately tested and intentionally straight-line where appropriate.

**Baseline:** Core road-distance and quote implementation exists on reviewed `main`; geometry binding/snapshot and full proof remain open.

### Gate G2 — Rider website

- [ ] Website shows the road route, road distance, and passenger-trip duration associated with the current fare quote.
- [ ] Route/quote invalidation, service-area, and routing-failure states pass.
- [ ] End-to-end evidence recorded.

**Baseline:** Backend capability reviewed; current end-to-end UI/runtime evidence must be recorded.

### Gate G3 — Native User / Rider APK

- [ ] PR #165 is aligned to current backend and merge revision is tested.
- [ ] Native route/fare/confirmation journey passes.
- [ ] Failure, stale-selection, and service-area cases pass.
- [ ] Release/build requirements are satisfied and approval obtained.

**Baseline refreshed 2026-11-29:** PR #165 is merged. Native UI implementation is present, but backend alignment and authenticated road-route ride-journey proof remain open.

### Gate G4 — Driver PWA

- [ ] Offers show the correct passenger trip road distance and duration.
- [ ] Active trip shows the relevant route facts and route view.
- [ ] Pickup ETA is separate from passenger trip duration.
- [ ] Driver route access is assignment-authorized.

**Baseline refreshed 2026-11-29:** Draft PR #168 implements passenger-route and separate pre-pickup ETA panels with phase gating; PWA contract and PostgreSQL 15/18 regressions passed. Browser E2E and live-provider proof remain open.

### Gate G5 — Native Driver APK

- [ ] Offers show correct passenger road facts.
- [ ] Active trip shows the authorized route in the correct trip phase.
- [ ] Pickup ETA remains separate.
- [ ] Native map/build requirements and authenticated Driver E2E pass.

**Baseline refreshed 2026-11-29:** Draft PR #170 implements native active-trip passenger-route and separate pre-pickup ETA UI; contract/TypeScript/Android JS bundle checks passed. Native offer UI, APK install and authenticated device journey remain open.

### Gate G6 — Production/runtime proof

- [ ] Routing provider is enabled/configured and healthy in the target runtime.
- [ ] Service-area policy is active and correct for the intended operating area.
- [ ] Production route success and safe failure are proven.
- [ ] Monitoring, logs, and operational response are adequate.
- [ ] Release is approved and evidence is recorded.

**Baseline:** Not proven. The reviewed GEO Valhalla default was disabled; production configuration was not inspected or changed in the baseline review.

---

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
| 2026-11-29 | PR #170 Native Driver road-route panel | Native Driver app | Tested head `4c9746d5bec6db85e2afb40cfc1860c642a4a814` | [Draft PR #170](https://github.com/twikirize/afcon360/pull/170); [Native Driver workflow #46278457274](https://github.com/twikirize/afcon360/actions/runs/46278457274) | Passed: contract, TypeScript and Android JS bundle | Trips screen renders accepted passenger geometry and separate pre-pickup Driver road ETA; foreground location refresh is explicit. No APK or OTA was produced; backend API dependency remains PR #167 and authenticated device E2E remains open. |
| 2026-11-29 | PR #167 road-measurement boundary tests and route-snapshot regression | Backend | Head `0bc32c7de2d0bf378dc202977a98ced9e1c5421e` | [Transport PostgreSQL #46301683760](https://github.com/twikirize/afcon360/actions/runs/46301683760); [Native-auth #46301683827](https://github.com/twikirize/afcon360/actions/runs/46301683827); [Draft PR #167](https://github.com/twikirize/afcon360/pull/167) | Passed: 499 tests on PostgreSQL 15 and 499 on PostgreSQL 18; Native-auth passed | All 24 direct `measure_road_route` boundary cases passed, including malformed values, invalid geometry/provider, timeout/offline and invalid coordinates. Quote snapshot/identity and historical B12 selected tests passed. Redis/Socket.IO/Celery smoke checks passed. PR remains draft/unmerged. |
| 2026-11-29 | PR #168 Driver PWA active-trip phase correction | Driver PWA | Head `7e8235b311e0e4b5ed96dd2a783e68fbfec5b686` | [PWA contract #46302283268](https://github.com/twikirize/afcon360/actions/runs/46302283268); [Transport PostgreSQL #46302283324](https://github.com/twikirize/afcon360/actions/runs/46302283324); [Draft PR #168](https://github.com/twikirize/afcon360/pull/168) | Passed: PWA contract and 371 tests each on PostgreSQL 15/18 | Pickup-route panel restricted to assigned/driver_en_route; phase labels distinguish pickup/passenger leg; ambiguous legacy distance removed. Browser E2E and live-provider proof remain open. |
| 2026-11-29 | PR #170 Native Driver road-route panel | Native Driver app | Head `5b899d9ccd7d6cb5cb30853453dbafb0dbd5f64a` | [Draft PR #170](https://github.com/twikirize/afcon360/pull/170); [route contract #46285627704](https://github.com/twikirize/afcon360/actions/runs/46285627704); [Mobile workspace #46285627674](https://github.com/twikirize/afcon360/actions/runs/46285627674) | Passed: contract, TypeScript and Android JS export | Active-trip passenger route and separate pre-pickup ETA implemented using existing WebView. Native offer UI, APK install and authenticated assigned-trip/device proof remain open. |
| 2026-11-29 | PR #172 Native Rider alignment and authenticated E2E iteration | Native User/Rider | Latest draft head `cccbfe37bcaa3f0392729b3f584b7e62b5398355` | [Draft PR #172](https://github.com/twikirize/afcon360/pull/172); [workflow validation #46303206958](https://github.com/twikirize/afcon360/actions/runs/46303206958); [Transport #46303206852](https://github.com/twikirize/afcon360/actions/runs/46303206852); [Native-auth #46303206849](https://github.com/twikirize/afcon360/actions/runs/46303206849); [Mobile workspace #46303206945](https://github.com/twikirize/afcon360/actions/runs/46303206945) | Validation, Transport and Native-auth passed; Mobile workspace pending | Transport passed 476 tests on PostgreSQL 15 and 18; Native-auth passed 163 API tests and both 12-test row-lock suites. Previous emulator runs reached place selection but stopped at clipped suggestion/sticky action interactions. Latest helper adds nested-scroll recovery and allowlisted bottom Rider controls while retaining the system-navigation cutoff. No ride quote or RideRequest has yet been proven by the emulator; all fixtures are disposable loopback-only. No merge or release action. |

---

## 15. Current blockers and decisions

Keep this section current. Remove a blocker only when its resolution is evidenced.

| ID | Blocker / decision | Impact | Resolution required | Status |
|---|---|---|---|---|
| B01 | Native User and backend main have divergent product histories; Native User-only commits must not be imported into backend main | Rider needs current backend route services without rewriting the protected Native User branch | Dedicated alignment branch `fix/native-rider-road-backend-alignment-20261129` and draft PR #172 target the Native User branch. Current head `cccbfe37bcaa3f0392729b3f584b7e62b5398355` includes backend GEO/service-area, quote-v3 route snapshot, Booking/RideRequest and authenticated Driver APIs. CI checks the PR merge revision. PR remains draft/unmerged; protected branch unchanged | [/] In progress |
| B02 | Quote geometry/identity continuity was missing on backend main | Driver could not reliably reproduce the exact route associated with the accepted Rider fare | Draft PR #167 implements quote v3, bounded route snapshot and SHA-256 route identity; round-trip/change-identity and persistence tests passed in the 499-test PG15/18 regression. PR remains unmerged pending review/acceptance | [/] In progress |
| B03 | No assignment-authorized Driver active-trip route API established on main | Driver route display cannot safely rely on the public Rider preview | Draft PR #167 adds the shared active-assignment-scoped passenger-route API plus separate pre-pickup Driver-to-pickup route/ETA API with session/native bearer adapters; backend and Native-auth tests passed. PR remains unmerged pending review/acceptance | [/] In progress |
| B04 | Driver PWA active-trip route experience is incomplete on main | Driver has offer measurements but no passenger-trip or pickup-navigation map | Draft PR #168 adds passenger-trip and pre-pickup panels, phase labels/gating and removes ambiguous legacy distance. PWA contract run 46302283268 and PostgreSQL 15/18 run 46302283324 (371 tests each) passed; browser E2E/live provider and backend acceptance remain | [/] In progress |
| B05 | Native Driver road-route experience | UI, API and native runtime must be proven together | Draft PR #170 adds passenger route and distinct pre-pickup ETA using existing WebView; contract, TypeScript and Android JS export passed in runs 46285627704/46285627674. Native offer UI, real APK build/install and authenticated assigned-trip/device proof remain outstanding; backend API dependency remains draft PR #167/#172 | [/] In progress |
| B06 | Passenger trip duration and Driver pickup ETA are distinct but pickup ETA flow is not yet end-to-end proven | Driver may see a misleading or stale estimate | Separate GEO pickup route uses authenticated persisted Driver location, is limited to ASSIGNED/DRIVER_EN_ROUTE and requires location age <=300 seconds. PWA PR #168 and Native Driver PR #170 render it separately; backend/client contract checks passed but live refresh E2E remains open | [/] In progress |
| B07 | GEO Valhalla default is disabled; production configuration not checked | Road routing may not be active in production | Inspect/health-check runtime configuration with explicit approval for changes | [?] Needs runtime proof |
| B08 | Service-area default policy has `enabled=False`; live policy not inspected | Service-area enforcement may not be active in production | Verify owner-managed policy/polygons and test live behavior | [?] Needs runtime proof |
| B09 | Actual travelled distance is not part of the reviewed route-estimate scope | Do not confuse estimate with real trip mileage | Decide separately whether GPS trace/map-matching is required | [?] Product decision |
| B10 | Separate `feat/native-driver-app-integration-20261108` branch is divergent (113 ahead / 34 behind backend `main`; 8 ahead / 359 behind Native User integration) | Blindly merging it would import a large unrelated history and its Driver map is not yet the passenger-route experience | Keep it as a reference; implement Native Driver work on the explicitly selected Native User integration base and port only reviewed, required pieces | [ ] Open |
| B11 | Backend `main` branch-protection details could not be read (GitHub API returned 403); Native User/Driver branch metadata reports `protected=true` but embedded protection is disabled and required-check enforcement is off | Required review/check policy is not reliably established by the available API response | Owner to verify branch/ruleset protection in repository settings before merge; no PR will be merged in this work without explicit approval | [?] Needs verification |
| B12 | Historical selected Transport assertion failures obscured route-regression results | They previously blocked a clean selected regression result | Resolved in the latest selected PR #167 regression: `test_valid_request_creates_one_request_and_one_cycle` and `TestOfferCardRenders::test_card_shows_contract_fields` both passed; total 499 tests passed on PostgreSQL 15 and 18. This is selected-suite evidence, not a claim that the entire repository suite has been run | [x] Cleared in selected regression |

### Decisions to record

- **Route snapshot format:** precision-six encoded polyline, 2–4,096 points, max 65,536 encoded characters; signed quote v3 with SHA-256 route identity (draft PR #167).
- **Snapshot storage / retention approach:** existing Booking/RideRequest JSONB metadata; no model/schema/migration change. Long-term archive/retention period still requires confirmation.
- **Driver navigation approach (embedded map vs handoff):** ________________
- **Pickup ETA source and refresh rule:** __________________________________
- **Actual travelled-distance scope (yes/no/later):** _______________________
- **Production route provider and owner:** ________________________________
- **Release approval reference:** _________________________________________

---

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
- Native Rider source inspection confirms `PlaceSearchField.tsx` consumes transport-scoped geocoding results and requires a fresh server-provided service-area verdict before accepting search candidates. `RideScreen.tsx` now sends GPS/map-pin coordinates directly to `/api/mobile/v1/transport/ride-options` without a second `/geo/api/service-area/check` request; the backend independently enforces the active Transport service area before road routing. The Rider still validates `distance_basis=road_network`, finite distance/duration and route geometry, then submits the signed quote token and confirmed amount. This is source inspection, not device/browser end-to-end evidence.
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

#### 2026-11-29 — Backend road-boundary tests, Driver phase UI and Native Rider E2E

- PR #167 head `0bc32c7de2d0bf378dc202977a98ced9e1c5421e`: added `tests/transport/test_road_distance_service.py` (24 focused cases) and wired it into the PostgreSQL 15/18 selected workflow. Transport passed 499/499 on both databases; quote snapshot/identity, Driver route access and the historical selected `pickup_schedule` / offer-label assertions passed. Native-auth and Redis/Socket.IO/Celery smoke checks passed. PR remains draft/unmerged.
- PR #168 head `7e8235b311e0e4b5ed96dd2a783e68fbfec5b686`: Driver PWA now separates passenger-trip route/duration from pre-pickup route/ETA, gates pickup navigation to assigned/driver_en_route, uses phase-specific labels and removes the unlabelled legacy estimated distance. PWA contract passed; PostgreSQL 15/18 each passed 371 tests. Browser-driven journey and live provider proof remain open.
- PR #170 head `5b899d9ccd7d6cb5cb30853453dbafb0dbd5f64a`: Native Driver route panel and separate pickup ETA use the existing WebView approach; route contract, TypeScript and Android JS export passed. Native offers, APK install and authenticated device journey remain open.
- PR #172 latest head `cccbfe37bcaa3f0392729b3f584b7e62b5398355`: separate Native Rider alignment branch tests against the actual PR merge revision. Transport passed 476 tests on each PostgreSQL version; Native-auth passed 163 API tests and two 12-test row-lock suites; workflow validation passed. Mobile workspace is pending.
- PR #172 Android E2E uses disposable loopback-only Photon/Valhalla fixtures and a synthetic Tier-2/Cash rider. No live provider, wallet funds, payment transaction or production configuration is involved. First Android attempt failed on a clipped destination suggestion; `tap_search_result` now scrolls only the nested Rider search panel and retries the exact result. Second attempt selected both places but the test helper rejected the valid sticky “See Ride Options” CTA at y=2291 on a 2400px screen (system-navigation boundary y=2304). Latest helper adds an allowlist for four Rider bottom actions while retaining the system-navigation cutoff, with unit tests for allowed, disallowed and system-navigation targets. The latest Mobile run is pending; no ride quote or RideRequest has yet been proven by the emulator.
- S01–S15 and G1–G6 remain open. Live service-area policy, production Valhalla configuration/health, website browser journey, native fare/confirmation flow, route invalidation/failure cases, native Driver device proof and production monitoring/release approvals remain outstanding.
- No PR was merged. No production database/configuration write, migration, deployment, APK/OTA publication or production provider configuration change was performed.

#### 2026-11-30 — Supply-aware Rider fare options and confirmation revalidation

- Corrected the Rider booking contract: the backend advertises and prices only vehicle classes for which the canonical dispatch candidate pipeline has at least one matchable Driver and active assigned physical Vehicle at the selected pickup, service type and passenger count. It uses the same candidate pool and ranker as dispatch; online/profile-only presence is not sufficient.
- Backend tier grouping is authoritative: Economy/Comfort → Ordinary; Premium/Luxury → VIP; Van → Group; Bus → Bus. Responses include only available classes and aggregate eligible-driver count plus capacity/luggage ranges. The Rider clients render the backend group metadata and do not define their own eligibility tiers.
- Confirmed read-only boundary: quote discovery creates no request, search cycle, booking, invoice, offer, notification or reservation. A single road route is measured for eligible options; zero supply returns `NO_SUPPLY` without manufacturing fares.
- RideRequest-first and Booking-first confirmation recheck the exact selected class before persistence. The shared session API now preserves the typed `NO_SUPPLY` code and returns 409; the Native bearer endpoint already maps the same conflict. Dispatch starts only after successful confirmation, then performs its own current eligibility/assignment checks.
- PR #167 backend test corrections: fixed a duplicate-active-vehicle test fixture, added missing fresh GPS/vehicle/capacity facts to matching/driver tests, bounded the synthetic licence-plate fixture to the database column, and corrected the shared RideRequest conflict response. Latest transport PostgreSQL run [#46415337183](https://github.com/twikirize/afcon360/actions/runs/46415337183) passed **505 tests / 0 failures on PostgreSQL 15** and **505 / 0 on PostgreSQL 18**. Native-auth run [#46415337218](https://github.com/twikirize/afcon360/actions/runs/46415337218) passed PostgreSQL 15 login/registration and PostgreSQL 15/18 row-lock jobs.
- Ported the shared API/test corrections to Native Rider PR #172 and updated its disposable Android E2E seed with one synthetic approved/online Driver, fresh location, active assigned Comfort Vehicle and history row. This lets the UI test exercise only a legitimately matchable class in the isolated test database. The Native Rider's exact-head PostgreSQL, native-auth and mobile-workspace CI are not yet final; do not count the Android fare → request journey as passed until evidence arrives.
- Reviewed Rider presentation: website code on PR #167 renders backend group labels, eligible-driver count and capacity; Native `VehicleCard` renders the same group/count/capacity/luggage facts. VIP selection uses backend `vehicle_group`. Both branches remain draft/unmerged.
- Scheduled ride qualification: visible availability is explicitly a current supply snapshot, not a reservation or promise of future supply; scheduled dispatch checks again in its lead window. Do not report future availability as guaranteed.
- No PR merge, production DB/configuration write, migration, deployment, APK build/release, OTA publication, branch rewrite or force-push performed.

---

#### 2026-11-30 — Remove duplicate Rider route and service-area requests

- Rider website: pickup/destination changes now invalidate the currently displayed quote route only. The browser no longer calls `POST /api/transport/route-preview`; it waits for the single `ride-options` response and displays that response's quote-bound road geometry, distance, duration, provider and route identity. The legacy route-preview API remains registered for compatibility; this website flow no longer invokes it.
- Native Rider: removed the separate GPS/map-pin `/geo/api/service-area/check` request before ride-options. Kept signed-in session revalidation through `authClient.getMe()` and retained the fresh transport-scoped service-area verdict used by `PlaceSearchField` for search candidate selection.
- Server authority: verified `RideOptionsResource` calls `assess_service_area_trip(..., service="transport")` and rejects unsupported trips before calling `measure_road_route`. Skipping the client preflight does not bypass service-area policy.
- Added website regression coverage for no preliminary route request, quote-bound route display and stale-geometry invalidation; strengthened the Native Rider route contract to require no duplicate preflight and to verify backend service-area enforcement before road measurement.
- Code changes are on the existing PR #167 and PR #172 work branches only. CI has been triggered by the branch updates and must pass on the new heads before this optimization is considered verified. No PR merge, production configuration/database change, migration, deployment, OTA or APK publication was performed.

## 17. Final definition of done

AFCON360's Rider–Driver road-distance work is complete only when all the following are true:

- [ ] The passenger fare is based on a valid GEO driving route, with no straight-line fallback.
- [ ] The Rider sees the route, road distance, and passenger-trip duration that belong to the selected fare quote.
- [ ] The accepted booking retains a verifiable reference to the exact route used for that quote.
- [ ] The assigned Driver sees the same passenger-trip route identity/facts, subject to the correct trip phase.
- [ ] Driver-to-pickup ETA is separate, current, and clearly labelled.
- [ ] Straight-line distance is retained only for the intended proximity/matching uses and is covered by tests.
- [ ] Service-area checks are active and enforced server-side in the intended operating area.
- [ ] Rider website, native User APK, Driver PWA, and native Driver APK have each passed their applicable end-to-end scenarios.
- [ ] Routing provider health and production behavior are proven in the actual target runtime.
- [ ] All six closure gates are checked, evidence is recorded, and release actions have explicit approval.

**Until these criteria are met, describe the work as “partially implemented / in progress,” not “fully complete.”**
