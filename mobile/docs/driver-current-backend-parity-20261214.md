# Driver native app — current backend and PWA parity record

**Audit date:** 2026-12-14  
**Backend source:** `main` at `de8c2bb9ca2b9981fbb5423e68b50399cb3da6e2` (post-#231)  
**Native source baseline:** `feat/native-driver-app-integration-20261108` at `07ea8f2384a1983bf771f2275f13d635778e06f4`  
**Purpose:** Record the current server-owned Driver contracts and the native implementation obligations. This is a client-only parity record; it does not authorize backend edits, migrations or deployments.

## Recent merged work reviewed

| PR | Merged improvement | Native-client consequence |
|---|---|---|
| #55 | Truthful recent-demand heatmap | Render only server-supplied aggregate demand; do not infer supply or expose rider points. |
| #56 | GEO place search and demand-intensity filters | Keep place search and match the PWA thresholds: high 10+, medium 6–9, low 3–5. |
| #78 | Driver trip-history and demand parity APIs | Use the authenticated Driver endpoints for upcoming/recent/all trips and aggregate demand. |
| #167 | Preserve fare route identity and authorize Driver route access | Display only server-verified road-route snapshots; never substitute straight-line routes. |
| #185 | Vehicle verification and go-live eligibility gates | Render the dynamic server checklist; do not calculate or bypass eligibility in the app. |
| #187 | Assigned vehicle class authoritative for supply | Present the actual current assigned vehicle; profile vehicle-class preferences are not the live supply authority. |
| #204 | Assigned vehicle class in nearby Driver cards | Keep vehicle-class presentation tied to assignment projections. |
| #208 | Authenticated self-location publishing | Publish only through the authenticated self endpoint and let the backend enforce ownership and online state. |
| #209 | Driver document-expiry notifications | Display Transport notifications supplied by the authenticated inbox. |
| #215 | Correct Driver names in assignment notifications | Display the current subject/body returned by the notification API; do not reconstruct identity client-side. |
| #217 | Mount passenger and pickup route panels on Trips | Show the passenger route separately from the Driver-to-pickup route and ETA. |
| #220 | Driver-native CI, authenticated journey and preview OTA isolation | Keep the dedicated Driver identity, branch gates and trusted APK process. |
| #229 | Resilient realtime fallback on Trips | Keep HTTP refresh/polling available when realtime is degraded. |
| #230 | Boot-safe Redis degradation and idempotent notification retries | Treat transient service degradation honestly and deduplicate inbox presentation by stable notification reference. |
| #231 | Canonical host redirects and browser session-cookie scope | This changes browser cookie/proxy behaviour, not the Driver Bearer-token client; do not port browser session-cookie handling into native authentication. |

## Current server contracts the native app consumes

All protected calls use the Driver Bearer-token client. Flask, Transport and Wallet remain authoritative.

| Driver work area | Current endpoint(s) | Client responsibility |
|---|---|---|
| Home/readiness | `GET /api/mobile/v1/driver/me` | Render identity, readiness, performance, operational preferences, compliance and the current assigned-vehicle projection. |
| Availability | `POST /api/mobile/v1/driver/status` | Submit the requested online/available transition; display server rejection and the returned checklist. |
| Offers | `GET /api/mobile/v1/driver/offers`; accept/decline endpoints | Display server-calculated fare presentation and respond using booking references. |
| Location | `POST /api/mobile/v1/driver/location` | Send a fresh foreground device observation; do not send location while offline or in the background. |
| Map | `GET /api/mobile/v1/driver/map-config`; `GET /api/mobile/v1/driver/demand/cells`; `GET /geo/api/geocode` | Render configured tiles, place-search results and the server's thresholded aggregate cells. The native demand filter is presentation-only. |
| Active trip and history | `GET /api/mobile/v1/driver/trips/active`; `GET /api/mobile/v1/driver/trips?scope=upcoming\|recent\|all` | Render the current trip, scheduled work, pickup timezone and safe history projection. |
| Road navigation | `GET /api/mobile/v1/driver/trips/{booking_reference}/route`; `GET /api/mobile/v1/driver/trips/{booking_reference}/pickup-route` | Keep accepted passenger route and Driver-to-pickup route separate. Require verified road-network facts. |
| Trip actions | `POST /api/mobile/v1/driver/trips/{booking_reference}/status`; cash-receipt endpoint | Ask the server to validate every transition, grace period and receipt. |
| Earnings | `GET /api/mobile/v1/driver/earnings` | Display captured earnings grouped by currency; never add different currencies together or calculate payment authority in the app. |
| Assignments/vehicles | `GET /api/mobile/v1/driver/assignments`; vehicle switch/register/update and marketplace endpoints | Use public vehicle identifiers, server ownership checks, current assignment and verification outcomes. |
| Notifications | `GET /api/mobile/v1/driver/notifications`; read/read-all endpoints | Display server-provided notification title/body/priority and use opaque notification references. |
| Incidents | `GET/POST /api/mobile/v1/driver/incidents` | Submit the driver's own report; identity and ownership are server-derived. |

## Go-live and vehicle authority

The `/driver/me` projection calls the canonical Transport `can_go_live(profile)` service. The returned checklist is dynamic and can include identity/KYC, blocked-state, compliance approval, valid licence, support verification, vehicle assignment and configured vehicle-verification requirements. The app must render the current checks and their hints without hard-coded KYC tiers or local eligibility decisions.

Assigned vehicle identity/class comes from the current assignment projection. Driver profile vehicle-class preferences are not a substitute for the assigned vehicle. Vehicle marketplace registration, ownership, assignment and go-live verification remain separate server concerns.

## Location safety

The native publisher remains foreground-only. It confirms online state using `/driver/me`, requests foreground permission, and publishes through `/driver/location`. The authenticated write contract currently validates and passes only `latitude`, `longitude`, `accuracy`, `speed`, `heading` and `client_ts` to TrackingService, and returns HTTP 204 after success. The current endpoint does not implement the PWA JavaScript extra `observation_id` or `idempotency_key`; the native client must not send or rely on those fields until the backend contract is extended and tested. Server validation, ownership, online-state guard, timestamp handling and TrackingService persistence remain authoritative. A GPS or network failure must not stop the rest of the Driver workspace; the app should expose a truthful degraded/retry state and should never replay stale coordinates.

## Local development connection

Internal preview Driver builds expose Connection Settings. Server changes must be checked through `GET /api/health/ready` before changing the saved API origin. Plain HTTP is restricted to private IPv4 port 5000 or an explicit USB ADB reverse loopback on `127.0.0.1:5000`. Metro is separate from the API origin and is exposed only by the dedicated Driver development-client identity/channel.

## Release and reproducibility gates

- Driver changes enter `feat/native-driver-app-integration-20261108` through a focused app-only PR.
- The trusted Driver APK workflow must trigger for Driver app/screens/services source changes, not only native configuration changes.
- The exact merged commit must pass Driver dependency/TypeScript/contract/export gates and the real Android authenticated journey (login, protected Driver reads, process restart/session restore and logout).
- The trusted APK must be built from that exact commit with the dedicated Driver package and EAS project, EAS-managed signing, verified package/min/target SDK and SHA-256 recorded.
- The current Driver workspace has no committed `mobile/pnpm-lock.yaml`; CI currently warns and uses `pnpm install --no-frozen-lockfile`. A committed lockfile is still required for fully reproducible dependency resolution and should be treated as a release-readiness follow-up, not hidden by weakening CI.
- Preview server selection, cleartext HTTP and Metro access must not be enabled in a production identity. Production publishing/store submission and backend deployments remain separate approved operations.
