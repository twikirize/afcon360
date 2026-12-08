"""Phase D3-A — Canonical Transport Admin foundation (Overview).

Contract under test
-------------------
``GET /admin/transport-admin`` is the canonical Platform Transport Admin entry
(D2 §15.2 / §15.3). It must:

- render **200** for any actor holding ``transport.view`` (``transport_admin``
  role, plus the preserved ``admin``/``owner`` broader authority);
- deny ordinary users;
- feed the Overview **exclusively** from the existing
  ``DashboardService.get_admin_dashboard_context()`` (no business logic in the
  route, no dependency on the non-canonical dynamic ``TransportPermission``
  table);
- never self-redirect (legacy ``/transport/admin/dashboard`` loop defect);
- leave the Driver Workspace and Organisation Transport scopes untouched;
- ship the ``datetimeformat`` template filter (D2 §15.12, D3-A prerequisite)
  so Transport templates stop failing to compile.
"""
import inspect
import uuid

import pytest

from app.extensions import db

TRANSPORT_ADMIN = "transport_admin"
ENTRY = "/admin/transport-admin"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_user(tag, role_names=()):
    """Create a committed user holding the named global roles."""
    from app.identity.models.roles_permission import Role
    from app.identity.models.user import User, UserRole

    uid = uuid.uuid4().hex[:8]
    user = User(
        public_id=str(uuid.uuid4()),
        username=f"ca_{tag}_{uid}",
        email=f"ca_{tag}_{uid}@example.com",
        is_verified=True,
        is_active=True,
        email_verified=True,
    )
    user.set_password("Password123!")
    db.session.add(user)
    db.session.flush()

    for name in role_names:
        role = Role.query.filter_by(name=name, scope="global").first()
        assert role is not None, f"global role {name!r} must be seeded"
        db.session.add(UserRole(user_id=user.id, role_id=role.id))

    db.session.commit()
    return user.public_id


def _make_driver(app, tag):
    """Create a user with a live PENDING DriverProfile (driver workspace)."""
    from app.identity.models.roles_permission import Role
    from app.identity.models.user import User, UserRole
    from app.transport.models import (
        ComplianceStatus,
        DriverProfile,
        VerificationTier,
    )

    uid = uuid.uuid4().hex[:8]
    user = User(
        public_id=str(uuid.uuid4()),
        username=f"cadrv_{tag}_{uid}",
        email=f"cadrv_{tag}_{uid}@example.com",
        is_verified=True,
        is_active=True,
        email_verified=True,
    )
    user.set_password("Password123!")
    db.session.add(user)
    db.session.flush()

    user_role = Role.query.filter_by(name="user", scope="global").first()
    if user_role is not None:
        db.session.add(UserRole(user_id=user.id, role_id=user_role.id))

    db.session.add(
        DriverProfile(
            user_id=user.id,
            driver_code=f"CA-{uid[:6].upper()}",
            verification_tier=VerificationTier.PENDING,
            compliance_status=ComplianceStatus.PENDING_REVIEW,
            is_active=True,
            is_online=False,
            is_available=False,
            max_passenger_capacity=4,
            vehicle_classes=["comfort"],
        )
    )
    db.session.commit()

    driver = DriverProfile.query.filter_by(user_id=user.id, is_deleted=False).first()
    assert driver is not None, "DriverProfile must exist"
    return user.public_id, driver.driver_code


def _login(client, public_id, *, context_type=None, context_role=None):
    with client.session_transaction() as sess:
        sess["_user_id"] = public_id
        sess["_fresh"] = True
        if context_type:
            sess["active_context_type"] = context_type
            sess["active_context_id"] = public_id
            sess["active_role"] = context_role


def _platform_login(client, public_id, role):
    _login(client, public_id, context_type="platform", context_role=role)


def _clear_cache():
    try:
        from app.extensions import cache

        cache.clear()
    except Exception:
        pass


def _get(client, url):
    _clear_cache()
    return client.get(url)


def _assert_denied(resp):
    """Denial = hard 403 OR redirect to ``/`` — never a login bounce."""
    if resp.status_code == 403:
        return
    assert resp.status_code == 302, (resp.status_code, resp.headers.get("Location"))
    location = resp.headers.get("Location", "")
    assert "login" not in location, location
    assert location.rstrip("/") in ("", "http:", "https:"), location


# ---------------------------------------------------------------------------
# A. Canonical entry renders for transport_admin and platform admins
# ---------------------------------------------------------------------------

class TestCanonicalEntryRenders:
    def test_transport_admin_gets_200_canonical_overview(self, app, client):
        with app.app_context():
            public_id = _make_user("ta", [TRANSPORT_ADMIN])
        _platform_login(client, public_id, TRANSPORT_ADMIN)

        resp = _get(client, ENTRY)
        assert resp.status_code == 200, resp.status_code
        body = resp.get_data(as_text=True)
        assert "Transport Admin" in body
        assert "Overview" in body
        assert "Total Bookings" in body
        assert "Active Drivers" in body
        assert "Available Vehicles" in body
        assert "Today's Completed Revenue" in body
        assert "Recent Activity" in body
        assert "Requests Matching" in body
        assert "Searches Without Driver (24h)" in body
        assert "Completed — Payment Pending" in body
        assert "Pending Payment Records" in body

    def test_legacy_admin_payment_endpoint_cannot_falsely_capture_a_trip(self, app, client):
        from datetime import datetime, timezone
        from app.identity.models.user import User
        from app.transport.models import (
            Booking, BookingPayment, BookingStatus, Currency, PaymentStatus, ProviderType, ServiceType,
        )

        with app.app_context():
            public_id = _make_user("ta_capture_guard", ["admin"])
            actor = User.query.filter_by(public_id=public_id).one()
            booking = Booking(
                user_id=actor.id,
                provider_type=ProviderType.INDIVIDUAL_DRIVER,
                service_type=ServiceType.ON_DEMAND,
                pickup_location={"address": "Kampala pickup"},
                dropoff_location={"address": "Kampala destination"},
                pickup_time=datetime.now(timezone.utc),
                passenger_count=1,
                base_price=25,
                subtotal=25,
                total_amount=25,
                final_price=25,
                currency=Currency.USD,
                payment_method="cash",
                payment_status=PaymentStatus.PENDING,
                status=BookingStatus.COMPLETED,
                completed_at=datetime.now(timezone.utc),
            )
            db.session.add(booking)
            db.session.commit()
            booking_id = booking.id

        _platform_login(client, public_id, "admin")
        response = client.post(
            f"/api/transport/bookings/{booking_id}/payments",
            json={
                "amount": "25.00",
                "currency": "USD",
                "payment_method": "cash",
                "payment_status": "captured",
            },
        )
        assert response.status_code == 409, response.get_data(as_text=True)
        assert response.get_json()["code"] == "verified_settlement_required"

        with app.app_context():
            booking = db.session.get(Booking, booking_id)
            assert booking.payment_status == PaymentStatus.PENDING
            assert BookingPayment.query.filter_by(booking_id=booking_id).count() == 0

    def test_operations_queues_render_and_keep_booking_ids_private(self, app, client):
        with app.app_context():
            public_id = _make_user("ta_ops", [TRANSPORT_ADMIN])
        _platform_login(client, public_id, TRANSPORT_ADMIN)

        response = _get(client, "/admin/transport-admin/operations")
        assert response.status_code == 200, response.get_data(as_text=True)
        body = response.get_data(as_text=True)
        assert "Transport Operations" in body
        assert "Requests matching a driver" in body
        assert "Unsuccessful searches" in body
        assert "Completed trips still unpaid" in body
        assert "Pending payment records" in body
        assert "internal booking id" not in body.lower()

    def test_canonical_entry_never_self_redirects(self, app, client):
        with app.app_context():
            public_id = _make_user("ta_loop", [TRANSPORT_ADMIN])
        _platform_login(client, public_id, TRANSPORT_ADMIN)

        resp = _get(client, ENTRY)
        # Legacy self-redirect defect must never return a redirect to the same URL.
        assert resp.status_code != 302, resp.headers.get("Location")
        assert resp.headers.get("Location", "").rstrip("/") != ENTRY.rstrip("/")

    def test_canonical_shell_has_no_legacy_dead_links(self, app, client):
        """D3-A §8 — the canonical shell must not link to non-implemented legacy
        endpoints (the broken ``/transport/admin/*`` family)."""
        with app.app_context():
            public_id = _make_user("ta_links", [TRANSPORT_ADMIN])
        _platform_login(client, public_id, TRANSPORT_ADMIN)

        body = _get(client, ENTRY).get_data(as_text=True)
        assert 'href="/transport/admin' not in body
        assert "transport_admin.admin_dashboard" not in body

    def test_platform_admin_preserved(self, app, client):
        with app.app_context():
            public_id = _make_user("adm", ["admin"])
        _platform_login(client, public_id, "admin")
        assert _get(client, ENTRY).status_code == 200

    def test_owner_preserved(self, app, client):
        with app.app_context():
            public_id = _make_user("own", ["owner"])
        _platform_login(client, public_id, "owner")
        assert _get(client, ENTRY).status_code == 200


# ---------------------------------------------------------------------------
# B. Denials
# ---------------------------------------------------------------------------

class TestDenials:
    def test_ordinary_user_denied(self, app, client):
        with app.app_context():
            public_id = _make_user("plain", ["user"])
        _platform_login(client, public_id, "user")
        _assert_denied(_get(client, ENTRY))

    def test_driver_denied(self, app, client):
        with app.app_context():
            public_id, driver_code = _make_driver(app, "deny")
        _login(client, public_id, context_type="driver", context_role="driver")
        with client.session_transaction() as sess:
            sess["active_context_id"] = driver_code
        _assert_denied(_get(client, ENTRY))


# ---------------------------------------------------------------------------
# C. Driver workspace separation
# ---------------------------------------------------------------------------

class TestDriverWorkspaceSeparation:
    def test_driver_workspace_unchanged(self, app, client):
        with app.app_context():
            public_id, driver_code = _make_driver(app, "ws")
        _login(client, public_id, context_type="driver", context_role="driver")
        with client.session_transaction() as sess:
            sess["active_context_id"] = driver_code

        resp = _get(client, "/transport/driver-dashboard")
        assert resp.status_code == 200, resp.status_code


# ---------------------------------------------------------------------------
# E. Vehicle-verification toggle redirect safety
# ---------------------------------------------------------------------------

class TestVehicleVerificationToggleRedirect:
    def test_external_referrer_is_ignored(self, app, client, monkeypatch):
        """The toggle must never send admins to a user-supplied external URL."""
        with app.app_context():
            public_id = _make_user("toggle_redirect", ["admin"])
        _platform_login(client, public_id, "admin")

        import app.transport.models as transport_models
        monkeypatch.setattr(transport_models, "init_transport_settings", lambda: None)
        monkeypatch.setattr(transport_models, "get_setting", lambda *args, **kwargs: False)
        monkeypatch.setattr(transport_models, "update_setting", lambda *args, **kwargs: True)

        response = client.post(
            "/admin/transport-admin/settings/vehicle-verification",
            headers={"Referer": "https://attacker.example/redirect"},
        )
        assert response.status_code == 302, response.get_data(as_text=True)
        from urllib.parse import urlsplit
        assert urlsplit(response.headers["Location"]).path == "/admin/transport-admin/settings"


# ---------------------------------------------------------------------------
# D. Overview data source — DashboardService only
# ---------------------------------------------------------------------------

class TestOverviewDataSource:
    def test_route_does_not_depend_on_transport_permissions_table(self, app):
        """The canonical Overview must not import or read
        ``app.core.transport_permissions`` (non-canonical; absent from the test
        DB bootstrap — D2 §15.12 PHASE-D2-4)."""
        from app.admin.route_modules.transport_admin import transport_admin_dashboard

        unwrapped = inspect.unwrap(transport_admin_dashboard)
        with open(unwrapped.__code__.co_filename, encoding="utf-8") as fh:
            text = fh.read()
        assert "transport_permissions import" not in text
        assert "TransportPermission" not in text

    def test_datetimeformat_filter_registered_and_safe(self, app):
        fil = app.jinja_env.filters.get("datetimeformat")
        assert fil is not None, "datetimeformat template filter must be registered"
        from datetime import datetime, timezone

        rendered = fil(datetime(2026, 9, 18, 7, 30, tzinfo=timezone.utc))
        assert isinstance(rendered, str) and "2026" in rendered
        assert fil(None) == ""

    def test_datetimeformat_filter_parses_iso_strings(self, app):
        """SMALL-01 (J1): ISO-8601 strings (service-dict shape) render in
        the same human-readable convention as datetimes; garbage passes
        through unchanged."""
        fil = app.jinja_env.filters.get("datetimeformat")
        assert fil is not None
        assert fil("2026-09-28T09:20:00+00:00") == "28 Sep 2026, 09:20"
        assert fil("not-a-date") == "not-a-date"
        assert fil("") == ""

    def test_service_module_enabled_key_must_not_shadow_template_helper(self, app):
        """DashboardService returns a ``module_enabled`` boolean (service
        contract). The canonical route must strip it before render so the
        global ``module_enabled()`` helper used by ``base.html`` stays
        callable — otherwise ``{% if module_enabled('wallet') %}`` fails with
        "'bool' object is not callable"."""
        from app.transport.services.dashboard_service import get_dashboard_service

        with app.app_context():
            context = get_dashboard_service().get_admin_dashboard_context()
            assert isinstance(context.get("module_enabled"), bool)
        assert not isinstance(app.jinja_env.globals.get("module_enabled"), bool)

        import inspect
        from app.admin.route_modules.transport_admin import transport_admin_dashboard

        unwrapped = inspect.unwrap(transport_admin_dashboard)
        with open(unwrapped.__code__.co_filename, encoding="utf-8") as fh:
            text = fh.read()
        assert 'context.pop("module_enabled", None)' in text