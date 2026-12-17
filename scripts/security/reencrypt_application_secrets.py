"""Inventory and re-encrypt application secrets after key rotation.

The default mode is a dry run. Applying changes requires both ``apply=True``
and an explicit backup confirmation at the CLI boundary. Any row/store failure
raises inside the caller's single transaction so every update is rolled back.
No row identifiers, plaintext values, or ciphertext are printed.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import sys
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

BASE_DIR = Path(__file__).resolve().parents[2]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts.security.secret_vault import VaultError, parse_env_files


JSON_ENVELOPE_KEY = "__afcon360_encrypted_json_v1__"
MFA_PREFIX = "enc:v1:"
SYSTEM_CONFIG_PREFIX = "afcon360:fernet:v1:"
WEBHOOK_PREFIX = "ENCRYPTED:"
RAW_TOKEN_PREFIX = "gAAAA"
DRIVER_PREFIX = "enc:"

LEGACY_REVIEW_STORES = (
    (
        "auth_configurations",
        ("google_client_secret", "sendgrid_api_key", "twilio_auth_token", "africa_talking_api_key"),
        "Legacy auth provider credential columns are outside automatic re-encryption coverage.",
    ),
    (
        "aggregators",
        ("api_secret", "sandbox_api_secret", "live_api_secret", "webhook_secret"),
        "Legacy aggregator credential columns are outside automatic re-encryption coverage.",
    ),
    (
        "organisation_payment_gateways",
        ("api_secret",),
        "Legacy organisation payment gateway secret is outside automatic re-encryption coverage.",
    ),
    (
        "payment_provider_configs",
        ("webhook_secret",),
        "payment_provider_configs.webhook_secret is stored in plaintext and is not re-encrypted by this tool.",
    ),
)


class RotationError(Exception):
    def __init__(self, message: str, results: list["StoreResult"] | None = None):
        super().__init__(message)
        self.results = list(results or [])


class RotationFailed(RotationError):
    pass


class RotationAborted(RotationError):
    pass


@dataclass
class StoreResult:
    store: str
    table: str
    columns: str
    scanned: int = 0
    values_present: int = 0
    encrypted: int = 0
    legacy_plaintext: int = 0
    to_update: int = 0
    updated: int = 0
    unchanged: int = 0
    failures: int = 0
    invalid: int = 0
    skipped_reason: str | None = None
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class KeyMaterial:
    fernet: Fernet
    material: bytes
    source: str


def _is_usable(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and not value.strip().upper().startswith("REPLACE_")


def _require_usable(env: Mapping[str, Any], name: str) -> str:
    value = env.get(name)
    if not isinstance(value, str):
        raise RotationAborted(f"{name} is required")
    stripped = value.strip()
    if not stripped or stripped.upper().startswith("REPLACE_"):
        raise RotationAborted(f"{name} is missing or is a placeholder")
    return stripped


def _derive_key(secret: str, source: str) -> KeyMaterial:
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return KeyMaterial(
        fernet=Fernet(base64.urlsafe_b64encode(digest)),
        material=digest,
        source=source,
    )


def _raw_key(value: str, name: str) -> KeyMaterial:
    try:
        encoded = value.encode("ascii")
        fernet = Fernet(encoded)
        material = base64.urlsafe_b64decode(encoded)
    except Exception:
        raise RotationAborted(f"{name} is not a valid Fernet key") from None
    if len(material) != 32:
        raise RotationAborted(f"{name} is not a valid Fernet key")
    return KeyMaterial(fernet=fernet, material=material, source=name)


def _app_key(env: Mapping[str, Any]) -> KeyMaterial:
    return _derive_key(_require_usable(env, "ENCRYPTION_KEY"), "ENCRYPTION_KEY")


def _db_key(env: Mapping[str, Any], source: str, label: str) -> KeyMaterial:
    if source not in ("auto", "db", "secret"):
        raise RotationAborted(f"{label} DB key source must be auto, db, or secret")
    raw_value = env.get("DB_ENCRYPTION_KEY")
    if source in ("auto", "db") and _is_usable(raw_value):
        return _raw_key(raw_value.strip(), "DB_ENCRYPTION_KEY")
    if source == "db":
        raise RotationAborted(f"{label} environment requires DB_ENCRYPTION_KEY")
    return _derive_key(_require_usable(env, "SECRET_KEY"), "SECRET_KEY")


def _webhook_key(env: Mapping[str, Any]) -> KeyMaterial | None:
    raw_value = env.get("WEBHOOK_PAYLOAD_ENCRYPTION_KEY")
    if _is_usable(raw_value):
        return _raw_key(raw_value.strip(), "WEBHOOK_PAYLOAD_ENCRYPTION_KEY")
    return None


def _is_empty_value(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value == ""
    if isinstance(value, (dict, list)):
        return len(value) == 0
    return False


def _column_exists(connection: Connection, table: str, column: str) -> bool:
    return bool(
        connection.execute(
            text(
                "SELECT EXISTS ("
                "SELECT 1 FROM information_schema.columns "
                "WHERE table_schema = current_schema() "
                "AND table_name = :table AND column_name = :column"
                ")"
            ),
            {"table": table, "column": column},
        ).scalar()
    )


def _table_columns_exist(connection: Connection, table: str, columns: tuple[str, ...]) -> bool:
    return all(_column_exists(connection, table, column) for column in columns)


def _select_rows(
    connection: Connection,
    table: str,
    columns: tuple[str, ...],
    where_sql: str = "",
    params: dict[str, Any] | None = None,
):
    column_sql = ", ".join(columns)
    sql = f"SELECT id, {column_sql} FROM {table}{where_sql} ORDER BY id"
    return connection.execute(text(sql), params or {}).mappings().all()


def _update_cell(
    connection: Connection,
    table: str,
    column: str,
    row_id: Any,
    value: Any,
    json_cast: str | None = None,
) -> None:
    if json_cast:
        sql = f"UPDATE {table} SET {column} = CAST(:value AS {json_cast}) WHERE id = :id"
        params = {"value": json.dumps(value), "id": row_id}
    else:
        sql = f"UPDATE {table} SET {column} = :value WHERE id = :id"
        params = {"value": value, "id": row_id}
    connection.execute(text(sql), params)


def _classify_prefixed(value: object, prefix: str) -> str:
    if isinstance(value, str) and value.startswith(prefix):
        return "encrypted"
    return "legacy_plaintext"


def _classify_raw(value: object) -> str:
    if isinstance(value, str) and value.startswith(RAW_TOKEN_PREFIX):
        return "encrypted"
    return "legacy_plaintext"


def _classify_webhook(value: object) -> str:
    if isinstance(value, str) and value.startswith(WEBHOOK_PREFIX):
        return "encrypted"
    return "legacy_plaintext"


def _classify_driver(value: object) -> str:
    if isinstance(value, str) and (value.startswith(DRIVER_PREFIX) or value.startswith(RAW_TOKEN_PREFIX)):
        return "encrypted"
    return "legacy_plaintext"


def _is_encrypted_json(value: object) -> bool:
    return (
        isinstance(value, dict)
        and value.get(JSON_ENVELOPE_KEY) == 1
        and isinstance(value.get("payload"), str)
    )


def _classify_json_envelope(value: object) -> str:
    if isinstance(value, dict):
        if JSON_ENVELOPE_KEY in value:
            return "encrypted" if _is_encrypted_json(value) else "invalid"
        return "legacy_plaintext"
    if isinstance(value, list):
        return "legacy_plaintext"
    return "invalid"


def _counts_for_columns(
    connection: Connection,
    store: str,
    table: str,
    columns: tuple[str, ...],
    classifier,
    where_sql: str = "",
    params: dict[str, Any] | None = None,
    skipped_reason: str | None = None,
) -> StoreResult:
    result = StoreResult(
        store=store,
        table=table,
        columns=", ".join(columns),
        skipped_reason=skipped_reason,
    )
    if not _table_columns_exist(connection, table, columns):
        result.error = "missing_table_or_column"
        result.failures = 1
        return result
    rows = _select_rows(connection, table, columns, where_sql=where_sql, params=params)
    for row in rows:
        result.scanned += 1
        for column in columns:
            value = row[column]
            if _is_empty_value(value):
                continue
            result.values_present += 1
            kind = classifier(value)
            if kind == "encrypted":
                result.encrypted += 1
            elif kind == "legacy_plaintext":
                result.legacy_plaintext += 1
            else:
                result.invalid += 1
    return result


def _process_string_columns(
    connection: Connection,
    store: str,
    table: str,
    columns: tuple[str, ...],
    old: KeyMaterial,
    new: KeyMaterial,
    classifier,
    transform,
    apply: bool,
    where_sql: str = "",
    params: dict[str, Any] | None = None,
    json_cast: str | None = None,
) -> StoreResult:
    if old.material == new.material:
        return _counts_for_columns(
            connection,
            store,
            table,
            columns,
            classifier,
            where_sql=where_sql,
            params=params,
            skipped_reason="unchanged_key",
        )
    result = StoreResult(store=store, table=table, columns=", ".join(columns))
    if not _table_columns_exist(connection, table, columns):
        result.error = "missing_table_or_column"
        result.failures = 1
        return result
    rows = _select_rows(connection, table, columns, where_sql=where_sql, params=params)
    for row in rows:
        result.scanned += 1
        row_id = row["id"]
        for column in columns:
            value = row[column]
            if _is_empty_value(value):
                continue
            result.values_present += 1
            kind = classifier(value)
            if kind == "encrypted":
                result.encrypted += 1
            elif kind == "legacy_plaintext":
                result.legacy_plaintext += 1
            else:
                result.invalid += 1
                result.failures += 1
                continue
            try:
                new_value = transform(value, old, new, kind)
            except Exception:
                result.failures += 1
                continue
            if new_value is None or new_value == value:
                result.unchanged += 1
                continue
            result.to_update += 1
            if apply:
                _update_cell(connection, table, column, row_id, new_value, json_cast=json_cast)
                result.updated += 1
    return result


def _prefixed_transform(value: str, old: KeyMaterial, new: KeyMaterial, kind: str, prefix: str, legacy_mode: str):
    if kind == "encrypted":
        token = value[len(prefix):]
        if not token:
            raise ValueError("empty token")
        plaintext = old.fernet.decrypt(token.encode("ascii"))
        new_token = new.fernet.encrypt(plaintext).decode("ascii")
        return prefix + new_token
    if legacy_mode == "encrypt":
        new_token = new.fernet.encrypt(value.encode("utf-8")).decode("ascii")
        return prefix + new_token
    return None


def _raw_transform(value: str, old: KeyMaterial, new: KeyMaterial, kind: str):
    if kind != "encrypted":
        return None
    plaintext = old.fernet.decrypt(value.encode("ascii"))
    return new.fernet.encrypt(plaintext).decode("ascii")


def _driver_transform(value: str, old: KeyMaterial, new: KeyMaterial, kind: str):
    if kind != "encrypted":
        return None
    if value.startswith(DRIVER_PREFIX):
        token = value[len(DRIVER_PREFIX):]
        plaintext = old.fernet.decrypt(token.encode("ascii"))
        return DRIVER_PREFIX + new.fernet.encrypt(plaintext).decode("ascii")
    plaintext = old.fernet.decrypt(value.encode("ascii"))
    return new.fernet.encrypt(plaintext).decode("ascii")


def _reencrypt_json_envelope_store(
    connection: Connection,
    store: str,
    table: str,
    column: str,
    old: KeyMaterial,
    new: KeyMaterial,
    apply: bool,
    json_cast: str | None = "json",
) -> StoreResult:
    columns = (column,)
    if old.material == new.material:
        result = _counts_for_columns(
            connection,
            store,
            table,
            columns,
            _classify_json_envelope,
            skipped_reason="unchanged_key",
        )
        return result
    result = StoreResult(store=store, table=table, columns=column)
    if not _table_columns_exist(connection, table, columns):
        result.error = "missing_table_or_column"
        result.failures = 1
        return result
    for row in _select_rows(connection, table, columns):
        result.scanned += 1
        value = row[column]
        if _is_empty_value(value):
            continue
        result.values_present += 1
        kind = _classify_json_envelope(value)
        if kind == "invalid":
            result.invalid += 1
            result.failures += 1
            continue
        if kind == "encrypted":
            result.encrypted += 1
            try:
                payload = value.get("payload")
                decoded = old.fernet.decrypt(payload.encode("ascii"))
                parsed = json.loads(decoded.decode("utf-8"))
                if not isinstance(parsed, (dict, list)):
                    raise ValueError("invalid envelope contents")
            except Exception:
                result.failures += 1
                continue
            source = parsed
        else:
            result.legacy_plaintext += 1
            source = value
        try:
            serialized = json.dumps(
                source,
                separators=(",", ":"),
                ensure_ascii=False,
                sort_keys=True,
            ).encode("utf-8")
            new_payload = new.fernet.encrypt(serialized).decode("ascii")
            new_value = {JSON_ENVELOPE_KEY: 1, "payload": new_payload}
        except Exception:
            result.failures += 1
            continue
        result.to_update += 1
        if apply:
            _update_cell(connection, table, column, row["id"], new_value, json_cast=json_cast)
            result.updated += 1
    return result


def _scan_withdrawal_destinations(
    connection: Connection,
    old: KeyMaterial,
    new: KeyMaterial | None,
    apply: bool,
    counts_only: bool,
) -> StoreResult:
    result = StoreResult(
        store="wallet_withdrawal_destinations",
        table="transactions",
        columns="tx_metadata.destination_ciphertext",
        skipped_reason="unchanged_key" if counts_only else None,
    )
    if not _table_columns_exist(connection, "transactions", ("id", "tx_metadata")):
        result.error = "missing_table_or_column"
        result.failures = 1
        return result
    rows = connection.execute(
        text(
            "SELECT id, tx_metadata FROM transactions "
            "WHERE tx_metadata IS NOT NULL "
            "AND tx_metadata ? 'destination_ciphertext' ORDER BY id"
        )
    ).mappings().all()
    for row in rows:
        result.scanned += 1
        metadata = row["tx_metadata"]
        if not isinstance(metadata, dict):
            result.invalid += 1
            if not counts_only:
                result.failures += 1
            continue
        value = metadata.get("destination_ciphertext")
        if _is_empty_value(value):
            continue
        result.values_present += 1
        if isinstance(value, str) and value.startswith(RAW_TOKEN_PREFIX):
            result.encrypted += 1
            if counts_only:
                continue
            try:
                plaintext = old.fernet.decrypt(value.encode("ascii"))
                new_value = new.fernet.encrypt(plaintext).decode("ascii")
            except Exception:
                result.failures += 1
                continue
            new_metadata = dict(metadata)
            new_metadata["destination_ciphertext"] = new_value
            result.to_update += 1
            if apply:
                _update_cell(connection, "transactions", "tx_metadata", row["id"], new_metadata, json_cast="jsonb")
                result.updated += 1
        elif isinstance(value, str):
            result.legacy_plaintext += 1
            result.unchanged += 1
        else:
            result.invalid += 1
            if not counts_only:
                result.failures += 1
    return result


def _reencrypt_webhooks(
    connection: Connection,
    old: KeyMaterial | None,
    new: KeyMaterial | None,
    apply: bool,
) -> StoreResult:
    result = StoreResult(
        store="wallet_webhook_raw_body",
        table="webhook_events",
        columns="raw_body",
    )
    if not _table_columns_exist(connection, "webhook_events", ("id", "raw_body")):
        result.error = "missing_table_or_column"
        result.failures = 1
        return result
    if old is not None and new is not None and old.material == new.material:
        return _counts_for_columns(
            connection,
            result.store,
            result.table,
            (result.columns,),
            _classify_webhook,
            skipped_reason="unchanged_key",
        )
    for row in _select_rows(connection, "webhook_events", ("raw_body",)):
        result.scanned += 1
        value = row["raw_body"]
        if _is_empty_value(value):
            continue
        result.values_present += 1
        kind = _classify_webhook(value)
        if kind == "legacy_plaintext":
            result.legacy_plaintext += 1
            result.unchanged += 1
            continue
        result.encrypted += 1
        if old is None:
            result.failures += 1
            result.error = "webhook_old_key_missing"
            continue
        if new is None:
            result.failures += 1
            result.error = "webhook_new_key_missing"
            continue
        try:
            token = value[len(WEBHOOK_PREFIX):]
            if not token:
                raise ValueError("empty token")
            plaintext = old.fernet.decrypt(token.encode("ascii"))
            new_token = new.fernet.encrypt(plaintext).decode("ascii")
            new_value = WEBHOOK_PREFIX + new_token
        except Exception:
            result.failures += 1
            continue
        result.to_update += 1
        if apply:
            _update_cell(connection, "webhook_events", "raw_body", row["id"], new_value)
            result.updated += 1
    if old is None or new is None:
        if result.failures == 0:
            result.skipped_reason = "webhook_key_not_configured"
    return result


def _legacy_review(connection: Connection) -> list[dict[str, Any]]:
    review: list[dict[str, Any]] = []
    for table, expected_columns, warning in LEGACY_REVIEW_STORES:
        existing = [column for column in expected_columns if _column_exists(connection, table, column)]
        missing = [column for column in expected_columns if column not in existing]
        entry: dict[str, Any] = {
            "table": table,
            "columns": ", ".join(expected_columns),
            "available": bool(existing),
            "rows_with_values": 0,
            "warning": warning,
        }
        if missing:
            entry["missing_columns"] = ", ".join(missing)
        if existing:
            conditions = " OR ".join(
                f"({column} IS NOT NULL AND {column}::text <> '')" for column in existing
            )
            count = connection.execute(
                text(f"SELECT count(*) FROM {table} WHERE {conditions}")
            ).scalar()
            entry["rows_with_values"] = int(count or 0)
        review.append(entry)
    return review


def inventory(connection: Connection) -> dict[str, Any]:
    stores: list[StoreResult] = []
    stores.append(
        _counts_for_columns(
            connection,
            "mfa_totp_secret",
            "mfa_secrets",
            ("secret",),
            lambda value: _classify_prefixed(value, MFA_PREFIX),
        )
    )
    stores.append(
        _counts_for_columns(
            connection,
            "mfa_backup_codes",
            "mfa_secrets",
            ("backup_codes",),
            _classify_raw,
        )
    )
    stores.append(
        _counts_for_columns(
            connection,
            "system_config_twilio_auth_token",
            "system_configs",
            ("value",),
            lambda value: _classify_prefixed(value, SYSTEM_CONFIG_PREFIX),
            where_sql=" WHERE key = :key",
            params={"key": "TWILIO_AUTH_TOKEN"},
        )
    )
    stores.append(
        _counts_for_columns(
            connection,
            "communication_settings_config",
            "communication_settings",
            ("config",),
            _classify_json_envelope,
        )
    )
    stores.append(
        _counts_for_columns(
            connection,
            "notification_aggregator_credentials",
            "notification_aggregators",
            ("credentials",),
            _classify_json_envelope,
        )
    )
    stores.append(
        _counts_for_columns(
            connection,
            "driver_license_number",
            "driver_profiles",
            ("license_number_encrypted",),
            _classify_driver,
        )
    )
    scanned_old = KeyMaterial(Fernet(Fernet.generate_key()), b"inventory", "inventory")
    stores.append(
        _scan_withdrawal_destinations(
            connection,
            old=scanned_old,
            new=None,
            apply=False,
            counts_only=True,
        )
    )
    stores.append(
        _counts_for_columns(
            connection,
            "payment_provider_config_credentials",
            "payment_provider_configs",
            ("secret_key", "public_key", "encryption_key"),
            _classify_raw,
        )
    )
    stores.append(
        _counts_for_columns(
            connection,
            "wallet_webhook_raw_body",
            "webhook_events",
            ("raw_body",),
            _classify_webhook,
        )
    )
    return {
        "stores": [result.as_dict() for result in stores],
        "legacy_review": _legacy_review(connection),
    }


def reencrypt(
    connection: Connection,
    *,
    old_env: Mapping[str, Any],
    new_env: Mapping[str, Any],
    apply: bool = False,
    old_db_key_source: str = "auto",
    new_db_key_source: str = "auto",
) -> list[StoreResult]:
    if not isinstance(old_env, Mapping) or not isinstance(new_env, Mapping):
        raise RotationAborted("Old and new environment values must be mappings")
    old_app = _app_key(old_env)
    new_app = _app_key(new_env)
    old_db = _db_key(old_env, old_db_key_source, "old")
    new_db = _db_key(new_env, new_db_key_source, "new")
    old_webhook = _webhook_key(old_env)
    new_webhook = _webhook_key(new_env)

    results: list[StoreResult] = []
    results.append(
        _process_string_columns(
            connection,
            "mfa_totp_secret",
            "mfa_secrets",
            ("secret",),
            old_app,
            new_app,
            lambda value: _classify_prefixed(value, MFA_PREFIX),
            lambda value, old, new, kind: _prefixed_transform(
                value, old, new, kind, MFA_PREFIX, "encrypt"
            ),
            apply,
        )
    )
    results.append(
        _process_string_columns(
            connection,
            "mfa_backup_codes",
            "mfa_secrets",
            ("backup_codes",),
            old_app,
            new_app,
            _classify_raw,
            _raw_transform,
            apply,
        )
    )
    results.append(
        _process_string_columns(
            connection,
            "system_config_twilio_auth_token",
            "system_configs",
            ("value",),
            old_app,
            new_app,
            lambda value: _classify_prefixed(value, SYSTEM_CONFIG_PREFIX),
            lambda value, old, new, kind: _prefixed_transform(
                value, old, new, kind, SYSTEM_CONFIG_PREFIX, "encrypt"
            ),
            apply,
            where_sql=" WHERE key = :key",
            params={"key": "TWILIO_AUTH_TOKEN"},
        )
    )
    results.append(
        _reencrypt_json_envelope_store(
            connection,
            "communication_settings_config",
            "communication_settings",
            "config",
            old_app,
            new_app,
            apply,
            json_cast="json",
        )
    )
    results.append(
        _reencrypt_json_envelope_store(
            connection,
            "notification_aggregator_credentials",
            "notification_aggregators",
            "credentials",
            old_app,
            new_app,
            apply,
            json_cast="json",
        )
    )
    results.append(
        _process_string_columns(
            connection,
            "driver_license_number",
            "driver_profiles",
            ("license_number_encrypted",),
            old_app,
            new_app,
            _classify_driver,
            _driver_transform,
            apply,
        )
    )
    results.append(
        _scan_withdrawal_destinations(
            connection,
            old=old_app,
            new=new_app,
            apply=apply,
            counts_only=(old_app.material == new_app.material),
        )
    )
    results.append(
        _process_string_columns(
            connection,
            "payment_provider_config_credentials",
            "payment_provider_configs",
            ("secret_key", "public_key", "encryption_key"),
            old_db,
            new_db,
            _classify_raw,
            _raw_transform,
            apply,
        )
    )
    results.append(_reencrypt_webhooks(connection, old_webhook, new_webhook, apply))

    if any(result.failures or result.error for result in results):
        for result in results:
            result.updated = 0
        raise RotationFailed("Re-encryption failed; transaction rolled back", results)
    return results


def _print_results(results: list[StoreResult], apply: bool) -> None:
    mode = "APPLY" if apply else "DRY-RUN"
    print(f"Re-encryption report ({mode})")
    for result in results:
        parts = [
            f"store={result.store}",
            f"scanned={result.scanned}",
            f"present={result.values_present}",
            f"encrypted={result.encrypted}",
            f"legacy_plaintext={result.legacy_plaintext}",
            f"to_update={result.to_update}",
            f"updated={result.updated}",
            f"unchanged={result.unchanged}",
            f"failures={result.failures}",
        ]
        if result.invalid:
            parts.append(f"invalid={result.invalid}")
        if result.skipped_reason:
            parts.append(f"skipped_reason={result.skipped_reason}")
        if result.error:
            parts.append(f"error={result.error}")
        print(" ".join(parts))


def _print_inventory(report: dict[str, Any]) -> None:
    print("Encrypted store inventory (read-only)")
    for store in report["stores"]:
        parts = [
            f"store={store['store']}",
            f"scanned={store['scanned']}",
            f"present={store['values_present']}",
            f"encrypted={store['encrypted']}",
            f"legacy_plaintext={store['legacy_plaintext']}",
        ]
        if store.get("invalid"):
            parts.append(f"invalid={store['invalid']}")
        if store.get("error"):
            parts.append(f"error={store['error']}")
        print(" ".join(parts))
    print("Legacy/plaintext review")
    for item in report["legacy_review"]:
        print(
            f"table={item['table']} available={item['available']} "
            f"rows_with_values={item['rows_with_values']} warning={item['warning']}"
        )


def _url_has_password(url_value: str) -> bool:
    from urllib.parse import urlsplit

    if "://" not in url_value:
        return False
    try:
        parsed = urlsplit(url_value)
    except Exception:
        return True
    return parsed.password is not None


def _resolve_database_url(env_file: str | None) -> str:
    if env_file:
        try:
            env = parse_env_files([env_file])
        except VaultError as exc:
            raise RotationAborted(str(exc)) from None
        url = env.get("DATABASE_URL") or env.get("TEST_DATABASE_URL")
    else:
        url = os.environ.get("DATABASE_URL") or os.environ.get("TEST_DATABASE_URL")
    if not isinstance(url, str) or not url.strip():
        raise RotationAborted("No DATABASE_URL or TEST_DATABASE_URL configured")
    url = url.strip()
    if _url_has_password(url):
        raise RotationAborted("Refusing a database URL with an embedded password; use pgpass")
    return url


def _load_env_file(path: str, label: str) -> dict[str, str]:
    try:
        return parse_env_files([path])
    except VaultError as exc:
        raise RotationAborted(f"{label}: {exc}") from None


def _connect(database_url: str):
    try:
        return create_engine(database_url)
    except Exception:
        raise RotationAborted("Could not initialise the database connection") from None


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Inventory or re-encrypt application secrets.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    inventory_parser = subparsers.add_parser("inventory", help="Read-only encrypted store inventory.")
    inventory_parser.add_argument("--database-url-env-file")
    inventory_parser.add_argument("--json", action="store_true", dest="as_json")
    reencrypt_parser = subparsers.add_parser("reencrypt", help="Dry-run or apply secret re-encryption.")
    reencrypt_parser.add_argument("--old-env-file", required=True)
    reencrypt_parser.add_argument("--new-env-file", required=True)
    reencrypt_parser.add_argument("--database-url-env-file")
    reencrypt_parser.add_argument("--apply", action="store_true")
    reencrypt_parser.add_argument("--confirm-backup-verified", action="store_true")
    reencrypt_parser.add_argument("--old-db-key-source", choices=("auto", "db", "secret"), default="auto")
    reencrypt_parser.add_argument("--new-db-key-source", choices=("auto", "db", "secret"), default="auto")
    reencrypt_parser.add_argument("--json", action="store_true", dest="as_json")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    engine = None
    try:
        database_url = _resolve_database_url(args.database_url_env_file)
        engine = _connect(database_url)
        if args.command == "inventory":
            with engine.connect() as connection:
                report = inventory(connection)
            if args.as_json:
                print(json.dumps(report, indent=2))
            else:
                _print_inventory(report)
            if any(store.get("error") or store.get("failures") for store in report["stores"]):
                return 1
            return 0
        if args.apply and not args.confirm_backup_verified:
            raise RotationAborted("--apply requires --confirm-backup-verified after a tested database backup")
        old_env = _load_env_file(args.old_env_file, "old environment")
        new_env = _load_env_file(args.new_env_file, "new environment")
        try:
            with engine.begin() as connection:
                results = reencrypt(
                    connection,
                    old_env=old_env,
                    new_env=new_env,
                    apply=args.apply,
                    old_db_key_source=args.old_db_key_source,
                    new_db_key_source=args.new_db_key_source,
                )
        except RotationFailed as exc:
            if args.as_json:
                print(json.dumps([result.as_dict() for result in exc.results], indent=2))
            else:
                _print_results(exc.results, args.apply)
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        if args.as_json:
            print(json.dumps([result.as_dict() for result in results], indent=2))
        else:
            _print_results(results, args.apply)
        return 0
    except RotationAborted as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("ERROR: cancelled", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"ERROR: unexpected failure ({type(exc).__name__})", file=sys.stderr)
        return 2
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
