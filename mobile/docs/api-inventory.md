# AFCON360 native API inventory

**Implementation branch:** `feat/native-mobile-apps-20261104` (PR #21, draft, not merged/deployed). Original source baseline inspected at `37f5d2c3b6ad606a6fa269693f6416aacce6c8f2`.

Protected native client routes under `/api/mobile/v1` are bearer-only and pin Flask-Login request identity to the validated bearer-token owner. Public exceptions are the password-reset request/confirmation endpoints and the existing anonymous GEO place-search route. Existing domain resources/services remain authoritative.

**Reconciled 2026-12-11** against this checkout at `324cfa22` (`work/ride-detail-parity-20261210`): the Driver section was found to list 9 of the 26 routes actually registered, and a loose `driver_routes.txt` dump circulating in the sibling `afcon360_app` checkout listed 21 of 26 with no HTTP methods. Both were merged into the single table below, which is now the canonical driver route reference; do not keep a second list.

## Identity and session

The browser-only exchange endpoint is `POST /auth/mobile-handoff/exchange` (outside the native API prefix); the app opens `/auth/mobile-handoff#handoff=<one-time-code>`. The browser removes the fragment before a same-origin, CSRF-protected exchange.

| Capability | Native route | Current implementation |
|---|---|---|
| Password sign-in | `POST /auth/login` | Uses existing `authenticate_user()`, account lockout and device session. |
| Password reset request | `POST /auth/password-reset/request` | Enumeration-safe username/email lookup; 6-digit code sent to the registered email address. |
| Password reset confirm | `POST /auth/password-reset/confirm` | Five-attempt, 10-minute OTP verification; password rules and session revocation are server-owned. |
| MFA | `POST /auth/mfa/verify` | TOTP/backup codes only. SMS MFA remains unsupported by the canonical Auth verifier. |
| Refresh | `POST /auth/refresh` | Rotating, one-use opaque refresh tokens; replay revokes the device session. |
| Logout | `POST /auth/logout` | Revokes current Identity device session and Auth server session. |
| Identity | `GET /auth/me` | Minimal user identity and eligible contexts. |
| Native website handoff | `POST /auth/web-handoff` | Bearer-protected issuance of a 60-second, single-use browser handoff code; the code is not a native access or refresh token. |
| Account closure | `POST /auth/account-deletion` | Shared closure service, reauth, MFA, session/API-key revocation, identifier scrubbing and record retention controls. |
| Web deletion resource | `GET/POST /apps/delete-account` | Public information page; POST requires signed-in owner, current password, confirmation and TOTP when enabled. |

## User

| Capability | Native route | Domain owner / behavior |
|---|---|---|
| Search places | `GET /geo/api/geocode` | GEO; provider-evidenced results and required attribution. |
| Fare discovery | `POST /transport/ride-options` | Transport; signed quote, no driver availability lookup or matching. |
| Payment readiness | `POST /transport/payment-methods/options` | Transport adapter delegates to Wallet certification. |
| Request ride | `POST /transport/ride-requests` | Request-first Transport service; signed quote, resolved geocode evidence, idempotency, Wallet invoice, profile/KYC gate. |
| Track request | `GET /transport/ride-requests/<reference>` | Rider-owned state; driver/vehicle detail only when assigned. |
| Activity | `GET /activity` | Recent ride requests and converted booking/payment data. |
| Booking detail | `GET /transport/bookings/<reference>` | Existing owner-scoped booking reader. |
| Retry Wallet settlement | `POST /transport/rides/<reference>/payment/settle-wallet` | Existing Wallet-owned settlement; server amount/currency. |
| Wallet balance | Existing `GET /api/wallet/me` | Existing Wallet balance reader; no client calculation. |

## Driver

Every route below is the complete `"/driver..."` surface registered on
`mobile_api_bp` in `app/auth/mobile_api.py` (prefix `/api/mobile/v1`), reconciled
against that file and against `mobile/apps/driver` on 2026-12-11. "Called" names
the driver-app file that requests it today; "no" means the backend serves it but
the native client does not use it yet.

| Capability | Native route | Method | Called by driver app | Behavior / owner |
|---|---|---|---|---|
| Driver home/readiness | `/driver/me` | GET | `app/(tabs)/index.tsx` | Resolves current driver's profile; uses `can_go_live()`. |
| Offer polling | `/driver/offers` | GET | `app/(tabs)/index.tsx` | Existing legacy + request-first offer services. |
| Accept offer | `/driver/offers/<reference>/accept` | POST | `app/(tabs)/index.tsx` | Existing assignment and offer ownership/expiry validation. |
| Decline offer | `/driver/offers/<reference>/decline` | POST | `app/(tabs)/index.tsx` | Existing assignment and offer ownership/expiry validation. |
| Availability | `/driver/status` | POST | `app/(tabs)/index.tsx` | Existing go-live and provider status services; no client-selected driver ID. |
| Foreground GPS | `/driver/location` | POST | `app/(tabs)/index.tsx`, `src/map/DriverTripRoutePanel.tsx` | Existing TrackingService; user-initiated while using app only. |
| Active trip | `/driver/trips/active` | GET | `app/(tabs)/index.tsx`, `app/(tabs)/trips.tsx` | Own assigned trip or completed unpaid cash receipt belonging to the completing driver. |
| Trip state | `/driver/trips/<reference>/status` | POST | `app/(tabs)/trips.tsx` | Existing Transport trip transition table. |
| Cash receipt | `/driver/trips/<reference>/payment/confirm-cash` | POST | `app/(tabs)/trips.tsx` | Existing Wallet invoice receipt; only after completion and actual cash handover. |
| Earnings | `/driver/earnings` | GET | `app/(tabs)/earnings.tsx` | Completed + captured trips grouped by currency. |
| Passenger route | `/driver/trips/<reference>/route` | GET | `src/map/DriverTripRoutePanel.tsx` | Not re-traced this pass; client validates `road_network` and sends `cache: "no-store"`. |
| Driver-to-pickup route | `/driver/trips/<reference>/pickup-route` | GET | `src/map/DriverTripRoutePanel.tsx` | Not re-traced this pass; client gates it on `canNavigateToPickup`. |
| Map config | `/driver/map-config` | GET | `src/map/DriverTripRoutePanel.tsx` | Not re-traced this pass. |
| Trip history | `/driver/trips` | GET | no | Not re-traced this pass. |
| Assignments | `/driver/assignments` | GET | no | Not re-traced this pass. |
| Demand heat cells | `/driver/demand/cells` | GET | no | Not re-traced this pass. See also `geo_bp` `/geo/demand/cells`. |
| Vehicles list/add | `/driver/vehicles` | POST | no | Not re-traced this pass. |
| Vehicle update | `/driver/vehicles/<vehicle_public_id>` | PUT | no | Not re-traced this pass. |
| Vehicle switch | `/driver/vehicles/switch` | POST | no | Not re-traced this pass. |
| Marketplace vehicles | `/driver/marketplace/vehicles` | GET | no | Not re-traced this pass. |
| Marketplace apply | `/driver/marketplace/vehicles/<listing_public_id>/apply` | POST | no | Not re-traced this pass. |
| Notifications | `/driver/notifications` | GET | no | Not re-traced this pass. |
| Notification read | `/driver/notifications/<notification_ref>/read` | POST | no | Not re-traced this pass. |
| Notifications read-all | `/driver/notifications/read-all` | POST | no | Not re-traced this pass. |
| Incidents read | `/driver/incidents` | GET | no | Not re-traced this pass. |
| Incidents report | `/driver/incidents` | POST | no | Not re-traced this pass. |

Rows marked "Not re-traced this pass" are confirmed to exist and to be registered
under `/api/mobile/v1`, but their server-side behaviour was not read during this
reconciliation — trace them in `app/auth/mobile_api.py` before documenting or
changing that behaviour. 13 of the 26 routes are consumed by the native driver app
today; the remaining 13 are backend surface the app does not use yet.

### Driver surfaces outside the native contract

These are server-rendered web/admin routes that mention drivers but are **not**
part of `/api/mobile/v1` and must not be called from either Expo app.

| Route | Method | Owner |
|---|---|---|
| `/admin/transport-admin/drivers` | GET | `app/admin/route_modules/transport_admin.py` |
| `/admin/transport-admin/drivers/<int:driver_id>/verify` | POST | `app/admin/route_modules/transport_admin.py` |
| `/admin/transport-admin/drivers/<int:driver_id>/reject` | POST | `app/admin/route_modules/transport_admin.py` |
| `/admin/moderator/transport/drivers` | GET | `app/admin/moderator/routes.py` (nested under `/admin`) |
| `/admin/moderator/transport/driver/<int:driver_id>` | GET | `app/admin/moderator/routes.py` |
| `/onboarding/driver` | GET, POST | `app/auth/onboarding_routes.py` |
| `/onboarding/driver/step/<int:step>` | GET, POST | `app/auth/onboarding_routes.py` |
| `/events/<event_ref>/available-drivers` | GET | `app/events/assignment.py` (nested under `/events`) |
| `/kyc/driver/kyc-status` | GET | `app/kyc/routes.py` |

## Not yet implemented

- Wallet deposits, withdrawals, transfers, transaction history, refunds and PIN flows.
- Native accommodation, event/ticket and tourism booking.
- Push notifications/APNs/FCM, device token registration and real-time trip streaming.
- Continuous/background driver location.
- Native SMS MFA support until Auth has a complete verified SMS-login contract.
- Physical device tests, live-like auth/booking/deletion end-to-end tests, EAS project linking and store release.
