# IDENTITY-CORRECTION-01 — Verified Identity Correction

## Guarantee

Unverified users may complete and correct their identity details.

Once verified, immutable identity fields cannot be changed through ordinary
profile editing or profile completion. Changes require an audited correction
case, initiated by the affected user or an authorised administrator.

## Current Behavior

The correction workflow exists on
work/identity-correction-backend-20261219.

The current branch contains an incorrect verified-profile completion bypass,
an unused profile-completion transition variable, and a regression in the
verified-identity banner.

## Scope-In

- Correct the UserProfile immutability listener.
- Correct profile-completion transition detection.
- Preserve editable identity fields for unverified accounts.
- Enforce verified identity locking independently of profile_completed.
- Preserve the audited user appeal and administrator-initiated case workflows.
- Preserve evidence attachment, clarification, review, approval and rejection.
- Restore the verified-identity banner and correction entry point.
- Add tests for unverified completion and verified identity protection.

## Scope-Out

- Changes to KYC document identifiers through this workflow.
- Changes to wallet, payment or settlement behavior.
- Changes to verification status as a shortcut to unlock identity fields.
- Database migrations.
- Native User or Driver application changes.

## Interface Contract

Unverified users use normal profile completion and editing.
Verified users use the identity correction appeal workflow.
Cases may be initiated by the user or an authorised administrator.
Only an independent Compliance Officer or Super Admin may approve and apply.
Privileged approval requires MFA and a fresh TOTP.
Supporting evidence must use the private, scanned KYC media pipeline.

## Proof of Done

- Unverified full-name completion succeeds.
- Unverified identity fields remain editable.
- Verified identity edits fail even when profile_completed is False.
- Verified stale completion state is repaired without changing identity.
- User appeals support multiple selected fields and supporting evidence.
- Administrator initiation and case visibility are enforced.
- Self-approval is denied.
- Clarification, rejection and approval are tested.
- Only exact approved values are applied.
- Verification status remains verified.
- Existing KYC document identifiers remain outside this workflow.
- All tests pass against afcon360_test.
- No migrations or production changes are made.

## Rollback

Revert the identity-correction PR. No database migration is required.

## Constraints

- Backend work targets main through a PR.
- Media security must pass and merge before identity correction.
- No native app files in either backend PR.
- No direct changes to shared test fixtures without authorisation.
- No production database, configuration or deployment changes.

## Acceptance Criteria

All guarantees and Proof of Done requirements pass.
No verified identity field can be changed without an approved case.
Unverified onboarding remains functional.
The user appeal and privileged review processes remain auditable.