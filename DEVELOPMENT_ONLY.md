# Development-only components — do not ship in Pamoja production

This file is the visible inventory for repository work that exists only to support
local development, diagnostics, or test environments. It is not part of the
customer-facing product contract.

## Current component: mobile server discovery

**Status: DEVELOPMENT-ONLY. Not a production API and not for production mobile clients.**

| Item | Location |
|---|---|
| Discovery route | `app/api/discovery.py` |
| LAN address / local binding helpers | `app/utils/network.py` |
| Route | `GET /api/v1/discovery/endpoints` |
| Registration guard | `app/__init__.py` |
| Container exclusion | `.dockerignore` |

Rules:

1. The route is registered only when the existing `_is_deployed_environment()`
   decision says the process is not deployed.
2. It is not registered for `APP_ENV=docker`, `APP_ENV=prod`,
   `APP_ENV=production`, `FLASK_ENV=production`, or an unspecified environment.
   The environment check is fail-closed.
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
