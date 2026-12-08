---
kind: configuration_system
name: Layered .env + Flask Config Class Configuration System
category: configuration_system
scope:
    - '**'
source_files:
    - app/config.py
    - config.py
    - env.example
    - docker-compose.yml
    - Dockerfile.production
    - docker-entrypoint.sh
    - app/__init__.py
---

## What system/approach is used

The application uses a **two-layer `.env` file loading strategy** (via `python-dotenv`) combined with a single Python `Config` class that reads every value from `os.environ`. There is no dedicated config framework (no Pydantic settings, no TOML/JSON config loader); configuration is purely environment variables surfaced through one central module.

Key libraries: `dotenv.load_dotenv`, `dotenv.dotenv_values`, `sqlalchemy.engine.make_url`.

## Key files and packages

- `app/config.py` — the authoritative configuration module. Defines `_load_env()`, the `Config` class, `TestingConfig(Config)`, and `get_config()`.
- `config.py` (root) — optional branding overlay imported as `import config as branding`; contains only `APP_NAME`, `TOURNAMENT_NAME`, `YEAR`, `VERSION`, `REQUIRE_EMAIL_VERIFICATION`, and email/SMS defaults. Imported lazily inside `Config` via `getattr(branding, ...)` so it is optional.
- `env.example` — documented template of all supported environment variables (secrets, DB, Redis, backups, payments, email, SMS, monitoring, wallet, compliance, logging, MFA/KYC/session/password policy).
- `docker-compose.yml` — injects `APP_ENV=docker`, `CONTAINER_ROLE=web|celery|celery-beat`, `GUNICORN_*`, and loads `.env` + `.env.docker` via `env_file:` for each service.
- `Dockerfile.production` — sets `FLASK_ENV=production` at build time; entrypoint is `/docker-entrypoint.sh`.
- `docker-entrypoint.sh` — pre-boot validation of `DATABASE_URL`, `REDIS_URL`, `SECRET_KEY`, `SECURITY_SALT`; runs `flask db upgrade` and `flask seed-roles` only when `CONTAINER_ROLE=web`.
- `app/__init__.py` — calls `get_config()` during `create_app()` to trigger `_load_env()` before any other code reads config.

## Architecture and conventions

### Layered env loading order

`_load_env()` in `app/config.py` implements an explicit precedence hierarchy (highest → lowest):

1. Anything already present in `os.environ` **before** `_load_env()` runs — shell exports, CI pipeline variables, Docker/OCI container `environment:` blocks, or test runner `os.environ[...]` assignments. These are captured into a `preexisting` snapshot and are **never clobbered** by either `.env` file.
2. `.env.{APP_ENV}` — e.g. `.env.local`, `.env.docker`, `.env.prod`. Loaded via `dotenv_values()` and applied only for keys not in `preexisting`.
3. Base `.env` — loaded first with `override=False` so it never overwrites anything already set.

`APP_ENV` defaults to `"local"` and is read from `os.getenv("APP_ENV", "local")`. The active function replaced a previous `override=True` variant because `load_dotenv(..., override=True)` could not distinguish between values set by the file vs. values already in `os.environ`, which caused `FLASK_ENV` to be silently overwritten by `.env.local` even when a shell export had explicitly set it. The trade-off documented in the module comment is that if a deployment sets env vars directly at the container/process level AND the matching `.env.{APP_ENV}` defines the same key differently, the **container-level value wins** — the file will not silently rescue it anymore.

### Config class design

`Config` is a plain class whose attributes are computed at import time from `os.getenv(...)`. Every setting follows the same shape:

- `os.getenv("VAR_NAME", default)` for string/int/bool parsing.
- Boolean flags parsed via `.strip().lower() in ("true", "1", "yes", "on")`.
- Numeric/decimal values wrapped in `int()` / `Decimal()`.
- Grouped settings exposed as dicts (`MODULE_FLAGS`, `WALLET_FEATURES`, `IDEMPOTENCY`, `AUDIT`, `MEDIA_MODULE_CONFIG`).

`TestingConfig(Config)` overrides selected attributes (test DB URL derived from `TEST_DATABASE_URL` or `DATABASE_URL` with a `_test` suffix, CSRF disabled, session type `simple`, rate limiting off, permissive email validation, all modules enabled except agents).

`get_config(app_env=None)` resolves the class from `config_map = {"local": Config, "phone-preview": Config, "docker": Config, "prod": Config, "testing": TestingConfig, "development": Config, "production": Config}` and then calls `cfg.validate_for_production()`.

### Production hardening

`Config.validate_for_production()` raises `RuntimeError` when `FLASK_ENV == "production"` and any of these are missing or invalid:

- `SQLALCHEMY_DATABASE_URI` (or `DB_HOST`/`DB_USER`/`DB_PASS`)
- `SECRET_KEY` (must not start with `REPLACE_`)
- `SECURITY_SALT` (must not start with `REPLACE_`)
- `ENCRYPTION_KEY_VALUE` (must not start with `REPLACE_`)
- `REFUND_POLICY_SIGNING_KEY` — must be independently configured, ≥ 32 chars, not starting with `REPLACE_`, and **not equal to `SECRET_KEY`**
- When `BACKUP_OFFSITE_ENABLED=true`: `BACKUP_OFFSITE_BUCKET`, `BACKUP_OFFSITE_ACCESS_KEY`, `BACKUP_OFFSITE_SECRET_KEY`, `OCI_ENDPOINT_URL`, `OCI_REGION`

Missing `MAIL_USERNAME` / `MAIL_PASSWORD` produce a warning rather than a fatal error, since the canonical SMTP provider may be stored in the encrypted `communication_settings` row managed by the Owner.

### Runtime role-based behavior

`CONTAINER_ROLE` (set by `docker-compose.yml`) controls startup behavior:
- `web` → runs `flask db upgrade` and `flask seed-roles`.
- `celery` / `celery-beat` → skips migrations.

`docker-entrypoint.sh` additionally validates `DATABASE_URL`, `REDIS_URL`, `SECRET_KEY`, `SECURITY_SALT` exist before boot and exits with code 1 otherwise.

### Feature flags and kill switches

- `MODULE_FLAGS` — top-level toggles for `geo`, `wallet`, `tourism`, `transport`, `accommodation`, `tournament`, `events`, `agents`, `admin`.
- `WALLET_FEATURES` — nested flags for deposit/withdraw/peer_send/refund/multi_currency/convert_currency/audit_trail plus daily/monthly limits.
- `SMS_DELIVERY_ENABLED` — global outbound SMS/WhatsApp kill switch, default `false`.
- `SOCKETIO_ENABLED` — process-level override; the owner-controlled `SystemConfig.SOCKETIO_ENABLED` row is authoritative.
- `TRANSPORT_BOOKING_SCHEMA_ENFORCE` — schema adoption rollout gate, default `False` (shadow mode).

### Secrets handling

- `SECRET_KEY` is required in production; `REFUND_POLICY_SIGNING_KEY` must be an independent key (≥ 32 chars, not `REPLACE_`, not equal to `SECRET_KEY`).
- `ENCRYPTION_KEY` and `MFA_ENCRYPTION_KEY` must remain stable across web/worker processes.
- Database password is intentionally **passwordless**: `SQLALCHEMY_DATABASE_URI` is built without the password; libpq resolves it from `pgpass.conf` (`%APPDATA%\postgresql\pgpass.conf` on Windows, `$HOME/.pgpass` elsewhere), so no secret lives in env or this file.
- `OTP_PEPPER` falls back to `SECRET_KEY`.

### Branding overlay convention

At module load, `app/config.py` tries `import config as branding`. If absent, it falls back to a local `_Branding` class with `APP_NAME="Pamoja"`, `TOURNAMENT_NAME="AFCON 360"`, `YEAR=2025`, `VERSION="0.1.0"`. All branding attributes are then read via `getattr(branding, ..., default)` so the root `config.py` is optional.

## Conventions and constraints

- **All configuration comes from environment variables.** No hardcoded secrets live in source; defaults are safe placeholders.
- **Environment precedence is strict:** external `os.environ` (shell/CI/container) > `.env.{APP_ENV}` > base `.env`. This is enforced by the `preexisting` snapshot in `_load_env()`.
- **`APP_ENV` selects the overlay** (`local` | `docker` | `prod` | `phone-preview`); `FLASK_ENV` is separate and drives `DEBUG` (`DEBUG = FLASK_ENV != "production"`).
- **Production startup fails fast** via `validate_for_production()` and via `docker-entrypoint.sh` variable checks.
- **`REFUND_POLICY_SIGNING_KEY` must be independent of `SECRET_KEY`** and ≥ 32 characters — enforced in `validate_for_production()`.
- **Database credentials are resolved via libpq `pgpass.conf`, not env**, so passwords are excluded from `SQLALCHEMY_DATABASE_URI`.
- **Redis passwords containing `@` must be percent-encoded as `%40`** in `REDIS_URL` (documented in a comment in `app/config.py`).
- **`AML_APPROVED_WORKING_CALENDARS` must be valid JSON** — a `json.JSONDecodeError` is re-raised as `RuntimeError`.
- **Email verification requirement is owned by the Owner-managed `AuthConfiguration.email_verification_required` toggle**; `REQUIRE_EMAIL_VERIFICATION` is only a fallback when that settings row cannot be read.
- **Owner-managed encrypted communication settings are authoritative** for SMTP; process-level `MAIL_*` values are legacy fallback only.
- **`SESSION_COOKIE_SECURE` defaults to `true`** unless overridden; `SESSION_TYPE` is `redis`.
- **`WTF_CSRF_ENABLED` defaults to `true`**; `WTF_CSRF_SECRET_KEY` falls back to `SECRET_KEY`.
- **`MEDIA_VIRUS_SCAN_ENABLED`, `MEDIA_CONTENT_MODERATION_ENABLED`, `MEDIA_PERCEPTUAL_HASH_ENABLED`, `MEDIA_QUOTA_ENABLED` default to `true`.**
- **`SMS_DELIVERY_ENABLED` defaults to `false`** and must be explicitly enabled after secure credential setup.
- **`BACKUP_OFFSITE_ENABLED` defaults to `false`**; enabling requires a private bucket and dedicated OCI IAM Customer Secret Key.
- **`TRANSPORT_OFFER_TTL_SECONDS` (25), `TRANSPORT_DISPATCH_MAX_CANDIDATES` (5), `TRANSPORT_MATCHING_WINDOW_SECONDS` (180)** are documented P0 defaults from transport dispatch docs; env overrides preserve existing deployments until reconfigured.
- **`KYC_DEFAULT_JURISDICTION_CODE` defaults to `"UG"`; `REGULATOR_REPORT_TIMEZONE` and `EVENT_REPORT_TIMEZONE` default to `"UTC"`.**
- **`CONFIG_MAP` aliases** `development` → `Config` and `production` → `Config` as fallbacks.