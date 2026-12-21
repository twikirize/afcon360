# MOBILE-WEB-SESSION-HANDOFF-01 — App-Initiated Browser Session Handoff

## Guarantee

An app-initiated website handoff automatically switches the browser to the
account already signed into the native app.

When the native app is signed in as User A and the same phone's browser is
signed in as User B, opening a protected Pamoja website page from the app ends
with the browser signed in as User A, and User B's current browser session
terminated. The native app remains signed in as User A.

No confirmation screen is required.

## Current Behavior

Native Bearer authentication and website Flask sessions are deliberately
separate. A signed-in native user does not currently authenticate the website;
the browser keeps whatever identity it already holds, so an app-initiated link
opens the page as the browser's existing user (User B) or as nobody.

No handoff authorization exists. There is no contract, endpoint, or native
navigation approval for this behavior.

## Scope-In

- Backend issuance of a secure, temporary, single-use handoff authorization
  from a verified native session.
- Backend validation of a handoff authorization and resolution to User A.
- Termination of only User B's current browser session.
- Creation of a fresh website login session for User A with session-ID
  rotation and normal security protections.
- Redirect of the browser to the requested protected page as User A.
- Native app navigation contract checker updated to approve and label the
  handoff.
- Tests for replay, revocation, wrong origin, session replacement, and failure
  to rotate the session.

## Scope-Out

- Creating, duplicating, or linking user accounts (this creates a new website
  login session, never a duplicate user).
- Logout or termination of User B's other devices or sessions.
- Exposing native app credentials to the browser.
- Wallet, payment, or settlement behavior.
- KYC document identifiers or KYC media pipelines.
- Database migrations.
- Changes to existing native Bearer authentication semantics.

## Interface Contract

- The app requests a secure, temporary handoff authorization from the backend
  for the signed-in native user.
- The backend verifies the native session before issuing the handoff.
- The handoff authorization is single-use, short-lived, hashed at rest, and
  bound to the issuing origin and destination.
- The website validates the handoff authorization and identifies User A.
- On valid authorization: the website logs out User B from the current browser
  session, establishes a fresh browser login for User A via session-ID
  rotation, and opens the requested page. The new session is rotated and
  non-fresh, preserving MFA step-up requirements.
- On expired, revoked, or invalid authorization: the browser's existing login
  is untouched and User B is not logged out.
- The native app's credentials are never exposed to the browser, URL, or web
  storage.
- Only User B's current browser session is terminated; their other devices and
  sessions remain untouched.

## Proof of Done

- App User A automatically replaces browser User B, but only in that browser
  session.
- Only User B's current browser session is terminated; other devices and
  sessions of User B remain untouched.
- Native credentials never enter the browser, URL, or web storage.
- Handoff code is short-lived, single-use, hashed at rest, and bound to the
  issuing origin and destination.
- Invalid or expired codes leave the browser's existing login untouched.
- The new web session is rotated and non-fresh, preserving MFA step-up
  requirements.
- The native app remains authenticated as User A throughout.
- Tests cover replay, revocation, wrong origin, session replacement, and
  failure to rotate the session.
- Native navigation contract checker approves and labels the handoff.
- All tests pass against afcon360_test.
- No migrations or production changes are made.

## Rollback

Revert the backend-and-native integration PR. No database migration is
required. Existing native and website authentication continues to operate
independently as before.

## Constraints

- Delivered as a separate backend-and-native integration PR.
- Backend work targets main through a PR; native app files stay on the native
  app branch and must not enter website/backend main.
- Native credentials are never exposed to the browser, URL, or web storage.
- Only the current browser session of the pre-existing identity is terminated.
- No changes to shared test fixtures without authorisation.
- No production database, configuration, or deployment changes.
- No migrations.

## Acceptance Criteria

All guarantees and Proof of Done requirements pass.

- App User A automatically replaces browser User B, but only in that browser
  session.
- Native credentials never enter the browser, URL, or web storage.
- Handoff code is short-lived, single-use, hashed at rest, and bound to the
  issuing origin and destination.
- Invalid or expired codes leave the browser's existing login untouched.
- The new web session is rotated and non-fresh, preserving MFA step-up
  requirements.
- Tests cover replay, revocation, wrong origin, session replacement, and
  failure to rotate the session.
- Native navigation contract checker is updated to approve and label the
  handoff.
