---
kind: error_handling
name: 'Flask Error Handling: Central errorhandlers, domain exception classes, and abort-based authorization'
category: error_handling
scope:
    - '**'
source_files:
    - app/__init__.py
    - app/notications/events/exceptions.py
    - app/accommodation/services/coordination_contract.py
    - app/accommodation/services/native_booking_service.py
    - app/auth/account_deletion_service.py
    - app/core/model_bootstrap.py
    - app/identity/services/capability_service.py
    - app/notifications/email_transport.py
    - app/admin/routes.py
    - app/events/guest_management.py
    - app/geo/routes.py
    - app/wallet/routes/regulator_api.py
    - app/accommodation/utils/decorators.py
---

## What system/approach is used

The AFCON360 Flask platform uses a hybrid error-handling approach built on three layers:

1. **Flask `abort()` for HTTP-level errors** — routes raise `flask.abort(code)` (400/403/404) to signal client/server errors.
2. **Domain-specific Python exceptions** — each subdomain defines its own exception classes (e.g. `CoordinationContractError`, `NativeAccommodationError`, `AccountDeletionError`, `CapabilityTransitionError`, `EventError` hierarchy) that bubble up through services and are caught by blueprint or app-level handlers.
3. **Centralized `@app.errorhandler(...)` + per-blueprint `@bp.errorhandler(...)`** — the application factory in `app/__init__.py` registers global handlers for `404`, `RateLimitExceeded`, `Exception`, and `CSRFError`; individual blueprints register their own handlers for domain exceptions and status codes.

There is no single shared base exception class across the whole app; instead, each module defines its own exception hierarchy rooted at `Exception` (or sometimes `ValueError` / `RuntimeError`).

## Key files and packages

- `app/__init__.py` — central error handler registration (lines ~1087–1206, ~3028–3049).
- `app/notications/events/exceptions.py` — event backbone exception hierarchy (`EventError`, `ConsumerError`, `RetryableConsumerError`, `PermanentConsumerError`, `PublishError`).
- `app/accommodation/services/coordination_contract.py` — `CoordinationContractError`.
- `app/accommodation/services/native_booking_service.py` — `NativeAccommodationError`.
- `app/auth/account_deletion_service.py` — `AccountDeletionError`.
- `app/core/model_bootstrap.py` — `ModelBootstrapError(RuntimeError)`.
- `app/identity/services/capability_service.py` — `CapabilityTransitionError(ValueError)`, `CapabilityNotFoundError(Exception)`, `CapabilityPermissionError(PermissionError)`.
- `app/notifications/email_transport.py` — `EmailDeliveryError(RuntimeError)`.
- `app/admin/routes.py` — `admin_bp.errorhandler(403)` and `admin_bp.errorhandler(404)`.
- `app/events/guest_management.py` — `guest_management_bp.errorhandler(CoordinationError)`.
- `app/geo/routes.py` — `geo_bp.errorhandler(RateLimitError)`.
- `app/wallet/routes/regulator_api.py` — dedicated `400/401/403/404/500` handlers for the regulator API blueprint.
- `app/accommodation/utils/decorators.py` — helper decorators that call `abort(400/403)` with messages.

## Architecture and conventions

### Global error handlers (`app/__init__.py`)

- **`@app.errorhandler(404)`** — returns empty body for static/favicon requests, logs a warning, returns JSON `{"error": "Not found", "path": ...}` for `/api/*` paths, otherwise renders `errors/404.html`.
- **`@app.errorhandler(RateLimitExceeded)`** — explicitly preserves HTTP 429 (the comment notes Flask-Limiter 4.x raises it without registering a handler, so without this it would be converted to 500 by the generic handler). Returns JSON with `error`, `status`, and `correlation_id`.
- **`@app.errorhandler(Exception)`** — the catch-all. If the exception is a `werkzeug.exceptions.HTTPException`, it keeps the original status code (so 405/403/409 stay correct); otherwise it logs via `logger.error(..., exc_info=True)`, rolls back the DB session, clears Flask `g` auth attributes (`_login_user`, `_cached_user`, `_cached_user_pubid`, `_identity_loaded`) to avoid `DetachedInstanceError` recursion, writes an `AuditLog.log(action="ERROR_OCCURRED")` entry with traceback into `meta`, then returns JSON `{"error": str(e)}` for `/api/*` or renders `errors/500.html` for browser routes.
- **`@app.errorhandler(CSRFError)`** — distinguishes `csrf_expired` / `csrf_missing` / `csrf_invalid` codes for JSON clients (returns `refresh_url: "/api/csrf-token"`), and redirects unauthenticated sessions to `auth.login` with a flash message.

### Blueprint-scoped handlers

Blueprints override or extend behavior for their own domains:
- `admin_bp` handles `403` and `404`.
- `guest_management_bp` handles `CoordinationError`.
- `geo_bp` handles `RateLimitError`.
- `regulator_api` blueprint has explicit `400/401/403/404/500` handlers.

### Domain exception hierarchies

Each subsystem defines its own exception classes rather than sharing a root:
- `app/notications/events/exceptions.py` provides the most structured hierarchy: `EventError` → `UnknownEventTypeError`, `EventValidationError`, `ConsumerError` → `RetryableConsumerError`, `PermanentConsumerError`, plus `PublishError`. The docstring explains the retry vs permanent distinction drives the DLQ strategy.
- Other modules use flat classes: `CoordinationContractError(Exception)`, `NativeAccommodationError(Exception)`, `AccountDeletionError(Exception)`, `ModelBootstrapError(RuntimeError)`, `CapabilityTransitionError(ValueError)`, `CapabilityPermissionError(PermissionError)`, `EmailDeliveryError(RuntimeError)`, etc.

### Authorization errors via `abort`

Authorization failures are raised as `HTTPException`s via `flask.abort(403, description=...)` from routes and decorators (e.g. `app/accommodation/routes.py`, `app/accommodation/utils/decorators.py`, `app/accommodation/__init__.py`). These flow through the global `Exception` handler which preserves the 403 status code.

### Validation errors via `ValueError`

Model validation uses bare `ValueError("message")` (e.g. `property.py`, `property_document.py`, `room.py`, `blockchain_reviews_service.py`). These are not caught by any special handler and therefore surface as 500 unless caught by callers.

## Conventions and constraints observed

- **API vs browser responses differ**: the global `Exception` handler branches on `request.path.startswith('/api/')` to return JSON vs HTML templates (`errors/404.html`, `errors/500.html`). This is the de-facto convention for all unhandled exceptions.
- **Rate limits must remain 429**: the `RateLimitExceeded` handler exists specifically to prevent the generic handler from converting it to 500 — documented in the inline comment.
- **CSRF errors are distinguished by token state**: `expired` vs `missing` vs `invalid` produce different `code` values so clients can decide whether to refresh the token.
- **Unhandled exceptions are audited**: every non-`HTTPException` path writes an `AuditLog` row with `action="ERROR_OCCURRED"` and full traceback in `meta`, guarded by try/except so logging failures cannot crash the error handler.
- **DB rollback before audit logging**: the handler calls `db.session.rollback()` first, with its own try/except, because a failed transaction would otherwise hide the original error during audit write.
- **No universal base exception**: there is no single `AppError` or `BaseError` class shared across modules; each domain defines its own exception types.
- **`abort()` is the standard way to signal HTTP errors** from route logic; `ValueError` is used for pure validation inside models/services.
- **Blueprints may register their own handlers** to customize responses for specific domains (admin, geo, events, wallet regulator API).

## Notable gaps

- `ValueError` raised from model validation is not given a dedicated handler and will fall through to the generic `Exception` handler, producing a 500 response — unlike `abort(4xx)` which preserves the intended status code.
- There is no centralized error-code enumeration or standardized error envelope beyond what the global handler produces.
- Exception hierarchies are inconsistent across modules (some inherit from `Exception`, some from `ValueError`/`RuntimeError`/`PermissionError`).