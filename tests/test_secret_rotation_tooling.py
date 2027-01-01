import base64
import hashlib
import json
import os
import subprocess
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import text

from scripts.security import reencrypt_application_secrets as rotation
from scripts.security import secret_vault


def _fernet_from_secret(secret: str) -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode("utf-8")).digest()))


def _raw_key() -> str:
    return Fernet.generate_key().decode("ascii")


def test_env_parser_handles_quotes_export_embedded_equals_and_exclusions(tmp_path):
    first = tmp_path / "first.env"
    second = tmp_path / "second.env"
    first.write_text(
        "\ufeff# comment\n"
        "export ENCRYPTION_KEY=\"value=with=equals\"\n"
        "SECRET_KEY='quoted-secret'\n"
        "DB_PASS=must-not-be-exported\n"
        "PGPASSWORD=must-not-be-exported-either\n"
        "SAME_KEY=one\n",
        encoding="utf-8",
    )
    second.write_text("SAME_KEY=one\nEXTRA_KEY=two\n", encoding="utf-8")

    parsed = secret_vault.load_env_files([first, second])

    assert parsed.secrets == {
        "ENCRYPTION_KEY": "value=with=equals",
        "SECRET_KEY": "quoted-secret",
        "SAME_KEY": "one",
        "EXTRA_KEY": "two",
    }
    assert parsed.excluded_keys == {"DB_PASS", "PGPASSWORD"}


def test_env_parser_rejects_conflicts_and_password_urls_without_leaking_values(tmp_path):
    first = tmp_path / "a.env"
    second = tmp_path / "b.env"
    first.write_text("MY_SECRET=first-value-12345\n", encoding="utf-8")
    second.write_text("MY_SECRET=second-value-67890\n", encoding="utf-8")

    with pytest.raises(secret_vault.VaultError) as exc:
        secret_vault.parse_env_files([first, second])
    message = str(exc.value)
    assert "MY_SECRET" in message
    assert "first-value-12345" not in message
    assert "second-value-67890" not in message

    url_file = tmp_path / "url.env"
    url_file.write_text("DATABASE_URL=postgresql://user:topsecret-password@localhost:5432/db\n", encoding="utf-8")
    with pytest.raises(secret_vault.VaultError) as url_exc:
        secret_vault.parse_env_files([url_file])
    assert "DATABASE_URL" in str(url_exc.value)
    assert "topsecret-password" not in str(url_exc.value)


def test_vault_encrypts_roundtrips_and_rejects_wrong_passphrase():
    secrets = {"ENCRYPTION_KEY": "secret-one", "SECRET_KEY": "secret-two"}
    envelope = secret_vault.encrypt_vault(secrets, "correct horse", iterations=1000)

    assert envelope["format"] == secret_vault.VAULT_FORMAT
    assert secret_vault.decrypt_vault(envelope, "correct horse") == secrets
    serialized = json.dumps(envelope)
    assert "secret-one" not in serialized
    assert "secret-two" not in serialized

    with pytest.raises(secret_vault.VaultError):
        secret_vault.decrypt_vault(envelope, "wrong passphrase")


def test_vault_file_write_refuses_repository_and_overwrite(tmp_path):
    repo_candidate = Path(__file__).resolve().parents[1] / f"tmp_vault_{uuid.uuid4().hex}.json"
    with pytest.raises(secret_vault.VaultError):
        secret_vault.write_vault_file(repo_candidate, {"A": "B"}, "pass", iterations=1000)
    assert not repo_candidate.exists()

    output = tmp_path / "secrets.vault.json"
    info = secret_vault.write_vault_file(output, {"A": "secret-value-xyz"}, "pass", iterations=1000)
    assert info["key_count"] == 1
    assert output.is_file()
    assert "secret-value-xyz" not in output.read_text(encoding="utf-8")

    with pytest.raises(secret_vault.VaultError):
        secret_vault.write_vault_file(output, {"A": "secret-value-xyz"}, "pass", iterations=1000)


def test_vault_cli_export_and_verify_never_print_values(tmp_path, monkeypatch, capsys):
    env_file = tmp_path / "app.env"
    env_file.write_text(
        "ENCRYPTION_KEY=do-not-print-encryption\n"
        "SECRET_KEY=do-not-print-secret\n"
        "DB_PASS=do-not-export-password\n",
        encoding="utf-8",
    )
    vault_file = tmp_path / "offline.vault.json"
    passphrases = iter(["vault-pass", "vault-pass"])
    monkeypatch.setattr(secret_vault.getpass, "getpass", lambda prompt="": next(passphrases))

    rc = secret_vault.main(
        [
            "export",
            "--env-file",
            str(env_file),
            "--output",
            str(vault_file),
            "--iterations",
            "1000",
        ]
    )
    export_output = capsys.readouterr()
    assert rc == 0
    assert "Vault written" in export_output.out
    assert "Excluded PostgreSQL password keys: DB_PASS" in export_output.out
    combined = export_output.out + export_output.err
    assert "do-not-print-encryption" not in combined
    assert "do-not-print-secret" not in combined
    assert "do-not-export-password" not in combined
    vault_text = vault_file.read_text(encoding="utf-8")
    assert "do-not-print-encryption" not in vault_text
    assert "do-not-export-password" not in vault_text

    passphrases = iter(["vault-pass"])
    monkeypatch.setattr(secret_vault.getpass, "getpass", lambda prompt="": next(passphrases))
    rc = secret_vault.main(["verify", "--vault", str(vault_file)])
    verify_output = capsys.readouterr()
    assert rc == 0
    assert "Vault verified: 2 secret key(s)" in verify_output.out
    assert "ENCRYPTION_KEY" not in verify_output.out
    assert "SECRET_KEY" not in verify_output.out
    assert "DB_PASS" not in verify_output.out
    assert "do-not-print-encryption" not in verify_output.out
    assert "do-not-print-secret" not in verify_output.out

    passphrases = iter(["wrong-pass"])
    monkeypatch.setattr(secret_vault.getpass, "getpass", lambda prompt="": next(passphrases))
    rc = secret_vault.main(["verify", "--vault", str(vault_file)])
    failed_output = capsys.readouterr()
    assert rc == 2
    assert "ERROR:" in failed_output.err


def test_application_config_exposes_dedicated_encryption_keys():
    project_root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env.update(
        {
            "APP_ENV": "testing",
            "FLASK_ENV": "testing",
            "DB_ENCRYPTION_KEY": "test-db-key-not-secret",
            "WEBHOOK_PAYLOAD_ENCRYPTION_KEY": "test-webhook-key-not-secret",
            "PYTHONPATH": str(project_root),
        }
    )
    code = (
        "from app.config import Config; "
        "assert Config.DB_ENCRYPTION_KEY == 'test-db-key-not-secret'; "
        "assert Config.WEBHOOK_PAYLOAD_ENCRYPTION_KEY == 'test-webhook-key-not-secret'; "
        "print('CONFIG_KEYS_OK')"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=project_root,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "CONFIG_KEYS_OK" in result.stdout
    assert "test-db-key-not-secret" not in result.stdout + result.stderr
    assert "test-webhook-key-not-secret" not in result.stdout + result.stderr


def test_db_key_resolution_prefers_valid_raw_key_and_rejects_placeholders():
    raw = _raw_key()
    resolved = rotation._db_key(
        {"DB_ENCRYPTION_KEY": raw, "SECRET_KEY": "secret"},
        "auto",
        "old",
    )
    assert resolved.source == "DB_ENCRYPTION_KEY"
    derived = rotation._db_key({"SECRET_KEY": "secret"}, "auto", "old")
    assert derived.source == "SECRET_KEY"
    with pytest.raises(rotation.RotationAborted):
        rotation._db_key({"DB_ENCRYPTION_KEY": "not-a-fernet", "SECRET_KEY": "secret"}, "auto", "old")
    with pytest.raises(rotation.RotationAborted):
        rotation._app_key({"ENCRYPTION_KEY": "REPLACE_ME"})


SCHEMA_STATEMENTS = (
    "CREATE TABLE mfa_secrets (id BIGSERIAL PRIMARY KEY, secret TEXT, backup_codes TEXT)",
    "CREATE TABLE system_configs (id BIGSERIAL PRIMARY KEY, key VARCHAR(100), value TEXT)",
    "CREATE TABLE communication_settings (id BIGSERIAL PRIMARY KEY, config JSON)",
    "CREATE TABLE notification_aggregators (id BIGSERIAL PRIMARY KEY, credentials JSON)",
    "CREATE TABLE driver_profiles (id BIGSERIAL PRIMARY KEY, license_number_encrypted TEXT)",
    "CREATE TABLE transactions (id UUID PRIMARY KEY, tx_metadata JSONB)",
    "CREATE TABLE payment_provider_configs (id BIGSERIAL PRIMARY KEY, secret_key TEXT, public_key TEXT, encryption_key TEXT)",
    "CREATE TABLE webhook_events (id BIGSERIAL PRIMARY KEY, raw_body TEXT)",
)


@contextmanager
def _temporary_secret_schema(engine):
    schema = f"secret_rotation_test_{uuid.uuid4().hex[:12]}"
    with engine.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        with engine.begin() as connection:
            connection.execute(text(f"SET LOCAL search_path TO {schema}, public"))
            for statement in SCHEMA_STATEMENTS:
                connection.execute(text(statement))
        yield schema
    finally:
        with engine.begin() as connection:
            connection.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))


@contextmanager
def _schema_connection(engine, schema):
    with engine.begin() as connection:
        connection.execute(text(f"SET LOCAL search_path TO {schema}, public"))
        yield connection


def _key_set():
    old_env = {
        "ENCRYPTION_KEY": f"old-app-{uuid.uuid4().hex}",
        "SECRET_KEY": f"old-db-{uuid.uuid4().hex}",
        "WEBHOOK_PAYLOAD_ENCRYPTION_KEY": _raw_key(),
    }
    new_env = {
        "ENCRYPTION_KEY": f"new-app-{uuid.uuid4().hex}",
        "SECRET_KEY": f"new-db-{uuid.uuid4().hex}",
        "WEBHOOK_PAYLOAD_ENCRYPTION_KEY": _raw_key(),
    }
    return old_env, new_env


def _seed_full_schema(connection):
    old_env, new_env = _key_set()
    old_app = _fernet_from_secret(old_env["ENCRYPTION_KEY"])
    new_app = _fernet_from_secret(new_env["ENCRYPTION_KEY"])
    old_db = _fernet_from_secret(old_env["SECRET_KEY"])
    new_db = _fernet_from_secret(new_env["SECRET_KEY"])
    old_webhook = Fernet(old_env["WEBHOOK_PAYLOAD_ENCRYPTION_KEY"].encode("ascii"))
    new_webhook = Fernet(new_env["WEBHOOK_PAYLOAD_ENCRYPTION_KEY"].encode("ascii"))

    def enc(fernet, value):
        return fernet.encrypt(value.encode("utf-8")).decode("ascii")

    def envelope(fernet, value):
        payload = enc(fernet, json.dumps(value, separators=(",", ":"), sort_keys=True))
        return {rotation.JSON_ENVELOPE_KEY: 1, "payload": payload}

    tx_id = uuid.uuid4()
    connection.execute(
        text("INSERT INTO mfa_secrets (secret, backup_codes) VALUES (:s, :b)"),
        {
            "s": rotation.MFA_PREFIX + enc(old_app, "TOTP-SECRET-1"),
            "b": enc(old_app, json.dumps(["CODE1"])),
        },
    )
    connection.execute(
        text("INSERT INTO mfa_secrets (secret, backup_codes) VALUES (:s, :b)"),
        {"s": "LEGACY-TOTP", "b": "LEGACY-CODES"},
    )
    connection.execute(
        text("INSERT INTO system_configs (key, value, is_deleted) VALUES (:k, :v, FALSE)"),
        {"k": "TWILIO_AUTH_TOKEN", "v": rotation.SYSTEM_CONFIG_PREFIX + enc(old_app, "TWILIO-TOKEN-1")},
    )
    connection.execute(
        text("INSERT INTO system_configs (key, value, is_deleted) VALUES (:k, :v, FALSE)"),
        {"k": "TWILIO_AUTH_TOKEN", "v": "TWILIO-LEGACY"},
    )
    connection.execute(
        text("INSERT INTO system_configs (key, value, is_deleted) VALUES (:k, :v, FALSE)"),
        {"k": "OTHER_SECRET", "v": "UNTOUCHED-SYSTEM"},
    )
    connection.execute(
        text("INSERT INTO communication_settings (config) VALUES (CAST(:c AS json))"),
        {"c": json.dumps(envelope(old_app, {"api_key": "COMM-SECRET"}))},
    )
    connection.execute(
        text("INSERT INTO communication_settings (config) VALUES (CAST(:c AS json))"),
        {"c": json.dumps({"api_key": "COMM-LEGACY"})},
    )
    connection.execute(
        text("INSERT INTO notification_aggregators (credentials) VALUES (CAST(:c AS json))"),
        {"c": json.dumps(envelope(old_app, {"token": "AGG-SECRET"}))},
    )
    connection.execute(
        text("INSERT INTO driver_profiles (license_number_encrypted) VALUES (:v)"),
        {"v": enc(old_app, "DL-RAW")},
    )
    connection.execute(
        text("INSERT INTO driver_profiles (license_number_encrypted) VALUES (:v)"),
        {"v": rotation.DRIVER_PREFIX + enc(old_app, "DL-PREFIX")},
    )
    connection.execute(
        text("INSERT INTO driver_profiles (license_number_encrypted) VALUES (:v)"),
        {"v": "DL-LEGACY"},
    )
    connection.execute(
        text("INSERT INTO transactions (id, tx_metadata) VALUES (:id, CAST(:m AS jsonb))"),
        {
            "id": tx_id,
            "m": json.dumps(
                {
                    "destination_ciphertext": enc(old_app, "+256700000000\nName"),
                    "keep": {"x": 1},
                }
            ),
        },
    )
    connection.execute(
        text("INSERT INTO transactions (id, tx_metadata) VALUES (:id, CAST(:m AS jsonb))"),
        {
            "id": uuid.uuid4(),
            "m": json.dumps({"destination_ciphertext": "LEGACY-DEST"}),
        },
    )
    connection.execute(
        text(
            "INSERT INTO payment_provider_configs (secret_key, public_key, encryption_key) "
            "VALUES (:s, :p, :e)"
        ),
        {
            "s": enc(old_db, "PAY-SECRET"),
            "p": "PAY-PUBLIC-LEGACY",
            "e": enc(old_db, "PAY-ENC"),
        },
    )
    connection.execute(
        text("INSERT INTO webhook_events (raw_body) VALUES (:v)"),
        {"v": rotation.WEBHOOK_PREFIX + enc(old_webhook, '{"event":"paid"}')},
    )
    connection.execute(
        text("INSERT INTO webhook_events (raw_body) VALUES (:v)"),
        {"v": '{"plain":true}'},
    )
    return {
        "old_env": old_env,
        "new_env": new_env,
        "old_app": old_app,
        "new_app": new_app,
        "old_db": old_db,
        "new_db": new_db,
        "old_webhook": old_webhook,
        "new_webhook": new_webhook,
        "tx_id": tx_id,
    }


def _rows_by_id(connection, table):
    return {
        row["id"]: row
        for row in connection.execute(text(f"SELECT * FROM {table} ORDER BY id")).mappings().all()
    }


def test_reencrypt_inventory_dry_run_apply_and_formats(app):
    with app.app_context():
        from app.extensions import db

        engine = db.engine
    with _temporary_secret_schema(engine) as schema:
        with _schema_connection(engine, schema) as connection:
            seeded = _seed_full_schema(connection)

        with _schema_connection(engine, schema) as connection:
            before = _rows_by_id(connection, "mfa_secrets")
            report = rotation.inventory(connection)
            after_inventory = _rows_by_id(connection, "mfa_secrets")
            assert before == after_inventory
            stores = {item["store"]: item for item in report["stores"]}
            assert stores["mfa_totp_secret"]["values_present"] == 2
            assert stores["mfa_totp_secret"]["encrypted"] == 1
            assert stores["mfa_totp_secret"]["legacy_plaintext"] == 1
            assert stores["communication_settings_config"]["encrypted"] == 1
            assert stores["communication_settings_config"]["legacy_plaintext"] == 1
            assert stores["driver_license_number"]["encrypted"] == 2
            assert stores["driver_license_number"]["legacy_plaintext"] == 1
            assert stores["payment_provider_config_credentials"]["encrypted"] == 2
            assert stores["payment_provider_config_credentials"]["legacy_plaintext"] == 1
            assert stores["wallet_webhook_raw_body"]["encrypted"] == 1
            assert stores["wallet_webhook_raw_body"]["legacy_plaintext"] == 1

        with _schema_connection(engine, schema) as connection:
            dry_results = rotation.reencrypt(
                connection,
                old_env=seeded["old_env"],
                new_env=seeded["new_env"],
                apply=False,
            )
            dry_map = {result.store: result for result in dry_results}
            assert all(result.updated == 0 for result in dry_results)
            assert dry_map["mfa_totp_secret"].to_update == 2
            assert dry_map["communication_settings_config"].to_update == 2
            assert dry_map["payment_provider_config_credentials"].to_update == 2
            assert _rows_by_id(connection, "mfa_secrets") == before

        with _schema_connection(engine, schema) as connection:
            applied = rotation.reencrypt(
                connection,
                old_env=seeded["old_env"],
                new_env=seeded["new_env"],
                apply=True,
            )
            applied_map = {result.store: result for result in applied}
            assert applied_map["mfa_totp_secret"].updated == 2
            assert applied_map["mfa_backup_codes"].updated == 1
            assert applied_map["system_config_twilio_auth_token"].updated == 2
            assert applied_map["communication_settings_config"].updated == 2
            assert applied_map["notification_aggregator_credentials"].updated == 1
            assert applied_map["driver_license_number"].updated == 2
            assert applied_map["wallet_withdrawal_destinations"].updated == 1
            assert applied_map["payment_provider_config_credentials"].updated == 2
            assert applied_map["wallet_webhook_raw_body"].updated == 1

        with _schema_connection(engine, schema) as connection:
            mfa_rows = _rows_by_id(connection, "mfa_secrets")
            mfa_values = list(mfa_rows.values())
            assert mfa_values[0]["secret"].startswith(rotation.MFA_PREFIX)
            token = mfa_values[0]["secret"][len(rotation.MFA_PREFIX):]
            assert seeded["new_app"].decrypt(token.encode("ascii")).decode("utf-8") == "TOTP-SECRET-1"
            assert seeded["new_app"].decrypt(mfa_values[0]["backup_codes"].encode("ascii")).decode("utf-8") == '["CODE1"]'
            assert mfa_values[1]["secret"].startswith(rotation.MFA_PREFIX)
            token = mfa_values[1]["secret"][len(rotation.MFA_PREFIX):]
            assert seeded["new_app"].decrypt(token.encode("ascii")).decode("utf-8") == "LEGACY-TOTP"
            assert mfa_values[1]["backup_codes"] == "LEGACY-CODES"

            configs = list(_rows_by_id(connection, "system_configs").values())
            twilio_values = [row["value"] for row in configs if row["key"] == "TWILIO_AUTH_TOKEN"]
            for value in twilio_values:
                assert value.startswith(rotation.SYSTEM_CONFIG_PREFIX)
                token = value[len(rotation.SYSTEM_CONFIG_PREFIX):]
                plaintext = seeded["new_app"].decrypt(token.encode("ascii")).decode("utf-8")
                assert plaintext in {"TWILIO-TOKEN-1", "TWILIO-LEGACY"}
            other = next(row for row in configs if row["key"] == "OTHER_SECRET")
            assert other["value"] == "UNTOUCHED-SYSTEM"

            comm = list(_rows_by_id(connection, "communication_settings").values())
            for row in comm:
                envelope = row["config"]
                assert envelope[rotation.JSON_ENVELOPE_KEY] == 1
                decoded = seeded["new_app"].decrypt(envelope["payload"].encode("ascii")).decode("utf-8")
                assert json.loads(decoded)["api_key"] in {"COMM-SECRET", "COMM-LEGACY"}

            agg = list(_rows_by_id(connection, "notification_aggregators").values())[0]
            decoded = seeded["new_app"].decrypt(agg["credentials"]["payload"].encode("ascii")).decode("utf-8")
            assert json.loads(decoded) == {"token": "AGG-SECRET"}

            drivers = list(_rows_by_id(connection, "driver_profiles").values())
            raw_driver, prefixed_driver, legacy_driver = drivers
            assert seeded["new_app"].decrypt(raw_driver["license_number_encrypted"].encode("ascii")).decode("utf-8") == "DL-RAW"
            assert prefixed_driver["license_number_encrypted"].startswith(rotation.DRIVER_PREFIX)
            token = prefixed_driver["license_number_encrypted"][len(rotation.DRIVER_PREFIX):]
            assert seeded["new_app"].decrypt(token.encode("ascii")).decode("utf-8") == "DL-PREFIX"
            assert legacy_driver["license_number_encrypted"] == "DL-LEGACY"

            tx_rows = list(_rows_by_id(connection, "transactions").values())
            encrypted_tx = next(row for row in tx_rows if row["id"] == seeded["tx_id"])
            metadata = encrypted_tx["tx_metadata"]
            assert metadata["keep"] == {"x": 1}
            assert seeded["new_app"].decrypt(metadata["destination_ciphertext"].encode("ascii")).decode("utf-8") == "+256700000000\nName"
            legacy_tx = next(row for row in tx_rows if row["id"] != seeded["tx_id"])
            assert legacy_tx["tx_metadata"]["destination_ciphertext"] == "LEGACY-DEST"

            provider = list(_rows_by_id(connection, "payment_provider_configs").values())[0]
            assert seeded["new_db"].decrypt(provider["secret_key"].encode("ascii")).decode("utf-8") == "PAY-SECRET"
            assert seeded["new_db"].decrypt(provider["encryption_key"].encode("ascii")).decode("utf-8") == "PAY-ENC"
            assert provider["public_key"] == "PAY-PUBLIC-LEGACY"

            webhooks = list(_rows_by_id(connection, "webhook_events").values())
            encrypted_hook, plain_hook = webhooks
            assert encrypted_hook["raw_body"].startswith(rotation.WEBHOOK_PREFIX)
            token = encrypted_hook["raw_body"][len(rotation.WEBHOOK_PREFIX):]
            assert seeded["new_webhook"].decrypt(token.encode("ascii")).decode("utf-8") == '{"event":"paid"}'
            assert plain_hook["raw_body"] == '{"plain":true}'


def test_reencrypt_skips_unchanged_key_and_rolls_back_on_failure(app):
    with app.app_context():
        from app.extensions import db

        engine = db.engine

    with _temporary_secret_schema(engine) as schema:
        old_env, _ = _key_set()
        old_app = _fernet_from_secret(old_env["ENCRYPTION_KEY"])
        old_token = rotation.MFA_PREFIX + old_app.encrypt(b"unchanged").decode("ascii")
        with _schema_connection(engine, schema) as connection:
            connection.execute(
                text("INSERT INTO mfa_secrets (secret, backup_codes) VALUES (:s, :b)"),
                {"s": old_token, "b": None},
            )
        with _schema_connection(engine, schema) as connection:
            results = rotation.reencrypt(
                connection,
                old_env=old_env,
                new_env=old_env,
                apply=True,
            )
            assert {result.store: result.skipped_reason for result in results}["mfa_totp_secret"] == "unchanged_key"
            assert all(result.updated == 0 for result in results)
            assert _rows_by_id(connection, "mfa_secrets")[1]["secret"] == old_token

    with _temporary_secret_schema(engine) as schema:
        old_env, new_env = _key_set()
        old_app = _fernet_from_secret(old_env["ENCRYPTION_KEY"])
        old_token = rotation.MFA_PREFIX + old_app.encrypt(b"good-value").decode("ascii")
        with _schema_connection(engine, schema) as connection:
            connection.execute(
                text("INSERT INTO mfa_secrets (secret, backup_codes) VALUES (:s, :b)"),
                {"s": old_token, "b": "gAAAA-invalid-token"},
            )
        with pytest.raises(rotation.RotationFailed) as exc:
            with _schema_connection(engine, schema) as connection:
                rotation.reencrypt(
                    connection,
                    old_env=old_env,
                    new_env=new_env,
                    apply=True,
                )
        assert all(result.updated == 0 for result in exc.value.results)
        with _schema_connection(engine, schema) as connection:
            stored = _rows_by_id(connection, "mfa_secrets")[1]["secret"]
            assert stored == old_token


def test_reencrypt_cli_requires_backup_confirmation_before_apply(monkeypatch, capsys):
    class DummyEngine:
        def dispose(self):
            return None

    monkeypatch.setattr(rotation, "_resolve_database_url", lambda _: "postgresql://unused")
    monkeypatch.setattr(rotation, "_connect", lambda _: DummyEngine())

    rc = rotation.main(
        [
            "reencrypt",
            "--old-env-file",
            "old.env",
            "--new-env-file",
            "new.env",
            "--apply",
        ]
    )
    captured = capsys.readouterr()
    assert rc == 2
    assert "--confirm-backup-verified" in captured.err
