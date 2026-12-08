---
kind: logging_system
name: Python stdlib logging with custom TRACE level and structured 'req' access logs
category: logging_system
scope:
    - '**'
source_files:
    - app/__init__.py
    - app.py
---

## System used

The application uses **Python's built-in `logging` module** exclusively — no third-party logger framework (loguru, structlog, python-json-logger, etc.) is imported anywhere in the source tree. All loggers are created via `logging.getLogger(__name__)` or `logging.getLogger("app")`, and output is written to `sys.stdout` / `sys.stderr` through `logging.StreamHandler`. A custom log level named `TRACE` (numeric value 5) is registered at the root of the app package.

## Key files

- `app/__init__.py` — central logging bootstrap: `configure_logging()`, `ReqFormatter`, per-logger handler wiring, request/response logging hooks, werkzeug suppression.
- `app.py` — top-level entry point that calls `logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s', handlers=[StreamHandler()])` before importing `create_app()`; this is the fallback for scripts that run directly.
- `app/accommodation/services/*.py` and other domain modules — use the standard pattern `import logging; logger = logging.getLogger(__name__)`.

## Architecture and conventions

### Level strategy

A custom `TRACE` level (value 5, below DEBUG) is defined:

```python
TRACE = 5
logging.addLevelName(TRACE, 'TRACE')
```

Log levels are resolved from the `LOG_LEVEL` environment variable (`DEBUG`, `TRACE`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`). When unset, the default is `DEBUG` for non-production environments and `INFO` for `FLASK_ENV=production`. The same resolution logic is duplicated in two places: `configure_logging()` (root logger) and the per-Flask-logger loop under `create_app()`.

### Root vs Flask loggers

- `configure_logging()` installs a single `StreamHandler` on the root logger with formatter `"%(asctime)s [%(levelname)s] %(name)s: %(message)s"`.
- Inside `create_app()`, Flask's default handler is cleared (`app.logger.handlers.clear()`) to avoid duplicate output when running under Gunicorn.
- A dedicated `afcon360.startup` logger writes the startup banner to `sys.stdout` with `propagate=False` so it bypasses the root handler.
- Per-module loggers (`app`, `flask`, `admin`, `admin.owner`, `admin.trust_settings`) get their own `StreamHandler` and `propagate = False`; only the `app` logger uses the custom `ReqFormatter`.

### Structured access logging

Request/response logging is implemented as a pair of `before_request`/`after_request` hooks in `create_app()`:

1. `set_correlation_id()` extracts `X-Correlation-ID` from the request header (validated as a canonical UUID), falls back to `uuid.uuid4()`, and stores it in `g.correlation_id` plus `g.t0` (perf_counter start) and `g.db_ms`.
2. `log_request()` emits one line per request at `TRACE` for GET and `INFO` otherwise: `f"📡 {method} {path} [corr:{correlation_id}]"`.
3. `after_request_pipeline()` computes duration and DB time, derives a short user id (`hashlib.sha256(public_id)[:12]`, or `anon`), and emits a structured record:

```python
logger.info("req", extra={
    "request_id": g.get('correlation_id', '-'),
    "user": uid_short,
    "method": request.method,
    "route": request.endpoint or '-',
    "status": response.status_code,
    "bytes": content_length if content_length is not None else -1,
    "dur_ms": dur_ms,
    "db_ms": db_ms,
})
```

The `ReqFormatter.format()` method detects records whose message equals `'req'` and renders them as key=value pairs:

```
timestamp req id=... user=... METHOD route STATUS bytes=... dur=...ms db=...ms
```

Non-`req` records fall back to the standard `%(asctime)s [%(levelname)s] %(name)s: %(message)s` format.

### Error handling

- HTTP 5xx responses trigger `logger.error(..., exc_info=True)`; 4xx triggers `logger.warning`; 2xx goes to `TRACE`.
- A global exception handler logs `💥 Exception: <type>: <str>` with `exc_info=True` and attempts to rollback the failed transaction.
- Werkzeug access logs are suppressed by a `_SuppressAccessLogs` filter that drops lines containing ` HTTP/1.` because the custom `after_request` pipeline already emits the access line.

### Secret redaction

During config loading, `register_environment_secrets()` and `register_secret_mapping(app.config)` capture runtime secrets into memory-only structures so they are never printed to logs. Comments explicitly state: "Values are held only in memory and are never written to logs or application config." Encryption keys are validated but never logged.

### Sentry integration

Sentry initialization is attempted during extension setup; failures are logged as warnings and skipped DSNs produce an info line. This is opt-in and does not change the stdlib logging pipeline.

## Conventions and constraints

- Every module uses the idiomatic `import logging; logger = logging.getLogger(__name__)` pattern; there is no shared logger factory beyond the root/app logger.
- Log level is always driven by the `LOG_LEVEL` environment variable (with `FLASK_ENV` as fallback); hard-coded levels are avoided except for the `TRACE`-level GET requests which are intentionally verbose.
- Request correlation IDs must be passed via the `X-Correlation-ID` header in canonical UUID form; invalid values are discarded and a new UUID is generated.
- User identifiers in logs are hashed (`sha256(public_id)[:12]`) rather than logged verbatim; unauthenticated users appear as `anon`.
- Content length is never computed by iterating streamed responses (SSE, streaming bodies); only buffered responses have their length calculated.
- The `afcon360.startup` logger is isolated (`propagate=False`) so startup banners always reach stdout regardless of root handler configuration.
- Duplicate handlers are guarded against both at the root level (`if root.handlers: return`) and per-Flask-logger level (`if not log.handlers:`), making the setup safe to re-run under process managers like Gunicorn.