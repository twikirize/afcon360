# afcon360_app/app/config.py
# ============================================================================
#  FLASK CONFIGURATION — Multi-environment layered loading
#
#  LOADING ORDER (each layer overrides the previous):
#    1. .env              — shared safe defaults
#    2. .env.{APP_ENV}    — environment-specific (local / docker / prod)
#
#  HOW TO USE:
#    local  → APP_ENV=local  → loads .env + .env.local
#    docker → APP_ENV=docker → loads .env + .env.docker
#    prod   → APP_ENV=prod   → loads .env + .env.prod
#
#  Set APP_ENV before launching the app, e.g.:
#    export APP_ENV=docker && flask run
#    or in Docker Compose env_file / environment block
# ============================================================================

import os
import json
import logging
from decimal import Decimal
from datetime import timedelta
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy.engine import make_url

logger = logging.getLogger(__name__)

# ============================================================================
# LAYERED ENV LOADING
# ============================================================================
#
# HISTORY / WHY THIS CHANGED
# ----------------------------------------------------------------------------
# Original design (see _load_env_OLD_OVERRIDE_TRUE below, kept for reference):
#   Layer 2 (.env.{APP_ENV}) used load_dotenv(..., override=True).
#   Intent: ".env.local should always beat .env" — i.e. later layer wins.
#
# The bug this caused (found 2026-11-12):
#   load_dotenv's `override` flag can only see "is this key already in
#   os.environ" — it cannot tell WHY it's there. That means override=True
#   on layer 2 beat not just layer-1-file values, but ALSO beat values that
#   were set explicitly from OUTSIDE any .env file: a manual shell export
#   ($env:FLASK_ENV = "testing"), a CI pipeline variable, or
#   tests/conftest.py's `os.environ['FLASK_ENV'] = 'testing'` set before
#   app.config was ever imported.
#
#   Concretely: running `$env:FLASK_ENV = "testing"` then `flask shell`
#   would print FLASK_ENV: development, because .env.local's
#   FLASK_ENV=development silently overwrote the shell's explicit value.
#   This didn't break pytest (TestingConfig.SQLALCHEMY_DATABASE_URI is
#   hardcoded, not FLASK_ENV-dependent) but it broke manual debugging via
#   flask shell/flask db upgrade, and silently falsified FLASK_ENV for any
#   code that reads it directly (e.g. app/__init__.py's
#   `os.getenv('FLASK_ENV') == 'testing'` fallback check).
#
# The fix (current, active function below):
#   Snapshot os.environ BEFORE either file layer runs. Layer 2 still beats
#   layer 1 (original intent preserved), but layer 2 can never beat a key
#   that was already present before _load_env() was called at all — i.e.
#   a real external export always wins over both files.
#
# KNOWN TRADE-OFF OF THE FIX (read before reverting):
#   If your deployment sets env vars directly at the container/process
#   level (Docker `environment:` block, OCI container config, systemd
#   `Environment=` lines) AND the matching .env.{APP_ENV} file defines the
#   same key with a different value — the OLD code made the FILE always
#   win (masking a stale container-level value). The NEW code makes the
#   CONTAINER-level value win (the file no longer rescues it). If you are
#   relying on .env.prod/.env.docker to override stale values baked into
#   a container spec, you must either stop setting those vars at the
#   container level, or update the container spec to match the file —
#   the file will not silently override it anymore.
#
# WHEN TO USE WHICH:
#   - Use the NEW function (default, active) if: you want explicit shell/
#     CI/container exports to always be authoritative, and you treat
#     .env files as the fallback/default layer beneath them. This is the
#     safer default for most teams and fixes real debugging footguns.
#   - Use the OLD function (commented out below) ONLY if: your deployment
#     strategy genuinely requires .env.{APP_ENV} files to be the final
#     authority no matter what's already in the process environment —
#     e.g. you deliberately pre-seed os.environ with stale/placeholder
#     values upstream and always want the checked-in file to win. This is
#     unusual and should be a deliberate, documented choice, not a default.
#   - To revert: comment out the active _load_env() below, uncomment
#     _load_env_OLD_OVERRIDE_TRUE, and rename it back to _load_env().
# ============================================================================


# ----------------------------------------------------------------------------
# OLD VERSION — kept for reference only. NOT CALLED. See trade-off notes above
# before reactivating.
# ----------------------------------------------------------------------------
# def _load_env_OLD_OVERRIDE_TRUE():
#     """
#     Load environment in two layers:
#       1. Base .env  (shared defaults, no secrets, no DB URLs)
#       2. .env.{APP_ENV}  (environment-specific overrides)
#
#     Searches from current working directory upward so this works
#     whether you run from the project root or the app/ subdirectory.
#     """
#     cwd = Path.cwd()
#     candidates = [cwd, cwd.parent, cwd.parent.parent]
#     root = next((p for p in candidates if (p / ".env").exists()), cwd)
#
#     # Layer 1: base defaults
#     base_env = root / ".env"
#     if base_env.exists():
#         load_dotenv(base_env, override=False)
#         logger.debug(f"Loaded base env: {base_env}")
#     else:
#         logger.warning(f".env not found at {root}")
#
#     # Layer 2: environment-specific overrides
#     # NOTE: override=True here beats EVERYTHING already in os.environ,
#     # including values set by the shell/CI/test runner before this ran.
#     # That's the exact behavior that caused the FLASK_ENV bug — see the
#     # HISTORY comment block above before reusing this.
#     app_env = os.getenv("APP_ENV", "local")
#     specific_env = root / f".env.{app_env}"
#     if specific_env.exists():
#         load_dotenv(specific_env, override=True)
#         logger.debug(f"Loaded {specific_env.name} (overrides applied)")
#     else:
#         logger.warning(
#             f".env.{app_env} not found at {root}. "
#             f"Only base .env values are active. "
#             f"Set APP_ENV correctly or create .env.{app_env}"
#         )


# ----------------------------------------------------------------------------
# ACTIVE VERSION — fixes the override=True footgun. See HISTORY above.
# ----------------------------------------------------------------------------
def _load_env():
    """
    Load environment in two layers:
      1. Base .env  (shared defaults, no secrets, no DB URLs)
      2. .env.{APP_ENV}  (environment-specific overrides)

    Searches from current working directory upward so this works
    whether you run from the project root or the app/ subdirectory.

    Precedence (highest to lowest):
      1. Anything already in os.environ before this function runs
         (shell export, CI variable, Docker/OCI container env, a test
         runner's os.environ assignment) — ALWAYS wins, untouched.
      2. .env.{APP_ENV}  (e.g. .env.local, .env.docker, .env.prod)
      3. .env             (shared base defaults)

    See the module-level HISTORY comment above this function for why
    this replaced a simpler override=True version, and the trade-off
    to check before reverting.
    """
    # Find project root (where .env lives)
    cwd = Path.cwd()
    candidates = [cwd, cwd.parent, cwd.parent.parent]
    root = next((p for p in candidates if (p / ".env").exists()), cwd)

    # --- Step 0: snapshot real external env BEFORE either file layer runs.
    # This is what lets us tell "the shell/CI/container set this on purpose"
    # apart from "a .env file set this a moment ago" — load_dotenv's own
    # override flag cannot make that distinction on its own.
    preexisting = set(os.environ.keys())
    logger.debug(
        f"_load_env: {len(preexisting)} vars already present externally "
        f"before file loading; these will never be overridden by .env files."
    )

    # --- Step 1: base defaults (.env). Never overrides anything already set.
    base_env = root / ".env"
    if base_env.exists():
        load_dotenv(base_env, override=False)
        logger.debug(f"Loaded base env: {base_env}")
    else:
        logger.warning(f".env not found at {root}")

    # --- Step 2: environment-specific file (.env.{APP_ENV}).
    # Beats layer 1's file-sourced values (preserves original intent: later
    # layer wins), but SKIPS any key that was in `preexisting` — i.e. a real
    # external export is never clobbered by a file, no matter which file.
    app_env = os.getenv("APP_ENV", "local")
    specific_env = root / f".env.{app_env}"
    if specific_env.exists():
        from dotenv import dotenv_values
        applied, skipped = [], []
        for key, value in dotenv_values(specific_env).items():
            if key in preexisting:
                skipped.append(key)
                continue
            if value is not None:
                os.environ[key] = value
                applied.append(key)
        logger.debug(
            f"Loaded {specific_env.name}: applied {len(applied)} override(s) "
            f"({', '.join(applied) or 'none'}); skipped {len(skipped)} "
            f"key(s) already set externally ({', '.join(skipped) or 'none'})."
        )
    else:
        logger.warning(
            f".env.{app_env} not found at {root}. "
            f"Only base .env values are active. "
            f"Set APP_ENV correctly or create .env.{app_env}"
        )


_load_env()


# ============================================================================
# BRANDING (optional config module)
# ============================================================================
try:
    import config as branding
except ImportError:
    class _Branding:
        APP_NAME = "Pamoja"
        TOURNAMENT_NAME = "AFCON 360"
        YEAR = 2025
        VERSION = "0.1.0"
    branding = _Branding()


# ============================================================================
# MAIN CONFIGURATION CLASS
# ============================================================================
class Config:

    # ---- Identity -----------------------------------------------------------
    APP_NAME        = getattr(branding, "APP_NAME",        os.getenv("APP_NAME",        "Pamoja"))
    TOURNAMENT_NAME = getattr(branding, "TOURNAMENT_NAME", os.getenv("TOURNAMENT_NAME", "AFCON 360"))
    YEAR            = getattr(branding, "YEAR",            int(os.getenv("YEAR",        "2025")))
    VERSION         = getattr(branding, "VERSION",         os.getenv("VERSION",         "0.1.0"))

    # Which environment are we in?
    APP_ENV   = os.getenv("APP_ENV", "local")   # local | docker | prod
    FLASK_ENV = os.getenv("FLASK_ENV", "development")
    DEBUG     = FLASK_ENV != "production"

    # Publicly reachable base URL (scheme + host, no trailing slash). Used to
    # build absolute links/QR codes that must work outside the current request
    # context (emails, notifications, printable passes). Falls back to the
    # request host when unset. Example: https://afcon360.com
    PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")

    # ---- Auth secrets -------------------------------------------------------
    SECRET_KEY    = os.getenv("SECRET_KEY")
    # A dedicated key is mandatory in production; the SECRET_KEY fallback is
    # retained only for local/test compatibility. validate_for_production()
    # refuses production startup unless this key is independently configured.
    REFUND_POLICY_SIGNING_KEY = os.getenv("REFUND_POLICY_SIGNING_KEY") or SECRET_KEY
    SECURITY_SALT = os.getenv("SECURITY_SALT")

    # Dedicated raw Fernet keys for wallet provider configs and payment
    # webhook payloads. When unset, PaymentProviderConfig keeps its legacy
    # SECRET_KEY-derived fallback and webhook payload encryption stays off.
    DB_ENCRYPTION_KEY = os.getenv("DB_ENCRYPTION_KEY")
    WEBHOOK_PAYLOAD_ENCRYPTION_KEY = os.getenv("WEBHOOK_PAYLOAD_ENCRYPTION_KEY")

    # Owner MFA can be bootstrapped after every active owner has enrolled.
    # Once persisted, SystemConfig.REQUIRE_OWNER_MFA is authoritative.
    REQUIRE_OWNER_MFA = os.getenv("REQUIRE_OWNER_MFA", "false").strip().lower() in (
        "true", "1", "yes", "on"
    )

    # ---- Database -----------------------------------------------------------
    # Config reads DATABASE_URL first; falls back to individual components.
    # NEVER hardcode a URL here — always read from env.
    # The URL is intentionally PASSWORDLESS: libpq resolves the password from
    # pgpass.conf (%APPDATA%\postgresql\pgpass.conf on Windows,
    # $HOME/.pgpass elsewhere), so no secret lives in env or in this file.
    DB_HOST = os.getenv("DB_HOST", "localhost")
    DB_PORT = os.getenv("DB_PORT", "5432")
    DB_NAME = os.getenv("DB_NAME", "afcon360_prod")
    DB_USER = os.getenv("APP_DB_USER") or os.getenv("DB_USER")
    DB_PASS = os.getenv("APP_DB_PASS") or os.getenv("DB_PASS")

    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL")
    if not SQLALCHEMY_DATABASE_URI and DB_USER:
        creds = f"{DB_USER}:{DB_PASS}" if DB_PASS else DB_USER
        SQLALCHEMY_DATABASE_URI = (
            f"postgresql://{creds}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
        )

    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "isolation_level": os.getenv("DB_ISOLATION_LEVEL", "READ_COMMITTED"),
        "pool_size":        int(os.getenv("DB_POOL_SIZE",     "10")),
        "max_overflow":     int(os.getenv("DB_MAX_OVERFLOW",  "15")),
        "pool_timeout":     int(os.getenv("DB_POOL_TIMEOUT",  "30")),
        "pool_recycle":     int(os.getenv("DB_POOL_RECYCLE",  "300")),  # 5 min recycle (was 1800)
        "pool_pre_ping":    True,
        "connect_args": {
            "options": (
                "-c timezone=UTC "
                "-c lock_timeout=5000 "
                "-c statement_timeout=60000 "
                "-c idle_in_transaction_session_timeout=30000"  # 30s (was 60000)
            ),
            "keepalives": 1,
            "keepalives_idle": 30,
            "keepalives_interval": 10,
            "keepalives_count": 5,
            "application_name": "afcon360_app",
        }
    }

    # ---- Redis (single source of truth) -------------------------------------
    # CRITICAL: @ in Redis password must be percent-encoded as %40 in URLs.
    # Correct:   redis://:MyP%40ss@redis:6379/0
    # Wrong:     redis://:MyP@ss@redis:6379/0   ← breaks URL parsing
    REDIS_URL              = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    CELERY_BROKER_URL      = os.getenv("CELERY_BROKER_URL",  REDIS_URL)
    CELERY_RESULT_BACKEND  = os.getenv("CELERY_RESULT_BACKEND", REDIS_URL)

    # Socket.IO real-time transport. The owner-controlled SystemConfig row
    # (SOCKETIO_ENABLED) is authoritative; this env value is the explicit
    # process-level override and the default when no row exists. Alembic/Flask
    # CLI one-shots always force this off regardless of the configured value.
    SOCKETIO_ENABLED = os.getenv("SOCKETIO_ENABLED", "true").strip().lower() not in (
        "false", "0", "no", "off"
    )

    # ---- Sessions -----------------------------------------------------------
    SESSION_TYPE             = "redis"
    SESSION_PERMANENT        = True
    PERMANENT_SESSION_LIFETIME = timedelta(hours=12)
    #SESSION_USE_SIGNER       = True
    SESSION_COOKIE_HTTPONLY  = True
    SESSION_COOKIE_NAME      = os.getenv("SESSION_COOKIE_NAME", "session")
    # Blank means a host-only cookie. Set a leading-dot domain only when the
    # same login must be shared across a host and its subdomains.
    SESSION_COOKIE_DOMAIN    = os.getenv("SESSION_COOKIE_DOMAIN") or None
    SESSION_COOKIE_PATH      = os.getenv("SESSION_COOKIE_PATH", "/")
    SESSION_COOKIE_SAMESITE  = os.getenv("SESSION_COOKIE_SAMESITE", "Strict")
    SESSION_COOKIE_SECURE    = os.getenv("SESSION_COOKIE_SECURE", "true").lower() == "true"
    SESSION_SERIALIZER       = "json"
    SESSION_REDIS_URL        = REDIS_URL

    # ---- Analytics ----------------------------------------------------------
    ANALYTICS_ENABLED    = os.getenv('ANALYTICS_ENABLED', 'true').lower() == 'true'
    REDIS_HOST           = os.getenv('REDIS_HOST', 'localhost')
    REDIS_PORT           = int(os.getenv('REDIS_PORT', 6379))
    REDIS_ANALYTICS_DB   = int(os.getenv('REDIS_ANALYTICS_DB', 1))

    # ---- Rate limiting ------------------------------------------------------
    RATELIMIT_STORAGE_URI   = REDIS_URL
    RATELIMIT_STRATEGY      = "fixed-window"
    RATELIMIT_DEFAULT       = os.getenv("RATELIMIT_DEFAULT", "2000 per day;500 per hour")
    RATELIMIT_ENABLED       = True
    RATELIMIT_HEADERS_ENABLED = True
    # A Redis outage must not turn every request into a 500. Flask-Limiter's
    # in-memory fallback keeps enforcement per worker at the same limits.
    RATELIMIT_IN_MEMORY_FALLBACK_ENABLED = True
    RATELIMIT_SWALLOW_ERRORS  = False

    # ---- Durable background jobs (Redis/Celery outage fallback) ------------
    DURABLE_JOB_POLL_ENABLED = True
    DURABLE_JOB_POLL_INTERVAL = float(os.getenv("DURABLE_JOB_POLL_INTERVAL", "10"))

    # ---- Module toggles (kill switches) ------------------------------------
    # NOTE: Dashboard is the live source of truth.
    # These are startup defaults only; ModuleToggleService overrides from DB.
    MODULE_FLAGS = {
        "geo":            True,
        "wallet":         os.getenv("ENABLE_WALLET",        "true").lower()  == "true",
        "tourism":        os.getenv("ENABLE_TOURISM",       "false").lower() == "true",
        "transport":      os.getenv("ENABLE_TRANSPORT",     "true").lower()  == "true",
        "accommodation":  os.getenv("ENABLE_ACCOMMODATION", "true").lower()  == "true",
        "tournament":     os.getenv("ENABLE_TOURNAMENT",    "true").lower()  == "true",
        "events":         True,
        "agents":         os.getenv("ENABLE_AGENTS",        "false").lower() == "true",
        "admin":          os.getenv("ENABLE_ADMIN",         "true").lower()  == "true",
    }

    # ---- Wallet feature flags -----------------------------------------------
    WALLET_FEATURES = {
        "enabled": MODULE_FLAGS["wallet"],
        "deposit":  {"enabled": os.getenv("WALLET_DEPOSIT_ENABLED",  "true").lower()  == "true"},
        "withdraw": {
            "enabled":              os.getenv("WALLET_WITHDRAW_ENABLED",             "true").lower()  == "true",
            "daily_limit":          int(os.getenv("WALLET_WITHDRAW_DAILY_LIMIT",     "1000")),
            "require_verification": os.getenv("WALLET_WITHDRAW_REQUIRE_VERIFICATION","true").lower()  == "true",
        },
        "peer_send":       {"enabled": os.getenv("WALLET_PEER_SEND_ENABLED",        "true").lower()  == "true"},
        "refund":          {"enabled": os.getenv("WALLET_REFUND_ENABLED",           "true").lower()  == "true"},
        "multi_currency":  {"enabled": os.getenv("WALLET_MULTI_CURRENCY_ENABLED",   "true").lower()  == "true"},
        "convert_currency":{"enabled": os.getenv("WALLET_CONVERT_ENABLED",         "true").lower()  == "true"},
        "audit_trail":     {"enabled": os.getenv("WALLET_AUDIT_ENABLED",           "true").lower()  == "true"},
    }

    WALLET_DAILY_LIMIT_HOME = Decimal(os.getenv("WALLET_DAILY_LIMIT_HOME", "10000"))
    WALLET_DAILY_LIMIT_LOCAL = Decimal(os.getenv("WALLET_DAILY_LIMIT_LOCAL", "37000000"))
    WALLET_MONTHLY_LIMIT_HOME = Decimal(os.getenv("WALLET_MONTHLY_LIMIT_HOME", "1000000"))
    WALLET_MONTHLY_LIMIT_LOCAL = Decimal(os.getenv("WALLET_MONTHLY_LIMIT_LOCAL", "100000000"))
    WALLET_MAX_DEPOSIT   = Decimal(os.getenv("WALLET_MAX_DEPOSIT",   "10000"))
    WALLET_MAX_WITHDRAWAL = Decimal(os.getenv("WALLET_MAX_WITHDRAWAL", "5000"))
    WALLET_MAX_TRANSFER  = Decimal(os.getenv("WALLET_MAX_TRANSFER",  "2000"))

    # Administrative driver online overrides remain in legacy compatibility mode
    # until a read-only inventory and the separately approved one-time legacy
    # transition are complete. Enable TTL enforcement only at that rollout gate.
    TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED = (
        os.getenv("TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED", "false").strip().lower()
        in ("true", "1", "yes", "on")
    )

    # High-entropy, deployment-managed proof used by the database-enforced
    # Transport override rollback fence. Never log or expose this value.
    TRANSPORT_OVERRIDE_POLICY_TOKEN = os.getenv(
        "TRANSPORT_OVERRIDE_POLICY_TOKEN", ""
    ).strip()

    # ---- Transport dispatch (TH-3-D2, docs/transport/d2-atomic-dispatch-claim.md §4.1) ----
    # Documented P0 defaults. Configurable override at ship/runtime; an override
    # changes only the constant, never the guard semantics (§5/§9).
    # MATCH-01-owned: per-offer timeout 25s and pool size 5 are pre-approved
    # MATCH-01 decisions (env overrides preserved; existing deployments that
    # export the old values keep them until reconfigured).
    TRANSPORT_OFFER_TTL_SECONDS      = int(os.getenv("TRANSPORT_OFFER_TTL_SECONDS", "25"))
    TRANSPORT_STALL_TIMEOUT_SECONDS  = int(os.getenv("TRANSPORT_STALL_TIMEOUT_SECONDS", "600"))
    # Contained dispatch-loop knobs: max ranked candidates offered per booking,
    # and the per-beat recovery batch cap.
    TRANSPORT_DISPATCH_MAX_CANDIDATES = int(os.getenv("TRANSPORT_DISPATCH_MAX_CANDIDATES", "5"))
    TRANSPORT_DISPATCH_RECOVERY_BATCH = int(os.getenv("TRANSPORT_DISPATCH_RECOVERY_BATCH", "50"))
    # MATCH-01-owned: matching window per attempt in seconds (pre-approved: 3 min).
    TRANSPORT_MATCHING_WINDOW_SECONDS = int(os.getenv("TRANSPORT_MATCHING_WINDOW_SECONDS", "180"))
    # Schema-adoption rollout gate (docs/transport/SCHEMA-ADOPTION-PLAN.md §5.5).
    # Default False everywhere: shadow mode. Enforcement is opt-in per env.
    TRANSPORT_BOOKING_SCHEMA_ENFORCE = (
        os.environ.get("TRANSPORT_BOOKING_SCHEMA_ENFORCE", "false").lower() == "true"
    )
    # Explicit business/reporting calendar policies. No global APP_TZ is used.
    KYC_DEFAULT_JURISDICTION_CODE = os.getenv("KYC_DEFAULT_JURISDICTION_CODE", "UG").strip().upper()
    REGULATOR_REPORT_TIMEZONE = os.getenv("REGULATOR_REPORT_TIMEZONE", "UTC").strip()
    # AML deadlines fail closed until a regulator-sourced calendar is approved.
    try:
        AML_APPROVED_WORKING_CALENDARS = json.loads(
            os.getenv("AML_APPROVED_WORKING_CALENDARS", "{}")
        )
    except json.JSONDecodeError as exc:
        raise RuntimeError("AML_APPROVED_WORKING_CALENDARS must be valid JSON") from exc
    if not isinstance(AML_APPROVED_WORKING_CALENDARS, dict):
        raise RuntimeError("AML_APPROVED_WORKING_CALENDARS must be a JSON object")
    EVENT_REPORT_TIMEZONE = os.getenv("EVENT_REPORT_TIMEZONE", "UTC").strip()
    ACCOMMODATION_REPORT_TIMEZONE = os.getenv("ACCOMMODATION_REPORT_TIMEZONE", "UTC").strip()

    # ---- Email --------------------------------------------------------------
    MAIL_SERVER         = os.getenv("MAIL_SERVER",    "smtp.gmail.com")
    MAIL_PORT           = int(os.getenv("MAIL_PORT",  "587"))
    MAIL_USE_TLS        = os.getenv("MAIL_USE_TLS",   "true").lower()  == "true"
    MAIL_USE_SSL        = os.getenv("MAIL_USE_SSL",   "false").lower() == "true"
    MAIL_USERNAME       = os.getenv("MAIL_USERNAME")
    MAIL_PASSWORD       = os.getenv("MAIL_PASSWORD")
    MAIL_DEFAULT_SENDER = os.getenv("MAIL_DEFAULT_SENDER", "noreply@example.com")
    MAIL_DEBUG          = os.getenv("MAIL_DEBUG", "false").lower() == "true"

    # ---- Flask-Security -----------------------------------------------------
    SECURITY_PASSWORD_SALT    = os.getenv("SECURITY_PASSWORD_SALT", SECURITY_SALT) if SECURITY_SALT else os.getenv("SECURITY_PASSWORD_SALT")
    SECURITY_REGISTERABLE     = os.getenv("SECURITY_REGISTERABLE",          "true").lower()  == "true"
    SECURITY_SEND_REGISTER_EMAIL = os.getenv("SECURITY_SEND_REGISTER_EMAIL","false").lower() == "true"
    SECURITY_RECOVERABLE      = os.getenv("SECURITY_RECOVERABLE",           "true").lower()  == "true"
    SECURITY_CHANGEABLE       = os.getenv("SECURITY_CHANGEABLE",            "true").lower()  == "true"
    SECURITY_CONFIRMABLE      = os.getenv("SECURITY_CONFIRMABLE",           "false").lower() == "true"
    SECURITY_TRACKABLE        = os.getenv("SECURITY_TRACKABLE",             "true").lower()  == "true"
    SECURITY_URL_PREFIX       = os.getenv("SECURITY_URL_PREFIX",            "/security")
    SECURITY_POST_LOGIN_VIEW  = os.getenv("SECURITY_POST_LOGIN_VIEW",       "/dashboard")
    SECURITY_POST_LOGOUT_VIEW = os.getenv("SECURITY_POST_LOGOUT_VIEW",      "/")
    SECURITY_POST_REGISTER_VIEW = os.getenv("SECURITY_POST_REGISTER_VIEW",  "/dashboard")

    REQUIRE_EMAIL_VERIFICATION = os.getenv("REQUIRE_EMAIL_VERIFICATION", "false").lower() == "true"
    ALLOW_USERNAME_LOGIN       = os.getenv("ALLOW_USERNAME_LOGIN",       "true").lower()  == "true"

    # ---- Email address validation (app/auth/email_validation.py) ------------
    # NOTE: whether verification is *required* is owned by the owner-managed
    # AuthConfiguration.email_verification_required toggle
    # (/admin/owner/settings/auth). REQUIRE_EMAIL_VERIFICATION above is only a
    # fallback used when that settings row cannot be read.
    EMAIL_VALIDATE_MX          = os.getenv("EMAIL_VALIDATE_MX",          "true").lower()  == "true"
    EMAIL_ALLOW_ROLE_ACCOUNTS  = os.getenv("EMAIL_ALLOW_ROLE_ACCOUNTS",  "false").lower() == "true"
    EMAIL_ALLOW_DISPOSABLE     = os.getenv("EMAIL_ALLOW_DISPOSABLE",     "false").lower() == "true"
    DISPOSABLE_EMAIL_REFRESH   = os.getenv("DISPOSABLE_EMAIL_REFRESH",   "false").lower() == "true"

    # ---- Signup OTP / pending registration ----------------------------------
    SIGNUP_OTP_TTL             = int(os.getenv("SIGNUP_OTP_TTL",             "600"))   # 10 min
    SIGNUP_OTP_MAX_LIFETIME    = int(os.getenv("SIGNUP_OTP_MAX_LIFETIME",    "900"))   # 15 min ceiling
    SIGNUP_OTP_KEEPALIVE       = int(os.getenv("SIGNUP_OTP_KEEPALIVE",       "120"))   # +2 min per heartbeat
    SIGNUP_OTP_MAX_ATTEMPTS    = int(os.getenv("SIGNUP_OTP_MAX_ATTEMPTS",    "5"))
    SIGNUP_EMAIL_RATE_LIMIT    = int(os.getenv("SIGNUP_EMAIL_RATE_LIMIT",    "3"))     # per window, per email
    SIGNUP_IP_RATE_LIMIT       = int(os.getenv("SIGNUP_IP_RATE_LIMIT",       "10"))    # per window, per IP
    SIGNUP_RATE_WINDOW         = int(os.getenv("SIGNUP_RATE_WINDOW",         "900"))   # 15 min
    # Log the OTP instead of failing when mail is unconfigured. Never enable in
    # production - it is auto-detected for local development.
    # Global outbound SMS/WhatsApp kill switch. Leave off until a provider has
    # credentials, a verified sender, and a successful owner-run delivery test.
    SMS_DELIVERY_ENABLED      = os.getenv("SMS_DELIVERY_ENABLED", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }
    OTP_DEV_LOG_FALLBACK       = os.getenv("OTP_DEV_LOG_FALLBACK",       "false").lower() == "true"
    OTP_FAILURE_ALERT_THRESHOLD = int(os.getenv("OTP_FAILURE_ALERT_THRESHOLD", "10"))
    OTP_PEPPER                 = os.getenv("OTP_PEPPER")  # falls back to SECRET_KEY

    # ---- CSRF ---------------------------------------------------------------
    WTF_CSRF_ENABLED      = os.getenv("WTF_CSRF_ENABLED",    "true").lower()  == "true"
    WTF_CSRF_SECRET_KEY   = os.getenv("WTF_CSRF_SECRET_KEY") or SECRET_KEY
    WTF_CSRF_TIME_LIMIT   = int(os.getenv("WTF_CSRF_TIME_LIMIT", "3600"))
    WTF_CSRF_SSL_STRICT   = os.getenv("WTF_CSRF_SSL_STRICT", "false").lower() == "true"
    WTF_CSRF_HEADERS      = ["X-CSRFToken", "X-CSRF-Token"]
    WTF_CSRF_FIELD_NAME   = "csrf_token"
    WTF_CSRF_CHECK_DEFAULT = True
    WTF_CSRF_METHODS      = ["POST", "PUT", "PATCH", "DELETE"]

    # ---- Idempotency & Audit ------------------------------------------------
    IDEMPOTENCY = {
        "enabled":                  os.getenv("IDEMPOTENCY_ENABLED",         "true").lower() == "true",
        "require_client_request_id": os.getenv("IDEMPOTENCY_REQUIRE_CLIENT_ID","true").lower() == "true",
        "ttl_seconds":              int(os.getenv("IDEMPOTENCY_TTL_SECONDS", "86400")),
    }
    AUDIT = {
        "enabled":        os.getenv("AUDIT_ENABLED",        "true").lower() == "true",
        "retention_days": int(os.getenv("AUDIT_RETENTION_DAYS", "3650")),
    }

    # ---- Observability --------------------------------------------------------
    SENTRY_DSN                    = os.getenv("SENTRY_DSN")
    OBSERVABILITY_ENABLED         = os.getenv("OBSERVABILITY_ENABLED", "true").lower() == "true"
    OTEL_EXPORTER_OTLP_ENDPOINT   = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")

    BOOKING_HOLD_MINUTES      = int(os.getenv("BOOKING_HOLD_MINUTES", "15"))
    PLATFORM_COMMISSION_PCT   = Decimal(os.getenv("PLATFORM_COMMISSION_PCT", "10.0"))

    # ── Media / Storage ────────────────────────────────────────────────────────
    STORAGE_TYPE = os.getenv('STORAGE_TYPE', 'local')  # destination for new uploads
    # Assign a new ID whenever a physical storage location changes. Existing
    # IDs remain registered for historical retrieval.
    MEDIA_STORAGE_LOCATION_ID = os.getenv("MEDIA_STORAGE_LOCATION_ID") or None
    MEDIA_STORAGE_CREDENTIAL_PROFILE = os.getenv(
        "MEDIA_STORAGE_CREDENTIAL_PROFILE", "default"
    )
    # Set MEDIA_STORAGE_CREDENTIAL_PROFILE=instance-principal to use the native
    # OCI SDK with Instance Principals instead of S3-compatible access keys.

    # Local storage (dev)
    MEDIA_LOCAL_PATH = os.getenv('MEDIA_LOCAL_PATH', '/tmp/afcon360_media')
    MEDIA_LOCAL_URL_PREFIX = os.getenv('MEDIA_LOCAL_URL_PREFIX', '/api/media/files')

    # OCI Object Storage (production Oracle)
    OCI_NAMESPACE = os.getenv('OCI_NAMESPACE')           # Oracle tenancy namespace
    OCI_BUCKET_NAME = os.getenv('OCI_BUCKET_NAME', 'afcon360-media')
    OCI_REGION = os.getenv('OCI_REGION', 'eu-frankfurt-1')
    OCI_ACCESS_KEY = os.getenv('OCI_ACCESS_KEY')         # OCI Customer Secret Key (Access Key)
    OCI_SECRET_KEY = os.getenv('OCI_SECRET_KEY')         # OCI Customer Secret Key (Secret)
    OCI_ENDPOINT_URL = os.getenv(
        'OCI_ENDPOINT_URL',
        f"https://{os.getenv('OCI_NAMESPACE', '')}.compat.objectstorage."
        f"{os.getenv('OCI_REGION', 'eu-frankfurt-1')}.oraclecloud.com"
    )
    CDN_BASE_URL = os.getenv('CDN_BASE_URL', '')         # Empty = serve from storage directly

    # Optional private off-site backup target. Uses a dedicated OCI IAM
    # Customer Secret Key, separate from the media-storage credentials.
    # Disabled by default; enabling it requires a private bucket and all
    # dedicated credentials before production startup.
    BACKUP_OFFSITE_ENABLED = os.getenv(
        "BACKUP_OFFSITE_ENABLED", "false"
    ).strip().lower() == "true"
    BACKUP_OFFSITE_BUCKET = os.getenv("BACKUP_OFFSITE_BUCKET")
    BACKUP_OFFSITE_ACCESS_KEY = os.getenv("BACKUP_OFFSITE_ACCESS_KEY")
    BACKUP_OFFSITE_SECRET_KEY = os.getenv("BACKUP_OFFSITE_SECRET_KEY")
    BACKUP_OFFSITE_PREFIX = os.getenv(
        "BACKUP_OFFSITE_PREFIX", "afcon360/backups"
    )
    BACKUP_OFFSITE_ENVIRONMENT = os.getenv(
        "BACKUP_OFFSITE_ENVIRONMENT", os.getenv("FLASK_ENV", "production")
    )

    # Upload limits. Keep the app ceiling aligned with Nginx client_max_body_size.
    MAX_CONTENT_LENGTH = int(os.getenv("MAX_CONTENT_LENGTH", str(50 * 1024 * 1024)))
    MAX_SELFIE_DATA_URL_BYTES = int(
        os.getenv("MAX_SELFIE_DATA_URL_BYTES", str(6 * 1024 * 1024))
    )
    MEDIA_MAX_PHOTO_SIZE = int(os.getenv('MEDIA_MAX_PHOTO_SIZE', str(20 * 1024 * 1024)))  # 20MB
    MEDIA_MAX_DOCUMENT_SIZE = int(os.getenv('MEDIA_MAX_DOCUMENT_SIZE', str(10 * 1024 * 1024)))  # 10MB
    MEDIA_MAX_PDF_PAGES = int(os.getenv("MEDIA_MAX_PDF_PAGES", "100"))
    MEDIA_UPLOAD_RATE_LIMIT = os.getenv('MEDIA_UPLOAD_RATE_LIMIT', '50 per minute')
    MEDIA_CHUNK_UPLOAD_RATE_LIMIT = os.getenv('MEDIA_CHUNK_UPLOAD_RATE_LIMIT', '100 per minute')

    # Image optimization
    IMAGE_QUALITY_WEBP = int(os.getenv('IMAGE_QUALITY_WEBP', '75'))
    IMAGE_QUALITY_AVIF = int(os.getenv('IMAGE_QUALITY_AVIF', '65'))
    IMAGE_QUALITY_JPEG = int(os.getenv('IMAGE_QUALITY_JPEG', '82'))

    # Security features
    MEDIA_VIRUS_SCAN_ENABLED = os.getenv('MEDIA_VIRUS_SCAN_ENABLED', 'true').lower() == 'true'
    MEDIA_CONTENT_MODERATION_ENABLED = os.getenv('MEDIA_CONTENT_MODERATION_ENABLED', 'true').lower() == 'true'
    MEDIA_PERCEPTUAL_HASH_ENABLED = os.getenv('MEDIA_PERCEPTUAL_HASH_ENABLED', 'true').lower() == 'true'
    MEDIA_QUOTA_ENABLED = os.getenv('MEDIA_QUOTA_ENABLED', 'true').lower() == 'true'

    # Perceptual hash threshold (0-64, lower = stricter)
    MEDIA_PERCEPTUAL_HASH_THRESHOLD = int(os.getenv('MEDIA_PERCEPTUAL_HASH_THRESHOLD', '6'))

    # User quotas (bytes)
    MEDIA_USER_QUOTA = int(os.getenv('MEDIA_USER_QUOTA', str(500 * 1024 * 1024)))  # 500MB
    MEDIA_HOST_QUOTA = int(os.getenv('MEDIA_HOST_QUOTA', str(5 * 1024 * 1024 * 1024)))  # 5GB
    MEDIA_ORG_QUOTA = int(os.getenv('MEDIA_ORG_QUOTA', str(10 * 1024 * 1024 * 1024)))  # 10GB

    # Module permissions — which roles can upload to which modules
    MEDIA_MODULE_CONFIG = {
        'accommodation': {
            'max_size': 20 * 1024 * 1024,
            'allowed_types': ['image/jpeg', 'image/png', 'image/webp', 'image/heic', 'image/heif'],
            'allowed_roles': ['owner', 'super_admin', 'admin', 'accommodation_admin'],
            'allow_host': True,   # Hosts (org members) can upload their own property photos
            'is_public': True,
        },
        'accommodation_documents': {
            'max_size': 10 * 1024 * 1024,
            'allowed_types': ['application/pdf', 'image/jpeg', 'image/png', 'image/heic', 'image/heif'],
            'allowed_roles': ['owner', 'super_admin', 'admin', 'accommodation_admin'],
            'allow_host': True,
            'is_public': False,
            'audit_required': True,
        },
        'user': {
            'max_size': 5 * 1024 * 1024,
            'allowed_types': ['image/jpeg', 'image/png', 'image/webp', 'image/heic', 'image/heif'],
            'allowed_roles': [],  # Any authenticated user can upload their own avatar
            'allow_self': True,
            'is_public': True,
        },
        'kyc': {
            'max_size': 10 * 1024 * 1024,
            'allowed_types': ['image/jpeg', 'image/png', 'image/heic', 'image/heif', 'application/pdf'],
            'allowed_roles': [],  # User uploads their own KYC docs
            'allow_self': True,
            'is_public': False,   # Private — signed URLs only
            'audit_required': True,  # ForensicAuditService on every operation
        },
        'transport': {
            'max_size': 20 * 1024 * 1024,
            'allowed_types': ['image/jpeg', 'image/png', 'image/webp', 'image/heic', 'image/heif'],
            'allowed_roles': ['owner', 'super_admin', 'admin', 'transport_admin'],
            'allow_driver': True,
            'is_public': True,
        },
        'transport_documents': {
            'max_size': 10 * 1024 * 1024,
            'allowed_types': ['application/pdf', 'image/jpeg', 'image/png', 'image/heic', 'image/heif'],
            'allowed_roles': ['owner', 'super_admin', 'admin', 'transport_admin', 'compliance_officer'],
            'allow_driver': True,
            'is_public': False,
            'audit_required': True,
        },
        'transport_vehicle_documents': {
            'max_size': 10 * 1024 * 1024,
            'allowed_types': ['application/pdf', 'image/jpeg', 'image/png', 'image/heic', 'image/heif'],
            'allowed_roles': ['owner', 'super_admin', 'admin', 'transport_admin'],
            'allow_driver': True,
            'allow_org': True,
            'is_public': False,
            'audit_required': True,
        },
        'events': {
            'max_size': 20 * 1024 * 1024,
            'allowed_types': ['image/jpeg', 'image/png', 'image/webp', 'image/heic', 'image/heif'],
            'allowed_roles': ['owner', 'super_admin', 'admin', 'event_manager'],
            'allow_org': True,    # Org admins can upload for their own events
            'is_public': True,
        },
        'tourism': {
            'max_size': 20 * 1024 * 1024,
            'allowed_types': ['image/jpeg', 'image/png', 'image/webp', 'image/heic', 'image/heif'],
            'allowed_roles': ['owner', 'super_admin', 'admin', 'tourism_admin'],
            # Tourism media authorization/visibility is intentionally deferred.
            # Do not mark uploads public until the canonical Tourism resource
            # and publication-read resolver is connected in app/media/routes.py.
            'is_public': False,
        },
    }

    # =========================================================================
    @classmethod
    def validate_for_production(cls):
        """
        Hard-fail on startup if required production variables are missing.
        Called automatically when APP_ENV=prod or FLASK_ENV=production.
        """
        if cls.FLASK_ENV != "production":
            return

        missing = []

        if not cls.SQLALCHEMY_DATABASE_URI:
            missing.append("DATABASE_URL (or DB_HOST/DB_USER/DB_PASS)")
        if not cls.SECRET_KEY or cls.SECRET_KEY.startswith("REPLACE_"):
            missing.append("SECRET_KEY")
        if not cls.SECURITY_SALT or cls.SECURITY_SALT.startswith("REPLACE_"):
            missing.append("SECURITY_SALT")
        if not cls.ENCRYPTION_KEY_VALUE or cls.ENCRYPTION_KEY_VALUE.startswith("REPLACE_"):
            missing.append("ENCRYPTION_KEY")

        # Refund policy HMAC evidence must verify identically on every web and
        # worker node. A SECRET_KEY fallback is not an acceptable production
        # configuration because it can mask a missing dedicated key or couple
        # refund evidence to unrelated application-secret rotation.
        refund_policy_signing_key = (
            os.getenv("REFUND_POLICY_SIGNING_KEY") or ""
        ).strip()
        if (
            len(refund_policy_signing_key) < 32
            or refund_policy_signing_key.startswith("REPLACE_")
            or not cls.SECRET_KEY
            or refund_policy_signing_key == cls.SECRET_KEY
        ):
            missing.append(
                "REFUND_POLICY_SIGNING_KEY (independent key, at least 32 characters)"
            )

        if cls.BACKUP_OFFSITE_ENABLED:
            for name in (
                "BACKUP_OFFSITE_BUCKET",
                "BACKUP_OFFSITE_ACCESS_KEY",
                "BACKUP_OFFSITE_SECRET_KEY",
                "OCI_ENDPOINT_URL",
                "OCI_REGION",
            ):
                if not getattr(cls, name, None):
                    missing.append(f"{name} (required when BACKUP_OFFSITE_ENABLED=true)")

        # SMTP environment values are now a migration fallback only. The
        # canonical provider may be configured in the encrypted
        # communication_settings row by the Owner, so missing process-level
        # username/password is not itself evidence that mail is unconfigured.
        warnings = []
        if not cls.MAIL_USERNAME:
            warnings.append("MAIL_USERNAME")
        if not cls.MAIL_PASSWORD:
            warnings.append("MAIL_PASSWORD")

        if warnings:
            logger.warning(
                "[CONFIG] SMTP environment fallback credentials not set: "
                f"{', '.join(warnings)}. The Owner-managed encrypted email "
                "provider may still be configured; verify it through the "
                "communication settings page and asynchronous delivery test."
            )

        if missing:
            raise RuntimeError(
                f"[CONFIG] FATAL: Missing required production environment variables:\n"
                f"  → {chr(10).join('  → ' + m for m in missing)}\n"
                f"  Check your .env.prod file."
            )

    # Expose ENCRYPTION_KEY as attribute for validation
    ENCRYPTION_KEY_VALUE = os.getenv("ENCRYPTION_KEY", "")

    # ---- Map tiles ----------------------------------------------------------
    # Rider map tile source. Defaults preserve current dev behavior (OSM).
    # A production operator sets these two env vars to switch providers with
    # no code change (e.g. MapTiler/Mapbox permitted for commercial traffic).
    TILE_PROVIDER_URL_TEMPLATE = os.getenv(
        "TILE_PROVIDER_URL_TEMPLATE",
        "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
    )

    TILE_PROVIDER_ATTRIBUTION = os.getenv(
        "TILE_PROVIDER_ATTRIBUTION",
        "\u00a9 OpenStreetMap"
    )


# ============================================================================
# TESTING CONFIGURATION
# ============================================================================
class TestingConfig(Config):
    """
    Testing configuration.
    Uses a separate test database — NEVER the production DB.
    """
    TESTING = True
    DEBUG   = True

    _configured_test_database_url = os.getenv("TEST_DATABASE_URL")
    if not _configured_test_database_url:
        _base_database_url = os.getenv("DATABASE_URL")
        if _base_database_url:
            _parsed_database_url = make_url(_base_database_url)
            _database_name = _parsed_database_url.database or "afcon360"
            _parsed_database_url = _parsed_database_url.set(
                database=f"{_database_name}_test"
            )
            _configured_test_database_url = str(_parsed_database_url)
        else:
            _configured_test_database_url = "postgresql://localhost:5432/afcon360_test"

    SQLALCHEMY_DATABASE_URI = _configured_test_database_url

    WTF_CSRF_ENABLED = False
    SERVER_NAME          = "localhost.localdomain"
    PREFERRED_URL_SCHEME = "http"
    APPLICATION_ROOT     = "/"

    # Disable expensive infrastructure for unit tests
    SESSION_TYPE      = "simple"
    SESSION_REDIS_URL = None
    SESSION_COOKIE_SECURE = False
    RATELIMIT_ENABLED = False
    DURABLE_JOB_POLL_ENABLED = False

    SECURITY_PASSWORD_SALT = "test-salt-only-not-for-production"

    MODULE_FLAGS = {
        "geo":            True,
        "wallet":         True,
        "tourism":        True,
        "transport":      True,
        "accommodation":  True,
        "tournament":     True,
        "events":         True,
        "agents":         False,
        "admin":          True,
    }

    # Disable strict email validation for tests
    EMAIL_VALIDATE_MX = False
    EMAIL_ALLOW_ROLE_ACCOUNTS = True
    EMAIL_ALLOW_DISPOSABLE = True


# ============================================================================
# CONFIG REGISTRY  — used by app factory
# ============================================================================
config_map = {
    "local":          Config,
    "phone-preview":  Config,   # TEMPORARY: phone preview env — remove before deployment
    "docker":         Config,
    "prod":           Config,
    "testing":        TestingConfig,
    "development":    Config,   # fallback alias
    "production":     Config,   # fallback alias
}

def get_config(app_env: str | None = None) -> Config:
    """
    Return the correct config class for the current environment.

    Usage in app factory:
        from app.config import get_config
        app.config.from_object(get_config())
    """
    env = app_env or os.getenv("APP_ENV") or os.getenv("FLASK_ENV", "local")
    cfg = config_map.get(env, Config)
    cfg.validate_for_production()
    return cfg
