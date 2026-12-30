# NATIVE-USER-MORE-ACCOUNT-01 — Contract

**Status:** APPROVED FOR IMPLEMENTATION  
**Owning workstream:** Native User mobile application  
**Contract path:** docs/mobile/nodes/NATIVE-USER-MORE-ACCOUNT-01-contract.md  
**Prepared at:** Human owner's explicit request  
**Approval:** Human owner approved on 2026-12-30 and clarified that More is only for application/system management.  
**Implementation baseline:** feat/native-user-app-integration-20261108 at 40f966b3976a2d21af630aa4e547161443ccf42c  
**Donor reference:** twikirize/afcon-react-final@main, reviewed at 0d5d2b1590974d1fe19549a887738d6f24c63c63

---

## 1. Guarantee

The fifth bottom-navigation destination becomes **More**, a focused application/system management area. Preserve the existing Expo route identity, /(tabs)/account; change only its visible purpose and label.

More must not become another user account, profile, services, activity, or workspace area. User-facing journeys remain in the authenticated Dashboard workspace. Existing account/profile/identity/security capabilities remain in that Dashboard workspace and are not redesigned in this node.

Preserve the five-item navigation, Dashboard APIs/feed/Next Up/offline behavior, sign-in and session recovery at /login, all existing Dashboard Account capabilities, and honest preference/update outcomes.

No backend, database, Wallet, Driver, PWA, production, release, or OTA publishing behavior is in scope.

## 2. Current Behavior

The baseline inspected on feat/native-user-app-integration-20261108 at 40f966b3976a2d21af630aa4e547161443ccf42c has these relevant characteristics:

1. The fifth tab route is /(tabs)/account, currently labelled Account in the tab navigator and custom PamojaTabBar.
2. The tab Account screen combines user profile/security/verification/workspace functions with app settings, privacy, Dashboard navigation, and the signed-out sign-in surface.
3. The workspace Account route currently re-exports the tab Account page, so the Dashboard workspace has no distinct route-owned Account screen component.
4. The Home header already routes signed-in users to /(workspace)/account and signed-out users to /login.
5. The authenticated workspace drawer includes Account, profile, settings, partner, and sign-out destinations.
6. The Dashboard has dedicated Next Up, unified feed, owner-scoped offline data, account-owner guards, and independent domain retry behavior.
7. The donor More page contains useful app preferences and system controls, but some donor support/legal links are marked pending or unverified.

## 3. Scope-In

### 3.1 More tab and route identity

- Change the visible fifth-tab label and accessibility label from Account to More.
- Preserve route name/key account and path /(tabs)/account.
- Use a settings/more-appropriate icon without changing the five-tab layout.
- Keep More accessible whether signed in or signed out.
- More contains application/system management only. It must not show a user profile, Manage account action, sign-in form, activity, booking, Wallet, or service shortcut.

### 3.2 More application/system management screen

Create the More screen at the existing /(tabs)/account route, reusing Pamoja mobile components and accessible native controls.

**Application preferences**
- Language choices: English (en), Français (fr), Kiswahili (sw), and Arabic (ar).
- Region choices: Uganda (UG), Kenya (KE), Tanzania (TZ), Rwanda (RW), Nigeria (NG), Morocco (MA), Egypt (EG), Tunisia (TN), and International (GLOBAL).
- Persist preferences locally with Expo SecureStore and a dedicated versioned key. Validate restored values and fall back to safe defaults when missing or invalid.
- Preferences are selections only. Do not claim the whole app has been translated, Arabic right-to-left layout is complete, or region selection changes wallet/payment currency, FX, routing, or financial calculations.
- A failed SecureStore write must be reported honestly; never claim an unsaved choice was saved.

**App and connection**
- Reuse the existing Version & Updates route at /(service)/settings.
- Show Connection settings only when SERVER_SELECTION_ENABLED is true.
- Keep Metro connection developer-only (__DEV__) and reuse /connection.
- Provide the verified official downloads destination https://www.pamoja.space/download and a platform Share action. Do not invent store listing destinations or claim app-store rating functionality is live.

**Privacy**
- The existing public Privacy notice destination https://www.pamoja.space/apps/privacy may be shown as an external website action.
- Do not describe the draft Privacy notice as legally approved.

**Not included in More**
- User sign-in, profile, identity, verification, security, account, workspace, partner, or account-deletion controls.
- Rides, Events, Stays, Tourism, Wallet, bookings, ticketing, activity history, or personal Dashboard shortcuts.
- Help Center, Contact, Terms, Community Guidelines, ratings, or donor destinations still marked pending/unverified.

### 3.3 Dashboard workspace Account preservation

Keep the existing user Account functionality in the authenticated Dashboard workspace at /(workspace)/account. Extract the existing screen into a reusable workspace component and route the workspace Account page to that component.

This is a relocation of existing presentation into its already-established Dashboard area, not a redesign or expansion of user-account functionality. Preserve:
- Profile identity/status, Public profile, and Edit profile.
- Account overview, Account settings, Change password, and Security centre using the existing secure website handoff.
- Native Identity & Verification at /(service)/verification.
- Existing personalization and Interests/Fan Profile destinations.
- Personal/organization workspace context display and workspace switching.
- Existing Become a Partner handoff.
- Native account deletion at /(service)/delete-account.
- Existing sign-out confirmation and honest remote-revocation failure messaging.

Remove only application/system controls that now belong in More and the redundant Dashboard shortcut from inside the Dashboard Account page. Do not otherwise redesign, rename, or re-scope user features.

The workspace Account route remains behind the authenticated workspace layout. Never expose raw identity-document data, KYC storage details, access/refresh tokens, internal database IDs, or other private implementation data.

### 3.4 Existing entry points and user journeys

- The Home header's signed-in Account shortcut continues to open /(workspace)/account.
- The Home header's signed-out action continues to open /login and the existing sign-in/MFA/session-recovery experience.
- The workspace drawer's Account item continues to open /(workspace)/account.
- The fifth bottom tab opens More; it must not become a second Account entry point.
- User-facing services and activity remain in the existing Dashboard workspace. Do not create parallel service/activity shortcuts in More.
- Product areas whose best placement or interaction model is not settled remain unchanged and are deferred for a separate product/design decision.

### 3.5 Dashboard preservation

WorkspaceHomeView, WorkspaceActivityView, Dashboard API client/types, Next Up contract, feed cursor behavior, offline repositories, owner-scoping guards, independent domain retries, and Explore/Discover behavior are outside this node.

Do not copy or replace the donor's older Native User Dashboard. No Dashboard redesign is authorized.

## 4. Scope-Out

Explicitly excluded:
- Backend endpoints, Flask routes/services, authentication/token changes, session semantics, website templates, or PWA changes.
- Database schema, migrations, production data, or configuration changes.
- Wallet, Transport, Driver, Events, Accommodation, Tourism, or KYC business logic.
- Account-deletion policy, server-side deletion behavior, or security authorization changes.
- Full translation rollout, Arabic RTL implementation, currency/FX changes, locale-driven financial behavior, or server-synced preferences.
- Redesign, relocation, or invention of unsettled user-facing features; these remain unchanged and deferred.
- Unverified Help, Contact, Terms, Community Guidelines, app-store rating, or unverified download destinations.
- Dashboard data, layout, feed ordering, pagination, Next Up, cache, offline, or Activity changes.
- New packages or tooling installations.
- EAS channel changes, OTA publishing, APK/AAB distribution builds, store submissions, deployments, or release configuration.
- Merging to protected branches or publishing any update without separate explicit approval.
- Driver app source, shared Driver behavior, or broad donor repository copying.

## 5. Interface Contract

### Navigation

| Surface | Destination | Rule |
|---|---|---|
| Fifth bottom tab | /(tabs)/account | Label becomes More; route key remains account. |
| Home header → Account (signed in) | /(workspace)/account | Remains the user Account entry point. |
| Home header → Sign in (signed out) | /login | Reuse existing sign-in and recovery flow. |
| Workspace drawer → Account | /(workspace)/account | Remains session-protected; any signed-out workspace route returns to public tabs. |
| More → Version & updates | /(service)/settings | Reuse existing updater; app/device-only settings remain public before sign-in. |
| More → Connection settings | /server-settings | Only when SERVER_SELECTION_ENABLED is true. |
| More → Metro connection | /connection | Developer builds only. |
| More → Privacy notice | https://www.pamoja.space/apps/privacy | Public external page; not represented as legally approved. |
| More → Official downloads | https://www.pamoja.space/download | Use only the verified public destination. |
| Dashboard Account → Verification | /(service)/verification | Existing protected route and secure handoff remain. |
| Dashboard Account → Account deletion | /(service)/delete-account | Existing native reauthentication and confirmation remain. |

Unauthenticated workspace routes remain protected and redirect to `/(tabs)`, preserving public Home/Wallet/More access after logout. The Home header provides the signed-out `/login` entry point. The Version & Updates screen is public because it contains app/device controls only; verification, notifications, account deletion, and trip-specific routes remain protected.

### Local preferences

- Use Expo SecureStore with a dedicated versioned key.
- Validate stored language and region against supported option sets.
- Read/write failures must not crash More. A failed write must not be reported as a successful save.
- Preferences must not alter auth tokens, wallet/payment currency, server locale, routing, or financial calculations.

### External navigation

- Every external website action must be visibly labelled as opening Pamoja/the website.
- Protected user-account pages continue to use createWebsiteHandoffUrl.
- Public legal/download pages may use their verified public URLs.
- Every changed external handoff must be represented in mobile/scripts/check-navigation-contracts.mjs.
- Never activate pending or unverified donor URLs.

### Ownership

- Native User owns More and Dashboard Account presentation/navigation.
- Flask remains authoritative for identity, KYC, authorization, account, verification, deletion, and domain records.
- The client must not infer access or mutate server-owned account state.

## 6. Proof of Done

The work is complete only with evidence on the exact PR head:

1. **Type and workspace checks**
   - Frozen pnpm workspace installation succeeds using the repository's prescribed CI command.
   - Strict Native User TypeScript check passes.
   - Existing mobile static/navigation contracts pass.
   - No shared test fixture or assertion is weakened.

2. **More behavior**
   - Fifth tab is labelled/accessibly announced as More with the existing route identity.
   - More renders signed in and signed out.
   - More contains only application/system controls; no user account/profile, sign-in, service, activity, Wallet, or booking actions.
   - Language and region preferences restore from SecureStore after remount.
   - Invalid stored data falls back safely.
   - SecureStore write failures are visible and do not claim success.
   - UI does not claim translation, RTL, currency changes, or legal approval are complete.
   - Version, connection, developer, privacy, and share/download actions use supported destinations/capabilities.
   - No pending/unverified donor route is active.

3. **Dashboard Account preservation**
   - Existing profile, account/security, verification, personalization, workspace, and partner actions remain reachable from the Dashboard workspace.
   - Account deletion retains native confirmation/reauthentication.
   - Sign-out remains confirmed and recoverable; remote-revocation failure is not reported as confirmed server sign-out.
   - Home header and workspace drawer continue to target /(workspace)/account.
   - Dashboard Account remains protected when signed out.

4. **Regression and isolation**
   - Current Dashboard Next Up, feed, Activity history, owner-scoping, Explore/Discover, and offline-cache behavior remain unchanged.
   - Existing Native User journey/E2E checks pass without weakening assertions.
   - No Native Driver, backend, Wallet, or production files are changed.
   - No OTA, APK distribution, EAS update, store release, or deployment is performed.

5. **Review evidence**
   - PR lists exact files and test commands/outcomes.
   - Visual review covers More, Dashboard Account, signed-out More, small-screen layout, dynamic text, and accessibility labels.
   - Device-only behavior without evidence is reported as residual risk, not PASS.

## 7. Rollback

- Revert the implementation PR if sign-in, MFA, verification, security, account-deletion, workspace, or sign-out behavior is lost.
- Because the fifth tab route key/path remain unchanged, rollback restores the old Account label and screen without changing route references.
- The preferences key is additive and versioned. Rollback must not delete credentials, session state, or unrelated SecureStore values.
- No backend rollback, migration, or production action is expected or authorized.

## 8. Constraints

- Follow UNDERSTAND → MAP → TRACE → PROVE → MINIMAL CHANGE → VERIFY → GATE → RECORD → NEXT.
- Work only on a separate Native User branch and submit a PR targeting feat/native-user-app-integration-20261108; do not push implementation directly to the protected integration branch or main.
- Do not modify Driver, backend, Wallet, KYC service, shared fixtures, CI release behavior, or production configuration.
- Avoid broad staging and donor history merges. Use explicit file-level changes only.
- No force push, protected-branch update, merge, OTA publish, APK distribution, EAS update, deployment, or store release.
- Donor repo is a design/reference source only. Reuse concepts selectively; do not wholesale copy donor files or older Dashboard behavior.
- Missing APIs, published routes, localization infrastructure, or unsettled product requirements are deferred, not permission to invent substitutes.
- Human owner reviews the implementation PR and controls merge/release approval.

## 9. Acceptance Criteria

- [x] Human owner reviewed and approved this contract and clarified More is app/system management only.
- [ ] Fifth tab is More and retains its existing route identity.
- [ ] More is accessible signed in and signed out and contains only application/system controls.
- [ ] Language/region preferences are stored locally and described as preferences, not completed translations or currency behavior.
- [ ] No unverified donor website route is exposed as a working link.
- [ ] Existing user Account functionality is preserved in the authenticated Dashboard workspace without broader redesign.
- [ ] Home header and workspace drawer Account entry points still target Dashboard Account.
- [ ] Signed-out workspace routes remain protected and return to public tabs; sign-in remains available from the Home header.
- [ ] Unsettled user-facing features and existing Dashboard behavior remain unchanged/deferred.
- [ ] Strict typecheck, navigation contracts, applicable mobile E2E checks, and visual review pass on exact PR head.
- [ ] No backend, Driver, Wallet, or release/publishing scope has been touched.
- [ ] Human reviewer confirms PR evidence and approves the implementation gate.

**Human approval:** Approved by the owner on 2026-12-30  
**Approved scope:** More is application/system management only. User Account functionality remains in the Dashboard workspace. Unsettled user-facing features remain deferred.  
**Implementation gate:** Pending verification evidence and PR review.

---

*This approved contract authorizes only the scoped Native User implementation above. It does not authorize merge, release, publishing, or work outside this node.*
