# DRIVER-AUTHENTICATED-E2E — Contract

**Node ID:** DRIVER-AUTHENTICATED-E2E  
**Owning domain:** operations  
**Contract authorisation:** Explicit human owner instruction issued 14 December 2026  
**Primary PR:** #232 — Driver native workspace parity  
**Tested branch target:** feat/native-driver-app-integration-20261108  
**Status:** OPEN — bounded authorization for the Driver authenticated journey and its disposable CI database only.

This contract authorizes Copilot/the implementing agent to diagnose, minimally correct, and prove the Driver native authenticated Android journey used by PR #232. The purpose is to verify real Driver login, protected workspace reads, persisted session restoration after process death, Connection Settings visibility, and logout/revocation without creating real operational activity.

**Database-target correction:** PR #232's current GitHub Actions workflow does not use persistent \`afcon_test\`. It provisions a new PostgreSQL service for each workflow run with database \`afcon360_driver_e2e_test\`. This contract authorizes that per-run disposable service only. It does not authorize access to \`afcon_test\`, \`afcon_prod\`, \`afcon360_isolated_test\`, any laptop database, or any Oracle database.

## 1. Guarantee

The Driver authenticated Android journey must provide trustworthy evidence that the internal Driver preview APK can:

1. Reject a customer-only identity at the Driver login boundary.
2. Authenticate a synthetic Driver test account.
3. Read the authenticated Driver identity and protected Driver workspace resources.
4. Preserve the authenticated session across a real Android process force-stop and relaunch.
5. Open the preview-only Connection Settings screen and visibly expose the server readiness-test control without changing the selected API origin.
6. Sign out, return to the login screen, and prove the server-side, device, and Redis-backed mobile session revocation assertions that the backend test harness is designed to verify.
7. Leave the synthetic Driver offline and without dispatch, location, trip, vehicle, booking, incident, or payment writes.

All database activity for this node must be confined to the fresh, per-run GitHub Actions PostgreSQL service named \`afcon360_driver_e2e_test\`. No persistent or production database may be used.

## 2. Current Behavior

PR #232 targets \`feat/native-driver-app-integration-20261108\` from \`work/driver-current-parity-20261214\`. Its changed files are confined to Driver native source, mobile scripts/docs, and mobile workflows.

The current compatibility workflow \`.github/workflows/mobile-preview-apk.yml\` provisions these ephemeral GitHub Actions services for the Driver authenticated journey:

- PostgreSQL 15, database \`afcon360_driver_e2e_test\`, host port \`5432\` on the runner.
- Redis 7, database index 15, host port \`6379\` on the runner.
- \`APP_ENV=testing\` and \`FLASK_ENV=testing\`.
- Both \`DATABASE_URL\` and \`TEST_DATABASE_URL\` point to the ephemeral \`afcon360_driver_e2e_test\` service.
- The workflow checks out the Driver app PR and separately checks out backend \`main\` as the backend candidate.

The older failing Android run on commit \`26c12160418a542575ebc7d577c296c2f7a6372d\` showed that the app rendered the Connection Settings page but the test timed out because it expected the lower \`Test and save server\` control before scrolling it into view. The current PR head \`c93f7b05c3b9ab6fd8459dbc2d5cf8e067dcb7d9\` includes a test-script correction that scrolls to that control.

The older backend evidence assertion also failed to prove identity restoration and logout/session revocation. Those assertions must not be removed, downgraded, or converted to warnings merely to obtain a green run. They must either pass with real request/evidence data or expose the exact remaining contract defect.

The older workflow also included a post-migration \`SystemConfig.__table__.create(..., checkfirst=True)\` bootstrap. This contract does not authorize manual DDL or model-table creation as a substitute for the Alembic schema. Inspect why that workaround exists. If the active migration chain does not create a table required by the application, stop and raise a separate migration-source correction for owner review; do not preserve or expand the workaround under this contract.

The repository's Native User/Driver branch isolation and migration policies remain authoritative. The backend candidate for this test is the exact \`main\` commit recorded by the workflow run; native branch migration directories are not to be merged into backend \`main\`.

## 3. Scope-In

This authorization includes only:

1. Read-only inspection of PR #232, its changed files, the Driver authenticated journey script, the backend evidence script, the associated CI workflow, and the current backend \`main\` migration source.
2. Recording the exact PR head SHA and exact backend \`main\` SHA used for each test run, so evidence cannot drift between backend candidates.
3. Minimal corrections to the Driver-only test harness and its CI wiring when the failure is demonstrably caused by stale selectors, missing scroll/visibility handling, incorrect evidence correlation, or test-runner orchestration.
4. Running the existing CI workflow's dependency, TypeScript, contract, Expo export, Android APK, iOS compatibility, and authenticated Driver journey gates.
5. Using only the per-run PostgreSQL service database \`afcon360_driver_e2e_test\` and per-run Redis service declared by that workflow.
6. Running \`flask db upgrade\` only against that fresh, per-run CI PostgreSQL database after proving its database name and service identity.
7. Seeding only the synthetic Driver and customer-only identities created by \`mobile/scripts/mobile-driver-e2e-backend.py\` in that disposable CI database.
8. Reading and asserting Driver APIs using the synthetic test identities and real app requests; the Android journey must not submit dispatch or operational writes.
9. Capturing sanitized test evidence, job/run URLs, commit SHAs, exact failure causes, exit codes, and test totals.

The test harness may be corrected to match the actual accessible UI hierarchy and actual server response contract. It may not weaken security assertions, remove journey steps, skip failed assertions, or declare success when the app did not perform the operation.

## 4. Scope-Out

This contract explicitly excludes:

- Any connection to, inspection of, migration of, or modification to persistent \`afcon_test\` or \`afcon_prod\`.
- Any connection to Oracle, staging, production, a laptop PostgreSQL service, \`afcon360_isolated_test\`, \`afcon360_test\`, or any database outside the ephemeral GitHub Actions service named \`afcon360_driver_e2e_test\`.
- Any SSH tunnel, port-forward, remote Docker host, or configuration that redirects the CI test connection to a persistent database.
- Any migration or schema change to a persistent database.
- Creating, editing, deleting, renaming, reordering, regenerating, or hand-editing any file under \`migrations/\`.
- Running \`flask db migrate\`, \`flask db downgrade\`, \`flask db stamp\`, manual DDL, \`db.create_all()\`, \`db.drop_all()\`, \`Table.create()\`, model-bootstrap scripts, or schema-repair scripts.
- Hiding schema defects by creating tables after migration or using an application model as a substitute for the approved migration chain.
- Changes to backend application code, backend models, database configuration, production settings, or non-test migrations.
- Changes to User app code, User mobile workflows, or either protected branch baseline directly.
- Weakening/removing assertions for Driver-only login authorization, identity retrieval, token/session restore, logout, server/device/Redis revocation, API response ownership, or no-operational-write guarantees.
- Using real user, Driver, employee, provider, or production credentials/data.
- Creating real bookings, offers, trips, payments, incidents, location pings, online status transitions, vehicle assignments, or dispatch writes.
- Building/signing/publishing a trusted production APK, OTA release, store submission, deployment, or database backup/restore.
- Merging PR #232 or any other PR without its required checks, changed-file review, and human approval.

Any discovered requirement outside this list requires a separate human-authored contract or explicit scope amendment.

## 5. Interface Contract

### Authorized database

The only authorized database target is the GitHub Actions service provisioned for the current workflow run:

- Service image: PostgreSQL 15.
- Database: \`afcon360_driver_e2e_test\`.
- Host from the workflow runner: \`127.0.0.1\`.
- Port: \`5432\`.
- Expected environment: \`APP_ENV=testing\`, \`FLASK_ENV=testing\`, \`PGTZ=UTC\`.
- Connection variables: \`DATABASE_URL\` and \`TEST_DATABASE_URL\`, both resolving to this exact per-run service database.
- Backend source: the exact \`main\` commit recorded by the run, not the Native User or Native Driver branch.

The database must be newly provisioned by the GitHub Actions service container for each run. Before running migrations, print sanitized connection identity and prove:

    SELECT current_database(), current_user, inet_server_addr(), inet_server_port();
    SHOW TimeZone;

The database name must equal \`afcon360_driver_e2e_test\`, the PostgreSQL service must be the workflow's local service container, and the session timezone must be UTC. Do not print passwords or full credential-bearing URLs.

The only permitted schema-changing command in this node is:

    python -m flask --app 'app:create_app()' db upgrade

It may run only in the workflow working directory for the exact backend candidate and only after the identity checks above pass. Verify \`flask db current\`, \`flask db heads\`, and \`flask db check\` after the upgrade.

Do not run this command from a local laptop checkout or against a persistent host.

### Authorized test identity and application

- The app under test is the Driver internal preview APK produced by the current PR's workflow.
- The backend under test is the immutable \`main\` SHA recorded in that workflow run.
- The only users are the synthetic test Driver and customer-only identity seeded by the existing Driver E2E seed script.
- The Android emulator reaches the isolated Flask API through the workflow's runner-local test server.
- Redis is the ephemeral Redis service configured for this workflow. No external Redis endpoint is permitted.

The approved journey includes read-only workspace verification, process restart/session restoration, Connection Settings page visibility, and logout. Server-side login/logout and token/session assertions are permitted as test operations for the synthetic identities only. The journey must not change the synthetic Driver's operational status or create business transactions.

## 6. Proof of Done

The node can be presented for human review only when all of the following evidence exists:

1. PR identity: record PR #232's exact head SHA, target branch, changed-file list, and the exact backend \`main\` SHA checked out for the run.
2. Database identity: show that PostgreSQL is the current workflow's ephemeral service and that \`current_database()\` is exactly \`afcon360_driver_e2e_test\`; record host/service identity, port, current user, UTC timezone, and successful \`SELECT 1\`.
3. Migration proof: show the exact \`flask db upgrade\` command, exit code zero, exactly one expected Alembic head, \`flask db current\`, and \`flask db check\`. No manual table creation or schema bootstrap may be used to satisfy this proof.
4. Schema integrity: show that all tables required by the authenticated Driver app are present because of the approved migration chain. If \`system_configs\` is absent after upgrade, mark BLOCKED and raise a separate model/migration-source investigation.
5. App build: show that the Driver preview APK build and package/signature/permission checks passed for the exact PR head. Do not report a build from an older cache/commit as proof for the current head unless the cache key and binary fingerprint prove exact source equivalence.
6. Android authenticated journey: show successful customer-only rejection, Driver login, identity read, protected Driver workspace reads, process force-stop/relaunch and session restore, Connection Settings visibility including the readiness-test control, logout confirmation, and return to the login screen.
7. Backend assertions: show successful identity read on sign-in and after restart, server-side logout, server session revocation, device session revocation, Redis mobile session revocation, and the no-operational-write assertions. No assertion may be skipped or weakened.
8. Platform checks: show the current PR's required Android compatibility and iOS 16.4/current simulator results. Report skipped jobs distinctly; do not count skipped as passed.
9. Isolation: show no network/database access to \`afcon_test\`, \`afcon_prod\`, Oracle, laptop databases, or any persistent external service. Show the only database used was the fresh run-scoped CI service and that it was discarded at runner teardown.
10. Change control: show that only the explicitly in-scope Driver test harness/workflow files changed, no migration or backend runtime file was changed, and PR #232 still targets \`feat/native-driver-app-integration-20261108\`.

A green workflow without database identity, schema provenance, and the protected journey assertions is not proof. A failed, skipped, or unexecuted acceptance item means the node is FAIL or BLOCKED, never PASS.

## 7. Rollback

No persistent database rollback is authorized or required. GitHub Actions owns the lifecycle of the per-run PostgreSQL and Redis service containers; they are discarded when the job completes.

If database identity is wrong, stop immediately and cancel the relevant test job. Do not retry against another endpoint.

If \`flask db upgrade\` fails, preserve the sanitized workflow logs and database identity evidence. Do not stamp, downgrade, apply manual DDL, create missing tables, or change the migration graph under this contract.

If the Android journey fails, preserve screenshots, UI hierarchy, logcat, sanitized request audit, backend assertion output, and exact job logs. Do not remove failing steps or suppress errors to obtain a green result.

If a test-harness change worsens the journey, revert only that scoped test-harness change on its working branch. Never reset or overwrite either protected integration branch.

## 8. Constraints

This is a narrow, explicit human-owner authorization for one Driver E2E work item.

- Follow root \`AGENTS.md\` and the shared Operating System. Run UNDERSTAND → MAP → TRACE → PROVE → MINIMAL CHANGE → VERIFY → GATE → RECORD → NEXT.
- Keep the Native Driver PR targeted at \`feat/native-driver-app-integration-20261108\`; do not retarget it to \`main\`.
- Do not merge native app files or native workflows into backend \`main\`.
- The backend candidate must be the exact \`main\` revision recorded for the test run. Repository migration differences between \`main\` and Native User/Driver branches are not evidence of any database revision.
- The persistent database revisions of \`afcon_test\` and \`afcon_prod\` are unknown and remain unverified. This node does not authorize access to either.
- The existing test workaround that creates \`SystemConfig\` through SQLAlchemy table DDL is not authorized. Fixing an actual schema omission requires a separate, owner-reviewed migration-source node.
- No production, staging, Oracle, laptop, or shared database is in scope.
- No production secret, signing key, real account, or personal data may be used.
- Test-only source changes must remain in the existing mobile test areas. Do not broaden this task into Driver product feature work.
- No trusted APK, OTA update, release, deployment, PR merge, or branch deletion is authorized by this contract.
- If a migration correction, backend feature change, or persistent database operation is required, stop and request a separate human-authored contract.

## 9. Acceptance Criteria

Acceptance is satisfied only when:

1. PR #232 remains an app-only PR targeting \`feat/native-driver-app-integration-20261108\`.
2. The current PR head is tested against a recorded, immutable backend \`main\` SHA.
3. The workflow provisions a fresh PostgreSQL 15 service and uses only \`afcon360_driver_e2e_test\`.
4. The explicit target identity checks pass before and after \`flask db upgrade\).
5. The reviewed active Alembic chain builds the complete schema required by the test without manual DDL, model-table creation, stamping, or schema-repair shortcuts.
6. The Driver preview APK is built/verified for the tested source and the Android authenticated journey passes each enumerated step.
7. The backend evidence proves identity restoration and all logout/session revocation outcomes; no security assertion is weakened or skipped.
8. Android platform compatibility and the iOS 16.4/current simulator checks required by the PR pass.
9. The synthetic test identities remain offline and no booking, dispatch, location, trip, vehicle, incident, or payment writes occur.
10. No persistent \`afcon_test\`, \`afcon_prod\`, Oracle, laptop, shared, or production database is accessed or changed.
11. No migration file, backend runtime code, User app code, protected branch, production configuration, or persistent database is changed.
12. The exact changed-file list and CI evidence are reviewed, and the human confirms the gate before any merge.

Until all criteria are proven and the human confirms PASS, the node remains OPEN. A partial result is BLOCKED, not PASS.