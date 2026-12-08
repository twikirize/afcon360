---
kind: build_system
name: Docker + GitHub Actions Build & Deployment Pipeline
category: build_system
scope:
    - '**'
source_files:
    - Dockerfile
    - Dockerfile.production
    - docker-entrypoint.sh
    - docker-compose.yml
    - .codebuddy/docker-compose.prod.yml
    - .github/workflows/transport-request-first-tests.yml
    - .github/workflows/h3-candidate-source-tests.yml
    - .github/workflows/native-app-branch-boundary.yml
    - .github/workflows/mobile-auth-postgres-tests.yml
    - .github/workflows/git-archive-helper-validation.yml
    - .github/workflows/postgresql-utc-session-policy.yml
    - .github/workflows/site-navigation-contract-tests.yml
    - .github/workflows/pamoja-homepage-hero-contract.yml
    - .github/workflows/oci-backup-recovery-drill.yml
    - .github/workflows/driver-passenger-route-ui.yml
    - .pre-commit-config.yaml
    - requirements.txt
---

## What system/approach is used

The repository has no `Makefile`, `build.sh`, `pyproject.toml`, or `setup.py` at the root. Build and deployment are expressed through:

- **Docker** — two Dockerfiles (`Dockerfile`, `Dockerfile.production`) plus a multi-service `docker-compose.yml` (and a `.codebuddy/docker-compose.prod.yml` overlay).
- **GitHub Actions** — one workflow per feature area under `.github/workflows/`, each triggered by push, pull request, or `workflow_dispatch`.
- **Python packaging** — flat `requirements.txt`; dependencies are installed with `pip install -r requirements.txt` in both containers and CI.
- **Flask CLI** — `flask db upgrade` / `flask seed-roles` drive migrations and seeding from the entrypoint.
- **pytest** — the test runner invoked directly via `python -m pytest` from every workflow; no tox/nox wrapper.
- **Alembic** — schema evolution managed under `migrations/`, validated as a single head before tests run.

## Key files and packages

- `Dockerfile` — development image based on `python:3.13-slim`, installs `requirements.txt`, creates non-root `appuser`, exposes port 5000, defines a `HEALTHCHECK` against `/health`, sets `ENTRYPOINT ["/docker-entrypoint.sh"]`.
- `Dockerfile.production` — production image based on `python:3.11-slim` (different base than dev), same structure but pinned to an older Python for production runtime.
- `docker-entrypoint.sh` — waits for PostgreSQL (`pg_isready`) and Redis (`nc -z`), validates `DATABASE_URL`, `REDIS_URL`, `SECRET_KEY`, `SECURITY_SALT`, runs `flask db upgrade` and `flask seed-roles` only when `CONTAINER_ROLE=web`, then dispatches to `gunicorn`, `celery worker`, or `celery beat` based on `$1`.
- `docker-compose.yml` — declares services `db` (postgres:15-alpine), `redis` (redis:7-alpine), `web` (Gunicorn), `celery`, `celery-beat`, `nginx` (alpine). Each service has `deploy.resources.limits` (memory/CPU) and healthchecks. `web` depends on `db` and `redis` being healthy.
- `.codebuddy/docker-compose.prod.yml` — resource/override overlay for production compose profile (lower limits, `nginx` disabled via `profiles`).
- `.github/workflows/*.yml` — nine workflows covering transport regression, H3 candidate source-only tests, mobile auth postgres tests, native-app branch boundary guard, OCI backup drill, contract tests, etc.
- `.pre-commit-config.yaml` — pre-commit hooks: `trailing-whitespace`, `end-of-file-fixer`, `check-yaml`, `check-added-large-files` (pre-commit-hooks v4.5.0).
- `requirements.txt` — single dependency manifest consumed by both Docker layers and CI.

## Architecture and conventions

### Container build

Both Dockerfiles follow the same layering convention: install system deps → copy `requirements.txt` → `pip install --no-cache-dir` → create `appuser` → copy entrypoint → copy app code → `chown -R appuser:appuser` → `USER appuser`. The `requirements.txt` layer is copied before application code so pip cache is reused across code changes. Both images set `PYTHONDONTWRITEBYTECODE=1`, `PYTHONUNBUFFERED=1`, `FLASK_ENV=production`, and expose port 5000.

### Runtime orchestration

`docker-entrypoint.sh` is the single process bootstrap. It enforces readiness checks for PostgreSQL and Redis before anything else, fails fast if required env vars are missing, and conditionally applies migrations only on the `web` role. The `case "$1"` block supports three roles: `gunicorn` (binds `0.0.0.0:5000`, workers/threads/timeouts read from `GUNICORN_WORKERS`/`GUNICORN_THREADS`/`GUNICORN_TIMEOUT`), `celery` (defaults to queues `critical,default,bulk` unless `CELERY_QUEUES` overrides), and `celery-beat`. Any other argument is passed through verbatim.

### Compose stack

`docker-compose.yml` version `3.9` defines a bridge network `afcon_net` and volumes `postgres_data`, `redis_data`, `app_logs`. Services use environment variables sourced from `.env` and `.env.docker`. Resource caps are applied per service (e.g., `db` 512M/0.5 CPU, `redis` 256M/0.3 CPU, `web` 512M/0.5 CPU, `celery` 384M/0.4 CPU, `celery-beat` 128M/0.1 CPU, `nginx` 128M/0.1 CPU). Nginx proxies to the web container and serves static assets mounted read-only from `./static`.

### CI pipeline

Each workflow is self-contained and follows a consistent shape:

1. `actions/checkout@v4`
2. `actions/setup-python@v5` with `python-version: "3.13"` and `cache: pip` (some use `cache-dependency-path: requirements.txt`)
3. Install dependencies from `requirements.txt` (or minimal subsets for source-only tests)
4. Run validation steps (shell syntax check, Alembic head count, Jinja template parse, Node `--check`)
5. Provision a disposable PostgreSQL service (matrixed over versions 15 and 18) and Redis
6. Apply migrations via `flask db upgrade`
7. Run `python -m pytest` with `--timeout=120 --timeout-method=signal --durations=30 --junitxml=artifacts/full-suite.xml`
8. Upload artifacts (`full-suite-postgres-<version>-results.xml`, retention 14 days)

Workflows use `concurrency` groups keyed by PR number or branch to cancel in-progress runs. The transport workflow uses a `strategy.matrix.postgres-version: ["15", "18"]` with `fail-fast: false`.

### Branch-boundary enforcement

`.github/workflows/native-app-branch-boundary.yml` runs on `pull_request_target` against `main` and inspects the PR file list via the GitHub API without checking out PR code. If any path matches `mobile/*`, `.github/workflows/mobile-*.yml` (except `mobile-auth-postgres-tests.yml`), or the guard itself, it posts a comment and closes the PR. This is the only policy that actively blocks merges.

### Test database provisioning

CI writes a `.pgpass` file with `umask 077` and `chmod 600` for passwordless authentication. The `TEST_DATABASE_URL` points at the service-hosted `afcon360_test` database. Before running tests, workflows assert exactly one Alembic head exists; failing this aborts the job.

### Pre-commit

`.pre-commit-config.yaml` registers four hooks from `pre-commit-hooks` v4.5.0: trailing whitespace, end-of-file fixer, YAML lint, and large-file detection. No linters (flake8, black, mypy) are registered here.

## Conventions and constraints

- **No Makefile or shell build script at the root.** All build commands are written inline in Dockerfiles and CI YAML steps rather than centralized in a top-level `Makefile` or `build.sh`. Verified by absence of any `Makefile*` match.
- **Two Docker base images:** development uses `python:3.13-slim`; production uses `python:3.11-slim`. This divergence is explicit in the two Dockerfiles.
- **Non-root user enforced in images.** Both Dockerfiles create `appuser` and switch to it before exposing the port.
- **Entrypoint-driven role dispatch.** Every container runs `docker-entrypoint.sh`; the command passed as `$1` selects `gunicorn`, `celery`, or `celery-beat`. Migrations run only when `CONTAINER_ROLE=web`.
- **Required env vars fail fast.** `docker-entrypoint.sh` requires `DATABASE_URL`, `REDIS_URL`, `SECRET_KEY`, `SECURITY_SALT`; missing any causes exit code 1.
- **PostgreSQL and Redis readiness gates.** The entrypoint loops on `pg_isready` and `nc -z` until both respond.
- **Single Alembic head invariant.** CI explicitly asserts `len(heads) == 1` before provisioning the test database; otherwise the job exits with an error.
- **Test runner is always `python -m pytest`.** No `tox`, `nox`, or `make test` wrapper exists.
- **CI matrix over PostgreSQL versions.** The transport workflow runs against both PG 15 and PG 18 with `fail-fast: false`.
- **Artifacts uploaded with 14-day retention.** JUnit XML results are uploaded via `actions/upload-artifact@v4` with `retention-days: 14`.
- **Branch boundary rule.** Native app code (`mobile/*`) and most mobile workflows must not be committed to `main`; the `native-app-branch-boundary` workflow enforces this by closing offending PRs.
- **Pre-commit hooks limited to whitespace/YAML/large-file checks.** No Python linter or type checker is configured in `.pre-commit-config.yaml`.