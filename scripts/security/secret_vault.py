"""Offline encrypted vault for environment secrets.

The vault is intended for operator-controlled delivery of rotated secrets.
It never prints secret values, never accepts a passphrase through CLI
arguments or environment variables, and refuses to write inside the repository.
"""
from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC


VAULT_FORMAT = "afcon360-secret-vault-v1"
DEFAULT_KDF_ITERATIONS = 600_000
EXCLUDED_DB_PASSWORD_KEYS = frozenset(
    {
        "DB_PASS",
        "APP_DB_PASS",
        "POSTGRES_PASSWORD",
        "DB_PASSWORD",
        "PGPASSWORD",
    }
)
_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class VaultError(Exception):
    """Raised for vault parsing, validation, and cryptographic failures."""


@dataclass
class ParsedEnv:
    secrets: dict[str, str] = field(default_factory=dict)
    excluded_keys: set[str] = field(default_factory=set)


def _value_has_password(url_value: str) -> bool:
    if "://" not in url_value:
        return False
    try:
        parsed = urlsplit(url_value)
    except Exception:
        return True
    return parsed.password is not None


def _parse_env_file(path: Path, values: dict[str, str], conflicts: set[str], excluded: set[str]) -> None:
    if not path.is_file():
        raise VaultError(f"Environment file not found: {path}")
    with path.open("r", encoding="utf-8-sig") as handle:
        for lineno, raw_line in enumerate(handle, start=1):
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export "):].lstrip()
            if "=" not in line:
                raise VaultError(f"Invalid environment line {lineno} in {path.name}")
            key, raw_value = line.split("=", 1)
            key = key.strip()
            if not _KEY_RE.match(key):
                raise VaultError(f"Invalid environment key on line {lineno} in {path.name}")
            value = raw_value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            if key in EXCLUDED_DB_PASSWORD_KEYS:
                excluded.add(key)
                continue
            if _value_has_password(value):
                raise VaultError(f"Refusing to export password-bearing URL in {key} from {path.name}")
            if key in values and values[key] != value:
                conflicts.add(key)
            else:
                values[key] = value


def load_env_files(paths: list[str | os.PathLike[str]]) -> ParsedEnv:
    values: dict[str, str] = {}
    conflicts: set[str] = set()
    excluded: set[str] = set()
    if not paths:
        raise VaultError("At least one environment file is required")
    for path_like in paths:
        _parse_env_file(Path(path_like), values, conflicts, excluded)
    if conflicts:
        raise VaultError("Conflicting values for: " + ", ".join(sorted(conflicts)))
    return ParsedEnv(secrets=values, excluded_keys=excluded)


def parse_env_files(paths: list[str | os.PathLike[str]]) -> dict[str, str]:
    return load_env_files(paths).secrets


def _derive_vault_key(passphrase: str, salt: bytes, iterations: int) -> bytes:
    if not isinstance(passphrase, str) or not passphrase:
        raise VaultError("Passphrase must not be empty")
    if not isinstance(iterations, int) or iterations < 1:
        raise VaultError("KDF iterations must be a positive integer")
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=iterations,
    )
    return base64.urlsafe_b64encode(kdf.derive(passphrase.encode("utf-8")))


def encrypt_vault(secrets: dict[str, str], passphrase: str, iterations: int = DEFAULT_KDF_ITERATIONS) -> dict:
    if not isinstance(secrets, dict):
        raise VaultError("Secrets payload must be a mapping")
    normalized: dict[str, str] = {}
    for key, value in secrets.items():
        if not isinstance(key, str) or not key:
            raise VaultError("Secret key names must be non-empty strings")
        if not isinstance(value, str):
            raise VaultError("Secret values must be text strings")
        normalized[key] = value
    salt = os.urandom(16)
    vault_key = _derive_vault_key(passphrase, salt, iterations)
    plaintext = json.dumps(
        {"version": 1, "secrets": normalized},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    token = Fernet(vault_key).encrypt(plaintext).decode("ascii")
    return {
        "format": VAULT_FORMAT,
        "kdf": {
            "name": "PBKDF2HMAC-SHA256",
            "iterations": iterations,
            "salt": base64.b64encode(salt).decode("ascii"),
        },
        "cipher": "Fernet",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "payload": token,
    }


def decrypt_vault(envelope: dict, passphrase: str) -> dict[str, str]:
    try:
        if not isinstance(envelope, dict) or envelope.get("format") != VAULT_FORMAT:
            raise VaultError("Unsupported vault format")
        kdf = envelope.get("kdf")
        if not isinstance(kdf, dict) or kdf.get("name") != "PBKDF2HMAC-SHA256":
            raise VaultError("Unsupported vault KDF")
        iterations = kdf.get("iterations")
        salt = base64.b64decode(kdf.get("salt", ""), validate=True)
        if not salt:
            raise VaultError("Invalid vault salt")
        payload = envelope.get("payload")
        if not isinstance(payload, str) or not payload:
            raise VaultError("Invalid vault payload")
        vault_key = _derive_vault_key(passphrase, salt, iterations)
        decoded = Fernet(vault_key).decrypt(payload.encode("ascii"))
        document = json.loads(decoded.decode("utf-8"))
        if not isinstance(document, dict) or document.get("version") != 1:
            raise VaultError("Unsupported vault document version")
        secrets = document.get("secrets")
        if not isinstance(secrets, dict):
            raise VaultError("Invalid vault secrets document")
        for key, value in secrets.items():
            if not isinstance(key, str) or not key or not isinstance(value, str):
                raise VaultError("Invalid vault secret entry")
        return dict(secrets)
    except VaultError:
        raise
    except Exception:
        raise VaultError("Vault authentication failed or vault file is invalid") from None


def _refuse_output_inside_repository(output_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    resolved = output_path.resolve()
    try:
        inside = resolved == repo_root or resolved.is_relative_to(repo_root)
    except AttributeError:
        inside = str(resolved).lower().startswith(str(repo_root).lower())
    if inside:
        raise VaultError("Refusing to write an encrypted vault inside the repository")


def write_vault_file(
    output_path: Path,
    secrets: dict[str, str],
    passphrase: str,
    iterations: int = DEFAULT_KDF_ITERATIONS,
) -> dict:
    output_path = Path(output_path)
    if output_path.exists() or output_path.is_symlink():
        raise VaultError(f"Refusing to overwrite existing vault file: {output_path}")
    parent = output_path.parent
    if not parent.is_dir():
        raise VaultError(f"Vault output directory does not exist: {parent}")
    _refuse_output_inside_repository(output_path)
    envelope = encrypt_vault(secrets, passphrase, iterations=iterations)
    encoded = json.dumps(envelope, sort_keys=True, indent=2).encode("utf-8")
    fd, temp_name = tempfile.mkstemp(prefix=".secret_vault_", suffix=".tmp", dir=str(parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp_name, 0o600)
        os.replace(temp_name, output_path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise
    return {"path": str(output_path), "key_count": len(secrets)}


def read_vault_file(vault_path: Path, passphrase: str) -> dict[str, str]:
    vault_path = Path(vault_path)
    if not vault_path.is_file():
        raise VaultError(f"Vault file not found: {vault_path}")
    try:
        envelope = json.loads(vault_path.read_text(encoding="utf-8"))
    except Exception:
        raise VaultError("Vault file is not valid JSON") from None
    return decrypt_vault(envelope, passphrase)


def _prompt_passphrase(confirm: bool) -> str:
    passphrase = getpass.getpass("Vault passphrase: ")
    if not passphrase:
        raise VaultError("Passphrase must not be empty")
    if confirm:
        confirmation = getpass.getpass("Confirm passphrase: ")
        if confirmation != passphrase:
            raise VaultError("Passphrases do not match")
    return passphrase


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Create or verify an encrypted offline secret vault.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    export_parser = subparsers.add_parser("export", help="Export environment files into an encrypted vault.")
    export_parser.add_argument("--env-file", action="append", required=True, dest="env_files")
    export_parser.add_argument("--output", required=True)
    export_parser.add_argument("--iterations", type=int, default=DEFAULT_KDF_ITERATIONS)
    verify_parser = subparsers.add_parser("verify", help="Decrypt and list vault key names only.")
    verify_parser.add_argument("--vault", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "export":
            parsed = load_env_files(args.env_files)
            passphrase = _prompt_passphrase(confirm=True)
            info = write_vault_file(
                Path(args.output),
                parsed.secrets,
                passphrase,
                iterations=args.iterations,
            )
            print(f"Vault written: {info['path']} ({info['key_count']} secret keys)")
            if parsed.excluded_keys:
                print("Excluded PostgreSQL password keys: " + ", ".join(sorted(parsed.excluded_keys)))
            if os.name == "nt":
                print("WARNING: Windows ACLs are not set by chmod; restrict the vault file to the operator account.")
        elif args.command == "verify":
            passphrase = _prompt_passphrase(confirm=False)
            secrets = read_vault_file(Path(args.vault), passphrase)
            print(f"Vault verified: {len(secrets)} secret key(s)")
            for name in sorted(secrets):
                print(name)
        return 0
    except VaultError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("ERROR: cancelled", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"ERROR: unexpected failure ({type(exc).__name__})", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
