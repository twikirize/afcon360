# app/auth/post_install_seed.py
"""
Post-install seed operations.

Run once after fresh install or migration upgrade:
    flask seed-post-install

Idempotent: safe to re-run. Uses same get_or_create / ON CONFLICT patterns
as the auto-seed fallback in __init__.py.
"""
from __future__ import annotations

import logging
from typing import List, Tuple

from app.extensions import db
from sqlalchemy import text

log = logging.getLogger(__name__)


# ============================================================================
# SEED DEFINITIONS
# ============================================================================

SYSTEM_CONFIG_DEFAULTS: List[Tuple[str, str, str]] = [
    ('accommodation_module_enabled', 'true', 'Enable accommodation module'),
    ('accommodation_max_photos', '10', 'Maximum photos per property'),
    ('accommodation_commission_rate', '10.0', 'Platform commission percentage'),
    ('accommodation_booking_hold_minutes', '15', 'Minutes to hold booking without payment'),
    ('accommodation_max_guests', '10', 'Maximum guests per property'),
    ('accommodation_enable_instant_book', 'false', 'Enable instant booking by default'),
    ('accommodation_default_cancellation_policy', 'moderate', 'Default cancellation policy'),
    ('accommodation_require_guest_verification', 'true', 'Require guest verification before booking'),
    ('accommodation_max_bookings_per_user', '5', 'Maximum active bookings per user'),
]

BUILTIN_PAYMENT_TIMINGS = {
    'wallet': ['pay_now', 'deposit', 'pay_on_completion'],
    'cash': ['pay_on_arrival', 'pay_on_completion'],
}


# ============================================================================
# SEED FUNCTIONS
# ============================================================================

def seed_system_configs(*, verbose: bool = True) -> int:
    """Seed system configuration defaults. Returns count of rows affected."""
    created = 0
    for key, value, description in SYSTEM_CONFIG_DEFAULTS:
        result = db.session.execute(text("""
            INSERT INTO system_configs (
                key, value, description, is_deleted, updated_at, created_at
            )
            VALUES (:key, :value, :description, FALSE, NOW(), NOW())
            ON CONFLICT (key) DO UPDATE
                SET value = EXCLUDED.value, updated_at = NOW()
            RETURNING key
        """), {'key': key, 'value': value, 'description': description})
        if result.fetchone():
            created += 1
    db.session.commit()
    if verbose:
        log.info("System configs seeded: %d rows", created)
    return created


def seed_payment_methods(*, verbose: bool = True) -> int:
    """Seed wallet payment method configurations."""
    from app.wallet import PaymentMethodConfig
    PaymentMethodConfig.initialize_defaults()
    repaired = 0
    for method_id, timings in BUILTIN_PAYMENT_TIMINGS.items():
        method = PaymentMethodConfig.query.filter_by(method_id=method_id).first()
        if method:
            current_timings = [
                str(timing).strip().lower()
                for timing in (method.allowed_timings or [])
            ]
            updated_timings = list(current_timings)
            for timing in timings:
                if timing not in updated_timings:
                    updated_timings.append(timing)
            if updated_timings != current_timings:
                method.allowed_timings = updated_timings
                repaired += 1
    db.session.commit()
    if verbose:
        log.info("Payment methods seeded: %d repaired", repaired)
    return repaired


def seed_accommodation_catalogs(*, verbose: bool = True) -> int:
    """Seed accommodation catalog lookup tables."""
    from app.accommodation.catalog_data import (
        PROPERTY_TYPE_CATALOG,
        LISTING_TYPE_LABELS,
        CANCELLATION_POLICY_TIERS,
        CANCELLATION_POLICY_TYPES,
        CANCELLATION_PHASES,
        NO_SHOW_CHARGE_TYPES,
        BOOKING_MODES,
        CURRENCIES,
    )
    from app.accommodation.models.catalog import (
        AccommodationPropertyTypeConfig,
        AccommodationListingTypeConfig,
        AccommodationPolicyTier,
        AccommodationBookingMode,
        AccommodationCurrency,
        PropertyTypeHostType,
        PropertyTypeListingType,
        AccommodationCancellationPolicyTypeConfig,
        AccommodationCancellationPhaseConfig,
        AccommodationNoShowChargeTypeConfig,
    )

    def _upsert(model, code_col, code, **fields):
        row = db.session.query(model).filter(code_col == code).first()
        if row:
            changed = False
            for k, v in fields.items():
                if getattr(row, k) != v:
                    setattr(row, k, v)
                    changed = True
            if changed:
                db.session.add(row)
            return row
        row = model(code=code, **fields)
        db.session.add(row)
        return row

    def _upsert_junction(model, col1, col2, val1, val2, **fields):
        row = db.session.query(model).filter(
            getattr(model, col1) == val1,
            getattr(model, col2) == val2,
        ).first()
        if row:
            changed = False
            for k, v in fields.items():
                if getattr(row, k) != v:
                    setattr(row, k, v)
                    changed = True
            if changed:
                db.session.add(row)
            return row
        row = model(**{col1: val1, col2: val2, **fields})
        db.session.add(row)
        return row

    count = 0

    # listing types FIRST (referenced by property type junctions)
    for sort_order, (code, label) in enumerate(LISTING_TYPE_LABELS.items()):
        _upsert(
            AccommodationListingTypeConfig,
            AccommodationListingTypeConfig.code,
            code,
            label=label,
            sort_order=sort_order,
            is_active=True,
        )
        count += 1

    # property types
    for sort_order, (code, meta) in enumerate(PROPERTY_TYPE_CATALOG.items()):
        _upsert(
            AccommodationPropertyTypeConfig,
            AccommodationPropertyTypeConfig.code,
            code,
            label=meta["label"],
            commercial=meta["commercial"],
            sort_order=sort_order,
            is_active=True,
        )
        count += 1
        for ht in meta["host_types"]:
            _upsert_junction(
                PropertyTypeHostType,
                "property_type_code",
                "host_type",
                code,
                ht,
                is_deleted=False,
            )
        for lt in meta["listing_types"]:
            _upsert_junction(
                PropertyTypeListingType,
                "property_type_code",
                "listing_type_code",
                code,
                lt,
                is_deleted=False,
            )

    # cancellation policy tiers
    for sort_order, tier in enumerate(CANCELLATION_POLICY_TIERS):
        _upsert(
            AccommodationPolicyTier,
            AccommodationPolicyTier.code,
            tier["code"],
            label=tier["label"],
            description=tier["description"],
            icon=tier["icon"],
            sort_order=sort_order,
            is_active=True,
        )
        count += 1

    # advanced cancellation policy types
    for sort_order, pt in enumerate(CANCELLATION_POLICY_TYPES):
        _upsert(
            AccommodationCancellationPolicyTypeConfig,
            AccommodationCancellationPolicyTypeConfig.code,
            pt["code"],
            label=pt["label"],
            description=pt["description"],
            pre_checkin_days=pt["pre_checkin_days"],
            pre_checkin_refund_pct=pt["pre_checkin_refund_pct"],
            mid_stay_refund_pct=pt["mid_stay_refund_pct"],
            no_show_penalty=pt["no_show_penalty"],
            sort_order=sort_order,
            is_active=True,
        )
        count += 1

    # cancellation phases
    for sort_order, phase in enumerate(CANCELLATION_PHASES):
        _upsert(
            AccommodationCancellationPhaseConfig,
            AccommodationCancellationPhaseConfig.code,
            phase["code"],
            label=phase["label"],
            description=phase["description"],
            sort_order=sort_order,
            is_active=True,
        )
        count += 1

    # no-show charge types
    for sort_order, ns in enumerate(NO_SHOW_CHARGE_TYPES):
        _upsert(
            AccommodationNoShowChargeTypeConfig,
            AccommodationNoShowChargeTypeConfig.code,
            ns["code"],
            label=ns["label"],
            description=ns["description"],
            sort_order=sort_order,
            is_active=True,
        )
        count += 1

    # booking modes
    for sort_order, mode in enumerate(BOOKING_MODES):
        _upsert(
            AccommodationBookingMode,
            AccommodationBookingMode.code,
            mode["code"],
            label=mode["label"],
            is_default=mode["is_default"],
            sort_order=sort_order,
            is_active=True,
        )
        count += 1

    # currencies
    for sort_order, cur in enumerate(CURRENCIES):
        _upsert(
            AccommodationCurrency,
            AccommodationCurrency.code,
            cur["code"],
            name=cur["name"],
            symbol=cur["symbol"],
            sort_order=sort_order,
            is_active=True,
        )
        count += 1

    db.session.commit()
    if verbose:
        log.info("Accommodation catalogs seeded: %d rows", count)
    return count


def seed_organisation_catalogues(*, verbose: bool = True) -> bool:
    """Seed organisation classification catalogues."""
    from app.identity.services.organisation_classification_service import (
        seed_organisation_catalogues,
    )
    result = seed_organisation_catalogues(force=False, verbose=verbose)
    if verbose:
        log.info("Organisation catalogues seeded: %s", result)
    return result


def seed_roles_permissions(*, verbose: bool = True) -> None:
    """Seed all roles, permissions, and links."""
    from app.auth.seed_roles import seed_all
    seed_all(verbose=verbose)


# ============================================================================
# MASTER POST-INSTALL SEED
# ============================================================================

def seed_post_install(*, verbose: bool = True) -> None:
    """
    Run all post-install seeds in dependency order.

    Order matters:
    1. Roles/permissions (referenced by other seeds)
    2. Organisation catalogues (referenced by org onboarding)
    3. System configs (referenced by app code)
    4. Payment methods (referenced by wallet)
    5. Accommodation catalogs (referenced by accommodation module)
    """
    log.info("=== Starting post-install seed ===")

    seed_roles_permissions(verbose=verbose)
    seed_organisation_catalogues(verbose=verbose)
    seed_system_configs(verbose=verbose)
    seed_payment_methods(verbose=verbose)
    seed_accommodation_catalogs(verbose=verbose)

    log.info("=== Post-install seed complete ===")


# ============================================================================
# CLI REGISTRATION
# ============================================================================

def register_post_install_commands(app) -> None:
    """Register flask seed-post-install command."""

    @app.cli.command("seed-post-install")
    def _seed_post_install():
        """Run all post-install seeds (idempotent)."""
        with app.app_context():
            seed_post_install(verbose=True)

    @app.cli.command("seed-system-configs")
    def _seed_system_configs():
        """Seed system configs only."""
        with app.app_context():
            seed_system_configs(verbose=True)

    @app.cli.command("seed-payment-methods")
    def _seed_payment_methods():
        """Seed payment methods only."""
        with app.app_context():
            seed_payment_methods(verbose=True)

    @app.cli.command("seed-accommodation-catalogs")
    def _seed_accommodation_catalogs():
        """Seed accommodation catalogs only."""
        with app.app_context():
            seed_accommodation_catalogs(verbose=True)

    @app.cli.command("seed-organisation-catalogues")
    def _seed_organisation_catalogues():
        """Seed organisation catalogues only."""
        with app.app_context():
            seed_organisation_catalogues(verbose=True)