---
kind: dependency_management
name: Python and Node.js Dependency Management via requirements.txt and package.json
category: dependency_management
scope:
    - '**'
source_files:
    - requirements.txt
    - package.json
    - package-lock.json
    - Dockerfile
    - docker-compose.yml
    - GEMINI.md
    - .pre-commit-config.yaml
---

## System / Approach

The AFCON360 Pamoja Platform uses two independent, per-language dependency managers with no cross-language lockfile or monorepo tooling:

- **Python**: `pip` (invoked from `Dockerfile` and documented in `GEMINI.md`) against a single pinned manifest at the repository root: `requirements.txt`. The file contains ~128 entries with exact versions (e.g. `Flask==3.1.2`, `alembic==1.17.2`, `celery==5.4.0`, `pydantic==2.10.0`, `psycopg2-binary==2.9.11`). There is no `Pipfile`, `pyproject.toml`, `poetry.lock`, or `setup.py`/`setup.cfg` for dependency declaration.
- **Node.js**: `npm` with `package.json` + `package-lock.json` at the repository root, declaring only one dev dependency — `@playwright/test@1.63.0` (for Playwright browser tests). A separate `node_modules/` directory exists at the root alongside the Python app; there is no frontend build pipeline beyond the test runner script `npm run test:browser`.

There is **no vendoring** of Python packages (no `vendor/` directory), no private PyPI registry configured, and no `GOOGLEAPIS`/`GOPRIVATE`-style environment for private sources. All Python packages resolve from the public PyPI index.

## Key Files

| File | Role |
| --- | --- |
| `requirements.txt` | Canonical pinned list of all Python runtime and dev dependencies (~128 entries) |
| `package.json` | Declares `@playwright/test@1.63.0` as the sole npm dependency |
| `package-lock.json` | npm v3 lockfile pinning `@playwright/test`, `playwright`, `playwright-core` to `1.63.0` |
| `Dockerfile` | Installs Python deps via `pip install --no-cache-dir -r requirements.txt` during image build |
| `docker-compose.yml` | Defines the full stack (PostgreSQL 15, Redis 7, Flask/Gunicorn, Celery worker, Celery Beat, Nginx) but does not declare application dependencies itself |
| `GEMINI.md` | Documents `pip install -r requirements.txt` as the setup step |
| `.pre-commit-config.yaml` | Pre-commit hooks (trailing-whitespace, end-of-file-fixer, check-yaml, check-added-large-files); no dependency audit hook is configured |
| `verify_freeze.py` | Example of importing application modules directly after `create_app()` — confirms runtime imports depend on what is installed from `requirements.txt` |

## Architecture and Conventions

- **Single flat manifest per language.** Python dependencies live only in `requirements.txt`; Node dependencies only in `root/package.json`. Subdirectories such as `.kilo/`, `.kilocode/`, `.opencode/`, `.continue/`, `.kiro/` each carry their own small `package.json`/`package-lock.json` for their respective tooling, isolated from the app's runtime.
- **Exact version pinning.** Every entry in `requirements.txt` pins an exact release (`==`), including transitive dependencies (e.g. `click==8.3.1`, `itsdangerous==2.2.0`, `zope.interface==8.6`). This makes the manifest act as a de facto freeze file.
- **Lockfile usage.** Only the npm side ships a generated lockfile (`package-lock.json`, `lockfileVersion: 3`). There is no equivalent `requirements.lock` / `uv.lock` / `pip-tools` output committed for Python.
- **Containerized install.** The production Docker image installs dependencies once during `docker build` (`COPY requirements.txt ... RUN pip install --no-cache-dir -r requirements.txt`), then copies the rest of the source tree. The same image is reused by the `web`, `celery`, and `celery-beat` services in `docker-compose.yml`.
- **No shared workspace.** Because Python and Node are managed independently, there is no `pnpm-workspace`, `yarn workspaces`, or `pip-tools`/`uv` sync between them.

## Conventions and Constraints Observed

- Dependencies are declared as exact versions in `requirements.txt` and installed via `pip install -r requirements.txt` (documented in `GEMINI.md`, executed inside `Dockerfile`).
- The npm dependency set is intentionally minimal: only `@playwright/test` is declared, used through the `test:browser` script.
- No private PyPI registry, `--index-url`, `--extra-index-url`, or `PIP_INDEX_URL` is configured anywhere in the repository; all Python packages come from the public index.
- No vendored third-party code is committed (no `vendor/` directory); only the vendored `flask_session/` package under the repo root is present as a local copy.
- Pre-commit configuration does not include any dependency-audit or vulnerability-check hook (only whitespace/EOL/YAML/large-file checks).
- The `node_modules/` directory at the repository root is present but not part of the application runtime — it belongs to the Playwright test harness.

Note: `verify_freeze.py` is a wallet-freeze functional test script; its filename does not indicate a dependency-freeze verification tool — it verifies account freezing behavior.