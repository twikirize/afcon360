# Native User account-workspace parity

**Integrated work branch:** `integration/native-user-account-ride-parity-20261211`  
**Pull request:** #194 (draft; do not merge without approval)  
**Parent:** `feat/native-user-app-integration-20261108`  
**Purpose:** provide one authenticated native User workspace with the same left-navigation/right-content pattern as the signed-in website, while routing each item to its real module screen or explicitly identified website destination.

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
| Rides | Existing authenticated Activity / My Rides dashboard, loading the user's ride requests and bookings from `/api/mobile/v1/activity`. Each ride opens its existing status/detail route. **Book a ride** links to the existing server-authoritative ride booking flow. |
| Stays | Existing native Stays screen in dashboard mode. The signed-in guest's accommodation bookings appear first, with the real property search, quote and booking flow below. |
| Tourism | Explicit, labelled hand-off to the live Pamoja Tourism service at `/tourism`. No native customer tourism-booking API/dashboard is exposed by the current mobile contract, so the app does not show fabricated bookings or a placeholder dashboard. |
| Become a Partner | Explicit, labelled hand-off to the existing partner onboarding route at `/onboarding/choose`. No parallel native partner application is created. |
| Public Profile | Explicit hand-off to the existing public profile at `/profile/me`. |
| Account | Existing native Account tab, including the account/security controls and existing labelled account-page hand-offs. |
| Edit Profile | Explicit hand-off to the existing profile editor at `/profile/edit` until a native profile-edit API contract is available. |
| Settings | Explicit hand-off to the exact user-dashboard settings pane at `/settings-pane`. Native app version/update and preview connection controls remain under Account → App settings. |

## Workspace behavior

- The workspace is opened only by the existing **Account → Dashboard → Open full dashboard** action. The app does not create a second install, EAS project, login or Wallet.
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
   - Rides shows the user's trips, opens trip details, and Book a ride opens the current ride flow.
   - Stays shows the user's bookings first and still allows property search/booking.
   - Tourism, Partner, Public Profile, Edit Profile and Settings open their exact labelled Pamoja destinations.
   - Account uses the existing Account tab and its app settings remain available.
   - Home returns the existing native User Home dashboard.
4. Verify wide-screen persistence, phone drawer behavior, active route indication, Android Back and return-to-app Home.

## Boundaries and remaining integration gates

- Flask/PostgreSQL remains authoritative. No client-side balance, fare, availability or booking calculations are introduced.
- No website templates, Flask routes, APIs, models, migrations, backend tests or production configuration are changed in this mobile PR.
- The native profile editor and tourism customer-booking dashboard are not claimed as native features without their corresponding API contracts.
- Any required backend contract correction is a separate PR against backend `main`; this branch remains native-client-only.
- No APK publication, OTA publication, production deployment, PR merge or store action is included.
- The authenticated Android device journey remains a release gate; passing static checks/CI alone is not device acceptance.
