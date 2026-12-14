# ISOLATED-TEST-DB-PROVISIONING — Contract

**Node ID:** ISOLATED-TEST-DB-PROVISIONING  
**Owning domain:** operations  
**Contract authorisation:** Human owner instruction issued 14 December 2026  
**Target database:** afcon360_isolated_test  
**Status:** OPEN — this contract authorises only the bounded local test-database work below.

This contract records the human owner's explicit instruction to provision one disposable PostgreSQL database on the developer's laptop, apply the repository's reviewed Alembic chain to that database, and run only the targeted tests named for the work item. It is not authority to change application code, migration files, shared database state, or any remote environment.

## 1. Guarantee

The developer environment will have one independently named, disposable PostgreSQL database, afcon360_isolated_test, whose name ends in _test.

The authorised operator may create that database on the PostgreSQL server running locally on the developer's laptop, run Flask-Migrate's flask db upgrade against that database only, and execute the targeted pytest tests against the same database.

Before and after every database-changing command, the connected database identity must be proven to be afcon360_isolated_test on the laptop's local PostgreSQL service. The test application and Alembic must use an explicit TEST_DATABASE_URL for this exact database.

No production, staging, Oracle-hosted, shared-development, or pre-existing shared test database may be read, altered, migrated, or used as a fallback under this contract.

## 2. Current Behavior

**Owner-supplied execution clarification (14 December 2026):** The owner reports that the only database changed for this work item was the disposable `afcon360_isolated_test`. Neither `afcon_prod` nor `afcon_test` was accessed or changed. This is recorded as an owner-supplied operational statement; this documentation update does not independently verify database audit logs or connection history.

**Repository-branch migration discrepancy — not database evidence:** At the branch snapshot checked on 14 December 2026, `main` (commit `8be6da5afe85bdd07ae65cf59eada5d45cda6975`) contains migration file `20261214010000_notification_idempotency.py`. The Native User integration branch `feat/native-user-app-integration-20261108` (commit `1c5950f1a6c2be90cbbacb9f6e9b0c95f3b82e4e`) contains migrations through `20261115100000_add_auditseverity_levels.py` and does not contain the later `20261208220000` or `20261214010000` migration files. This establishes a difference between repository branches only. It does **not** establish the Alembic revision or physical schema of either `afcon_test` or `afcon_prod`. Their actual database revisions remain unknown because this session has no configured connection to those database endpoints. Do not infer database state from a Git branch, migration filename, or branch head.

The repository currently has these relevant behaviors:

- app/config.py defines TestingConfig. It prefers TEST_DATABASE_URL; otherwise it derives a database name by appending _test to DATABASE_URL; if neither is set, it defaults to postgresql://localhost:5432/afcon360_test. The derived-name fallback is not acceptable for this node because it can select a differently named database than the operator intended.
- migrations/env.py has an assert_testing_database guard. When APP_ENV or FLASK_ENV is testing, it requires PostgreSQL, a database name ending in _test, and (when TEST_DATABASE_URL is supplied) a matching host, port, and database name.
- tests/conftest.py reads .env.testing or .env.test, requires a PostgreSQL TEST_DATABASE_URL or DATABASE_URL ending in _test, and checks that the database is already migration-built at the repository's Alembic head. The pytest fixture does not create the database or apply migrations.
- The root AGENTS.md §52 identifies h3b20261104 as the static V1 baseline and describes a fresh-install migration path from an empty disposable PostgreSQL database. At the time this contract is written, the migration files on main include that baseline and a subsequent chain ending at 20261214010000.
- The h3b20261104 migration file still contains older candidate/not-yet-active wording in its module docstring. Older guidance in docs/POSTGRES_TESTING_CONTRACT.md and .kilicode/rules/postgres-test-db-rules.md also describes a snapshot-restore prerequisite and human-only migration workflow. These statements conflict with the later root AGENTS.md §52 fresh-install rule. The active local migration graph and exactly one Alembic head must therefore be confirmed before upgrading. If the graph or baseline does not match the root directive, stop and obtain a human decision; do not fall back to restoring a shared or production snapshot.

The existing shared/default database name afcon360_test is deliberately not selected. This node uses the separate name afcon360_isolated_test to avoid collision with other local work.

## 3. Scope-In

This authorisation includes only:

1. Read-only inspection of the local PostgreSQL service, local port, repository migration graph, Flask testing configuration, and test database environment inputs.
2. Creation of afcon360_isolated_test on the PostgreSQL service running on the developer's laptop, but only if that exact database does not already exist.
3. Setting APP_ENV=testing, FLASK_ENV=testing, PGTZ=UTC, and an explicit TEST_DATABASE_URL that resolves to afcon360_isolated_test on 127.0.0.1:5432.
4. Running flask db upgrade once against afcon360_isolated_test only, after the preflight checks in Sections 5 and 6 pass.
5. Verifying the migrated database revision and schema state using read-only checks.
6. Running tests/test_database_contract.py and the specific additional pytest test paths named in the implementation task for this node. The whole test suite is not included.
7. Capturing the exact commands, target identity, migration revision, targeted test paths, exit codes, and relevant output for the later evidence record.

The authorised operator may use the local PostgreSQL role already configured for development. Passwords must remain in the machine's PostgreSQL password file or other already-approved local credential mechanism; they must not be embedded in commands, URLs, commits, or logs.

## 4. Scope-Out

This contract explicitly excludes:

- Any connection to or operation against production, staging, Oracle, or any remote PostgreSQL server.
- Any SSH tunnel, port-forward, Docker service hostname, VPN route, or other indirect route that makes a remote database appear as localhost.
- afcon_test and afcon_prod (the real test and production database names), including their endpoints; neither was accessed or changed for this work item.
- The existing afcon360_test database, afcon360_prod, afcon360_prod_old, afcon360_p1_candidate, afcon360_h3_candidate_cutover_test, or any other shared, restored, candidate, or production database.
- Any database name other than afcon360_isolated_test.
- Dropping, renaming, restoring, cloning, overwriting, or changing ownership/permissions on any existing database.
- Restoring production data, a production dump, or a shared snapshot into this database.
- Running flask db migrate, flask db downgrade, flask db stamp, manual DDL, db.create_all(), db.drop_all(), model-bootstrap scripts, or schema-repair scripts.
- Creating, editing, deleting, renaming, reordering, or regenerating any file under migrations/.
- Changes to application code, configuration files, .env files, tests/conftest.py, shared fixtures, CI workflows, Docker/Compose configuration, or production configuration.
- Running the complete pytest suite, unrelated tests, load tests, browser journeys, or tests that target another database.
- Merging, deploying, publishing an artifact, or changing any Oracle resource.

Any discovered requirement outside this list is a follow-up and requires a separate human-authored contract or explicit scope amendment.

## 5. Interface Contract

The only permitted database target is:

- Database: afcon360_isolated_test
- Backend: PostgreSQL
- Host: 127.0.0.1 on the developer's laptop
- Port: 5432
- Application environment: testing
- PostgreSQL session timezone: UTC
- Alembic target: the single active head in the current local checkout

The operator must verify that the PostgreSQL server process listening on local port 5432 belongs to the laptop's local PostgreSQL installation. A localhost address alone is insufficient if an SSH tunnel, port-forward, proxy, container mapping, or remote forwarding process could own that port. If the listener cannot be established as the local PostgreSQL service, stop.

Before creating the database, confirm by a read-only catalog query that afcon360_isolated_test does not already exist. If it exists, do not drop or reuse it automatically; stop and obtain human direction after inspecting its identity and ownership.

Use an explicit passwordless TEST_DATABASE_URL, for example:

    postgresql://<local_test_role>@127.0.0.1:5432/afcon360_isolated_test

The credential must be resolved through the approved local PostgreSQL password file. Do not put a password in the URL.

For every Flask or pytest process, establish the following environment in the current PowerShell session:

    $env:APP_ENV = "testing"
    $env:FLASK_ENV = "testing"
    $env:PGTZ = "UTC"
    $env:TEST_DATABASE_URL = "postgresql://<local_test_role>@127.0.0.1:5432/afcon360_isolated_test"
    Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
    Remove-Item Env:SQLALCHEMY_DATABASE_URI -ErrorAction SilentlyContinue
    Remove-Item Env:DB_NAME -ErrorAction SilentlyContinue

Because tests/conftest.py loads .env.testing or .env.test into the process environment, inspect those files before execution. Any database URL they provide must resolve to the exact host, port, user, and database named above. If a file redirects the process elsewhere, stop; do not modify the file under this contract.

The only permitted schema-changing command is:

    .venv\Scripts\python.exe -m flask --app 'app:create_app()' db upgrade

It may be run only after the current database identity, testing configuration, single Alembic head, local PostgreSQL service, and UTC timezone have been verified. The target must be checked again immediately after the command.

The permitted targeted test commands are:

    .venv\Scripts\python.exe -m pytest tests/test_database_contract.py -q
    .venv\Scripts\python.exe -m pytest <additional-test-paths-named-in-the-implementation-task> -q

The additional test paths must be named before execution and directly related to the active work item. Every test process must use the same explicit TEST_DATABASE_URL. Do not run a broad pytest invocation.

## 6. Proof of Done

The node can be presented for human review only when all of the following evidence exists:

1. Local PostgreSQL identity: record the local listener/process identity, PostgreSQL version, port, and proof that no SSH tunnel or remote forward owns the connection path.
2. Database creation: show that the database was absent before provisioning and that the only database created was afcon360_isolated_test.
3. Target verification: from the actual application connection and a direct PostgreSQL connection, show current_database() = afcon360_isolated_test, PostgreSQL backend, local server address/port, current_user, and SELECT 1 success. Do not expose credentials.
4. Timezone: show SHOW TimeZone returns UTC for the migration/application session.
5. Migration graph: show flask db heads returns exactly one head and that the current local migration graph is rooted at the approved V1 baseline h3b20261104. If the graph differs, stop before upgrade.
6. Migration: show the exact flask db upgrade command, exit code zero, and flask db current resolving to the one expected head.
7. Schema contract: show the required migrated application tables exist, the afcon360_model_bootstrap marker table is absent, and flask db check succeeds. Do not use a model-bootstrap schema as migration-equivalent proof.
8. Tests: show tests/test_database_contract.py and every additional pre-named targeted test path passed, including total passed/failed/skipped counts and exit codes.
9. Isolation: show the effective TEST_DATABASE_URL host, port, and database match the exact target; show no command used another database; and show git diff/status confirms no migration file, application file, shared fixture, or environment file was changed.

A successful command without target-identity evidence is not proof. Any database mismatch, multiple Alembic heads, unexpected migration root, failed schema check, or failed targeted test means the node is FAIL or BLOCKED, not PASS.

## 7. Rollback

This node does not authorize an Alembic downgrade or an automatic database drop.

If database creation fails, stop without attempting to alter another database. If flask db upgrade fails, preserve the disposable database and its logs for inspection; do not stamp, downgrade, hand-edit a migration, or retry against another target to make the command pass.

If a test fails, preserve the failure output and database state needed to diagnose it. Do not reset or recreate the database under this contract.

Dropping afcon360_isolated_test after the work is complete, or after a failed attempt, requires a separate explicit human approval naming that exact database. No other database may be dropped as cleanup or rollback.

This contract does not authorize inspection, migration, rollback, or any other operation on afcon_test or afcon_prod. Any later work on either database requires a separate authorization that explicitly names the database and its exact endpoint (host, port, and connection target). Any production migration on afcon_prod additionally requires its own reviewed rollout plan, pre-migration recovery point, rollback plan, and explicit approval.

## 8. Constraints

This is a narrow, explicit human-owner authorisation for the local developer environment only. It authorizes the implementing operator to create the one named disposable database, execute flask db upgrade only against that database, and run only the targeted tests defined in this contract and its implementation task.

The authorisation does not relax any other rule in AGENTS.md. In particular:

- The active migration source remains authoritative; migration files are immutable under this task.
- The current local checkout must be inspected before running the command. Do not infer the active head from memory, an old transcript, or a documentation snippet.
- The database must be a new, empty disposable database. No snapshot import, model bootstrap, or schema shortcut is allowed.
- The root AGENTS.md migration and UTC rules apply. Keep PostgreSQL and migration sessions at UTC.
- No production/shared database, Oracle host, remote endpoint, or remote tunnel is in scope. In particular, afcon_test and afcon_prod are expressly excluded; their endpoints and current revisions have not been verified in this session.
- Repository branch migration differences are not database-revision evidence. A separate, explicit authorization must name the exact database and endpoint before either afcon_test or afcon_prod can be inspected or changed. Any production migration needs its own rollout and rollback plan.
- No password, dump, backup, or local environment file is to be committed.
- The register remains human-owned. Evidence and record files are not created until the human confirms the gate result.
- Any scope expansion requires a separate human decision before action.

## 9. Acceptance Criteria

Acceptance is satisfied only when:

1. The database created is exactly afcon360_isolated_test and it exists on the developer's local PostgreSQL service at 127.0.0.1:5432.
2. The database was confirmed absent before creation; no pre-existing database was dropped, repurposed, restored over, or altered.
3. The actual Flask app and Alembic process resolved the explicit TEST_DATABASE_URL to afcon360_isolated_test, with APP_ENV=testing and FLASK_ENV=testing.
4. flask db upgrade completed successfully against that database only.
5. flask db current equals the single head of the inspected local migration graph, whose approved root is h3b20261104.
6. The schema checks passed and the model-bootstrap marker is absent.
7. tests/test_database_contract.py and all additional targeted tests named before execution passed against the same database.
8. No production, staging, Oracle, shared, or other test database was contacted or changed.
9. No migration file, application code, shared test fixture, environment file, or deployment file was changed.

Until every criterion is proven and the human confirms the result, the node remains OPEN. A partial result is not PASS.