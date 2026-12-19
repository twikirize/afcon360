# Native User account-workspace parity

**Integrated work branch:** `integration/native-user-account-ride-parity-20261211`  
**Pull request:** #194 (draft; do not merge without approval)  
**Parent:** `feat/native-user-app-integration-20261108`  
**Purpose:** provide one authenticated native User workspace with the same left-navigation/right-content pattern as the signed-in website, while making Dashboard a first-class destination in the five-item native bottom navigation.

## Website reference

The signed-in website shell is defined by:

- `templates/user/base_user_dashboard.html` — left navigation and right content pane.
- `templates/user/user_dashboard.html` — Home and Events sections.
- `static/js/modules/user/dashboard-shell.js` — in-pane navigation, pane loading, browser history and mobile drawer behavior.

The website navigation includes Home, Events, Wallet, Rides, Stays, Tourism, Become a Partner, Public Profile, Account, Edit Profile and Settings.

## Native navigation and destination map

| Workspace item | Actual destination |
|---|---|
| Home | Existing native User Home dashboard. |
| Events | Existing native Events screen in dashboard mode. The signed-in user's ticket registrations, status/payment state and QR ticket view appear first; event discovery and registration remain available below. |
| Wallet | Existing native Wallet tab and canonical Wallet API. This reuses the app's already implemented Wallet; it does not create a second wallet. |
| Rides | The single native **My Trips** and rider-activity destination, consolidating the former Activity view with the PWA Rides pane: Upcoming, Past, route/reference search, View/Track actions and Book a Ride. It loads owner-scoped request-first and booking-first records from `/api/mobile/v1/activity` and routes each item to its existing status/detail screen. The current native feed returns at most 30 combined items; the screen discloses this limit. Full-history server-side search/pagination requires a separate backend API enhancement and is not claimed as complete native parity yet. |
| Stays | Existing native Stays screen in dashboard mode. The signed-in guest's accommodation bookings appear first, with the real property search, quote and booking flow below. |
| Tourism | Explicit, labelled hand-off to the live Pamoja Tourism service at `/tourism`. No native customer tourism-booking API/dashboard is exposed by the current mobile contract, so the app does not show fabricated bookings or a placeholder dashboard. |
| Become a Partner | Explicit, labelled hand-off to the existing partner onboarding route at `/onboarding/choose`. No parallel native partner application is created. |
| Public Profile | Explicit hand-off to the existing public profile at `/profile/me`. |
| Account | Existing native Account tab, including the account/security controls and existing labelled account-page hand-offs. |
| Edit Profile | Explicit hand-off to the existing profile editor at `/profile/edit` until a native profile-edit API contract is available. |
| Settings | Explicit hand-off to the exact user-dashboard settings pane at `/settings-pane`. Native app version/update and preview connection controls remain under Account → App settings. |

## Workspace behavior

- The workspace is opened directly by **Dashboard** in the primary native bottom navigation (Home, Dashboard, Explore, Wallet, Account). The Account page retains its existing dashboard shortcut for continuity; it is no longer the only entry point. The app does not create a second install, EAS project, login or Wallet.
- On phones, the same five-item primary bottom navigation stays visible throughout workspace pages. Dashboard remains selected while navigating its Home, Events, Wallet, Rides, Stays, Tourism and account panes; selecting Home, Explore, Wallet or Account returns to the corresponding existing native tab.
- Activity is no longer a separate bottom-tab destination. Existing Activity links redirect to the canonical Dashboard → Rides screen, so trip-history capability is neither discarded nor duplicated.
- Wider screens use a persistent left navigation pane.
- Phone screens use an off-canvas drawer with a scrim.
- Selecting a native destination changes the right-hand route while the workspace shell stays mounted.
- Website-only destinations remain in the right pane as clearly labelled hand-offs and open only after an explicit tap.
- Returning to app Home exits the workspace and returns to the existing native tabs.

## Validation plan

1. Run `node mobile/scripts/check-navigation-contracts.mjs`.
2. Run the User app TypeScript check and full Mobile workspace CI on the current PR head.
3. On an authenticated Android device, select every navigation item and verify:
   - Events shows the user's tickets/QR section first and can browse events.
   - Wallet opens the existing Wallet, not a duplicate.
   - Rides shows distinct Upcoming and Past sections, searches by route/destination/reference, opens View/Track details, and Book a Ride opens the current ride flow. When the native endpoint returns its 30-item cap, the limit is disclosed rather than presenting the feed as complete history.
   - Stays shows the user's bookings first and still allows property search/booking.
   - Tourism, Partner, Public Profile, Edit Profile and Settings open their exact labelled Pamoja destinations.
   - Dashboard opens directly from the second primary tab; Rides contains the merged Activity and My Trips history; the bottom bar remains available while navigating workspace panes.
   - Account uses the existing Account tab and its app settings remain available.
   - Home returns the existing native User Home dashboard.
4. Verify wide-screen persistence, phone drawer behavior, active route indication, Android Back and return-to-app Home.

## Boundaries and remaining integration gates

- Flask/PostgreSQL remains authoritative. No client-side balance, fare, availability or booking calculations are introduced.
- No website templates, Flask routes, APIs, models, migrations, backend tests or production configuration are changed in this mobile PR.
- The native profile editor and tourism customer-booking dashboard are not claimed as native features without their corresponding API contracts.
- The current native `/api/mobile/v1/activity` endpoint returns at most 30 combined request-first and booking-first records. Full PWA history parity (server-side search and paginated past trips over the larger PWA history window) requires a separate backend contract/implementation PR against `main`; this branch remains native-client-only and must not claim complete history until that endpoint is available.
- Any required backend contract correction is a separate PR against backend `main`; this branch remains native-client-only.
- No APK publication, OTA publication, production deployment, PR merge or store action is included.
- The authenticated Android device journey remains a release gate; passing static checks/CI alone is not device acceptance.


## Android E2E OTA startup and bundle provenance

- The reusable User E2E APK cache is keyed by the stable CI-only channel (`afcon360-user-e2e`), Expo native fingerprint and build recipe. Each PR maps that channel to its own EAS branch (for example, `afcon360-user-e2e-pr-271`) and the authenticated-journey job serializes channel remapping. Do not include the JavaScript source commit/hash in the APK cache key: JavaScript/TypeScript navigation changes must publish to the PR branch and reuse a compatible APK.
- The primary CI job publishes the current bundle to the PR-specific EAS branch behind the stable E2E channel before the Android matrix starts. This is an isolated CI test route, not the user-facing Preview or Production channel. The matrix installs the exact verified APK and checks that the current update is loaded by looking for the Dashboard tab on the first Home screen.
- Before first app launch, the Android journey waits for two consecutive successful DNS resolutions of `u.expo.dev`. This prevents an early emulator DNS failure from silently making the app use the older embedded JS bundle.
- If the EAS Update host cannot be resolved within the bounded readiness window, the journey records an infrastructure failure; it does not rebuild the APK or count the embedded fallback as proof that the current OTA update was tested.
- The journey fails closed if the first Home screen still exposes the legacy Activity tab. A missing Dashboard label must never be replaced with a positional tap into the legacy tab slot.
- A native rebuild is considered only when the native fingerprint/build recipe is incompatible, no verified compatible APK exists, or an operator explicitly requests a candidate rebuild after the required test gates.
