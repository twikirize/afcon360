# Development-only components — do not ship in Pamoja production

This file is the visible inventory for repository work that exists only to support
local development, diagnostics, or test environments. It is not part of the
customer-facing product contract.

## Current component: mobile server discovery

**Status: DEVELOPMENT-ONLY — DO NOT SHIP IN PRODUCTION. Not a production API and not for production mobile clients.**

| Item | Location |
|---|---|
| Discovery route | `app/api/discovery.py` |
| LAN address / local binding helpers | `app/utils/network.py` |
| Route | `GET /api/v1/discovery/endpoints` |
| Registration guard | `app/__init__.py` |
| Container exclusion | `.dockerignore` |
| Source-level production gate | Explicit development environment allowlist in `app/__init__.py` |
| Tests directory container exclusion | `.dockerignore` excludes `tests/` |

Rules:

1. The route is registered only for the explicit development allowlist:
   `APP_ENV=local`, `development`, `testing`, or `phone-preview`; or,
   when `APP_ENV` is unset, `FLASK_ENV=development` or `testing`.
2. The shared `_is_deployed_environment()` guard must also say the process is
   not deployed. Production, Docker, staging, unknown, and fully unspecified
   environments stay disabled (fail-closed).
3. The discovery Python modules are excluded from Docker build contexts. The
   production Dockerfile copies the build context, so these exclusions prevent
   those files from entering the resulting container image.
4. Do not add this route or LAN/USB discovery behavior to production User or
   Driver mobile builds. Production clients use their configured production API.
5. Any future development-only component must be listed here and excluded from
   the production runtime/build path before its work is considered complete.

## Important Git distinction

`.gitignore` does **not** remove files already tracked and committed to Git.
A normal `git clone` therefore still contains tracked development source files.
The production boundary here is enforced at runtime (route not registered) and
at the Docker build boundary (source modules excluded from the image). A raw
production checkout that runs Python directly without building an image will
still contain the source files, although the endpoint remains unregistered.

No production deployment, image build, or release was performed by this change.
