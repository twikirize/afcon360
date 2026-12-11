# Native User account-workspace parity

**Work branch:** \`feat/native-user-account-workspace-20261210\`  
**Parent:** \`feat/native-user-app-integration-20261108\`  
**Purpose:** introduce the signed-in User website's left-navigation/right-content workspace as an additive native experience. This branch is isolated and must not be merged without review and explicit approval.

## Website reference

The signed-in website shell is defined by:

- \`templates/user/base_user_dashboard.html\` — left navigation and right content pane.
- \`templates/user/user_dashboard.html\` — Home and Events sections.
- \`static/js/modules/user/dashboard-shell.js\` — in-pane navigation, pane loading, browser history and mobile drawer behavior.

The website's main service links are Home, Events, Wallet, Rides, Stays and Tourism. The lower account group contains Public Profile, Account, Edit Profile and Settings. The website loads selected content in the right pane without navigating away from the shell.

## Native implementation

The new route group \`mobile/apps/user/app/(workspace)/\` is an authenticated, additive shell. It is opened only by an explicit **Try the workspace navigation** action in the existing signed-in Account screen; the app's normal launch route and existing bottom-tab navigation are unchanged.

- Wider screens use a persistent left navigation pane.
- Phone screens use an off-canvas drawer with a scrim, matching the website's responsive pattern.
- Selecting a menu item replaces the right-hand route while the shell stays mounted.
- A return-to-app action exits the preview to the existing native Home experience.
- Existing native Home, Events, Wallet, Rides, Stays, Account and Settings screens are reused instead of creating parallel data or transaction logic.

## Service readiness and hand-offs

| Workspace destination | Native behavior on this branch |
|---|---|
| Home | Reuses the existing native Home screen. |
| Events | Reuses the existing native Events screen and its current API client/commitment rules. |
| Wallet | Reuses the existing canonical Wallet client and native Wallet screen. |
| Rides | Reuses the native Rider screen; quote, route, payment and request authority remain server-side. |
| Stays | Reuses the existing native Stays screen and its current API client. |
| Tourism | Shows a truthful native availability notice and offers an explicit, labelled website hand-off. |
| Public Profile | Keeps the destination in the right pane and offers an explicit website hand-off; native profile APIs/screens are not claimed. |
| Account | Reuses the existing native Account screen. Its existing account/security website hand-offs are unchanged. |
| Edit Profile | Offers an explicit website hand-off until the native profile-edit contract exists. |
| Settings | Reuses the existing native app Settings screen. |

The workspace does not pretend that a website hand-off is a native implementation. The installed app's existing service screens may still be subject to their separately documented backend/API and device acceptance gates.

## Test path

1. Install/run a build made from this feature branch.
2. Sign in and open the existing **Account** tab.
3. Tap **Try the workspace navigation**.
4. Verify the left-pane destinations, right-pane changes, active selection, phone drawer behavior, screen safe areas, Android back behavior and return-to-app action.
5. Check the existing navigation contract and full Mobile workspace CI on the draft PR.

## Explicit boundaries

- No changes to website templates, Flask routes, backend APIs, models, migrations, production configuration or database.
- No change to the existing app launch route or the existing tab navigator.
- No automatic website opening. Website destinations require an explicit user tap and are visibly labelled.
- No APK publication, Preview OTA publication, production deployment, PR merge or application-store action is part of this work.
- The draft PR is an integration/test link to the canonical Native User branch, not approval to merge.


## Backend integration dependencies

- The native integration base receives the timestamp-only `/api/mobile/v1/auth/me` correction through PR #196. PR #195 is the corresponding correction on backend `main`; merging #195 alone did not update this native integration base.
- The ride-rating UI is only a client surface. The backend rating endpoint, input validation, race-safe aggregate refresh and their PostgreSQL tests must be merged separately before this UI is released.
- Re-run Mobile workspace CI against the updated `feat/native-user-app-integration-20261108` base and complete the authenticated Android journey before considering this PR ready to merge or publish.
