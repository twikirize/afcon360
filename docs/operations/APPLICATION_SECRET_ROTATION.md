# AFCON360 application secret rotation runbook

**Status:** Procedure only. No live key has been rotated by this document.

This runbook covers application root keys, re-encryption of encrypted PostgreSQL
stores, runtime secret relocation, provider credential rotation, and the encrypted
offline vault. Root PostgreSQL/Redis password rotation remains governed by
[PRODUCTION_CREDENTIAL_ROTATION.md](PRODUCTION_CREDENTIAL_ROTATION.md).

Related references:

- [PRODUCTION_SECRET_MANAGEMENT.md](PRODUCTION_SECRET_MANAGEMENT.md) — runtime root-secret policy.
- [SECRETS_AND_KEYS_ARCHITECTURE.md](../architecture/SECRETS_AND_KEYS_ARCHITECTURE.md) — what each key protects and the rotation impact ladder.
- [WALLET_SECURITY_ARCHITECTURE.md](../architecture/WALLET_SECURITY_ARCHITECTURE.md) — wallet provider-config encryption and the `DB_ENCRYPTION_KEY` fallback.
- [AGENTS.md](../../AGENTS.md) §9 — pgpass-only database credentials.

## Non-negotiable safeguards

- Never create a plaintext “all keys” file in the repository, workspace, chat, logs,
  command arguments, screenshots, or evidence files.
- Never print or record secret values. Verify variables with `SET`, `EMPTY`, or
  `MISSING` presence checks only.
- PostgreSQL passwords belong only in the libpq pgpass file
  (`%APPDATA%\postgresql\pgpass.conf` on Windows, `$HOME/.pgpass` on Linux) or the
  container-mounted pgpass file. Database URLs must be passwordless.
- Never commit old/new environment files, `.env.runtime`, `.env.docker.runtime`,
  `.pgpass-container`, vault files, dumps, or credential-bearing copies.
- Do not use `docker compose down -v`; never remove PostgreSQL or Redis data volumes.
- Do not rotate a key without a verified backup and restore drill, an approved
  maintenance window, and explicit production authorization.
- No wallet/KYC model or ledger changes are implied by re-encryption. This tooling
  only reads and updates existing encrypted columns in place under a single
  transaction.
- `ENCRYPTION_KEY` is a hard single-key cutover: there is no key versioning or
  old-key window. Every web and worker/Beat process must switch at the same time
  after all stored ciphertext has been re-encrypted.

## 1. Current code prerequisites and gaps

Inspect these facts before scheduling any rotation:

1. **`app/config.py` maps `DB_ENCRYPTION_KEY` and
   `WEBHOOK_PAYLOAD_ENCRYPTION_KEY` from the environment into application config.**
   - The config-loader change must be deployed before either dedicated key can take
     effect in the running application. Until that deployment, `PaymentProviderConfig._get_fernet()`
     falls back to a key derived from `SECRET_KEY`, and webhook raw-body encryption
     remains disabled.
   - Do not enable `DB_ENCRYPTION_KEY` or `WEBHOOK_PAYLOAD_ENCRYPTION_KEY` in runtime
     configuration while running an application build that ignores them: the
     re-encryption tool would write values the application cannot read.
   - The re-encryption tool supports both key models with
     `--old-db-key-source` / `--new-db-key-source` (`auto`, `db`, or `secret`).
     `secret` exercises the current `SECRET_KEY`-derived behavior; `db` requires a
     valid Fernet `DB_ENCRYPTION_KEY`; `auto` uses a valid raw
     `DB_ENCRYPTION_KEY` when present, otherwise the `SECRET_KEY` derivation.
2. **`QR_SECRET_KEY` is read directly from `os.environ`** in
   `app/events/models.py`; it is not loaded via `app.config`. Every service that
   verifies event tickets must receive the same rotated value.
3. **`MFA_ENCRYPTION_KEY` is unused.** Real MFA records use `ENCRYPTION_KEY`. There
   is no separate MFA key to rotate.
4. **`REGULATOR_ENCRYPTION_KEY` is separate** if regulatory reporting has been
   configured. Confirm its status before changing it; it is not part of the stores
   covered by this re-encryption tool.
5. **Legacy plaintext stores are reported but not automatically re-encrypted.**
   The inventory flags `auth_configurations`, `aggregators`,
   `organisation_payment_gateways`, and the plaintext
   `payment_provider_configs.webhook_secret`. Review these rows and rotate their
   provider credentials deliberately.

## 2. Required rotation order

Run the following sequence in one approved maintenance window (or separate approved
windows where noted):

1. **Verified database backup and restore drill.**
2. **Activate the dedicated `DB_ENCRYPTION_KEY` path and migrate wallet
   `PaymentProviderConfig` values away from the `SECRET_KEY` derivation** — only
   after the separate config-loader change is authorized, deployed, and verified.
3. **Inventory and re-encrypt every `ENCRYPTION_KEY` store** before activating a new
   `ENCRYPTION_KEY`.
4. **Rotate signing keys:** `SECRET_KEY`, `SECURITY_SALT`, `QR_SECRET_KEY`, and
   `REFUND_POLICY_SIGNING_KEY`.
5. **Relocate runtime secrets** from `.env`-style files to protected host-only files
   or Docker secrets.
6. **Rotate provider credentials** at each provider and update their storage.
7. **Produce one encrypted offline vault** for operator-controlled delivery.

Do not rotate `SECRET_KEY` while `PaymentProviderConfig` still relies on the
`SECRET_KEY`-derived encryption key without re-encrypting those rows in the same
window. If the config-loader change is not yet approved, use the current
`--old-db-key-source secret --new-db-key-source secret` path when rotating
`SECRET_KEY` and verify the provider-config counts, or defer the `SECRET_KEY`
rotation until the dedicated DB-key migration is complete.

## 3. Phase 0 — inventory and preflight (read-only)

Create protected, owner-only old/new environment files outside the repository. They
must contain only variable names and values, never database passwords. The parser
excludes `DB_PASS`, `APP_DB_PASS`, `POSTGRES_PASSWORD`, `DB_PASSWORD`, and
`PGPASSWORD`, and refuses password-bearing URLs.

Use placeholder examples in notes only; never paste real values:

```text
ENCRYPTION_KEY=<current-or-new-value>
SECRET_KEY=<current-or-new-value>
DB_ENCRYPTION_KEY=<optional-current-or-new-value>
WEBHOOK_PAYLOAD_ENCRYPTION_KEY=<optional-current-or-new-value>
```

Run the read-only inventory against the intended database. Supply the passwordless
database URL through process environment or a protected file:

```bash
python scripts/security/reencrypt_application_secrets.py inventory \
  --database-url-env-file /protected/path/database-url.env \
  --json
```

Record the store/table/column inventory counts, `legacy_plaintext` counts, and
`legacy_review` warnings. Do not record row IDs, values, or ciphertext. Resolve any
unexpected failures, invalid tokens, or plaintext-review rows before proceeding.

Stores covered by automatic re-encryption:

| Store | Table / columns | Format |
|---|---|---|
| MFA TOTP secret | `mfa_secrets.secret` | `enc:v1:` prefix; legacy plaintext encrypted |
| MFA backup codes | `mfa_secrets.backup_codes` | raw Fernet token; legacy plaintext preserved |
| Twilio auth token | `system_configs.value` where `key = 'TWILIO_AUTH_TOKEN'` | `afcon360:fernet:v1:` prefix; legacy plaintext encrypted |
| Communication settings | `communication_settings.config` | encrypted JSON envelope; legacy plaintext converted |
| Notification aggregators | `notification_aggregators.credentials` | encrypted JSON envelope; legacy plaintext converted |
| Driver licence number | `driver_profiles.license_number_encrypted` | raw or `enc:`-prefixed token; legacy plaintext preserved |
| Withdrawal destination | `transactions.tx_metadata['destination_ciphertext']` | raw Fernet ciphertext; legacy plaintext preserved, other metadata preserved |
| Payment provider config | `payment_provider_configs.secret_key`, `public_key`, `encryption_key` | raw Fernet or legacy plaintext preserved; may use `DB_ENCRYPTION_KEY` or `SECRET_KEY` derivation |
| Wallet webhook raw body | `webhook_events.raw_body` | optional `ENCRYPTED:` prefix; plaintext preserved; missing old/new webhook key fails closed |

The tool skips stores whose old and new key material is identical
(`skipped_reason=unchanged_key`).

## 4. Phase 1 — backup and restore proof

1. Confirm a fresh PostgreSQL backup completed with recorded size and SHA-256.
2. Prefer a verified off-host copy and test restoring into a disposable database.
3. Record the actual database name, Alembic revision, and backup location.
4. Do not proceed to any apply command until the restore path is proven and the
   owner has explicitly authorized the maintenance window.

Apply commands require both `--apply` and `--confirm-backup-verified`; the
confirmation flag is an operator assertion, not a substitute for the backup proof.

## 5. Phase 2 — dedicated DB encryption key migration

1. Deploy the `app/config.py` change that maps `DB_ENCRYPTION_KEY` and
   `WEBHOOK_PAYLOAD_ENCRYPTION_KEY` from the environment into application config.
   Verify the application reads existing provider rows before changing the active
   key values.
3. Prepare new environment files with the dedicated key and keep the old
   `SECRET_KEY`-derived source available for decryption.
4. Run a dry-run with the appropriate sources:

```bash
python scripts/security/reencrypt_application_secrets.py reencrypt \
  --old-env-file /protected/path/old.env \
  --new-env-file /protected/path/new.env \
  --database-url-env-file /protected/path/database-url.env \
  --old-db-key-source secret \
  --new-db-key-source db
```

5. Inspect the `payment_provider_config_credentials` result: confirm expected
   encrypted values, `legacy_plaintext` preservation, and zero failures.
6. Apply only after backup confirmation and dry-run review:

```bash
python scripts/security/reencrypt_application_secrets.py reencrypt \
  --old-env-file /protected/path/old.env \
  --new-env-file /protected/path/new.env \
  --database-url-env-file /protected/path/database-url.env \
  --old-db-key-source secret \
  --new-db-key-source db \
  --apply --confirm-backup-verified
```

7. Deploy the new `DB_ENCRYPTION_KEY` to every web/worker/Beat process and verify
   wallet provider configuration reads and one harmless wallet read path.
8. If the config-loader change cannot be deployed, do not activate
   `DB_ENCRYPTION_KEY`; defer this phase and record the decision.

For webhook payload encryption, activate `WEBHOOK_PAYLOAD_ENCRYPTION_KEY` only
after the config-loader deployment is verified on every service. Existing plaintext
`raw_body` rows are preserved; encrypted rows fail closed if the old or new webhook
key is missing.

## 6. Phase 3 — rotate `ENCRYPTION_KEY`

1. Keep all application writes stopped or in the approved maintenance mode before
   the apply transaction.
2. Put the current key in `old.env` and the new key in `new.env`; include
   `DB_ENCRYPTION_KEY` and `WEBHOOK_PAYLOAD_ENCRYPTION_KEY` values if those paths
   are active and unchanged (or are being rotated in the same reviewed pass).
3. Run `reencrypt` without `--apply` and verify:
   - every expected store has `to_update` equal to the values requiring rotation;
   - `legacy_plaintext` counts match the inventory expectations;
   - `failures` and `invalid` are zero;
   - no `error` or `skipped_reason` is unexpected.
4. Apply with `--apply --confirm-backup-verified`. The tool updates all stores in
   one transaction; any failure resets reported updates to zero and rolls back the
   entire transaction.
5. Immediately update the protected runtime environment on Server 1 and Server 2 to
   the new `ENCRYPTION_KEY`, then recreate the affected web, worker, and Beat
   containers together. Do not run old and new application instances against the
   same database for longer than necessary.
6. Verify MFA login/secret access, notification settings, Twilio config, driver
   profile reads, withdrawal destination handling, and wallet provider config reads.
   Confirm no service still uses the old key.
7. Only after verification, move the old key to the approved offline retention
   location (see vault) and never write it into the repository or logs.

If the application is already using a database-backed key path, keep the DB-key
rotation separate from the `ENCRYPTION_KEY` rotation unless a reviewed pass
explicitly combines them. Reversing ciphertext during the maintenance window is
possible only while both key sets remain in protected files; after activation, a
rollback normally requires restoring the verified backup or a controlled reverse
re-encryption before switching runtimes back.

## 7. Phase 4 — rotate signing keys

Rotate each signing key only after its impact is accepted and accounted for:

- **`SECRET_KEY`:**
  - Invalidates sessions, CSRF tokens, signed email/reset links, withdrawal quote
    signatures, and KYC-related ephemeral tokens. Users must sign in again; pending
    links and signed flows require reissue.
  - Also feeds the legacy `PaymentProviderConfig` encryption fallback. Re-encrypt
    provider configurations in the same window unless Phase 2 has already moved
    them to `DB_ENCRYPTION_KEY`.
  - `REFUND_POLICY_SIGNING_KEY` must remain independent, at least 32 characters, and
    different from `SECRET_KEY`.
- **`SECURITY_SALT`:**
  - Invalidates outstanding tokens that use it; coordinate with `SECRET_KEY`
    rotation.
- **`QR_SECRET_KEY`:**
  - Invalidates already-issued event ticket QR codes. Rotate only with a planned
    re-sign pass or an approved two-key verifier window; do not silently invalidate
    active tickets without operational sign-off.
- **`REFUND_POLICY_SIGNING_KEY`:**
  - Invalidates verification of previously signed refund-policy evidence. Retain
    evidence/process needed for disputes during the transition.

Use the same dry-run/apply discipline for any key that also changes encrypted-store
keys; for pure signing keys, update protected runtime configuration on all
instances, recreate containers, and run targeted verification.

## 8. Phase 5 — relocate runtime secrets

1. Inventory the protected host-side files consumed by Server 1 and Server 2.
   Track only variable names and `SET`/`EMPTY`/`MISSING` status.
2. Move runtime secret values out of ordinary `.env` files into protected host-only
   files or Docker secrets with owner-only permissions. Preserve the existing
   Compose mounts for `.env.runtime`, `.env.docker.runtime`, and
   `.pgpass-container`; never add secrets to tracked Compose files.
3. Keep PostgreSQL passwords only in pgpass. Keep Redis/Celery credentials in the
   protected runtime configuration; coordinate rotated values with
   [PRODUCTION_CREDENTIAL_ROTATION.md](PRODUCTION_CREDENTIAL_ROTATION.md).
4. Recreate only affected application containers. Never remove data volumes.
5. Verify every required variable is present on every web/worker/Beat service
   without printing values.

## 9. Phase 6 — rotate provider credentials

Rotate credentials at each provider independently, then update the corresponding
encrypted or owner-managed record:

- Communication/notification provider credentials: update through the owner settings
  UI (write-only fields preserve existing values when blank).
- Wallet/payment provider keys: update the encrypted
  `payment_provider_configs` records and any plaintext
  `payment_provider_configs.webhook_secret` after provider rotation.
- Legacy authentication/aggregator/organisation gateway credentials: review the
  inventory warnings, rotate at the provider, and clear/update legacy plaintext
  fields through the approved owner flow.
- Provider-side webhooks may need re-registration or signing-secret updates; verify
  callback health and reconciliation after each provider change.
- Never paste provider secrets into command arguments, chat, logs, or the repository.

## 10. Phase 7 — encrypted offline vault

Build one encrypted offline vault from the final protected environment files. The
vault is intentionally not plaintext and is not a substitute for a protected
runtime secret store.

```bash
python scripts/security/secret_vault.py export \
  --env-file /protected/path/runtime.env \
  --output /offline/secure/path/afcon360-secrets.vault.json
```

- Repeat `--env-file` for multiple files when needed; conflicting values for the
  same key are rejected and only key names are reported.
- The passphrase is entered twice via a terminal prompt; it is never accepted as a
  CLI argument or environment variable.
- The default KDF is PBKDF2-HMAC-SHA256 with a random salt and 600,000 iterations.
- The output is written atomically with owner-only permissions where supported; it
  refuses to write inside the repository and refuses to overwrite an existing vault.
- PostgreSQL password keys are excluded, and password-bearing URLs are refused.
- Verify only the key count (key names and values are not printed):

```bash
python scripts/security/secret_vault.py verify \
  --vault /offline/secure/path/afcon360-secrets.vault.json
```

Store the vault and its passphrase separately in approved operator-controlled
locations. Never place either in Git, a workspace, chat, or an evidence directory.

## 11. Rollback and evidence

- **Apply failure:** the single database transaction rolls back; reported `updated`
  counts are reset to zero. Stop and reconcile the failure before retrying.
- **Post-apply application failure:** keep writes stopped. While both old and new key
  sets are still available, reverse re-encrypt with the current keys as `old_env`
  and the target keys as `new_env`, then switch application runtime back; otherwise
  restore the verified PostgreSQL backup and redeploy the prior protected runtime
  files. Never recover secrets from chat or Git.
- **Credential failure:** follow the rollback boundary in
  [PRODUCTION_CREDENTIAL_ROTATION.md](PRODUCTION_CREDENTIAL_ROTATION.md); never
  delete volumes or recreate databases to mask a credential problem.
- **Evidence to retain:** timestamp, operator, maintenance window, backup location
  and checksum, database name/Alembic revision, command exits, store names with
  counts/status only, key names rotated, container recreation results, health
  checks, and any follow-up decision. Never retain secret values, row IDs, raw
  ciphertext, full connection URLs, or `docker inspect` environment output.
