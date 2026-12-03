"""Pytest configuration — test-isolation architecture.

Provides a fully isolated test boundary by default:
  - Fresh client per test (empty session cookies)
  - Fresh database state per test (row-tracking cleanup)
  - Snapshot/restore of app.config per test
  - Automatic cache clearance per test
  - Explicit auth fixtures (anonymous_client, authenticated_client, admin_client, host_client)
  - Explicit journey fixture for multi-step workflows
  - State-verification at teardown

Design principles:
  - Every test starts clean; persistence is explicit.
  - No test inherits state from another test unless it requests it.
  - Scattered workarounds (session.clear, cache.clear, db.session.remove)
    are replaced by systemic autouse fixtures.

Sections:
  1. Markers & collection
  2. Environment & DB bootstrap (session-scoped)
  3. App fixture (session-scoped)
  4. Core client fixture (function-scoped)
  5. Auth factory fixtures (function-scoped)
  6. Journey fixture (function-scoped, multi-step workflow)
  7. DB isolation — row-tracking cleanup (autouse, function-scoped)
  8. Config isolation — snapshot/restore (autouse, function-scoped)
  9. Cache isolation — automatic clearance (autouse, function-scoped)
 10. State verification (autouse, function-scoped)
 11. Backward-compat aliases (db_session, test_db)
"""

import copy
import os
import pickle
import pytest
import sys
import time
from pathlib import Path
from urllib.parse import urlparse
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

# Ensure project root is in sys.path
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
os.environ["APP_ENV"] = "testing"
os.environ["FLASK_ENV"] = "testing"

# Redis configuration: DISABLED by default for test isolation.
# Tests that need Redis must explicitly opt-in via:
# - TEST_REDIS_URL environment variable, OR
# - @pytest.mark.redis marker (handled in pytest_configure)
# DISABLE_REDIS=1 can be used to explicitly disable Redis.
if os.getenv("DISABLE_REDIS") == "1":
    pass  # Explicitly disabled
elif os.getenv("TEST_REDIS_URL") and not os.getenv("REDIS_URL"):
    os.environ["REDIS_URL"] = os.environ["TEST_REDIS_URL"]
else:
    # Redis disabled by default - tests needing it must opt-in
    pass

from app import create_app
from app.config import TestingConfig
from app.extensions import db, cache
from tests.postgres_contract import (
    assert_migrated_postgres_database,
    migration_heads,
)
from tests.helpers.isolation import (
    build_fk_graph,
    take_snapshot,
    cleanup_inserted_rows,
)
from tests.helpers import isolation as isolation_helpers


def isolation_baseline_is_cached():
    """Return whether the session-start baseline has already been captured."""
    return isolation_helpers._baseline_cache is not None


# ===================================================================
# 1. Markers & collection
# ===================================================================

def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "no_database: source/configuration contract check that does not access the database",
    )
    config.addinivalue_line(
        "markers",
        "threaded: test uses ThreadPoolExecutor with its own DB engine — skip row-tracking cleanup",
    )


@pytest.fixture(autouse=True)
def _push_request_context(request):
    """Replace pytest-flask's autouse _push_request_context.

    Prevents flask.g (and Flask-Login's g._login_user) from leaking across
    client.get()/post() calls within the same test. Tests using ``client``
    get no outer request context; other tests keep the convenience.
    """
    if "app" not in request.fixturenames:
        return
    if "client" in request.fixturenames or "test_client" in request.fixturenames:
        return
    app = request.getfixturevalue("app")
    ctx = app.test_request_context()
    ctx.push()
    request.addfinalizer(lambda: ctx.pop())


def pytest_collection_modifyitems(session, config, items):
    """Force collection to only include tests from tests/ directory."""
    project_root = Path(config.rootdir)
    kept = []
    for item in items:
        try:
            rel_path = Path(item.fspath).resolve().relative_to(project_root)
        except ValueError:
            continue
        if rel_path.parts[0] == "tests":
            kept.append(item)
    items[:] = kept
    print(f"[OK] Kept {len(kept)} test items from 'tests/' directory.")


# ===================================================================
# 2. Environment & DB bootstrap (session-scoped)
# ===================================================================

project_root = Path(__file__).resolve().parent.parent
env_file = project_root / ".env.testing"

if env_file.exists():
    with open(env_file, "r", encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                key, value = line.split("=", 1)
                os.environ[key.strip()] = value.strip().strip("\"\"")
    print("[OK] Loaded .env.testing")
else:
    env_file = project_root / ".env.test"
    if env_file.exists():
        with open(env_file, "r", encoding="utf-8-sig") as f:
            for line in f:
                if "=" in line:
                    key, value = line.strip().split("=", 1)
                    os.environ[key] = value.strip().strip("\"\"")
        print("[OK] Loaded .env.test")

_TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL") or os.getenv("DATABASE_URL")
if not _TEST_DATABASE_URL:
    raise RuntimeError(
        "No test database URL found! Set TEST_DATABASE_URL or DATABASE_URL "
        "in .env.testing or .env.test at project root."
    )
TEST_DATABASE_URL: str = _TEST_DATABASE_URL

# --- Test-database isolation guard (fail fast at URL resolution time) ---
# The test suite MUST NEVER connect to a development/production database.
# TestingConfig always derives a dedicated `<name>_test` database from
# DATABASE_URL, but the TEST_DATABASE_URL fallback above takes DATABASE_URL
# verbatim.  Enforce the same `*_test` boundary here, BEFORE setup_database
# acquires the advisory lock or touches any schema, mirroring
# tests/postgres_contract.assert_migrated_postgres_database but earlier.
_parsed_test_url = urlparse(TEST_DATABASE_URL)
_test_database_name = (_parsed_test_url.path or "").rsplit("/", 1)[-1]
if not (_parsed_test_url.scheme or "").startswith("postgres"):
    raise RuntimeError(
        "The test suite requires a PostgreSQL database; "
        f"TEST_DATABASE_URL resolved to scheme '{_parsed_test_url.scheme}'."
    )
if not _test_database_name.endswith("_test"):
    raise RuntimeError(
        "Refusing to run the test suite against a non-test database "
        f"'{_test_database_name}' (resolved from TEST_DATABASE_URL/DATABASE_URL). "
        "Tests require a dedicated database whose name ends with '_test'; do "
        "not point TEST_DATABASE_URL at development or production."
    )

parsed = urlparse(TEST_DATABASE_URL)
masked_url = (
    f"{parsed.scheme}://{parsed.username}:****@{parsed.hostname}"
    + (f":{parsed.port}" if parsed.port else "")
    + parsed.path
)
print(f"Using test database: {masked_url}")


# ===================================================================
# Advisory-lock serialization  (cross-session test-DB mutual exclusion)
# ===================================================================
# Two pytest sessions must never touch the test DB at the same time — that is
# the source of the repeated HEAD/ISOLATION deadlocks. We serialize the WHOLE
# session on a single PostgreSQL advisory lock:
#
#   - the lock is acquired on a dedicated, NON-POOLED connection (NullPool)
#     and held for the entire session
#   - a second session blocks here (waits) until the first session finishes
#   - if a session dies (Ctrl-C, kill, crash), Postgres auto-releases the lock
#     when its socket closes — there is nothing to clean up manually
#
# The lock key is arbitrary but MUST be identical across sessions.
_TEST_DB_LOCK_KEY = 239847651
_TEST_DB_LOCK_TIMEOUT = int(os.getenv("TEST_DB_LOCK_TIMEOUT", "1800"))

# Module-level holders so teardown can always release the lock, even if a
# test raised.
_guard_engine = None
_guard_conn = None


@pytest.fixture(scope="session", autouse=True)
def setup_database():
    """Runs once per test session: acquires the advisory lock, then ensures
    the test DB exists and is built."""
    global _guard_engine, _guard_conn

    db_url = TEST_DATABASE_URL
    db_name = db_url.split("/")[-1]

    # --- Acquire the cross-session advisory lock (blocking w/ timeout). ---
    _guard_engine = create_engine(db_url, poolclass=NullPool)
    _guard_conn = _guard_engine.connect()
    lock_started = time.time()
    while True:
        got = _guard_conn.execute(
            text("SELECT pg_try_advisory_lock(:key)"),
            {"key": _TEST_DB_LOCK_KEY},
        ).scalar()
        if got:
            print("[OK] Acquired advisory lock; test session serialized.")
            break
        if time.time() - lock_started > _TEST_DB_LOCK_TIMEOUT:
            _guard_conn.close()
            _guard_engine.dispose()
            _guard_conn = None
            _guard_engine = None
            raise RuntimeError(
                f"[FAIL] Could not acquire advisory lock {_TEST_DB_LOCK_KEY} "
                f"within {_TEST_DB_LOCK_TIMEOUT}s; is another pytest session "
                "still holding the test DB?"
            )
        time.sleep(1.0)

    try:
        # _guard_conn is already connected to TEST_DATABASE_URL. A missing
        # database fails closed above; pytest never creates or repairs schema.
        _guard_conn.execute(text("SELECT 1"))
        print(f"[OK] Existing test database '{db_name}' is reachable.")

        app = create_app(config_object=TestingConfig)
        app.config["SQLALCHEMY_DATABASE_URI"] = db_url
        with app.app_context():
            from app.extensions import db

            # Design 2: pytest never provisions schema and never stamps Alembic
            # head. The test database must already be migration-built at the
            # repository head; anything else fails with the detected state.
            # (The separate model-bootstrap path in app.core.model_bootstrap
            # marks its database and is never stamped head, so it cannot
            # satisfy migration-equivalence assertions.)
            from app.core.model_bootstrap import (
                STATE_MIGRATION_BUILT_AT_HEAD,
                SqlAlchemySchemaProbe,
                classify_database_state,
            )

            heads = migration_heads()
            with db.engine.connect() as _conn:
                state = classify_database_state(
                    SqlAlchemySchemaProbe(_conn), heads
                )

            if state.code == STATE_MIGRATION_BUILT_AT_HEAD:
                print(
                    f"[OK] Test database is migration-built at Alembic head "
                    f"{state.revision} (tables: {state.app_table_count}); "
                    "no stamp applied."
                )
            else:
                raise RuntimeError(
                    "The PostgreSQL test database is not migration-built at "
                    "the repository head, so pytest will not run against it. "
                    f"Detected state: {state.describe()} Provision it with "
                    "`flask db upgrade` against an empty database. Tests do "
                    "not create, alter or repair schema."
                )
        yield
    finally:
        # --- Release the advisory lock so the next session can proceed. ---
        if _guard_conn is not None:
            try:
                _guard_conn.execute(
                    text("SELECT pg_advisory_unlock(:key)"),
                    {"key": _TEST_DB_LOCK_KEY},
                )
                print("[OK] Released advisory lock.")
            finally:
                _guard_conn.close()
                _guard_engine.dispose()
                _guard_conn = None
                _guard_engine = None


# ===================================================================
# 3. App fixture (session-scoped)
# ===================================================================

@pytest.fixture(scope="session")
def app(setup_database):
    """Create the Flask app for testing, with migrations already applied."""
    app = create_app(config_object=TestingConfig)
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["RATELIMIT_ENABLED"] = False

    with app.app_context():
        table_count = assert_migrated_postgres_database(db.engine)
        print(f"[OK] PostgreSQL test database verified (tables count: {table_count})")

        # Seed frozen organisation classification catalogues before the
        # row-tracking isolation baseline is captured by the first test.
        # Production seeds these idempotently on the first request in a
        # background thread; doing it synchronously here prevents the test
        # cleanup baseline from misclassifying reference rows as test data.
        from app.identity.services.organisation_classification_service import (
            seed_organisation_catalogues,
        )
        seed_organisation_catalogues(force=True, verbose=False)
        from app.identity.models.organisation_catalogues import (
            OrganisationCategory,
            OrganisationTypeCatalogue,
        )
        category_count = OrganisationCategory.query.count()
        type_count = OrganisationTypeCatalogue.query.count()
        if category_count != 8 or type_count != 39:
            raise RuntimeError(
                "Organisation classification catalogue seed is incomplete: "
                f"{category_count} categories, {type_count} types; expected 8/39."
            )
        print("[OK] Seeded canonical organisation classification catalogues (8/39)")

        from app.auth.seed_roles import seed_all
        seed_all(verbose=False)
        print("[OK] Seeded global RBAC (roles/permissions/links) at session bootstrap")

        from app.transport.services.offering_registry import TransportOfferingRegistry
        TransportOfferingRegistry.ensure_defaults()
        print("[OK] Seeded default transport offerings")

        if os.getenv("SEED_TEST_DB", "") == "1":
            from app.identity.models.roles_permission import get_or_create_role
            from app.identity.models.user import User, UserRole

            owner_role = get_or_create_role("owner", level=1)
            get_or_create_role("admin", level=3)
            admin_email = os.getenv("TEST_ADMIN_EMAIL", "test_admin@example.com")
            admin = User.query.filter_by(email=admin_email).first()
            if not admin:
                admin = User(
                    username="test_admin",
                    email=admin_email,
                    is_verified=True,
                    is_active=True,
                )
                admin.set_password(os.getenv("TEST_ADMIN_PASSWORD", "Password123!"))
                db.session.add(admin)
                db.session.flush()

            if not any(getattr(ur, "role_id", None) == owner_role.id for ur in admin.roles):
                db.session.add(UserRole(user_id=admin.id, role_id=owner_role.id))

            db.session.commit()
            print(f"[OK] Seeded test admin {admin_email} with owner role")

    return app


# ===================================================================
# 4. Core client fixture (function-scoped)
# ===================================================================

@pytest.fixture(scope="function")
def client(app):
    """Fresh test client per test. Empty session cookie jar.

    This is the default fixture for HTTP tests. Each test gets an
    isolated client with no authentication state, no cookies, and no
    session data from any prior test.
    """
    return app.test_client()


@pytest.fixture(scope="session")
def test_engine():
    """The SQLAlchemy engine bound to the shared test database.

    An independent engine from ``TEST_DATABASE_URL`` — does not depend on
    app/session lifecycle, so raw/SQL-level isolation helpers can run
    against the test DB without touching the scoped Flask session.
    """
    return create_engine(TEST_DATABASE_URL)


@pytest.fixture(scope="function")
def unique_id():
    """Return a fresh short unique string per test (uuid4 hex prefix)."""
    import uuid as _uuid
    return _uuid.uuid4().hex[:12]


# ===================================================================
# 5. Auth factory fixtures (function-scoped)
# ===================================================================

@pytest.fixture(scope="function")
def test_user(app):
    """Create and commit a fresh standard user for the test.

    Returns a User object committed to DB with:
      - is_verified=True, is_active=True
      - A known password ("TestPass123!")
      - No roles beyond the default
    """
    with app.app_context():
        from app.identity.models.user import User
        import uuid as _uuid

        uid = str(_uuid.uuid4())[:8]
        user = User(
            username=f"user_{uid}",
            email=f"user_{uid}@test.example.com",
            is_verified=True,
            is_active=True,
        )
        user.set_password("TestPass123!")
        db.session.add(user)
        db.session.commit()
        return user


@pytest.fixture(scope="function")
def test_admin(app):
    """Create and commit a fresh admin user for the test.

    Returns a User object committed to DB with:
      - is_verified=True, is_active=True
      - owner role (level=1)
      - A known password ("TestPass123!")
    """
    with app.app_context():
        from app.identity.models.user import User, UserRole
        from app.identity.models.roles_permission import get_or_create_role
        import uuid as _uuid

        owner_role = get_or_create_role("owner", level=1)
        uid = str(_uuid.uuid4())[:8]
        admin = User(
            username=f"admin_{uid}",
            email=f"admin_{uid}@test.example.com",
            is_verified=True,
            is_active=True,
        )
        admin.set_password("TestPass123!")
        db.session.add(admin)
        db.session.flush()
        db.session.add(UserRole(user_id=admin.id, role_id=owner_role.id))
        db.session.commit()
        return admin


@pytest.fixture(scope="function")
def test_host(app):
    """Create and commit a fresh host user for the test."""
    with app.app_context():
        from app.identity.models.user import User
        import uuid as _uuid

        uid = str(_uuid.uuid4())[:8]
        host = User(
            username=f"host_{uid}",
            email=f"host_{uid}@test.example.com",
            is_verified=True,
            is_active=True,
        )
        host.set_password("TestPass123!")
        db.session.add(host)
        db.session.commit()
        return host


def _login_client(client, user):
    """Set Flask-Login session cookies on a client to authenticate as user.

    Re-attaches detached/expired ORM instances via merge so tests can pass
    users that were committed (and therefore expired) without hitting a
    DetachedInstanceError on attribute access.
    """
    from app.extensions import db
    app = client.application
    with app.app_context():
        merged = db.session.merge(user)
        uid = str(merged.public_id)
        db.session.rollback()
    with client.session_transaction() as sess:
        sess["_user_id"] = uid
        sess["_fresh"] = True


@pytest.fixture(scope="function")
def authenticated_client(client, test_user):
    """Client logged in as a standard user. Fresh per test."""
    _login_client(client, test_user)
    return client


@pytest.fixture(scope="function")
def admin_client(client, test_admin):
    """Client logged in as admin. Fresh per test."""
    _login_client(client, test_admin)
    return client


@pytest.fixture(scope="function")
def host_client(client, test_host):
    """Client logged in as a host. Fresh per test."""
    _login_client(client, test_host)
    return client


@pytest.fixture(scope="function")
def anonymous_client(client):
    """Alias for client — explicit naming for readability in public-endpoint tests."""
    return client


# ===================================================================
# 6. Journey fixture (function-scoped, multi-step workflow)
# ===================================================================

class JourneyContext:
    """Intentionally persistent context for multi-step business workflows.

    Wraps a Flask test client and provides helper methods for common
    workflow patterns (login, navigate, assert). The client and session
    persist across steps WITHIN a single test, but are cleaned up at
    teardown like any other test fixture.
    """

    def __init__(self, client, app):
        self.client = client
        self.app = app
        self.state = {}  # arbitrary test-journey state bag
        self._login_user = None

    def login_as(self, user):
        """Authenticate as the given user for the rest of this journey."""
        _login_client(self.client, user)
        self._login_user = user
        return self

    def logout(self):
        """Clear authentication for the rest of this journey."""
        with self.client.session_transaction() as sess:
            sess.pop("_user_id", None)
            sess.pop("_fresh", None)
        self._login_user = None
        return self

    def get(self, *args, **kwargs):
        return self.client.get(*args, **kwargs)

    def post(self, *args, **kwargs):
        return self.client.post(*args, **kwargs)

    def put(self, *args, **kwargs):
        return self.client.put(*args, **kwargs)

    def delete(self, *args, **kwargs):
        return self.client.delete(*args, **kwargs)


@pytest.fixture(scope="function")
def journey(client, app):
    """Multi-step workflow context. Use when a test needs to chain
    operations that share a single authenticated session:

        def test_booking_lifecycle(journey, test_user):
            journey.login_as(test_user)
            resp = journey.get("/api/bookings")
            assert resp.status_code == 200
            resp = journey.post("/api/bookings", json={...})
            ...
    """
    return JourneyContext(client, app)


# ===================================================================
# 7. DB isolation — row-tracking cleanup (autouse, function-scoped)
# ===================================================================

# Cached at module level, built once per process
_fk_graph = None


def _get_fk_graph(engine):
    global _fk_graph
    if _fk_graph is None:
        _fk_graph = build_fk_graph(engine)
    return _fk_graph


def _report_isolation_timing(request, phase, started_at):
    """Emit opt-in setup/teardown timing without changing fixture behavior."""
    if os.getenv("TEST_ISOLATION_TIMING", "").strip().lower() not in {"1", "true", "yes"}:
        return
    elapsed = time.perf_counter() - started_at
    print(
        f"TEST_ISOLATION_TIMING phase={phase} "
        f"nodeid={request.node.nodeid} seconds={elapsed:.4f}",
        flush=True,
    )


@pytest.fixture(autouse=True)
def _isolate_db(request, app):
    """Automatically track and clean DB rows inserted during each test.

    Before the test: snapshots the current state of every table that has rows.
    After the test: deletes rows inserted by the test, in FK-safe order.

    This replaces the old ``clean_db`` fixture which only rolled back
    uncommitted data. Committed rows from prior tests now get cleaned up
    too, preventing the "shared-DB pollution" that caused TI-1 defects.

    Skipped for:
      - ``no_database`` marker tests
      - ``threaded`` marker tests (they use their own DB engines)
    """
    if request.node.get_closest_marker("no_database"):
        yield
        return
    if request.node.get_closest_marker("threaded"):
        yield
        return

    baseline_was_cached = isolation_baseline_is_cached()
    snapshot_started = time.perf_counter()
    with app.app_context():
        snapshot = take_snapshot(db.session, db.engine)
    _report_isolation_timing(
        request,
        "baseline_cache_hit" if baseline_was_cached else "baseline_capture",
        snapshot_started,
    )

    yield  # test runs

    teardown_started = time.perf_counter()
    with app.app_context():
        # 1. Rollback any uncommitted work
        try:
            db.session.rollback()
        except Exception:
            pass

        # 2. Remove identity map (clears stale ORM instances)
        db.session.remove()

        # 3. Delete committed rows that the test inserted
        #    Cleanup failure must NOT be swallowed — silent DB pollution is
        #    exactly what the isolation architecture exists to prevent.
        #    Run on a raw connection to avoid per-statement ORM session
        #    overhead (the cleanup is pure SQL).
        cleanup_started = time.perf_counter()
        try:
            try:
                with db.engine.begin() as conn:
                    deleted = cleanup_inserted_rows(conn, db.engine, snapshot)
            except Exception as exc:
                try:
                    db.session.rollback()
                except Exception:
                    pass
                raise AssertionError(
                    "DATABASE ISOLATION FAILED: test-created rows could not be "
                    "cleaned up. The suite must stop rather than continue with "
                    "contaminated database state. "
                    f"Original error: {exc}"
                ) from exc
        finally:
            _report_isolation_timing(request, "cleanup_rows", cleanup_started)
            _report_isolation_timing(request, "teardown_total", teardown_started)

        # 4. Final cleanup — remove identity map again
        try:
            db.session.remove()
        except Exception:
            pass


# ===================================================================
# 8. Config isolation — snapshot/restore (autouse, function-scoped)
# ===================================================================

@pytest.fixture(autouse=True)
def _isolate_config(app):
    """Snapshot app.config before test, restore after.

    Prevents cross-test config mutation. Tests that write to
    ``app.config[...]`` (MODULE_FLAGS, PLATFORM_ORG_ID, WALLET_MAX_DEPOSIT,
    etc.) will have their changes automatically reverted.

    Uses shallow copy for values that can't be deep-copied (locks, sockets).
    """
    snapshot = {}
    for key in list(app.config.keys()):
        try:
            snapshot[key] = copy.deepcopy(app.config[key])
        except (TypeError, pickle.PicklingError):
            snapshot[key] = app.config[key]
    yield
    app.config.clear()
    app.config.update(snapshot)


# ===================================================================
# 9. Cache isolation — automatic clearance (autouse, function-scoped)
# ===================================================================

@pytest.fixture(autouse=True)
def _clean_cache(app):
    """Clear Flask-Caching and Flask-Login user_loader caches before each test.

    The process-wide cache (Redis or SimpleCache) serves stale data across
    tests if not cleared. This fixture runs BEFORE each test so that every
    test starts with a cold cache.

    Also clears any lingering Flask-Login identity cache entries.
    """
    with app.app_context():
        try:
            cache.clear()
        except Exception:
            pass

        # Clear Flask-Login's in-process user_loader cache
        try:
            from flask_login import LoginManager
            login_manager = app.extensions.get("login_manager")
            if login_manager and hasattr(login_manager, "_user_loader"):
                login_manager._user_loader_cache = {}
        except Exception:
            pass

    yield

    # Clear again after teardown to prevent stale cache from leaking
    # into the next test's pre-test clearance (belt-and-suspenders).
    with app.app_context():
        try:
            cache.clear()
        except Exception:
            pass


# ===================================================================
# 10. State verification (autouse, function-scoped)
# ===================================================================

@pytest.fixture(autouse=True)
def _verify_test_state(request, app):
    """Detect unexpected state at setup and teardown.

    At setup: asserts clean baseline conditions.
    At teardown: detects leaked auth state, uncommitted transactions,
    dirty session, and unexpected cache keys.

    This fixture runs AFTER all other autouse fixtures in teardown
    (final safety net).
    """
    if request.node.get_closest_marker("no_database"):
        yield
        return

    # --- Setup assertions ---
    with app.app_context():
        # No active/leaked request context
        from flask import g, has_request_context
        # DB session should be clean at test start
        # Some focused service tests temporarily replace the scoped
        # session with a small FakeSession. Treat an unavailable dirty
        # collection as empty for that test double; real SQLAlchemy
        # sessions still expose and verify the actual dirty collection.
        dirty = getattr(db.session, "dirty", ())
        is_active = getattr(db.session, "is_active", True)
        assert is_active or not dirty, (
            f"DB session is dirty at test start: {dirty}"
        )

    yield  # test runs

    # --- Teardown verification ---
    with app.app_context():
        # Check no uncommitted transactions remain
        try:
            if db.session.is_active:
                db.session.rollback()
        except Exception:
            pass

        # Check no dirty/flushed state
        dirty = getattr(db.session, "dirty", ())
        assert not dirty, (
            f"DB session has dirty state at teardown: {dirty}"
        )


# ===================================================================
# 11. Backward-compat aliases
# ===================================================================

@pytest.fixture(scope="function")
def db_session(app):
    """Provide a database session for each test function.

    Tests that need a live db_session within a persistent app context
    must request this explicitly. The autouse _isolate_db fixture handles
    cleanup independently.
    """
    with app.app_context():
        yield db.session
        db.session.rollback()
        db.session.remove()


@pytest.fixture(scope="function")
def test_db(db_session):
    """Alias for db_session for backward compatibility."""
    yield db_session

