# NATIVE-USER-MORE-ACCOUNT-01 — Contract (Draft)

**Status:** DRAFT — awaiting human review and approval  
**Owning workstream:** Native User mobile application  
**Contract path:** `docs/mobile/nodes/NATIVE-USER-MORE-ACCOUNT-01-contract.md`  
**Prepared at:** User's explicit request to draft this contract  
**Implementation branch baseline:** `feat/native-user-app-integration-20261108`  
**Baseline commit:** `40f966b3976a2d21af630aa4e547161443ccf42c`  
**Donor reference:** `twikirize/afcon-react-final@main` (reviewed donor state: `0d5d2b1590974d1fe19549a887738d6f24c63c63`)  
**Approval:** Not yet recorded. This draft is not authorization to start implementation until the human owner accepts or corrects it.

---

## 1. Guarantee

The Native User app's fifth bottom-navigation destination becomes a **More** utility hub, while the existing Expo route identity remains stable. Profile, identity, security, workspace and account actions are available through a distinct authenticated **Account management** page inside the existing workspace.

The change must reorganize access to existing features, not replace or weaken them:

- The More tab remains reachable when signed out and signed in.
- A signed-out user retains a clear route to the existing sign-in and session-recovery experience.
- A signed-in user can open Account management from More.
- Existing profile, verification, security, workspace, partner, account-deletion and sign-out behavior remains available.
- The existing Dashboard, its backend contracts, unified feed, Next Up logic, offline cache and retry behavior remain unchanged.

No backend, database, Wallet, Driver, PWA, production, release or OTA behavior is part of this work item.

## 2. Current Behavior

The following baseline was inspected on `feat/native-user-app-integration-20261108` at `40f966b3976a2d21af630aa4e547161443ccf42c`:

1. The fifth tab route is `/(tabs)/account`; its visible label is currently **Account** in both the tab navigator and the custom `PamojaTabBar`.
2. `mobile/apps/user/app/(tabs)/account.tsx` currently renders the signed-in Account page. When signed out, it renders the existing `SignInScreen` in place.
3. `mobile/apps/user/app/(workspace)/account.tsx` currently re-exports the tab Account page, so the workspace has no distinct Account management screen.
4. The current Account page includes profile identity, profile links, account overview/security links, native Verification, personalization/Fan Profile, workspace context display, partner onboarding, Dashboard access, app/update and connection settings, Privacy, native account deletion and sign-out.
5. The authenticated workspace shell already has an Account destination in its drawer and routes it to `/(workspace)/account`.
6. The current User tab navigator and workspace shell both reuse `PamojaTabBar`.
7. The current More/Account feature surface does not yet exist as a dedicated utility page.
8. The current Dashboard implementation is newer than the donor's Native User Dashboard. It uses the dedicated Next Up contract, owner-scoped offline data, account-owner guards, separate domain retry behavior and the current activity/feed integration.

The donor's useful ideas are a separate More utility screen, a language/region preference editor and a distinct Account management page. Donor support/legal entries marked as pending web routes are not considered working destinations.

## 3. Scope-In

### 3.1 More tab and route identity

- Change the visible fifth-tab label from **Account** to **More**.
- Preserve the Expo route name/key `account` and the existing `/(tabs)/account` destination. Do not rename or move the route in this node.
- Keep the existing tab icon unless accessibility or visual testing demonstrates that a minimal adjustment is necessary.
- Update the tab navigator title and custom tab accessibility label to **More**.
- The shared tab bar may display **More** wherever the same account route is represented; it must not create a second account tab or a new parallel route.

### 3.2 More utility page

Create a dedicated More screen in the existing `/(tabs)/account` route. Organize the content into clearly separated, accessible sections using the donor's useful card-and-row hierarchy, while reusing current Pamoja design tokens and components where appropriate.

Required sections and behavior:

**Account**
- When signed in, show a concise **Manage account** entry that opens `/(workspace)/account`.
- When signed out, show a clear **Sign in** action that opens the existing `/login` route. The existing `SignInScreen`, password flow, MFA, saved-session restore/retry and connection-preview action remain the authentication implementation.
- Do not embed a second sign-in implementation or duplicate credential state in More.

**Preferences**
- Provide the donor-reviewed language choices: English (`en`), Français (`fr`), Kiswahili (`sw`) and Arabic (`ar`).
- Provide the donor-reviewed region choices: Uganda (`UG`), Kenya (`KE`), Tanzania (`TZ`), Rwanda (`RW`), Nigeria (`NG`), Morocco (`MA`), Egypt (`EG`), Tunisia (`TN`) and International (`GLOBAL`).
- Save and restore the selected preference locally using Expo SecureStore, including for signed-out users. Validate stored values and fall back safely to defaults when storage is absent, invalid or unavailable.
- Display the selected language and region in the More page.
- This node stores a **preference only**. It does not claim that the whole app has been translated, that currency is changed, or that Arabic right-to-left (RTL) layout is complete. Clearly disclose that full translated UI and RTL mirroring are not yet applied until a separate localization implementation is delivered and verified.
- Do not introduce AsyncStorage, a backend preference endpoint, analytics, or a new localization package in this node.

**Support and legal**
- Include only destinations whose current Pamoja web route has been verified.
- The existing public Privacy notice destination `https://www.pamoja.space/apps/privacy` may be included, with a clear external-page indication.
- Help Center, Contact Us, Terms of Service and Community Guidelines must not be wired to the donor's pending routes merely because those entries exist in the donor. Omit them or present a clearly non-interactive **Coming soon** state until their real destinations are verified in a separate change.
- Do not describe the draft Privacy notice as legally approved.

**App and connection**
- Reuse the existing native Version & updates screen at `/(service)/settings`; do not implement a second updater.
- Show Connection settings only when the existing `SERVER_SELECTION_ENABLED` capability is true.
- Keep Metro connection developer-only (`__DEV__`) and reuse the existing route.
- Provide Share Pamoja using the existing verified official download destination and the platform Share API. Do not invent store listing URLs.
- Do not show a working Rate Pamoja action unless verified store listing destinations already exist. A placeholder must not imply that a published store listing is available.

### 3.3 Distinct Account management page

Turn `mobile/apps/user/app/(workspace)/account.tsx` into the authenticated Account management screen instead of re-exporting the More tab.

Retain the existing Account functionality and organize it into concise, readable sections:

- Pamoja profile identity and the currently available account status indicators.
- Public profile and Edit profile.
- Account overview, Account settings, Change password and Security centre using the existing secure native-to-website handoff mechanism.
- Native Identity & Verification route `/(service)/verification`.
- Existing personalization and Interests/Fan Profile destinations.
- Existing personal/organization workspace context display and workspace-switch handoff.
- Existing Become a Partner handoff.
- Native account deletion at `/(service)/delete-account`.
- Existing sign-out behavior, including confirmation and honest messaging when remote server revocation cannot be confirmed.

The Account management page must remain behind the existing authenticated workspace layout. It must not display or expose raw identity-document data, KYC storage details, access/refresh tokens, internal database IDs or other private implementation data.

Move utility responsibilities out of Account management and into More:
- Version & updates.
- Preview connection settings.
- Privacy notice.
- Official downloads and sharing.

Do not remove any existing capability while moving it. Keep all existing account actions reachable through their new, documented route.

### 3.4 Existing entry points

- The Account item in the workspace drawer continues to open `/(workspace)/account`.
- Existing workspace header account shortcuts continue to open Account management, not the More utility screen.
- The More page's Manage account action opens `/(workspace)/account`.
- Existing direct links to `/(tabs)/account` continue to resolve to the fifth tab, now labelled More.
- Existing sign-out and post-sign-out session behavior must remain recoverable.

### 3.5 Dashboard preservation

The current `WorkspaceHomeView`, `WorkspaceActivityView`, Dashboard API client/types, Next Up API contract, feed cursor behavior, offline repositories, owner-scoping guards and individual domain retries are outside this node's implementation scope.

Do not copy or replace the donor's older Native User `WorkspaceHomeView` or its combined activity-loading implementation. Visual Dashboard changes are deferred unless a specific, independently evidenced defect is found and approved as a separate work item.

## 4. Scope-Out

The following are explicitly excluded:

- Backend endpoints, Flask routes/services, authentication/token changes, session semantics, website templates or PWA changes.
- Database schema, migrations, production data or configuration changes.
- Changes to Wallet, Transport, Driver, Events, Accommodation or KYC business logic.
- Changes to account-deletion policy, server-side deletion behavior or security authorization.
- A full translation rollout, Arabic RTL implementation, currency/FX changes, locale-driven financial behavior or server-synced preferences.
- Unverified Help, Contact, Terms, Community Guidelines, app-store rating or download destinations.
- Dashboard data, layout, feed ordering, pagination, Next Up, cache or offline changes.
- New packages or tooling installations.
- Changes to EAS channels, OTA publishing, APK/AAB builds for distribution, store submissions, production deployments or release configuration.
- Merging to protected branches or publishing any update without separate explicit approval.
- Driver app source, shared Driver behavior or broad donor repository copying.

## 5. Interface Contract

### Navigation

| Surface | Required destination | Rule |
|---|---|---|
| Fifth bottom tab | Existing `/(tabs)/account` | Visible label becomes More; route key remains `account`. |
| More → Manage account | `/(workspace)/account` | Only available as an account-management action when signed in. |
| More → Sign in | `/login` | Reuse the existing sign-in route and auth provider. |
| Workspace drawer → Account | `/(workspace)/account` | Remains session-protected. |
| Workspace header account shortcut | `/(workspace)/account` | Must not be redirected to More. |
| Version & updates | `/(service)/settings` | Reuse existing update capability and truthful status handling. |
| Connection settings | `/server-settings` | Render only when `SERVER_SELECTION_ENABLED` is true. |
| Metro connection | `/connection` | Developer builds only. |
| Verification | `/(service)/verification` | Existing protected native route and verified handoff behavior remain. |
| Account deletion | `/(service)/delete-account` | Existing native reauthentication and deletion confirmation remain. |

### Local preferences

- Use SecureStore for local persistence; never put preferences in auth-token keys or general-purpose analytics storage.
- Use a dedicated, versioned key and a schema validator/normalizer.
- Read/write failures must not crash the More screen. Show an honest persistence warning if a save cannot be confirmed.
- A preference value must not silently modify wallet currency, payment currency, server locale, routing or financial calculations.

### External navigation

- Every external website action must have a visible label indicating that it opens Pamoja/the website.
- Authenticated protected account pages must use the existing `createWebsiteHandoffUrl` secure handoff.
- Public legal/download pages may use their verified public URL.
- Every changed external handoff must be represented in `mobile/scripts/check-navigation-contracts.mjs`.
- Never use an unverified or pending URL as an active destination.

### Ownership

- Native User mobile app owns More and Account screen presentation and navigation.
- Flask remains authoritative for Identity, KYC, authorization, account, verification, deletion and all domain records.
- The client may not infer access or change server-owned account state.

## 6. Proof of Done

The work is not complete until all applicable items below have evidence on the exact PR head:

1. **Type and workspace checks**
   - Frozen pnpm workspace installation succeeds using the repository's prescribed CI command.
   - Strict Native User TypeScript check passes.
   - Existing mobile static/navigation contracts pass.
   - No shared test fixture or test assertion has been weakened.

2. **Navigation contract**
   - The fifth tab visibly and accessibly announces More while preserving the `account` route key and `/(tabs)/account` destination.
   - More → Manage account opens `/(workspace)/account` for a signed-in user.
   - More → Sign in opens the existing `/login` and full existing sign-in/MFA/session-recovery experience for a signed-out user.
   - Workspace drawer and header account shortcuts still open Account management.
   - The workspace Account route is protected when signed out.

3. **More page behavior**
   - More renders for both signed-in and signed-out states.
   - Preferences remain accessible before sign-in.
   - Language and region choices survive app remount using SecureStore.
   - Invalid stored preference data falls back to defaults without a crash.
   - A SecureStore failure is handled honestly without claiming that the preference persisted.
   - UI text does not claim that translation, RTL, currency changes or legal approval are complete.
   - No pending/unverified donor route is presented as an active link.
   - Update, connection, developer and share actions use the existing supported app capabilities.

4. **Account management behavior**
   - Profile identity, public/edit profile, account/security, verification, personalization, workspaces and partner actions remain reachable.
   - Native account deletion remains reachable and uses its existing confirmation/reauthentication path.
   - Sign-out remains confirmed and recoverable; remote-revocation failure is not reported as a confirmed server sign-out.
   - No account or verification action is accidentally moved to an unprotected route.

5. **Regression and isolation**
   - Current Dashboard Next Up, feed, activity, owner-scoping and offline-cache behavior remain unchanged.
   - Existing Native User authenticated journey/E2E checks pass without weakening assertions.
   - No Native Driver, backend, Wallet or production files are changed.
   - No OTA, APK distribution, EAS update, store release or deployment is performed by this work item.

6. **Review evidence**
   - PR lists exact files and test commands/outcomes.
   - A visual review covers the More page, Account management page, signed-out More state, small-screen layout, dynamic text and accessibility labels.
   - Any unverified device-only behavior is reported as residual risk, not marked PASS.

## 7. Rollback

- Revert the implementation PR if any existing sign-in, MFA, verification, security, account-deletion, workspace or sign-out behavior is lost.
- Because the fifth tab route key and path remain unchanged, rollback must restore the previous visible label and previous Account screen without changing stored route references.
- The preferences key is additive and versioned. Rollback must not delete auth credentials, session state or unrelated SecureStore values.
- No backend rollback, migration or production action is expected or authorized.

## 8. Constraints

- Follow the project sequence: UNDERSTAND → MAP → TRACE → PROVE → MINIMAL CHANGE → VERIFY → GATE → RECORD → NEXT.
- Work only on a separate Native User work branch and submit a PR targeting `feat/native-user-app-integration-20261108`; do not push implementation directly to the protected feature branch or `main`.
- Do not modify the Driver app, backend, Wallet, KYC service, shared test fixtures, CI release behavior or production configuration.
- Avoid broad staging and donor history merges. Use explicit file-level changes only.
- No force push, direct protected-branch update, merge, OTA publish, APK distribution, EAS update, deployment or store release.
- The donor repository is a design/reference source only. Reuse concepts selectively; do not wholesale copy donor files or older Dashboard behavior.
- Any missing API, published route, localization infrastructure or product requirement discovered during implementation is a follow-up/blocker, not permission to invent a substitute.
- The human owner reviews the implementation PR and controls merge/release approval.

## 9. Acceptance Criteria

This node may be marked **PASS** only when:

- [ ] Human owner has reviewed and accepted this contract before implementation.
- [ ] Fifth tab is More and retains the existing route identity.
- [ ] More is a real utility hub and works for signed-in and signed-out users.
- [ ] Existing sign-in, session restore, MFA and connection-preview access remain intact.
- [ ] Language/region preferences are safely stored locally and are honestly described as preferences, not completed app translations.
- [ ] No unverified donor website route is exposed as a working link.
- [ ] Account management is available at `/(workspace)/account` and preserves all existing account/verification/security/deletion/sign-out capabilities.
- [ ] Existing drawer and header account entry points still target Account management.
- [ ] Current Dashboard data/API/offline behavior is preserved.
- [ ] Strict typecheck, navigation contracts, applicable mobile E2E checks and visual review pass on the exact PR head.
- [ ] No backend, Driver, Wallet or release/publishing scope has been touched.
- [ ] Human reviewer confirms the PR evidence and approves the implementation gate.

**Human review decision:** Pending  
**Approved implementation scope:** Pending  
**Human reviewer/date:** Pending

---

*This document is a proposed contract drafted at the human owner's explicit request. It must be reviewed and accepted by the human owner before implementation begins.*
