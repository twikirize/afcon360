# app/transport/services/provider_service.py
"""
AFCON360 Transport Module - Provider Service with Identity Verification
Single source of truth for identity management
"""

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Dict, List, Optional, Any, Tuple
import hashlib
import secrets
import json
import uuid
import logging
from functools import wraps
from flask import current_app, request
from sqlalchemy import or_, and_, func, case, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import joinedload, load_only

from app.extensions import db, redis_client, cache
from app.admin.models import ContentFlag
from app.transport.models import (
    DriverProfile, OrganisationTransportProfile, Vehicle, ScheduledRoute,
    VerificationTier, ComplianceStatus, TransportSetting, Booking, BookingStatus,
    Rating, organisation_drivers, VehicleClass, ProviderType, ServiceType,
    DriverVehicleHistory,
)
from app.identity.models.user import User
from app.utils.enums import VerificationTier as CentralVerificationTier
from app.transport.services.settings_service import (
    SettingsService, feature_enabled, development_only
)
from app.utils.exceptions import (
    ValidationError, NotFoundError, PermissionError,
    RateLimitError, ServiceUnavailableError, ConflictError
)

from app.utils.security import (
    sanitize_input, encrypt_field, decrypt_field,
    generate_secure_token, verify_permission, require_permission
)

from app.utils.validators import (
    validate_driver_registration, validate_vehicle_registration,
    validate_organisation_transport, validate_booking_request,
    validate_payment, validate_rating,
)

from app.utils.monitoring import (
    monitor_endpoint, record_metric, start_span,
    track_operation, with_circuit_breaker
)
from app.utils.caching import (
    cached_query, invalidate_cache_pattern,
    with_cache_lock, cache_invalidate_on_change
)
from app.utils.rate_limiting import rate_limit
from app.utils.idempotency import idempotent_request
from app.utils.audit import audit_log
from contextlib import contextmanager

# Create module-level logger
logger = logging.getLogger(__name__)


@contextmanager
def _redis_lock(key: str, ttl: int = 10):
    """Best-effort Redis distributed lock as a context manager.

    SUPPLY-00: ``with_cache_lock`` in app.utils.caching is a decorator
    factory, not a context manager, so ``with with_cache_lock(...)`` raised
    TypeError before any registration logic ran. This helper provides the
    intended check-then-insert serialization with identical best-effort
    semantics (proceed on lock failure; the DB unique constraint on
    ``driver_profiles.user_id`` remains authoritative).
    """
    acquired = False
    try:
        from app.extensions import redis_client
        lock_client = getattr(redis_client, "optional_cache_client", redis_client)
        acquired = bool(
            lock_client is not None
            and lock_client.set(key, "1", nx=True, ex=ttl)
        )
    except Exception:
        acquired = False
    try:
        yield acquired
    finally:
        if acquired:
            try:
                from app.extensions import redis_client
                lock_client = getattr(redis_client, "optional_cache_client", redis_client)
                if lock_client is not None:
                    lock_client.delete(key)
            except Exception:
                pass


def _assert_no_open_flags(entity_type: str, entity_id: int):
    """Raise ValueError if the entity has any unresolved ContentFlag records."""
    count = ContentFlag.query.filter_by(
        entity_type=entity_type,
        entity_id=entity_id,
        status="open",
    ).count()
    if count:
        raise ValueError(
            f"Cannot activate {entity_type} {entity_id}: open flags must be resolved first."
        )


class ProviderService:
    """Service for managing transport providers with identity-first approach"""

    CACHE_PREFIX = "transport:provider"
    DRIVER_CACHE_TTL = 300
    VEHICLE_CACHE_TTL = 600

    def __init__(self):
        """Initialize provider service"""
        self.cache_prefix = self.CACHE_PREFIX
        self.driver_cache_ttl = self.DRIVER_CACHE_TTL
        self.vehicle_cache_ttl = self.VEHICLE_CACHE_TTL
        logger.debug("ProviderService initialized")

    # ===========================================================================
    # IDENTITY VERIFICATION METHODS
    # ===========================================================================

    def get_user_identity(self, user_id: int) -> Dict[str, Any]:
        """Read transport eligibility facts from the canonical account, profile and KYC authorities.

        There is no app.identity.services.identity_service module in this
        repository. Never fabricate verified identity data when an adapter is
        missing: driver onboarding must use persisted account state.
        """
        try:
            from datetime import date
            from app.profile.services.canonical_identity import get_canonical_identity

            user = db.session.get(User, user_id)
            if not user or getattr(user, "is_deleted", False):
                raise NotFoundError(
                    message="User identity not found",
                    resource_type="user",
                    resource_id=user_id,
                    code="IDENTITY_NOT_FOUND",
                )

            canonical = get_canonical_identity(user)
            dob = getattr(canonical, "date_of_birth", None)
            if isinstance(dob, str):
                try:
                    dob = date.fromisoformat(dob)
                except ValueError:
                    dob = None
            age = None
            if dob is not None and hasattr(dob, "year"):
                today = datetime.now(timezone.utc).date()
                age = today.year - dob.year - (
                    (today.month, today.day) < (dob.month, dob.day)
                )

            decisions = getattr(canonical, "kyc_decisions", {}) or {}
            kyc_status = decisions.get("verification_status", "pending")
            kyc_tier = int(getattr(canonical, "kyc_tier", 0) or 0)
            raw_profile_status = getattr(canonical, "verification_status", "pending")
            profile_status = str(
                getattr(raw_profile_status, "value", raw_profile_status) or "pending"
            ).lower()

            return {
                "user_id": user_id,
                # A separately verified canonical profile or verified Tier-2
                # KYC satisfies the identity check. Profile completion alone
                # does not; the Tier-2 Go-Live capability is still enforced
                # independently by can_go_live().
                "identity_verified": profile_status == "verified" or kyc_tier >= 2,
                "email_verified": bool(getattr(user, "email_verified", False) or getattr(user, "is_verified", False)),
                "phone_verified": bool(getattr(user, "phone_verified", False)),
                "kyc_status": kyc_status,
                "age": age,
                # No authoritative criminal-screening provider exists in this
                # repository. None means UNKNOWN and is handled fail-closed if
                # the screening feature is enabled.
                "has_criminal_record": None,
                "account_status": (
                    "active"
                    if bool(getattr(user, "is_active", False))
                    and not bool(getattr(user, "is_deleted", False))
                    else "inactive"
                ),
                "profile": {
                    "name": getattr(canonical, "full_name", None),
                    "email": getattr(canonical, "email", None) or user.email,
                    "phone": getattr(canonical, "phone", None) or user.phone,
                    "birth_year": getattr(dob, "year", None),
                },
            }

        except NotFoundError:
            raise
        except Exception as e:
            logger.error("Error reading canonical user identity for user_id=%s: %s", user_id, e, exc_info=True)
            raise ServiceUnavailableError(
                message="Canonical identity data is unavailable",
                code="IDENTITY_SERVICE_UNAVAILABLE",
            )

    def validate_driver_eligibility(self, user_id: int) -> Dict[str, Any]:
        """
        Validate if user is eligible to register as driver
        """
        # Get identity from single source of truth
        identity = self.get_user_identity(user_id)

        # Check identity verification
        if not identity['identity_verified']:
            raise ValidationError(
                message="Identity not verified",
                details={'identity_verified': False},
                code="IDENTITY_NOT_VERIFIED"
            )

        # Check email verification
        if not identity['email_verified']:
            raise ValidationError(
                message="Email not verified",
                details={'email_verified': False},
                code="EMAIL_NOT_VERIFIED"
            )

        # Check phone verification (if required)
        if SettingsService.is_feature_enabled('require_phone_verification') and not identity['phone_verified']:
            raise ValidationError(
                message="Phone not verified",
                details={'phone_verified': False},
                code="PHONE_NOT_VERIFIED"
            )

        # Age is a driver safety/eligibility requirement. Missing DOB must
        # not bypass it; collect the missing fact in the canonical profile.
        min_driver_age = int(SettingsService.get_setting('min_driver_age', 21))
        age = identity.get("age")
        if age is None:
            raise ValidationError(
                message="Date of birth is required to confirm driver age eligibility",
                details={"age": None, "minimum_age": min_driver_age},
                code="AGE_NOT_AVAILABLE",
            )
        if age < min_driver_age:
            raise ValidationError(
                message=f"Must be at least {min_driver_age} years old",
                details={"age": age, "minimum_age": min_driver_age},
                code="AGE_REQUIREMENT_NOT_MET",
            )

        # Criminal screening must never assume a clean result. No screening
        # provider is currently integrated, so an enabled check with no
        # authoritative result fails closed rather than defaulting to False.
        if SettingsService.is_feature_enabled('check_criminal_record'):
            criminal_result = identity.get('has_criminal_record')
            if criminal_result is None:
                raise ServiceUnavailableError(
                    message="Criminal-record screening is enabled but no authoritative screening result is available.",
                    code="CRIMINAL_SCREENING_UNAVAILABLE",
                )
            if criminal_result:
                raise ValidationError(
                    message="Cannot register due to criminal record",
                    details={'has_criminal_record': True},
                    code="CRIMINAL_RECORD_FOUND"
                )

        # Check account status
        if identity.get('account_status') != 'active':
            raise ValidationError(
                message="Account is not active",
                details={'account_status': identity.get('account_status')},
                code="ACCOUNT_NOT_ACTIVE"
            )

        return {
            'eligible': True,
            'identity': identity
        }

    def get_organisation_identity(self, organisation_id: int) -> Dict[str, Any]:
        """
        Get organisation identity from central registry
        """
        try:
            from app.organisation.services.registry_service import OrganisationRegistry

            org_identity = OrganisationRegistry.get_organisation(organisation_id)
            if not org_identity:
                raise NotFoundError(
                    message="Organisation not found",
                    resource_type="organisation",
                    resource_id=organisation_id,
                    code="ORGANISATION_NOT_FOUND"
                )

            return {
                'organisation_id': organisation_id,
                'verified': org_identity.get('verified', False),
                'business_registered': org_identity.get('business_registered', False),
                'status': org_identity.get('status', 'inactive'),
                'profile': {
                    'name': org_identity.get('name'),
                    'type': org_identity.get('type'),
                    'registration_number': org_identity.get('registration_number')
                }
            }

        except ImportError:
            # Fail closed: never fabricate organisation verification. If the
            # central registry is unavailable, organisation transport profile
            # creation must not proceed on assumed-active/verified data.
            logger.error(
                "Organisation identity registry unavailable; refusing to "
                "fabricate organisation verification (fail-closed)."
            )
            raise ServiceUnavailableError(
                "Organisation registry unavailable; organisation identity cannot be verified"
            )

    def validate_organisation_eligibility(self, organisation_id: int) -> Dict[str, Any]:
        """
        Validate if organisation is eligible for transport registration
        """
        org_identity = self.get_organisation_identity(organisation_id)

        # Check organisation status
        if org_identity['status'] != 'active':
            raise ValidationError(
                message=f"Organisation is not active (status: {org_identity['status']})",
                details={'status': org_identity['status']},
                code="ORGANISATION_NOT_ACTIVE"
            )

        # Check verification status
        if SettingsService.is_feature_enabled('require_organisation_verification') and not org_identity['verified']:
            raise ValidationError(
                message="Organisation not verified",
                details={'verified': False},
                code="ORGANISATION_NOT_VERIFIED"
            )

        # Check business registration
        if not org_identity['business_registered']:
            raise ValidationError(
                message="Organisation not legally registered",
                details={'business_registered': False},
                code="BUSINESS_NOT_REGISTERED"
            )

        # Stage 4B: organisation must be classified as transport-enabled
        from app.identity.models.organisation import Organisation

        organisation = db.session.get(Organisation, organisation_id)
        if organisation is None:
            raise ValidationError("Organisation not found")
        if not organisation.can_manage_transport():
            raise ValidationError(
                "Organisation is not transport-enabled"
            )

        return {
            'eligible': True,
            'organisation': org_identity
        }

    # ===========================================================================
    # COUNT METHODS (For Admin Dashboard)
    # ===========================================================================

    def count_pending_drivers(self) -> int:
        """Count drivers pending approval"""
        try:
            return DriverProfile.query.filter_by(
                verification_tier=CentralVerificationTier.PENDING,
                is_deleted=False
            ).count()
        except Exception as e:
            logger.error(f"Error counting pending drivers: {e}", exc_info=True)
            return 0

    def count_pending_vehicles(self) -> int:
        """Count vehicles pending approval"""
        try:
            return Vehicle.query.filter_by(
                status='pending',
                is_deleted=False
            ).count()
        except Exception as e:
            logger.error(f"Error counting pending vehicles: {e}", exc_info=True)
            return 0

    def count_active_drivers(self) -> int:
        """Count active drivers (online and available)"""
        try:
            return DriverProfile.query.filter_by(
                is_online=True,
                is_available=True,
                is_deleted=False
            ).count()
        except Exception as e:
            logger.error(f"Error counting active drivers: {e}", exc_info=True)
            return 0

    def count_available_vehicles(self) -> int:
        """Count available vehicles"""
        try:
            return Vehicle.query.filter_by(
                is_available=True,
                is_deleted=False
            ).count()
        except Exception as e:
            logger.error(f"Error counting available vehicles: {e}", exc_info=True)
            return 0

    def count_total_drivers(self) -> int:
        """Count total drivers"""
        try:
            return DriverProfile.query.filter_by(is_deleted=False).count()
        except Exception as e:
            logger.error(f"Error counting total drivers: {e}", exc_info=True)
            return 0

    def count_approved_drivers(self) -> int:
        """Count approved drivers"""
        try:
            return DriverProfile.query.filter_by(
                compliance_status=ComplianceStatus.APPROVED,
                is_deleted=False
            ).count()
        except Exception as e:
            logger.error(f"Error counting approved drivers: {e}", exc_info=True)
            return 0

    def count_total_vehicles(self) -> int:
        """Count total vehicles"""
        try:
            return Vehicle.query.filter_by(is_deleted=False).count()
        except Exception as e:
            logger.error(f"Error counting total vehicles: {e}", exc_info=True)
            return 0

    # ===========================================================================
    # ORGANISATION-SCOPED COUNTS
    # ===========================================================================

    def count_org_vehicles(self, org_id: int) -> int:
        """Count vehicles belonging to an organisation."""
        try:
            return Vehicle.query.filter_by(
                owner_type='organisation', owner_id=org_id, is_deleted=False
            ).count()
        except Exception as e:
            logger.error(f"Error counting org vehicles: {e}", exc_info=True)
            return 0

    def count_org_available_vehicles(self, org_id: int) -> int:
        """Count available vehicles belonging to an organisation."""
        try:
            return Vehicle.query.filter_by(
                owner_type='organisation', owner_id=org_id,
                is_available=True, is_deleted=False
            ).count()
        except Exception as e:
            logger.error(f"Error counting org available vehicles: {e}", exc_info=True)
            return 0

    def count_org_drivers(self, org_id: int) -> int:
        """Count drivers belonging to an organisation."""
        try:
            from app.transport.models import organisation_drivers
            return db.session.query(organisation_drivers).filter(
                organisation_drivers.c.organisation_id == org_id,
                organisation_drivers.c.is_active == True,  # noqa: E712
            ).count()
        except Exception as e:
            logger.error(f"Error counting org drivers: {e}", exc_info=True)
            return 0

    def count_org_active_drivers(self, org_id: int) -> int:
        """Count online+available drivers belonging to an organisation."""
        try:
            from app.transport.models import organisation_drivers
            driver_ids = db.session.query(organisation_drivers.c.driver_id).filter(
                organisation_drivers.c.organisation_id == org_id,
                organisation_drivers.c.is_active == True,  # noqa: E712
            ).subquery()
            return DriverProfile.query.filter(
                DriverProfile.id.in_(driver_ids),
                DriverProfile.is_online == True,  # noqa: E712
                DriverProfile.is_available == True,  # noqa: E712
                DriverProfile.is_deleted == False,
            ).count()
        except Exception as e:
            logger.error(f"Error counting org active drivers: {e}", exc_info=True)
            return 0

    def get_org_vehicles(self, org_id: int, limit: int = 10) -> List[Dict[str, Any]]:
        """Get vehicles belonging to an organisation."""
        try:
            vehicles = Vehicle.query.filter_by(
                owner_type='organisation', owner_id=org_id, is_deleted=False
            ).order_by(Vehicle.created_at.desc()).limit(limit).all()
            return [v.to_dict() for v in vehicles]
        except Exception as e:
            logger.error(f"Error getting org vehicles: {e}", exc_info=True)
            return []

    # ===========================================================================
    # GET METHODS
    # ===========================================================================

    def get_driver(self, driver_id: int) -> Optional[DriverProfile]:
        """Get driver by ID"""
        try:
            return db.session.get(DriverProfile, driver_id)
        except Exception as e:
            logger.error(f"Error getting driver {driver_id}: {e}", exc_info=True)
            return None

    def get_driver_profile(self, user_id: int) -> Optional[DriverProfile]:
        """Get driver profile by user ID"""
        try:
            return DriverProfile.query.filter_by(
                user_id=user_id,
                is_deleted=False
            ).first()
        except Exception as e:
            logger.error(f"Error getting driver profile for user {user_id}: {e}", exc_info=True)
            return None

    def get_driver_rating(self, driver_id: int) -> float:
        """Get driver's average rating"""
        try:
            driver = db.session.get(DriverProfile, driver_id)
            if driver:
                return float(driver.average_rating) if driver.average_rating else 0.0
            return 0.0
        except Exception as e:
            logger.error(f"Error getting driver rating: {e}", exc_info=True)
            return 0.0

    def get_driver_vehicle(self, driver_id: int) -> Optional[Dict[str, Any]]:
        """Get driver's current vehicle"""
        try:
            driver = db.session.get(DriverProfile, driver_id)
            if driver and driver.current_vehicle:
                return {
                    'id': driver.current_vehicle.id,
                    'license_plate': driver.current_vehicle.license_plate,
                    'make': driver.current_vehicle.make,
                    'model': driver.current_vehicle.model,
                    'vehicle_class': driver.current_vehicle.vehicle_class.value
                }
            return None
        except Exception as e:
            logger.error(f"Error getting driver vehicle: {e}", exc_info=True)
            return None

    def get_driver_online_status(self, driver_id: int) -> bool:
        """Get driver's online status"""
        try:
            driver = db.session.get(DriverProfile, driver_id)
            return driver.is_online if driver else False
        except Exception as e:
            logger.error(f"Error getting driver online status: {e}", exc_info=True)
            return False

    def get_driver_availability(self, driver_id: int) -> bool:
        """Get driver's availability"""
        try:
            driver = db.session.get(DriverProfile, driver_id)
            return driver.is_available if driver else False
        except Exception as e:
            logger.error(f"Error getting driver availability: {e}", exc_info=True)
            return False

    def get_vehicle(self, vehicle_id: int) -> Optional[Vehicle]:
        """Get vehicle by ID"""
        try:
            return db.session.get(Vehicle, vehicle_id)
        except Exception as e:
            logger.error(f"Error getting vehicle {vehicle_id}: {e}", exc_info=True)
            return None

    def get_user_vehicles(self, user_id: int) -> List[Vehicle]:
        """Get vehicles owned by the user.

        Ownership resolves through two existing mappings that need no schema
        change:

        * ``owner_type='driver'`` / ``owner_id=DriverProfile.id`` - vehicles
          owned through any of the user's driver profiles;
        * ``owner_type='user'`` / ``owner_id=User.id`` - vehicles owned
          directly by the user as a personal (non-driver) owner.

        Assignment (``DriverVehicleHistory``) never creates ownership.
        """
        try:
            drivers = DriverProfile.query.filter_by(
                user_id=user_id,
                is_deleted=False
            ).all()
            driver_ids = [d.id for d in drivers]
            return Vehicle.query.filter(
                Vehicle.is_deleted.is_(False),
                or_(
                    and_(
                        Vehicle.owner_type == 'driver',
                        Vehicle.owner_id.in_(driver_ids),
                    ),
                    and_(
                        Vehicle.owner_type == 'user',
                        Vehicle.owner_id == user_id,
                    ),
                ),
            ).order_by(Vehicle.created_at.desc()).all()
        except Exception as e:
            logger.error(f"Error getting vehicles for user {user_id}: {e}", exc_info=True)
            return []

    # ===========================================================================
    # LIST METHODS
    # ===========================================================================

    def list_drivers(self, page: int = 1, per_page: int = 25,
                     status: Optional[str] = None,
                     online: Optional[str] = None):
        """List drivers with pagination - returns Flask-SQLAlchemy Pagination object"""
        try:
            query = DriverProfile.query.filter_by(is_deleted=False)

            if status:
                status_value = str(status).strip().lower()
                if status_value in {"pending", "pending_review"}:
                    query = query.filter(
                        DriverProfile.compliance_status.in_(
                            ("pending_review", "under_review")
                        )
                    )
                else:
                    query = query.filter_by(compliance_status=status_value)

            if online is not None:
                is_online = online.lower() in ('true', '1', 'yes')
                query = query.filter_by(is_online=is_online)

            return query.order_by(
                DriverProfile.created_at.desc()
            ).paginate(page=page, per_page=per_page, error_out=False)
        except Exception:
            logger.exception("Error listing drivers")
            raise

    def list_vehicles(self, page: int = 1, per_page: int = 25,
                      status: Optional[str] = None):
        """List vehicles with pagination - returns Flask-SQLAlchemy Pagination object"""
        try:
            query = Vehicle.query.filter_by(is_deleted=False)

            if status:
                query = query.filter_by(status=status)

            return query.order_by(
                Vehicle.created_at.desc()
            ).paginate(page=page, per_page=per_page, error_out=False)
        except Exception:
            logger.exception("Error listing vehicles")
            raise

    # ===========================================================================
    # DRIVER REGISTRATION
    # ===========================================================================

    @monitor_endpoint("register_driver")
    @rate_limit("provider_registration", limit=10, period=3600)
    @feature_enabled('provider_onboarding_enabled')
    @require_permission('provider:register')
    @idempotent_request('driver_registration', ttl=3600)
    def register_driver(self, user_id: int, driver_data: Dict[str, Any],
                        request_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Register a user as a driver after identity verification
        """
        span = start_span("register_driver")
        span.set_attribute("user.id", user_id)

        try:
            # PHASE 1: IDENTITY VERIFICATION
            eligibility = self.validate_driver_eligibility(user_id)

            # PHASE 2: VALIDATE DRIVER DATA
            # SUPPLY-00: sanitize_input operates on strings; sanitize each
            # string value of the mapping (same pattern as
            # register_vehicle_internal below).
            sanitized_data = {
                key: sanitize_input(value) if isinstance(value, str) else value
                for key, value in (driver_data or {}).items()
            }
            # SUPPLY-00: validate_driver_registration returns
            # Tuple[bool, List[str]]; unpack positionally.
            is_valid, validation_errors = validate_driver_registration(sanitized_data)

            if not is_valid:
                raise ValidationError(
                    message="Driver registration validation failed",
                    details=validation_errors,
                    code="VALIDATION_FAILED"
                )

            # Operating market is a required Transport declaration, separate
            # from nationality and Wallet home currency. Never infer it from
            # either identity field.
            from app.utils.validators import resolve_country_code
            operating_country_code = resolve_country_code(
                sanitized_data.get("operating_country_code", "")
            )
            if operating_country_code not in {"UG", "KE", "TZ"}:
                raise ValidationError(
                    message="A supported driver operating country is required",
                    details=["Choose Uganda, Kenya, or Tanzania as your operating country."],
                    code="INVALID_OPERATING_COUNTRY",
                )

            # PHASE 3: CHECK FOR EXISTING REGISTRATION
            with _redis_lock(f"lock:driver_registration:{user_id}", ttl=10):
                existing = DriverProfile.query.filter_by(
                    user_id=user_id,
                    is_deleted=False
                ).first()

                if existing:
                    raise ConflictError(
                        message="User is already registered as a driver",
                        resource_type="driver",
                        resource_id=user_id,
                        code="ALREADY_REGISTERED"
                    )

                # PHASE 4: PROCEED WITH REGISTRATION
                # Guard: cannot activate driver if there are open ContentFlag records
                _assert_no_open_flags("driver", user_id)

                # Declare transport provider intention (resource-free) BEFORE
                # creating the DriverProfile — INTENT != eligibility != resource.
                from app.identity.models.organisation_provider_capability import (
                    ProviderCapabilityCode,
                )
                from app.identity.models.user import User
                from app.identity.services.provider_participation_service import (
                    create_individual_intention,
                )

                owner = db.session.get(User, user_id)
                create_individual_intention(owner, ProviderCapabilityCode.TRANSPORT.value)

                db.session.begin_nested()

                # Get settings
                auto_approve = SettingsService.is_feature_enabled('auto_approve_providers')
                require_license = SettingsService.is_feature_enabled('require_license_verification')
                require_police = SettingsService.is_feature_enabled('require_police_clearance')

                # Encrypt sensitive data
                license_number = sanitized_data.get('license_number')
                if license_number and SettingsService.is_feature_enabled('data_encryption_enabled'):
                    license_number = encrypt_field(license_number)

                # Create driver profile
                driver = DriverProfile(
                    user_id=user_id,
                    license_number=license_number,
                    license_verified=auto_approve and bool(license_number) and not require_license,
                    license_expiry=sanitized_data.get('license_expiry'),
                    police_clearance_verified=auto_approve and bool(
                        sanitized_data.get('police_clearance_number')) and not require_police,
                    police_clearance_date=sanitized_data.get('police_clearance_date'),
                    verification_tier=VerificationTier.BASIC_VERIFIED if auto_approve else VerificationTier.PENDING,
                    compliance_status=ComplianceStatus.APPROVED if auto_approve else ComplianceStatus.PENDING_REVIEW,
                    languages_spoken=sanitized_data.get('languages_spoken', ['en']),
                    vehicle_classes=sanitized_data.get('vehicle_classes', []),
                    service_types=sanitized_data.get('service_types', [ServiceType.ON_DEMAND.value]),
                    operational_zones=sanitized_data.get('operational_zones', ['general']),
                    preferred_zones=sanitized_data.get('preferred_zones', []),
                    max_passenger_capacity=sanitized_data.get('passenger_capacity', 4),
                    max_luggage_capacity=sanitized_data.get('luggage_capacity', 2),
                    # SUPPLY-00b: registration always creates the driver in
                    # the qualified, not-online state. auto_approve -> compliance
                    # APPROVED -> qualified (is_available=True). No vehicle
                    # exists yet -> not dispatch-ready (is_online=False).
                    # Admin override enables dispatch without a vehicle via
                    # the dedicated control on the admin driver detail page.
                    is_online=False,
                    is_available=auto_approve,
                    auto_accept_bookings=False,
                    commission_rate=Decimal('15.00'),
                    emergency_contact_name=sanitized_data.get('emergency_contact_name'),
                    emergency_contact_phone=sanitized_data.get('emergency_contact_phone'),
                    emergency_contact_relationship=sanitized_data.get('emergency_contact_relationship'),
                    driver_metadata={
                        'identity_verified': eligibility['identity']['identity_verified'],
                        'email_verified': eligibility['identity']['email_verified'],
                        'phone_verified': eligibility['identity']['phone_verified'],
                        'registration_source': sanitized_data.get('registration_source', 'web'),
                        'ip_address': request.remote_addr if request else None,
                        'request_id': request_id,
                        'operating_country_code': operating_country_code,
                        'operating_country_verified': False,
                    }
                )

                db.session.add(driver)
                db.session.flush()

                # Create audit log (persists via the commit below)
                audit_log(
                    action='driver_registered',
                    resource_type='driver',
                    resource_id=str(driver.id),
                    user_id=user_id,
                    details={
                        'auto_approved': auto_approve,
                        'identity_check': eligibility,
                        'verification_tier': driver.verification_tier.value,
                        'request_id': request_id,
                    },
                    db_session=db.session,
                )

                # Reviewer inbox alerts are part of the same registration
                # transaction. Only active holders of transport.driver_review
                # receive them; the helper applies organisation membership
                # scoping when this driver already belongs to a fleet.
                from app.transport.services.driver_review_service import (
                    DriverReviewService,
                )
                pending_review_notifications = (
                    DriverReviewService.add_submission_reviewer_notifications(driver)
                )

                # Note: Vehicle registration is a SEPARATE, later operation
                # (owner_type='driver'). Driver registration creates only the
                # DriverProfile — never a Vehicle (scope gate T-1/T-5).

                db.session.commit()

                # State, audit and the pending inbox rows are now durable.
                # External channels are dispatched afterward and filtered by
                # each recipient's notification preferences.
                DriverReviewService.dispatch_notifications(
                    pending_review_notifications
                )

                # Invalidate caches
                self._invalidate_provider_caches()

                # Return response
                response = {
                    'success': True,
                    'message': 'Driver registered successfully',
                    'data': {
                        'driver_id': driver.id,
                        'driver_code': driver.driver_code,
                        'verification_tier': driver.verification_tier.value,
                        'compliance_status': driver.compliance_status.value,
                        'auto_approved': auto_approve,
                        'requires_verification': require_license or require_police,
                        'identity_verified': eligibility['identity']['identity_verified'],
                        'next_steps': self._get_next_steps(driver)
                    },
                    'metadata': {
                        'request_id': request_id,
                        'timestamp': datetime.now(timezone.utc).isoformat()
                    }
                }

                span.set_status("OK")
                return response

        except (ValidationError, ConflictError, RateLimitError, NotFoundError) as e:
            db.session.rollback()
            span.set_status("ERROR", str(e))
            record_metric('driver_registration', tags={'status': 'failed', 'error_type': type(e).__name__}, value=1)
            raise

        except SQLAlchemyError as e:
            db.session.rollback()
            logger.error(f"Database error in driver registration: {e}", exc_info=True)
            span.set_status("ERROR", f"Database error: {str(e)}")
            record_metric('driver_registration', tags={'status': 'failed', 'error_type': 'database'}, value=1)
            raise ServiceUnavailableError(
                message="Registration service temporarily unavailable",
                code="SERVICE_UNAVAILABLE"
            )

        except Exception as e:
            db.session.rollback()
            logger.error(f"Unexpected error in driver registration: {e}", exc_info=True)
            span.set_status("ERROR", f"Unexpected error: {str(e)}")
            record_metric('driver_registration', tags={'status': 'failed', 'error_type': 'unexpected'}, value=1)
            raise

        finally:
            span.end()

    # ===========================================================================
    # VEHICLE REGISTRATION
    # ===========================================================================

    def register_vehicle_internal(self, owner_type: str, owner_id: int, vehicle_data: Dict[str, Any],
                                  driver_id: Optional[int] = None,
                                  organisation_id: Optional[int] = None,
                                  request_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Internal method for vehicle registration
        """
        try:
            # Two coexisting field vocabularies: the UI/route and the
            # ``Vehicle`` model use ``license_plate`` / ``passenger_capacity``,
            # while ``validate_vehicle_registration`` expects
            # ``plate_number`` / ``capacity``. Normalize aliases so both
            # vocabularies validate.
            raw_data = dict(vehicle_data or {})
            if not raw_data.get('plate_number') and raw_data.get('license_plate'):
                raw_data['plate_number'] = raw_data['license_plate']
            if not raw_data.get('license_plate') and raw_data.get('plate_number'):
                raw_data['license_plate'] = raw_data['plate_number']
            if not raw_data.get('capacity') and raw_data.get('passenger_capacity'):
                raw_data['capacity'] = raw_data['passenger_capacity']
            if not raw_data.get('passenger_capacity') and raw_data.get('capacity'):
                raw_data['passenger_capacity'] = raw_data['capacity']

            # Validate vehicle data. ``sanitize_input`` operates on strings,
            # so sanitize each string value of the mapping (preserving any
            # non-string values such as ints) instead of passing the dict.
            sanitized_data = {
                key: sanitize_input(value) if isinstance(value, str) else value
                for key, value in raw_data.items()
            }
            is_valid, validation_errors = validate_vehicle_registration(sanitized_data)

            if not is_valid:
                return {
                    'success': False,
                    'error': 'Vehicle validation failed',
                    'details': validation_errors,
                }

            # Check for duplicate license plate before attempting insert
            license_plate = sanitized_data.get('license_plate', '').upper().strip()
            if license_plate:
                existing_vehicle = Vehicle.query.filter(
                    Vehicle.license_plate == license_plate,
                    Vehicle.is_deleted.is_(False)
                ).first()
                if existing_vehicle:
                    return {
                        'success': False,
                        'details': {
                            'license_plate': 'A vehicle with this license plate is already registered'
                        },
                        'code': 'DUPLICATE_LICENSE_PLATE'
                    }

            # Generate identifiers
            qr_hash = self._generate_vehicle_qr_code(owner_type, owner_id, sanitized_data)
            verification_code = secrets.token_hex(3).upper()

            # Create vehicle
            vehicle = Vehicle(
                owner_type=owner_type,
                owner_id=owner_id,
                license_plate=sanitized_data.get('license_plate', '').upper().strip() or
                              self._generate_temporary_plate(),
                make=sanitized_data.get('make', 'Unknown').title(),
                model=sanitized_data.get('model', 'Unknown').title(),
                year=sanitized_data.get('year', datetime.now().year),
                vehicle_type=sanitized_data.get('vehicle_type', 'sedan'),
                vehicle_class=VehicleClass(sanitized_data.get('vehicle_class', VehicleClass.COMFORT.value)),
                passenger_capacity=sanitized_data.get('passenger_capacity', 4),
                luggage_capacity=sanitized_data.get('luggage_capacity', 2),
                insurance_verified=not SettingsService.is_feature_enabled('require_insurance_verification'),
                qr_code_hash=qr_hash,
                verification_code=verification_code,
                is_trackable=SettingsService.is_feature_enabled('enable_live_tracking'),
                status='pending',  # newly registered vehicles are pending verification
                is_available=True,
                metadata={
                    'registered_internal': True,
                    'request_id': request_id
                }
            )

            db.session.add(vehicle)
            db.session.flush()

            return {
                'success': True,
                'vehicle_id': vehicle.id,
                'qr_code_hash': vehicle.qr_code_hash,
                'verification_code': vehicle.verification_code
            }

        except Exception as e:
            logger.error(f"Error in internal vehicle registration: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e)
            }

    @monitor_endpoint("register_vehicle")
    @rate_limit("vehicle_registration", limit=20, period=3600)
    def register_vehicle(self, owner_type: str, owner_id: int, vehicle_data: Dict[str, Any],
                         request_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Public API for vehicle registration with ownership verification
        """
        span = start_span("register_vehicle")

        try:
            # Verify ownership
            if owner_type == 'driver':
                # Check the owning DriverProfile exists and is approved
                driver = db.session.get(DriverProfile, owner_id)
                if not driver or driver.is_deleted:
                    raise ValidationError("Driver not found")

                if driver.compliance_status != ComplianceStatus.APPROVED:
                    raise ValidationError(
                        "Driver must be approved to register vehicles"
                    )
            elif owner_type == 'user':
                # Check the owning User exists (personal, non-driver owner)
                user = db.session.get(User, owner_id)
                if not user or getattr(user, 'is_deleted', False):
                    raise ValidationError("Vehicle owner not found")
            else:  # organisation
                org_profile = OrganisationTransportProfile.query.filter_by(
                    organisation_id=owner_id,
                    is_deleted=False
                ).first()

                if not org_profile:
                    raise ValidationError(
                        message="Organisation must have transport profile",
                        code="NO_TRANSPORT_PROFILE"
                    )

            # Guard: cannot register vehicle if there are open ContentFlag records
            _assert_no_open_flags("vehicle", owner_id)

            # Use internal method for registration
            result = self.register_vehicle_internal(
                owner_type=owner_type,
                owner_id=owner_id,
                vehicle_data=vehicle_data,
                request_id=request_id
            )

            if not result['success']:
                raise ValidationError(
                    message="Vehicle registration failed",
                    details=result.get('details', {}),
                    code="VEHICLE_REGISTRATION_FAILED"
                )

            # Vehicle ownership and active driver assignment are separate
            # concepts. A driver-owned vehicle must converge through the
            # canonical assignment history service so DriverProfile.current_vehicle
            # and supply eligibility can resolve it immediately.
            if owner_type == "driver":
                vehicle = db.session.get(Vehicle, result["vehicle_id"])
                if vehicle is None:
                    raise ServiceUnavailableError(
                        message="Registered vehicle could not be reloaded for assignment",
                        code="VEHICLE_ASSIGNMENT_UNAVAILABLE",
                    )
                from app.transport.models import assign_driver_to_vehicle

                assign_driver_to_vehicle(
                    driver,
                    vehicle,
                    reason="driver_vehicle_registration",
                    authorized_by=driver.user,
                    notes="Initial driver self-registration",
                )

            # The canonical assignment helper commits its history row and the
            # pending vehicle resource in the same SQLAlchemy session.
            db.session.commit()

            # Cache the vehicle
            cache.set(
                f"{self.cache_prefix}:vehicle:{result['vehicle_id']}",
                result,
                timeout=self.vehicle_cache_ttl
            )

            response = {
                'success': True,
                'message': 'Vehicle registered successfully',
                'data': result,
                'metadata': {
                    'request_id': request_id,
                    'timestamp': datetime.now(timezone.utc).isoformat()
                }
            }

            span.set_status("OK")
            return response

        except (ValidationError, ConflictError) as e:
            db.session.rollback()
            span.set_status("ERROR", str(e))
            record_metric('vehicle_registration', tags={'status': 'failed', 'error_type': type(e).__name__}, value=1)
            raise

        except SQLAlchemyError as e:
            db.session.rollback()
            logger.error(f"Database error: {e}", exc_info=True)
            span.set_status("ERROR", f"Database error: {str(e)}")
            record_metric('vehicle_registration', tags={'status': 'failed', 'error_type': 'database'}, value=1)
            raise ServiceUnavailableError(
                message="Vehicle registration service unavailable",
                code="SERVICE_UNAVAILABLE"
            )

        finally:
            span.end()

    # ===========================================================================
    # ORGANISATION TRANSPORT REGISTRATION
    # ===========================================================================

    @monitor_endpoint("register_organisation_transport")
    @rate_limit("organisation_registration", limit=5, period=3600)
    @feature_enabled('provider_onboarding_enabled')
    @require_permission('organisation:register_transport')
    @idempotent_request('organisation_transport_registration', ttl=3600)
    def register_organisation_transport(self, organisation_id: int, data: Dict[str, Any],
                                        user_id: Optional[int] = None,
                                        request_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Register organisation for transport services
        """
        span = start_span("register_organisation_transport")
        span.set_attribute("organisation.id", organisation_id)

        try:
            # Verify organisation eligibility
            eligibility = self.validate_organisation_eligibility(organisation_id)

            # Validate transport data. ``sanitize_input`` operates on strings
            # only; sanitize each string value of the mapping (same pattern
            # as register_driver / register_vehicle_internal).
            sanitized_data = {
                key: sanitize_input(value) if isinstance(value, str) else value
                for key, value in (data or {}).items()
            }
            # validate_organisation_transport returns Tuple[bool, List[str]].
            is_valid, validation_errors = validate_organisation_transport(sanitized_data)

            if not is_valid:
                raise ValidationError(
                    message="Organisation transport validation failed",
                    details=validation_errors,
                    code="VALIDATION_FAILED"
                )

            # Check for existing registration. with_cache_lock is a decorator
            # factory, not a context manager; _redis_lock is the module-local
            # context-manager equivalent already proven at site 667.
            with _redis_lock(f"lock:org_transport:{organisation_id}", ttl=10):
                existing = OrganisationTransportProfile.query.filter_by(
                    organisation_id=organisation_id,
                    is_deleted=False
                ).first()

                if existing:
                    raise ConflictError(
                        message="Organisation already registered for transport",
                        resource="organisation_transport",
                        conflict_type="ALREADY_REGISTERED",
                        code="ALREADY_REGISTERED",
                        details={"organisation_id": organisation_id},
                    )

                # Guard: cannot register organisation transport if there are open ContentFlag records
                _assert_no_open_flags("organisation_transport", organisation_id)

                # Begin registration
                db.session.begin_nested()

                auto_approve = SettingsService.is_feature_enabled('auto_approve_providers')
                require_insurance = SettingsService.is_feature_enabled('require_insurance_verification')

                # Create organisation transport profile
                profile = OrganisationTransportProfile(
                    organisation_id=organisation_id,
                    registration_type=sanitized_data['registration_type'],
                    business_license_number=sanitized_data.get('business_license_number'),
                    tax_identification_number=sanitized_data.get('tax_identification_number'),
                    compliance_status=ComplianceStatus.APPROVED if auto_approve else ComplianceStatus.PENDING_REVIEW,
                    license_verified=auto_approve and bool(sanitized_data.get('transport_license_number')),
                    insurance_verified=auto_approve and bool(
                        sanitized_data.get('insurance_policy_number')) and not require_insurance,
                    insurance_expiry=sanitized_data.get('insurance_expiry'),
                    insurance_coverage_amount=sanitized_data.get('insurance_coverage_amount'),
                    can_provide_airport_transfers=sanitized_data.get('can_provide_airport_transfers', False),
                    can_provide_stadium_shuttles=sanitized_data.get('can_provide_stadium_shuttles', False),
                    can_provide_hotel_transfers=sanitized_data.get('can_provide_hotel_transfers', False),
                    can_provide_city_tours=sanitized_data.get('can_provide_city_tours', False),
                    can_provide_on_demand=False,
                    fleet_size=sanitized_data.get('fleet_size', 0),
                    operational_zones=sanitized_data.get('operational_zones', []),
                    languages_supported=sanitized_data.get('languages_supported', ['en']),
                    service_hours=sanitized_data.get('service_hours', {
                        'default': {'start': '06:00', 'end': '22:00'}
                    }),
                    transport_manager_name=sanitized_data.get('transport_manager_name'),
                    transport_manager_phone=sanitized_data.get('transport_manager_phone'),
                    transport_manager_email=sanitized_data.get('transport_manager_email'),
                    commission_rate=Decimal(sanitized_data.get('commission_rate', '12.00')),
                    payment_terms_days=sanitized_data.get('payment_terms_days', 7),
                    accepts_bookings=auto_approve,
                    metadata={
                        'registered_by': user_id,
                        'organisation_verified': eligibility['organisation']['verified'],
                        'request_id': request_id
                    }
                )

                db.session.add(profile)
                db.session.flush()

                # Note: vehicle registration is a SEPARATE, later operation
                # (owner_type='organisation'). Organisation transport profile
                # creation never registers vehicles (scope gate T-4).

                db.session.commit()

                # Invalidate caches
                self._invalidate_provider_caches()

                response = {
                    'success': True,
                    'message': 'Organisation transport registered successfully',
                    'data': {
                        'profile_id': profile.id,
                        'registration_type': profile.registration_type,
                        'compliance_status': profile.compliance_status.value,
                        'fleet_size': profile.fleet_size,
                        'auto_approved': auto_approve,
                        'organisation_verified': eligibility['organisation']['verified'],
                        'vehicles_registered': 0
                    },
                    'metadata': {
                        'request_id': request_id,
                        'timestamp': datetime.now(timezone.utc).isoformat()
                    }
                }

                span.set_status("OK")
                return response

        except (ValidationError, ConflictError, NotFoundError) as e:
            db.session.rollback()
            span.set_status("ERROR", str(e))
            record_metric('organisation_transport_registration',
                          tags={'status': 'failed', 'error_type': type(e).__name__},
                          value=1)
            raise

        except SQLAlchemyError as e:
            db.session.rollback()
            logger.error(f"Database error: {e}", exc_info=True)
            span.set_status("ERROR", f"Database error: {str(e)}")
            record_metric('organisation_transport_registration',
                          tags={'status': 'failed', 'error_type': 'database'},
                          value=1)
            raise ServiceUnavailableError(
                message="Registration service unavailable",
                code="SERVICE_UNAVAILABLE"
            )

        finally:
            span.end()

    # ===========================================================================
    # DRIVER STATUS MANAGEMENT
    # ===========================================================================

    @monitor_endpoint("update_driver_status")
    @rate_limit("driver_status_update", limit=60, period=60)
    def update_driver_status(self, driver_id: int, status_data,
                             user_id: Optional[int] = None) -> Dict[str, Any]:
        """Update driver status.

        Accepts either a dict of field updates (``{'is_online': True}``) or a
        plain string representing a compliance/approval action
        (``"approved"`` / ``"rejected"``).  The string form is a convenience
        used by the admin approve/reject web routes.

        Authorization (DRIVER_GATE-3): this method intentionally carries NO
        RBAC permission decorator.  The ``driver:update_status`` permission was
        never granted to any role, so the removed decorator denied every
        legitimate admin approve/reject while solving nothing.  The single
        authorization boundary is the calling route's guard: the transport
        admin ``approve_driver`` / ``reject_driver`` web routes are gated by
        ``@module_enabled_required`` + ``@login_required`` +
        ``@role_required("admin")``.  Partial-status keys that carry their own
        lifecycle checks (e.g. ``is_available`` requires ``is_online``) remain
        enforced in the body below.
        """
        try:
            driver = db.session.get(DriverProfile, driver_id)
            if not driver:
                raise NotFoundError(
                    message="Driver not found",
                    resource_type="driver",
                    resource_id=driver_id
                )

            # Verify permission
            if user_id and driver.user_id != user_id:
                raise PermissionError(
                    message="Cannot update another driver's status"
                )

            updates = {}

            # --- String shorthand for compliance approve / reject -----------
            if isinstance(status_data, str):
                action = status_data.lower().strip()
                if action == 'approved':
                    driver.compliance_status = ComplianceStatus.APPROVED
                    updates['compliance_status'] = driver.compliance_status.value
                elif action == 'rejected':
                    driver.compliance_status = ComplianceStatus.REVOKED
                    updates['compliance_status'] = driver.compliance_status.value
                elif action == 'suspended':
                    driver.compliance_status = ComplianceStatus.SUSPENDED
                    updates['compliance_status'] = driver.compliance_status.value
                else:
                    raise ValidationError(
                        message=f"Unknown driver status action: {action}",
                        field="compliance_status",
                    )
                db.session.commit()
                self._invalidate_driver_caches(driver_id)
                self._invalidate_available_drivers_cache()
                return {
                    'success': True,
                    'message': f'Driver status updated to {action}',
                    'data': {'driver_id': driver_id, 'updates': updates}
                }

            # --- Dict form (online / availability toggles) -----------------
            if 'compliance_status' in status_data:
                raw = status_data['compliance_status']
                try:
                    driver.compliance_status = ComplianceStatus(raw)
                except ValueError:
                    raise ValidationError(
                        message=f"Invalid compliance_status: {raw}",
                        field="compliance_status",
                    )
                updates['compliance_status'] = driver.compliance_status.value

            # SUPPLY-00b: corrected invariant — is_online ⇒ is_available.
            # Validate the projected end state before writing either field.
            projected_online = bool(status_data.get('is_online', driver.is_online))
            projected_available = bool(status_data.get('is_available', driver.is_available))
            if projected_online and not projected_available:
                raise ValidationError(
                    message="Driver must be available to become online",
                    field="is_online",
                )

            if 'is_online' in status_data:
                driver.is_online = projected_online
                driver.last_seen_at = datetime.now(timezone.utc)
                updates['is_online'] = driver.is_online

            if 'is_available' in status_data:
                driver.is_available = projected_available
                updates['is_available'] = driver.is_available

            db.session.commit()

            # Invalidate driver cache
            self._invalidate_driver_caches(driver_id)
            self._invalidate_available_drivers_cache()

            return {
                'success': True,
                'message': 'Driver status updated',
                'data': {
                    'driver_id': driver_id,
                    'updates': updates
                }
            }

        except (NotFoundError, PermissionError, ValidationError) as e:
            db.session.rollback()
            raise

        except SQLAlchemyError as e:
            db.session.rollback()
            logger.error(f"Database error: {e}", exc_info=True)
            raise ServiceUnavailableError(
                message="Status update service unavailable",
                service_name="driver_status",
                retry_after=60,
            )

    # =========================================================================
    # DRIVER SELF-SERVICE GO-LIVE / STATUS TRANSITION
    # =========================================================================
    #
    # This is the driver's OWN operational state transition (toggle online /
    # availability), used by the driver dashboard toggle and the REST endpoint
    # ``driver_go_live_status``.  Separation of concerns:
    #
    #   ``can_go_live(driver)`` (go_live_service)  decides whether the driver is
    #                                              ALLOWED to become operational
    #   this method                                 safely performs the
    #                                              ALREADY-AUTHORIZED state change
    #
    # Unlike ``update_driver_status`` (admin compliance approve/reject path,
    # see DRIVER_GATE-3), this method carries NO RBAC permission decorator:
    # the ``driver:update_status`` permission was retired because it was never
    # granted to any role and would block the driver's own legitimate toggle
    # while solving nothing.  Ownership is enforced via ``user_id`` matching
    # the profile owner, exactly like the location-publish gate.

    @monitor_endpoint("driver_self_service_status")
    @rate_limit("driver_status_update", limit=60, period=60)
    def set_driver_operational_status(
        self,
        driver_id: int,
        user_id: int,
        is_online: Optional[bool] = None,
        is_available: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Transition the caller's own driver profile operational state.

        Ownership is enforced here (``user_id`` must be the profile owner) and
        the go-live eligibility is re-derived from ``can_go_live`` as the
        authoritative answer — a transition can never slip through as a remote
        side effect.  The REST endpoint performs the same checks to return a
        clean 403 with the checklist before reaching the service.

        Raises ``NotFoundError`` if the profile does not exist and
        ``PermissionError`` if ``user_id`` is not the profile owner.
        """
        from app.transport.services.go_live_service import can_go_live

        driver = db.session.get(DriverProfile, driver_id)
        if not driver or driver.is_deleted:
            raise NotFoundError(
                message="Driver not found",
                resource_type="driver",
                resource_id=driver_id,
            )

        if driver.user_id != user_id:
            raise PermissionError(
                message="Cannot update another driver's status"
            )

        # Only check can_go_live when attempting to go online (is_online=True)
        checklist = None
        if is_online is True:
            checklist = can_go_live(driver)
            if not checklist.ready:
                raise ValidationError(
                    message="Driver is not eligible to go live",
                    field="is_online",
                    details={"go_live": checklist.to_dict()},
                )

        if is_online is None and is_available is None:
            raise ValidationError(
                message="Nothing to update",
                field="status",
            )

        # SUPPLY-00b: corrected invariant — is_online ⇒ is_available.
        # Validate the projected end state before writing either field.
        projected_online = bool(is_online) if is_online is not None else driver.is_online
        projected_available = bool(is_available) if is_available is not None else driver.is_available
        if projected_online and not projected_available:
            raise ValidationError(
                message="Driver must be available to become online",
                field="is_online",
            )

        updates: Dict[str, Any] = {}
        if is_online is not None:
            driver.is_online = projected_online
            driver.last_seen_at = datetime.now(timezone.utc)
            updates['is_online'] = driver.is_online

        if is_available is not None:
            driver.is_available = projected_available
            updates['is_available'] = driver.is_available

        # Check if this is an override-driven online transition before commit
        meta = dict(driver.driver_metadata or {})
        override = meta.get("admin_online_override") if isinstance(meta, dict) else None
        override_active = bool(isinstance(override, dict) and override.get("enabled"))
        went_online_via_override = (
            is_online is True and
            override_active and
            not driver.is_online  # was offline, now going online
        )
        override_reason = override.get("reason") if override_active else None
        override_admin_id = override.get("by") if override_active else None

        db.session.commit()
        self._invalidate_driver_caches(driver_id)
        self._invalidate_available_drivers_cache()

        # Send notifications if driver went online via admin override
        if went_online_via_override:
            self._notify_override_online(driver, override_reason, override_admin_id)

        return {
            'success': True,
            'message': 'Driver status updated',
            'data': {
                'driver_id': driver_id,
                'updates': updates,
                'go_live': checklist.to_dict() if checklist else None,
            }
        }

    def _notify_override_online(self, driver, override_reason: str, override_admin_id: int):
        """Send notification when driver goes online via admin override."""
        try:
            from app.notifications.services import NotificationService
            from app.notifications.models import NotificationType, NotificationChannel
            
            # Notify the driver
            NotificationService.send(
                user_id=driver.user_id,
                notification_type=NotificationType.SYSTEM_ALERT,
                title="Admin Override Active - You Are Online",
                message=(
                    "You are now online via an admin override. "
                    "This bypasses normal KYC, vehicle, and license checks. "
                    f"Reason: {override_reason or 'Not specified'}"
                ),
                data={
                    "override_reason": override_reason,
                    "override_admin_id": override_admin_id,
                    "driver_id": driver.id,
                },
                channels=[NotificationChannel.IN_APP, NotificationChannel.PUSH],
                priority="high",
                module="transport",
                link="/transport/driver-dashboard",
            )
            
            # Also notify the admin who enabled the override
            if override_admin_id:
                NotificationService.send(
                    user_id=override_admin_id,
                    notification_type=NotificationType.ADMIN_NOTIFICATION,
                    title="Driver Online via Your Override",
                    message=(
                        f"Driver {driver.driver_code} (ID: {driver.id}) is now online "
                        f"via the override you enabled. Reason: {override_reason or 'Not specified'}"
                    ),
                    data={
                        "driver_id": driver.id,
                        "driver_code": driver.driver_code,
                        "override_reason": override_reason,
                    },
                    channels=[NotificationChannel.IN_APP, NotificationChannel.EMAIL],
                    priority="normal",
                    module="transport",
                    link=f"/transport/admin/drivers/{driver.driver_code}/detail",
                )
        except Exception as e:
            # Log but don't fail the status update if notification fails
            logger.warning(f"Failed to send override online notification: {e}")

    def _notify_override_enabled(self, driver, reason: str, admin_id: int):
        """Send notification when admin enables override for a driver."""
        try:
            from app.notifications.services import NotificationService
            from app.notifications.models import NotificationType, NotificationChannel
            
            # Notify the driver that an override has been enabled for them
            NotificationService.send(
                user_id=driver.user_id,
                notification_type=NotificationType.SYSTEM_ALERT,
                title="Admin Override Enabled on Your Account",
                message=(
                    "An admin has enabled an online override for your driver account. "
                    "You can now go online even if you don't meet all normal requirements. "
                    f"Reason: {reason or 'Not specified'}"
                ),
                data={
                    "override_reason": reason,
                    "override_admin_id": admin_id,
                    "driver_id": driver.id,
                },
                channels=[NotificationChannel.IN_APP, NotificationChannel.PUSH, NotificationChannel.EMAIL],
                priority="high",
                module="transport",
                link="/transport/driver-dashboard",
            )
            
            # Also notify the admin who enabled the override
            from app.identity.models.user import User
            admin_user = db.session.get(User, admin_id)
            if admin_user:
                NotificationService.send(
                    user_id=admin_id,
                    notification_type=NotificationType.ADMIN_NOTIFICATION,
                    title="Admin Override Enabled",
                    message=(
                        f"You have enabled an admin online override for driver "
                        f"{driver.driver_code} (ID: {driver.id}). "
                        f"Reason: {reason or 'Not specified'}"
                    ),
                    data={
                        "driver_id": driver.id,
                        "driver_code": driver.driver_code,
                        "override_reason": reason,
                    },
                    channels=[NotificationChannel.IN_APP, NotificationChannel.EMAIL],
                    priority="normal",
                    module="transport",
                    link=f"/transport/admin/drivers/{driver.driver_code}/detail",
                )
        except Exception as e:
            # Log but don't fail the status update if notification fails
            logger.warning(f"Failed to send override enabled notification: {e}")

    @monitor_endpoint("driver_admin_online_override")
    @rate_limit("driver_status_update", limit=60, period=60)
    def set_admin_online_override(
        self,
        driver_id: int,
        enabled: bool,
        actor_user_id: int,
        reason: str = "",
    ) -> Dict[str, Any]:
        """Grant or revoke the per-driver admin online override.

        When enabled: forces is_available=True and records the audit fields
        under driver_metadata.admin_online_override.  can_go_live then
        returns ready=True for this driver, bypassing KYC, compliance-
        approval, licence and vehicle gates.  Blocked states remain
        absolute: a suspended / revoked / blacklisted driver cannot be
        override-enabled.

        When disabled: clears the flag, reverts is_available to the
        compliance-driven state, and forces is_online=False if the driver
        would no longer pass can_go_live.  All transitions are audited.

        Intended for testing and controlled rollout when the standard
        verification path is temporarily unavailable.
        """
        from sqlalchemy.orm.attributes import flag_modified
        from app.transport.services.go_live_service import can_go_live

        driver = db.session.get(DriverProfile, driver_id)
        if not driver or driver.is_deleted:
            raise NotFoundError(
                message="Driver not found",
                resource_type="driver",
                resource_id=driver_id,
            )

        compliance_raw = (
            driver.compliance_status.value
            if hasattr(driver.compliance_status, "value")
            else driver.compliance_status
        )
        compliance_lower = str(compliance_raw or "").lower()

        # Safety gate -- blocked drivers cannot be override-enabled.
        if enabled and compliance_lower in ("suspended", "revoked", "blacklisted"):
            raise ValidationError(
                message="Cannot enable override for a blocked driver. "
                        "Clear the compliance block first.",
                field="compliance_status",
            )

        meta = dict(driver.driver_metadata or {})
        now_iso = datetime.now(timezone.utc).isoformat()

        if enabled:
            meta["admin_online_override"] = {
                "enabled": True,
                "by": actor_user_id,
                "at": now_iso,
                "reason": (reason or "").strip()[:200],
            }
            # Override vouches for qualification -- force is_available=True so
            # the invariant is_online => is_available holds.
            driver.is_available = True
        else:
            meta["admin_online_override"] = {
                "enabled": False,
                "by": actor_user_id,
                "at": now_iso,
                "reason": (reason or "").strip()[:200],
            }
            # Revert is_available to compliance-driven state.
            driver.is_available = (compliance_lower == "approved")

        driver.driver_metadata = meta
        flag_modified(driver, "driver_metadata")

        if not enabled:
            # Flush so can_go_live sees the updated (disabled) metadata.
            db.session.flush()
            if driver.is_online and not can_go_live(driver).ready:
                driver.is_online = False

        # SUPPLY-00: audit row must precede the commit to persist in the
        # same transaction as the metadata write (utility only adds).
        audit_log(
            action="driver_admin_online_override_set",
            resource_type="driver",
            resource_id=str(driver_id),
            user_id=actor_user_id,
            details={
                "enabled": bool(enabled),
                "reason": (reason or "").strip()[:200],
                "is_available": driver.is_available,
                "is_online": driver.is_online,
            },
            db_session=db.session,
        )

        db.session.commit()
        self._invalidate_driver_caches(driver_id)
        self._invalidate_available_drivers_cache()

        # Send notifications when override is enabled
        if enabled:
            self._notify_override_enabled(driver, reason, actor_user_id)

        return {
            "success": True,
            "data": {
                "driver_id": driver_id,
                "admin_online_override": bool(enabled),
                "admin_online_override_by": actor_user_id,
                "admin_online_override_at": now_iso,
                "admin_online_override_reason": (reason or "").strip()[:200],
                "is_available": driver.is_available,
                "is_online": driver.is_online,
            },
        }

    # ===========================================================================
    # VEHICLE STATUS MANAGEMENT
    # ===========================================================================

    def update_vehicle(self, vehicle_id: int, vehicle_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Update a vehicle's editable specification fields.

        Ownership, status, availability, insurance, QR/verification and
        assignment state are preserved — only the specification fields
        exposed by the edit form are written.
        """
        try:
            vehicle = db.session.get(Vehicle, vehicle_id)
            if not vehicle:
                raise NotFoundError(
                    message="Vehicle not found",
                    resource_type="vehicle",
                    resource_id=vehicle_id
                )

            # Normalize the two coexisting field vocabularies (same aliases
            # as registration, so the canonical validator sees both keys).
            raw_data = dict(vehicle_data or {})
            if not raw_data.get('plate_number') and raw_data.get('license_plate'):
                raw_data['plate_number'] = raw_data['license_plate']
            if not raw_data.get('license_plate') and raw_data.get('plate_number'):
                raw_data['license_plate'] = raw_data['plate_number']
            if not raw_data.get('capacity') and raw_data.get('passenger_capacity'):
                raw_data['capacity'] = raw_data['passenger_capacity']
            if not raw_data.get('passenger_capacity') and raw_data.get('capacity'):
                raw_data['passenger_capacity'] = raw_data['capacity']

            sanitized_data = {
                key: sanitize_input(value) if isinstance(value, str) else value
                for key, value in raw_data.items()
            }
            is_valid, validation_errors = validate_vehicle_registration(sanitized_data)
            if not is_valid:
                raise ValidationError(
                    message="Vehicle validation failed",
                    details=validation_errors,
                    code="VEHICLE_VALIDATION_FAILED",
                )

            def _to_int(value, default):
                try:
                    return int(value) if value not in (None, '') else default
                except (TypeError, ValueError):
                    return default

            def _to_decimal(value):
                try:
                    return Decimal(str(value)) if value not in (None, '') else None
                except (TypeError, ValueError, InvalidOperation):
                    return None

            license_plate = (sanitized_data.get('license_plate') or '').strip()
            if not license_plate:
                raise ValidationError(
                    message="License plate is required",
                    field="license_plate",
                    code="VEHICLE_LICENSE_REQUIRED",
                )

            vehicle.license_plate = license_plate.upper()
            vehicle.registration_number = sanitized_data.get('registration_number')
            vehicle.make = (sanitized_data.get('make') or vehicle.make).title()
            vehicle.model = (sanitized_data.get('model') or vehicle.model).title()
            vehicle.year = _to_int(sanitized_data.get('year'), vehicle.year)
            vehicle.color = sanitized_data.get('color') or vehicle.color
            vehicle.vin_number = sanitized_data.get('vin_number')
            vehicle.vehicle_type = sanitized_data.get('vehicle_type') or vehicle.vehicle_type
            vehicle.passenger_capacity = _to_int(
                sanitized_data.get('passenger_capacity'), vehicle.passenger_capacity
            )
            vehicle.luggage_capacity = _to_int(
                sanitized_data.get('luggage_capacity'), vehicle.luggage_capacity
            )
            luggage_space = _to_decimal(sanitized_data.get('luggage_space_cubic_meters'))
            if luggage_space is not None:
                vehicle.luggage_space_cubic_meters = luggage_space

            vehicle_class_value = sanitized_data.get('vehicle_class')
            if vehicle_class_value:
                try:
                    vehicle.vehicle_class = VehicleClass(vehicle_class_value)
                except ValueError:
                    raise ValidationError(
                        message=f"Invalid vehicle class: {vehicle_class_value}",
                        field="vehicle_class",
                        code="VEHICLE_CLASS_INVALID",
                    )

            db.session.commit()

            cache.delete(f"{self.cache_prefix}:vehicle:{vehicle_id}")
            self._invalidate_provider_caches()

            return {
                'success': True,
                'message': 'Vehicle updated successfully',
                'data': {'vehicle_id': vehicle_id},
            }

        except (NotFoundError, ValidationError, ConflictError) as e:
            db.session.rollback()
            raise
        except IntegrityError as e:
            db.session.rollback()
            logger.error(
                "Vehicle update integrity error for vehicle_id=%s: %s",
                vehicle_id, e, exc_info=True,
            )
            raise ConflictError(
                message="License plate already in use by another vehicle",
                resource="vehicle",
                conflict_type="duplicate_license_plate",
            )
        except SQLAlchemyError as e:
            db.session.rollback()
            logger.error(
                "Vehicle update failed for vehicle_id=%s: %s",
                vehicle_id, e, exc_info=True,
            )
            raise ServiceUnavailableError(
                message="Vehicle update unavailable",
                service_name="vehicle",
                retry_after=60,
            )

    @monitor_endpoint("update_vehicle_status")
    @rate_limit("vehicle_status_update", limit=60, period=60)
    @require_permission('vehicle:update_status')
    def update_vehicle_status(self, vehicle_id: int, status: str) -> Dict[str, Any]:
        """Update vehicle moderation status (approve / reject / suspend).
        
        Setting status to 'active' requires:
        - insurance_verified = True
        - insurance_expiry not expired
        - roadworthiness_expiry not expired
        """
        from datetime import datetime, timezone
        try:
            vehicle = db.session.get(Vehicle, vehicle_id)
            if not vehicle:
                raise NotFoundError(
                    message="Vehicle not found",
                    resource_type="vehicle",
                    resource_id=vehicle_id
                )

            action = status.lower().strip()
            valid_statuses = ('active', 'pending', 'clarification_requested', 'suspended', 'rejected',
                              'maintenance', 'retired')
            if action not in valid_statuses:
                # Map common moderation strings to valid vehicle statuses
                status_map = {
                    'approved': 'active',
                    'verified': 'active',
                }
                mapped = status_map.get(action)
                if mapped is None:
                    raise ValidationError(
                        message=f"Invalid vehicle status: {action}",
                        field="status",
                    )
                action = mapped

            # Setting to 'active' requires verification checks
            if action == 'active':
                now = datetime.now(timezone.utc)
                
                # Insurance must be verified and not expired
                if not bool(getattr(vehicle, "insurance_verified", False)):
                    raise ValidationError(
                        message="Vehicle insurance must be verified before approval",
                        field="insurance_verified",
                    )
                insurance_expiry = getattr(vehicle, "insurance_expiry", None)
                if insurance_expiry is not None:
                    try:
                        if insurance_expiry.tzinfo is None:
                            insurance_expiry = insurance_expiry.replace(tzinfo=timezone.utc)
                        if insurance_expiry < now:
                            raise ValidationError(
                                message="Vehicle insurance has expired",
                                field="insurance_expiry",
                            )
                    except ValidationError:
                        raise
                    except Exception:
                        raise ValidationError(
                            message="Invalid insurance expiry date",
                            field="insurance_expiry",
                        )
                
                # Roadworthiness must not be expired
                roadworthiness_expiry = getattr(vehicle, "roadworthiness_expiry", None)
                if roadworthiness_expiry is not None:
                    try:
                        if roadworthiness_expiry.tzinfo is None:
                            roadworthiness_expiry = roadworthiness_expiry.replace(tzinfo=timezone.utc)
                        if roadworthiness_expiry < now:
                            raise ValidationError(
                                message="Vehicle roadworthiness certificate has expired",
                                field="roadworthiness_expiry",
                            )
                    except ValidationError:
                        raise
                    except Exception:
                        raise ValidationError(
                            message="Invalid roadworthiness expiry date",
                            field="roadworthiness_expiry",
                        )

            vehicle.status = action
            db.session.commit()

            cache.delete(f"{self.cache_prefix}:vehicle:{vehicle_id}")
            self._invalidate_provider_caches()

            return {
                'success': True,
                'message': f'Vehicle status updated to {action}',
                'data': {'vehicle_id': vehicle_id, 'status': action}
            }

        except (NotFoundError, ValidationError) as e:
            db.session.rollback()
            raise
        except SQLAlchemyError as e:
            db.session.rollback()
            logger.error(
                "Vehicle status update failed for vehicle_id=%s status=%s: %s",
                vehicle_id, status, e, exc_info=True,
            )
            raise ServiceUnavailableError(
                message="Vehicle status update unavailable",
                service_name="vehicle",
                retry_after=60,
            )

    # ===========================================================================
    # AVAILABLE DRIVERS QUERY
    # ===========================================================================

    def get_available_drivers(self, zone: Optional[str] = None,
                              vehicle_class: Optional[str] = None,
                              limit: int = 50) -> List[Dict[str, Any]]:
        """Return up to `limit` available driver candidates for ranking.

        THIS METHOD IS A POOL SELECTOR, NOT A RANKER.

        Ordering, proximity scoring, freshness filtering, and
        final selection happen in
        MatchingService._rank_drivers_for_booking. This method
        only returns a superset of candidates that pass the
        base eligibility filters (deleted, online, available,
        approved).

        Because the pool is unordered and the ranker applies a
        score threshold, `limit` must be large enough that the
        geographically closest and freshest drivers are unlikely
        to be truncated before the ranker sees them.

        DO NOT add ORDER BY here — there is no product-level
        ordering rule at the pool level. Any concrete ordering
        would silently bias the ranker by pre-truncating the
        candidate set.

        DO NOT cache this method — deliberate.

        The matching pipeline filters on `location_updated_at`
        freshness (see MatchingService._rank_drivers_for_booking
        and TrackingService.LOCATION_TTL_SECONDS = 300). Caching
        this result for any TTL would return stale timestamps to
        the freshness filter and silently corrupt matches.

        If DB load becomes a problem, add explicit cache
        invalidation in TrackingService.update_location —
        do NOT add @cached_query here.
        """
        try:
            query = DriverProfile.query.options(
                joinedload(DriverProfile.user).joinedload(User.profile),
            ).filter(
                DriverProfile.is_deleted == False,  # noqa: E712
                DriverProfile.is_online == True,    # noqa: E712
                DriverProfile.is_available == True, # noqa: E712
                DriverProfile.compliance_status == ComplianceStatus.APPROVED
            )

            if zone:
                query = query.filter(
                    DriverProfile.operational_zones.contains([zone])
                )

            if vehicle_class:
                # Class-specific selection is determined by the actual
                # currently assigned vehicle class, never by the legacy
                # DriverProfile.vehicle_classes declaration. Require exactly
                # one active assignment so an ambiguous driver cannot enter
                # or duplicate supply.
                class_value = str(
                    getattr(vehicle_class, "value", vehicle_class)
                ).strip().lower()
                try:
                    class_enum = VehicleClass(class_value)
                except ValueError:
                    return []

                single_active_assignment = (
                    select(DriverVehicleHistory.driver_id)
                    .where(
                        DriverVehicleHistory.ended_at.is_(None),
                        DriverVehicleHistory.is_deleted.is_(False),
                    )
                    .group_by(DriverVehicleHistory.driver_id)
                    .having(func.count(DriverVehicleHistory.id) == 1)
                )
                assigned_class_matches = (
                    select(DriverVehicleHistory.driver_id)
                    .join(Vehicle, Vehicle.id == DriverVehicleHistory.vehicle_id)
                    .where(
                        DriverVehicleHistory.ended_at.is_(None),
                        DriverVehicleHistory.is_deleted.is_(False),
                        Vehicle.is_deleted.is_(False),
                        Vehicle.vehicle_class == class_enum,
                    )
                )
                query = query.filter(
                    DriverProfile.id.in_(single_active_assignment),
                    DriverProfile.id.in_(assigned_class_matches),
                )

            drivers = query.limit(limit).all()

            return [
                {
                    'driver_id': driver.id,
                    'driver_code': driver.driver_code,
                    'user': {
                        'name': driver.user.display_name if driver.user else 'Unknown',
                        'phone': driver.user.phone if driver.user else None
                    },
                    'vehicle': {
                        'license_plate': driver.current_vehicle.license_plate if driver.current_vehicle else None,
                        'vehicle_class': driver.current_vehicle.vehicle_class.value if driver.current_vehicle else None
                    },
                    'vehicle_id': driver.current_vehicle.id if driver.current_vehicle else None,
                    'vehicle_classes': driver.vehicle_classes or [],
                    'average_rating': float(driver.average_rating) if driver.average_rating else 0.0,
                    'acceptance_rate': float(driver.acceptance_rate) if driver.acceptance_rate is not None else 100.0,
                    'service_types': driver.service_types or [],
                    'current_location': driver.last_location if isinstance(driver.last_location, dict) else None,
                    'location_updated_at': driver.location_updated_at.isoformat() if driver.location_updated_at else None,
                }
                for driver in drivers
            ]

        except Exception as e:
            logger.error(f"Error getting available drivers: {e}", exc_info=True)
            return []

    # ===========================================================================
    # HELPER METHODS
    # ===========================================================================

    def _generate_vehicle_qr_code(self, owner_type: str, owner_id: int,
                                  vehicle_data: Dict[str, Any]) -> str:
        """Generate QR code hash for vehicle"""
        unique_data = f"{owner_type}:{owner_id}:{vehicle_data.get('license_plate', '')}:{secrets.token_hex(16)}"
        return hashlib.sha256(unique_data.encode()).hexdigest()

    def _generate_temporary_plate(self) -> str:
        """Generate temporary license plate"""
        import string
        random_part = ''.join(secrets.choice(string.ascii_uppercase + string.digits)
                              for _ in range(6))
        return f"TEMP-{random_part}"

    def _get_next_steps(self, driver: DriverProfile) -> List[Dict[str, Any]]:
        """Get next steps for driver"""
        steps = []

        if driver.verification_tier == VerificationTier.PENDING:
            steps.append({
                'step': 'complete_verification',
                'title': 'Complete Verification',
                'priority': 'high'
            })

        # Check if the driver has any registered vehicles via the
        # owner_type='driver' / owner_id=DriverProfile.id relationship.
        has_vehicle = Vehicle.query.filter_by(
            owner_type='driver',
            owner_id=driver.id,
            is_deleted=False,
        ).first() is not None
        if not has_vehicle:
            steps.append({
                'step': 'register_vehicle',
                'title': 'Register Vehicle',
                'priority': 'high'
            })

        steps.append({
            'step': 'set_availability',
            'title': 'Set Availability',
            'priority': 'low'
        })

        return steps

    def _invalidate_driver_caches(self, driver_id: int):
        """Invalidate driver-specific caches"""
        cache.delete(f"{self.cache_prefix}:driver:{driver_id}")

    def _invalidate_available_drivers_cache(self):
        """Invalidate available drivers cache"""
        try:
            for key in cache.cache._client.scan_iter(f"{self.cache_prefix}:available_drivers:*"):
                cache.delete(key)
        except Exception:
            pass

    def _invalidate_provider_caches(self):
        """Invalidate all provider caches"""
        try:
            for key in cache.cache._client.scan_iter(f"{self.cache_prefix}:*"):
                cache.delete(key)
        except Exception:
            pass


# ===========================================================================
# INITIALIZATION
# ===========================================================================

def init_provider_service():
    """Initialize provider service"""
    try:
        # Register with dependency container if available
        try:
            from app.core.di import Container
            container = Container()
            container.register('provider_service', ProviderService, singleton=True)
        except ImportError:
            pass

        logger.info("✅ Provider Service Initialized")
        return ProviderService

    except Exception as e:
        logger.error(f"Failed to initialize provider service: {e}", exc_info=True)
        raise


# ===========================================================================
# Singleton getter
# ===========================================================================
from threading import Lock

_provider_service_instance = None
_provider_service_lock = Lock()


def get_provider_service() -> ProviderService:
    """Get singleton instance of ProviderService"""
    global _provider_service_instance
    if _provider_service_instance is None:
        with _provider_service_lock:
            if _provider_service_instance is None:
                _provider_service_instance = ProviderService()
                logger.debug("ProviderService singleton created")
    return _provider_service_instance
