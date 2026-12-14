# AFCON360 Alembic Versioning and Reconciliation Policy

**Status:** Project database governance  
**Applies to:** Production, test, local development, CI and disposable migration rehearsals

## 1. Source of truth

SQLAlchemy models and their shared metadata define the intended schema. Migration files are the ordered, reviewable mechanism for moving an existing database to that schema; they are not a second place to invent business rules.

When drift is found:

1. Identify the affected table, field, type, default, relationship, index or constraint.
2. Trace it to the canonical model, enum, metadata registration, configuration or other authoritative source.
3. Correct that source first.
4. Generate the migration from the corrected metadata where Alembic supports it.
5. For CHECK constraints, use `scripts/sync_check_constraints.py --dry-run` to discover semantic drift and generate a reviewed migration only after the model is accepted as authoritative.
6. Review the generated operations and rehearse them on disposable PostgreSQL copies before touching persistent databases.

Do not use a migration patch to conceal an incorrect model or missing model registration.

## 2. Revision identity and history

- Every revision ID is unique.
- Once a revision has been applied to any persistent database, its revision ID and historical upgrade operations are immutable.
- Do not delete, rename, squash over, or rewrite an applied revision.
- Keep the original revision file available in the active Alembic history so databases that record it can continue upgrading.
- A migration that has never been applied to any persistent database may be retired or re-parented, but only after checking every known production, test and development database revision and every descendant reference.
- Keep one intended Alembic head for the normal release path. Use a merge revision only when two distinct branches have already become part of persistent database history and both histories must be preserved.

The `alembic_version` table records the database's current revision. It does not replace schema verification. Different environments may be at different intermediate revisions; they must have valid upgrade paths to the same intended head and converge on the same intended schema.

## 3. Divergent environments

When production and test are at different valid revisions:

1. Record each database's actual revision and read-only schema evidence.
2. Reconstruct each starting point on a separate disposable PostgreSQL database.
3. Upgrade each rehearsal to the same intended head.
4. Verify each has exactly one version row at that head and that the resulting schemas agree.
5. Apply to test first after approval; verify; then apply to production after approval.

Prefer upgrading forward from the recorded revisions. Do not downgrade test merely to make its revision number look like production's. Do not stamp a database to head to conceal missing or extra objects.

A merge revision is required if independent applied branches must be joined. It is not required merely because two databases are at different points on one linear history.

## 4. Migration generation and review

For ordinary schema changes:

```bash
flask db current
flask db heads
flask db history --verbose
flask db check
flask db migrate -m "describe the schema change"
```

Review the generated migration against the corrected models. Do not assume autogenerate captures every PostgreSQL feature: CHECK constraints need the dedicated synchronizer; triggers, functions, extensions, partial indexes and other unsupported or custom DDL require explicit review.

Hand-written migration operations are an exception, not the default. Use them only when autogenerate cannot correctly express the required change or when a conditional/data-preserving operation is necessary. Document why the exception is needed and add tests for both upgrade and downgrade behaviour.

Never hand-edit the frozen baseline or an applied revision to make the file tree appear clean.

## 5. CHECK constraints and enums

- Define allowed values once in the canonical enum/model source.
- Derive model CHECK constraints from that source where practical.
- Use `scripts/sync_check_constraints.py --dry-run` to compare model metadata with PostgreSQL semantics.
- Review the generated migration before applying it.
- Do not prune database-only constraints implicitly. Legacy constraints require explicit review and authorization.
- Test application-level validation and the database CHECK contract together.

A matching MD5 is not the only way to establish equivalence: PostgreSQL may render logically equivalent CHECK expressions differently. Compare normalized or parsed semantics, not only raw text or hashes.

## 6. Downgrade and recovery safety

- Forward upgrades are the normal deployment mechanism.
- A downgrade must be rehearsed against a disposable copy containing representative data.
- Never downgrade through a revision whose downgrade drops columns or constraints owned by its parent, can reject existing rows, or can delete upload/payment/ledger/audit data.
- Prefer a new forward corrective migration when a deployed revision has an unsafe downgrade.
- Use `stamp` only as an explicitly approved recovery action after independently proving that the physical schema exactly matches the stamped revision. Stamping does not create, repair or validate schema.

## 7. Required CI gates

Every database migration PR must:

1. Prove there is one intended Alembic head and no duplicate or missing revision IDs.
2. Build a fresh disposable PostgreSQL database from the frozen root.
3. Rehearse upgrades from every distinct revision currently recorded by persistent environments.
4. Run `flask db check` after upgrade to detect pending SQLAlchemy autogeneration operations.
5. Run `scripts/sync_check_constraints.py --dry-run` and fail if model-to-database CHECK migration is still required.
6. Verify critical tables, columns, types, defaults, foreign keys, unique constraints and indexes.
7. Run applicable application regression tests.
8. Confirm that every rehearsal ends with exactly one `alembic_version` row at the intended head.

Do not merge a migration PR while any required PostgreSQL version or starting-revision rehearsal is failing or unverified.

## 8. Operational protections

- No production or persistent test migration is run as part of a code-review rehearsal.
- Backups, target database identity, current revision and pending operations must be verified before an approved live migration.
- Production and persistent test are never reset, recreated, manually stamped or altered to make CI pass.
- Test database protection remains active: test URLs must resolve to a dedicated database whose name ends in `_test`.
- Keep migration PRs narrowly scoped. Do not bundle data cleanup, unrelated model refactors, production configuration changes or application feature work into a schema-history repair.

## 9. Release checklist

- [ ] Source-of-truth model/metadata correction reviewed.
- [ ] Migration generated or a documented autogenerate limitation recorded.
- [ ] Applied revision identities preserved.
- [ ] All known starting revisions rehearsed on disposable PostgreSQL copies.
- [ ] One intended Alembic head.
- [ ] `flask db check` clean after upgrade.
- [ ] CHECK-constraint synchronizer reports no required migration.
- [ ] Schema and application regression tests pass.
- [ ] Test migration approved, applied and verified.
- [ ] Production migration separately approved, applied and verified.
