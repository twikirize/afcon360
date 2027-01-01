#app/transport/models.py
"""
AFCON360 Transport Module - Production Ready Models
All production features implemented but disabled by default settings

TERMINOLOGY (CRITICAL):
  System User Account = User (app/identity/models/user.py)
                        - Core platform identity (authentication, roles, profile)
                        - Internal ID: user.id (BIGINT) - for DB relations/FKs only
                        - External ID: user.public_id (UUID) - for URLs/APIs

  Financial Account = AccountModel (app/wallet/models/ledger.py)
                      - Money/ledger account (balances, transactions, double-entry)
                      - Owned by User via User.wallet relationship (optional)

  Transport Participant Identity:
    Booking.user_id           → FK to User.id (System User Account who booked - NOT NULL currently)
    Booking.passenger_details → JSON list of passengers (can include non-User participants)
    Booking.group_leader_id   → FK to User.id (group booking leader)
    DriverProfile.user_id     → FK to User.id (System User Account of driver)

  Wallet/Payment Relationship:
    Booking.wallet_transaction_id → Transaction reference
    Booking.wallet_balance_used   → Amount paid from wallet
    NEVER use wallet balance for booking eligibility
"""

from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Optional, List, Dict, Any
from decimal import Decimal
from sqlalchemy.dialects.postgresql import TSVECTOR

import hashlib
import secrets
import uuid as uuid_lib

import sqlalchemy as sa
from sqlalchemy import (
    Index, UniqueConstraint, CheckConstraint, Enum as SQLEnum,
    ForeignKeyConstraint, event, and_,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID, ENUM as PgEnum
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import validates, relationship, backref
from sqlalchemy.sql import column, expression

from app.extensions import db
from app.models.base import BaseModel
# Note: geoalchemy2 is optional for PostGIS support
# Uncomment and install if spatial features are needed
# from geoalchemy2 import Geometry
from app.utils.id_kinds import IDKind
from app.utils.security import encrypt_field, decrypt_field
from app.utils.enums import (
    ServiceType as ServiceTypeEnum,
    BookingStatus as BookingStatusEnum,
    ComplianceStatus as ComplianceStatusEnum,
    PaymentStatus as PaymentStatusEnum,
    VehicleClass as VehicleClassEnum,
    IncidentSeverity as IncidentSeverityEnum,
    Currency as CurrencyEnum,
    ProviderType as ProviderTypeEnum,
    VerificationTier as VerificationTierEnum,
    CompensationModel as CompensationModelEnum,
    ContractStatus as ContractStatusEnum,
)

# Public re-exports: callers and tests import these enum names FROM this module
# (e.g. ``from app.transport.models import ServiceType``). The enum
# centralization imports them under ``*Enum`` aliases, which removes the public
# names from this module's namespace; rebind them here so the public import
# surface is preserved. These bind the same objects, so no divergence with the
# columns above.
ServiceType = ServiceTypeEnum
BookingStatus = BookingStatusEnum
ComplianceStatus = ComplianceStatusEnum
PaymentStatus = PaymentStatusEnum
VehicleClass = VehicleClassEnum
IncidentSeverity = IncidentSeverityEnum
Currency = CurrencyEnum
ProviderType = ProviderTypeEnum
VerificationTier = VerificationTierEnum
CompensationModel = CompensationModelEnum
ContractStatus = ContractStatusEnum


# ===========================================================================
# SHARED PYTHON ENUMS AND TRANSPORT-SPECIFIC ENUMS
# ===========================================================================
# Shared Python enum classes are defined canonically in app/utils/enums.py
# and re-exported above. Their declarations centralize member names/values;
# they do not determine physical database storage by themselves. The column
# mappings below preserve each field's configured native PostgreSQL ENUM or
# String/VARCHAR representation. Verify physical schemas independently.
#
# PassengerStatus remains a transport-specific Python enum. Its mapped status
# column uses VARCHAR; this model declaration does not define a CHECK
# constraint, so physical constraint presence must be verified separately.
# ===========================================================================

class PassengerStatus(str, Enum):
    """Transport passenger lifecycle.

    Distinguishes a Transport participant that is still linked to a System
    User Account (LINKED) from one that exists accountless pending a secure
    claim (PENDING / CLAIMED).
    """
    PENDING = 'pending'
    CONFIRMED = 'confirmed'
    ASSIGNED = 'assigned'
    CLAIMED = 'claimed'
    LINKED = 'linked'
    CANCELLED = 'cancelled'


# ===========================================================================
# Shared enum classes above are re-exported from app.utils.enums. Keep only
# transport-specific Python-only enums (such as PassengerStatus) defined here.
# ===========================================================================

# ===========================================================================
# MIXINS (Reusable functionality)
# ===========================================================================

class TimestampMixin:
    """Automatic timestamp fields"""
    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )
    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False
    )
    deleted_at = db.Column(db.DateTime(timezone=True), nullable=True, index=True)


class AuditMixin:
    """Audit trail fields"""
    created_by = db.Column(db.BigInteger, db.ForeignKey("users.id"))
    updated_by = db.Column(db.BigInteger, db.ForeignKey("users.id"))
    version = db.Column(db.Integer, default=1, nullable=False)


class SoftDeleteMixin:
    """Soft delete functionality"""
    is_deleted = db.Column(db.Boolean, default=False, nullable=False, index=True)

    @hybrid_property
    def is_active(self):
        return not self.is_deleted

    @is_active.expression
    def is_active(cls):
        return expression.not_(cls.is_deleted)


# ===========================================================================
# BASE MODELS
# ===========================================================================

class TransportBase(BaseModel):
    """Abstract base model for all transport entities"""
    __abstract__ = True

    # Tenant isolation for multi-tenant setup
    tenant_id = db.Column(db.String(50), nullable=False, default='default')

    # Optimistic concurrency control
    version = db.Column(db.Integer, default=1, nullable=False)

    def to_dict(self, include: Optional[List[str]] = None, exclude: Optional[List[str]] = None):
        """Safe serialization with field control"""
        from app.core.serializers import ModelSerializer

        return ModelSerializer.serialize(self, include=include, exclude=exclude)


# ===========================================================================
# DRIVER PROFILES (Production)
# ===========================================================================

class DriverProfile(TransportBase, AuditMixin):
    """Individual driver with complete verification tracking"""
    __tablename__ = "driver_profiles"
    __table_args__ = (
        # Composite indexes for common queries
        Index("ix_driver_user_id", "user_id", unique=True),
        Index("ix_driver_status", "verification_tier", "compliance_status", "is_deleted"),
        Index("ix_driver_online", "is_online", "is_available", "last_seen_at"),

        # Partial indexes for performance
        Index("ix_driver_not_deleted", "is_deleted", postgresql_where=column("is_deleted") == expression.false()),
        Index("ix_driver_deleted", "is_deleted"),

        # Foreign key constraints
        ForeignKeyConstraint(
            ["user_id"], ["users.id"],
            ondelete="RESTRICT",
            name="fk_driver_user"
        ),

        # Check constraints
        CheckConstraint(
            "reliability_score >= 0 AND reliability_score <= 100",
            name="chk_driver_reliability_score"
        ),
        CheckConstraint(
            "safety_score >= 0 AND safety_score <= 100",
            name="chk_driver_safety_score"
        ),
    )

    # Core identity
    user_id = db.Column(db.BigInteger, nullable=False, unique=True)
    driver_code = db.Column(db.String(20), unique=True, nullable=False, index=True)

    # Verification tracking
    verification_tier = db.Column(
        PgEnum(VerificationTierEnum, name="verificationtier", create_type=False),
        default=VerificationTierEnum.PENDING,
        nullable=False,
        index=True
    )
    compliance_status = db.Column(
        PgEnum(ComplianceStatusEnum, name="compliancestatus", create_type=False),
        default=ComplianceStatusEnum.PENDING_REVIEW,
        nullable=False,
        index=True
    )

    # Document verification (encrypted at rest)
    license_number_encrypted = db.Column(db.Text, nullable=True)
    license_verified = db.Column(db.Boolean, default=False, nullable=False)
    license_verified_at = db.Column(db.DateTime(timezone=True))
    license_verified_by = db.Column(db.BigInteger, db.ForeignKey("users.id"))#change to admin users.d when created later
    license_expiry = db.Column(db.DateTime(timezone=True))

    police_clearance_verified = db.Column(db.Boolean, default=False, nullable=False)
    police_clearance_date = db.Column(db.DateTime(timezone=True))
    background_check_status = db.Column(db.String(20), default='pending')
    background_check_reference = db.Column(db.String(100))

    # Performance metrics
    reliability_score = db.Column(db.Integer, default=80, nullable=False)
    safety_score = db.Column(db.Integer, default=80, nullable=False)
    acceptance_rate = db.Column(db.Numeric(5, 2), default=100.00)  # Percentage
    cancellation_rate = db.Column(db.Numeric(5, 2), default=0.00)  # Percentage

    # Trip statistics
    total_trips = db.Column(db.Integer, default=0, nullable=False)
    completed_trips = db.Column(db.Integer, default=0, nullable=False)
    total_duration_minutes = db.Column(db.Integer, default=0)
    total_distance_km = db.Column(db.Numeric(10, 2), default=0)

    # Ratings
    average_rating = db.Column(db.Numeric(3, 2), default=0.00)
    total_ratings = db.Column(db.Integer, default=0)
    rating_distribution = db.Column(JSONB, default=lambda: {'1': 0, '2': 0, '3': 0, '4': 0, '5': 0})

    # Capabilities and preferences
    languages_spoken = db.Column(JSONB, default=lambda: ['en'], nullable=False)
    # Deprecated: the assigned Vehicle is the sole authority for the driver's
    # vehicle class. Retained for compatibility; new profiles default to [].
    vehicle_classes = db.Column(JSONB, default=lambda: [], nullable=False)
    service_types = db.Column(JSONB, default=lambda: ['on_demand'], nullable=False)

    operational_zones = db.Column(JSONB, default=lambda: [], nullable=False)
    preferred_zones = db.Column(JSONB, default=lambda: [], nullable=False)
    blacklisted_zones = db.Column(JSONB, default=lambda: [], nullable=False)

    max_passenger_capacity = db.Column(db.Integer, default=4, nullable=False)
    max_luggage_capacity = db.Column(db.Integer, default=2, nullable=False)

    # Operational settings
    is_online = db.Column(db.Boolean, default=False, nullable=False, index=True)
    is_available = db.Column(db.Boolean, default=False, nullable=False, index=True)
    last_seen_at = db.Column(db.DateTime(timezone=True))
    last_location = db.Column(JSONB)  # Encrypted in application layer
    location_updated_at = db.Column(db.DateTime(timezone=True))

    auto_accept_bookings = db.Column(db.Boolean, default=False)
    max_concurrent_bookings = db.Column(db.Integer, default=1)

    # Financial
    wallet_balance = db.Column(db.Numeric(10, 2), default=0.00)
    total_earnings = db.Column(db.Numeric(10, 2), default=0.00)
    commission_rate = db.Column(db.Numeric(5, 2), default=15.00)  # Percentage

    # Compliance flags
    requires_retraining = db.Column(db.Boolean, default=False)
    last_training_date = db.Column(db.DateTime(timezone=True))
    next_training_due = db.Column(db.DateTime(timezone=True))

    # Emergency contact
    emergency_contact_name = db.Column(db.String(100))
    emergency_contact_phone = db.Column(db.String(20))
    emergency_contact_relationship = db.Column(db.String(50))

    # Metadata
    driver_metadata = db.Column("metadata",JSONB, default=lambda: {})

    # Relationships
    user = relationship("User",foreign_keys=[user_id],backref=backref("driver_profile", uselist=False))

    # The vehicles this driver owns (as primary/owner)
    owned_vehicles = relationship(
        "Vehicle",
        primaryjoin="and_(Vehicle.owner_id==DriverProfile.id, Vehicle.owner_type=='driver')",
        foreign_keys="Vehicle.owner_id",
        backref="vehicle_owner",
        viewonly=True  # This is read-only to avoid confusion
    )


    # Index for full-text search
    __ts_vector__ = db.Column(
        TSVECTOR,
        db.Computed(
            "to_tsvector('english', "
            "COALESCE(driver_code, '') || ' ' || "
            "COALESCE(license_number_encrypted, ''))",
            persisted=True
        )
    )
    # Add this inside the DriverProfile class, with the other relationships

    # Complete driving history (all vehicles they've ever driven)
    driving_history = relationship(
        "DriverVehicleHistory",
        foreign_keys="DriverVehicleHistory.driver_id",
        back_populates="driver",
        order_by="desc(DriverVehicleHistory.started_at)"
    )
    # All vehicles this driver has ever driven (through history) - ADD THIS
    vehicles = relationship(
        "Vehicle",
        secondary="driver_vehicle_history",
        primaryjoin="DriverProfile.id==DriverVehicleHistory.driver_id",
        secondaryjoin="Vehicle.id==DriverVehicleHistory.vehicle_id",
        viewonly=True
    )
    # Organisations this driver belongs to (through the association table)
    organisations = relationship(
        "OrganisationTransportProfile",
        secondary="organisation_drivers",
        back_populates="drivers",
        viewonly=True  # Read-only to avoid conflicts
    )

    # Marketplace applications submitted by this driver
    marketplace_applications = relationship(
        "DriverVehicleApplication",
        foreign_keys="DriverVehicleApplication.driver_id",
        back_populates="driver",
        order_by="desc(DriverVehicleApplication.applied_at)",
    )

    # Marketplace applications approved for this driver
    approved_applications = relationship(
        "DriverVehicleApplication",
        foreign_keys="DriverVehicleApplication.approved_driver_id",
        back_populates="approved_driver",
    )

    # Active and past vehicle contracts for this driver
    vehicle_contracts = relationship(
        "VehicleContract",
        foreign_keys="VehicleContract.driver_id",
        back_populates="driver",
        order_by="desc(VehicleContract.start_date)",
    )

    # Get current active assignment (if any)
    @property
    def current_assignment(self):
        """Get the current active driving assignment.

        Excludes ended relationships and soft-deleted history rows.
        """
        from sqlalchemy import and_
        return DriverVehicleHistory.query.filter(
            and_(
                DriverVehicleHistory.driver_id == self.id,
                DriverVehicleHistory.ended_at == None,  # noqa: E711
                DriverVehicleHistory.is_deleted == False,  # noqa: E712
            )
        ).first()



    @validates('license_number_encrypted')
    def encrypt_license_number(self, key, value):
        """Encrypt license number before storage"""
        if value and not value.startswith('enc:'):
            return encrypt_field(value)
        return value

    @hybrid_property
    def license_number(self):
        """Decrypt license number for authorized access"""
        if self.license_number_encrypted and self.license_number_encrypted.startswith('enc:'):
            return decrypt_field(self.license_number_encrypted)
        return self.license_number_encrypted

    @license_number.setter
    def license_number(self, value):
        self.license_number_encrypted = encrypt_field(value) if value else None

    @hybrid_property
    def is_fully_verified(self):
        """Check if driver is fully verified"""
        return (
                self.verification_tier == VerificationTier.PLATFORM_VERIFIED and
                self.compliance_status == ComplianceStatus.APPROVED and
                self.license_verified and
                self.police_clearance_verified
        )

    @is_fully_verified.expression
    def is_fully_verified(cls):
        return expression.and_(
            cls.verification_tier == VerificationTier.PLATFORM_VERIFIED,
            cls.compliance_status == ComplianceStatus.APPROVED,
            cls.license_verified == True,
            cls.police_clearance_verified == True
        )

    def update_location(self, latitude: float, longitude: float, accuracy: float = 0.0):
        """Update driver location with validation"""
        from app.core.validators import validate_coordinates

        validate_coordinates(latitude, longitude)

        self.last_location = {
            'latitude': latitude,
            'longitude': longitude,
            'accuracy': accuracy,
            'updated_at': datetime.now(timezone.utc).isoformat()
        }
        self.location_updated_at = datetime.now(timezone.utc)

    @property
    def current_vehicle(self):
        """The driver's current authorized vehicle, or None.

        Excludes ended relationships and soft-deleted history/vehicle rows.
        """
        return next(
            (
                h.vehicle
                for h in self.driving_history
                if h.ended_at is None
                and not h.is_deleted
                and h.vehicle is not None
                and not h.vehicle.is_deleted
            ),
            None,
        )


# ===========================================================================
# ORGANISATIONS
# ===========================================================================
class OrganisationTransportProfile(TransportBase, AuditMixin):
    """Organisation transport provider with fleet management"""
    __tablename__ = "organisation_transport_profiles"
    __table_args__ = (
        # Composite indexes for common queries
        Index("ix_org_profile_org_id", "organisation_id", unique=True),
        Index("ix_org_profile_status", "registration_type", "compliance_status", "is_deleted"),

        # Partial indexes for performance
        Index("ix_org_not_deleted", "is_deleted", postgresql_where=column("is_deleted") == expression.false()),
        Index("ix_org_verified", "registration_type",
              postgresql_where=column("registration_type").in_(['platform_verified', 'event_certified'])),
        Index("ix_org_deleted", "is_deleted"),

        # Business rule constraints
        CheckConstraint(
            "registration_type != 'hotel_fleet' OR can_provide_on_demand = FALSE",
            name="chk_hotel_no_on_demand"
        ),
        CheckConstraint(
            "registration_type != 'tour_operator' OR can_provide_on_demand = FALSE",
            name="chk_tour_no_on_demand"
        ),
        CheckConstraint(
            "fleet_size >= 0",
            name="chk_fleet_size_positive"
        ),
    )

    # Core identity
    organisation_id = db.Column(db.BigInteger, db.ForeignKey("organisations.id"), nullable=False, unique=True)
    registration_type = db.Column(db.String(50), nullable=False, index=True)
    business_license_number = db.Column(db.String(100))
    tax_identification_number = db.Column(db.String(50))

    # Verification
    compliance_status = db.Column(
        PgEnum(ComplianceStatusEnum, name="compliancestatus", create_type=False),
        default=ComplianceStatusEnum.PENDING_REVIEW,
        nullable=False,
        index=True
    )
    license_verified = db.Column(db.Boolean, default=False, nullable=False)
    insurance_verified = db.Column(db.Boolean, default=False, nullable=False)
    insurance_expiry = db.Column(db.DateTime(timezone=True))
    insurance_coverage_amount = db.Column(db.Numeric(12, 2))

    # Performance metrics
    reliability_score = db.Column(db.Integer, default=80, nullable=False)
    safety_score = db.Column(db.Integer, default=80, nullable=False)
    average_rating = db.Column(db.Numeric(3, 2), default=0.00)
    total_bookings = db.Column(db.Integer, default=0)
    completed_bookings = db.Column(db.Integer, default=0)

    # Capabilities
    can_provide_airport_transfers = db.Column(db.Boolean, default=False)
    can_provide_stadium_shuttles = db.Column(db.Boolean, default=False)
    can_provide_hotel_transfers = db.Column(db.Boolean, default=False)
    can_provide_city_tours = db.Column(db.Boolean, default=False)
    can_provide_on_demand = db.Column(db.Boolean, default=False)

    # Fleet management
    fleet_size = db.Column(db.Integer, default=0)
    available_fleet_size = db.Column(db.Integer, default=0)
    max_group_size = db.Column(db.Integer, default=20)
    total_passenger_capacity = db.Column(db.Integer, default=0)

    # Operational
    operational_zones = db.Column(JSONB, default=lambda: [], nullable=False)
    languages_supported = db.Column(JSONB, default=lambda: ['en'], nullable=False)
    service_hours = db.Column(JSONB, default=lambda: {
        'monday': {'start': '06:00', 'end': '22:00'},
        'tuesday': {'start': '06:00', 'end': '22:00'},
        'wednesday': {'start': '06:00', 'end': '22:00'},
        'thursday': {'start': '06:00', 'end': '22:00'},
        'friday': {'start': '06:00', 'end': '23:00'},
        'saturday': {'start': '07:00', 'end': '23:00'},
        'sunday': {'start': '08:00', 'end': '22:00'}
    })

    # Contact information
    transport_manager_name = db.Column(db.String(100))
    transport_manager_phone = db.Column(db.String(20))
    transport_manager_email = db.Column(db.String(255))

    # Financial
    commission_rate = db.Column(db.Numeric(5, 2), default=12.00)  # Percentage
    payment_terms_days = db.Column(db.Integer, default=7)

    # Status
    accepts_bookings = db.Column(db.Boolean, default=True, nullable=False)
    is_suspended = db.Column(db.Boolean, default=False, nullable=False)

    # Metadata
    org_metadata = db.Column(JSONB, default=lambda: {})

    # Relationships
    organisation = relationship(
        "Organisation",
        foreign_keys=[organisation_id],
        backref=backref("transport_profile", uselist=False)
    )
    fleet_vehicles = relationship(
        "Vehicle",
        primaryjoin="and_(OrganisationTransportProfile.organisation_id==Vehicle.owner_id, "
                    "Vehicle.owner_type=='organisation')",
        foreign_keys="[Vehicle.owner_id]",
        # NO uselist here - defaults to True (one-to-many)
        viewonly=True,
        back_populates="organisation_owner"
    )
    drivers = relationship(
        "DriverProfile",
        secondary="organisation_drivers",
        back_populates="organisations"
    )


# ===========================================================================
# VEHICLES (Production)
# ===========================================================================

class Vehicle(TransportBase):
    """Vehicle with complete tracking and maintenance"""
    __tablename__ = "transport_vehicles"
    __table_args__ = (
        # Composite indexes for common queries
        Index("ix_vehicle_plate", "license_plate", unique=True),
        Index("ix_vehicle_owner", "owner_type", "owner_id"),
        Index("ix_vehicle_status", "status", "is_available", "is_deleted"),
        Index("ix_vehicle_class", "vehicle_class", "status"),
        Index("ix_vehicle_location", "current_location"),

        # Check constraints
        CheckConstraint(
            "passenger_capacity > 0 AND passenger_capacity <= 100",
            name="chk_passenger_capacity"
        ),
        CheckConstraint(
            "year >= 2000 AND year <= EXTRACT(YEAR FROM CURRENT_DATE) + 1",
            name="chk_vehicle_year"
        ),
    )

    # Ownership
    owner_type = db.Column(db.String(20), nullable=False)
    owner_id = db.Column(db.BigInteger, nullable=False)

    # Identification
    license_plate = db.Column(db.String(20), unique=True, nullable=False)
    vin_number = db.Column(db.String(17))  # Vehicle Identification Number
    registration_number = db.Column(db.String(50))

    # Specifications
    make = db.Column(db.String(50), nullable=False)
    model = db.Column(db.String(50), nullable=False)
    year = db.Column(db.Integer, nullable=False)
    color = db.Column(db.String(30))
    vehicle_type = db.Column(db.String(30), nullable=False)
    vehicle_class = db.Column(PgEnum(VehicleClassEnum, name="vehicleclass", create_type=False), nullable=False)

    # Capacity
    passenger_capacity = db.Column(db.Integer, nullable=False)
    max_passenger_capacity = db.Column(db.Integer)
    luggage_capacity = db.Column(db.Integer)
    luggage_space_cubic_meters = db.Column(db.Numeric(5, 2))

    # Compliance and insurance
    insurance_policy_number = db.Column(db.String(100))
    insurance_provider = db.Column(db.String(100))
    insurance_verified = db.Column(db.Boolean, default=False, nullable=False)
    insurance_expiry = db.Column(db.DateTime(timezone=True))
    insurance_coverage_amount = db.Column(db.Numeric(12, 2))

    roadworthiness_certificate = db.Column(db.String(100))
    roadworthiness_expiry = db.Column(db.DateTime(timezone=True))
    last_inspection_date = db.Column(db.DateTime(timezone=True))
    next_inspection_due = db.Column(db.DateTime(timezone=True))



    # Features and amenities
    features = db.Column(JSONB, default=lambda: {
        'ac': True,
        'music_system': True,
        'charging_ports': True,
        'wifi': False,
        'refreshments': False
    })
    accessibility_features = db.Column(JSONB, default=lambda: [])
    safety_features = db.Column(JSONB, default=lambda: [
        'seatbelts',
        'first_aid_kit',
        'fire_extinguisher',
        'emergency_exits'
    ])

    # Tracking and location
    current_location = db.Column(JSONB)
    last_location_update = db.Column(db.DateTime(timezone=True))
    is_trackable = db.Column(db.Boolean, default=False, nullable=False)
    tracking_device_id = db.Column(db.String(100))

    # Safety and verification
    qr_code_hash = db.Column(db.String(64), unique=True, index=True)
    verification_code = db.Column(db.String(10))

    # Maintenance
    odometer_reading_km = db.Column(db.Integer, default=0)
    last_service_km = db.Column(db.Integer)
    next_service_km = db.Column(db.Integer)
    last_service_date = db.Column(db.DateTime(timezone=True))
    next_service_date = db.Column(db.DateTime(timezone=True))
    maintenance_status = db.Column(db.String(20), default='ok')

    # Status
    status = db.Column(db.String(20), default='pending', nullable=False)
    is_available = db.Column(db.Boolean, default=True, nullable=False, index=True)
    is_reserved = db.Column(db.Boolean, default=False, nullable=False)

    # Clarification / resubmission tracking
    clarification_reason = db.Column(db.Text, nullable=True)
    clarification_requested_at = db.Column(db.DateTime(timezone=True), nullable=True)
    clarification_requested_by = db.Column(db.BigInteger, db.ForeignKey('users.id'), nullable=True)

    # Current assignment
    current_booking_id = db.Column(db.BigInteger) #Removed the foreign key db.ForeignKey("transport_bookings.id"))

    # Images
    photo_urls = db.Column(JSONB, default=lambda: [])
    document_urls = db.Column(JSONB, default=lambda: {
        'insurance': None,
        'registration': None,
        'inspection': None
    })

    # Relationships
    # The driver who owns this vehicle
    owner_driver = relationship(
        "DriverProfile",
        primaryjoin="and_(Vehicle.owner_id==DriverProfile.id, Vehicle.owner_type=='driver')",
        foreign_keys=[owner_id],
        back_populates="owned_vehicles",
        overlaps="fleet_vehicles"
    )
    organisation_owner = relationship(
        "OrganisationTransportProfile",
        primaryjoin="and_(Vehicle.owner_id==OrganisationTransportProfile.organisation_id, "
                    "Vehicle.owner_type=='organisation')",
        foreign_keys=[owner_id],
        uselist=False,  # CRITICAL: This makes it many-to-one from Vehicle's perspective
        viewonly=True,
        back_populates="fleet_vehicles"
    )
    # Complete driving history (all drivers who've driven this vehicle)
    driving_history = relationship(
        "DriverVehicleHistory",
        foreign_keys="DriverVehicleHistory.vehicle_id",
        back_populates="vehicle",
        order_by="desc(DriverVehicleHistory.started_at)",
        cascade="all, delete-orphan",
    )

    # All drivers who have driven this vehicle (through history) - ADD THIS
    drivers = relationship(
        "DriverProfile",
        secondary="driver_vehicle_history",
        primaryjoin="Vehicle.id==DriverVehicleHistory.vehicle_id",
        secondaryjoin="DriverProfile.id==DriverVehicleHistory.driver_id",
        viewonly=True
    )

    # Marketplace listing for this vehicle (if listed)
    marketplace_listing = relationship(
        "VehicleMarketplaceListing",
        foreign_keys="VehicleMarketplaceListing.vehicle_id",
        back_populates="vehicle",
        uselist=False,
        cascade="all, delete-orphan",
    )

    def generate_qr_code(self):
        """Generate secure QR code hash"""
        import hashlib
        import secrets

        if not self.qr_code_hash:
            unique_data = f"{self.id}:{self.license_plate}:{secrets.token_hex(16)}"
            self.qr_code_hash = hashlib.sha256(unique_data.encode()).hexdigest()

        return self.qr_code_hash

    @validates('current_location')
    def validate_location(self, key, value):
        """Validate geographic coordinates stored as JSONB"""
        if value and isinstance(value, dict):
            lat = value.get('latitude')
            lng = value.get('longitude')
            if lat is not None and not (-90 <= lat <= 90):
                raise ValueError("Invalid latitude value")
            if lng is not None and not (-180 <= lng <= 180):
                raise ValueError("Invalid longitude value")
        return value

    # Get current active driver assignment (if any)
    @property
    def current_assignment(self):
        """Get the current active driver assignment.

        Excludes ended relationships and soft-deleted history rows.
        """
        from sqlalchemy import and_
        return DriverVehicleHistory.query.filter(
            and_(
                DriverVehicleHistory.vehicle_id == self.id,
                DriverVehicleHistory.ended_at == None,  # noqa: E711
                DriverVehicleHistory.is_deleted == False,  # noqa: E712
            )
        ).first()
    @property
    def current_driver(self):
        """The vehicle's current driver, or None.

        Excludes ended relationships and soft-deleted history/driver rows.
        """
        return next(
            (
                h.driver
                for h in self.driving_history
                if h.ended_at is None
                and not h.is_deleted
                and h.driver is not None
                and not h.driver.is_deleted
            ),
            None,
        )

    @property
    def current_booking(self):
        """Get the current active booking for this vehicle"""
        from sqlalchemy import and_
        # Since Booking is defined in the same file, we can use it directly
        # But to be safe, let's check if it's available
        # First, try to get Booking from the current module's globals
        import sys
        current_module = sys.modules[__name__]
        Booking = getattr(current_module, 'Booking', None)

        if Booking:
            return Booking.query.filter(
                and_(
                    Booking.assigned_vehicle_id == self.id,
                    Booking.status.in_([
                        BookingStatus.CONFIRMED,
                        BookingStatus.ASSIGNED,
                        BookingStatus.IN_PROGRESS,
                        BookingStatus.DRIVER_EN_ROUTE
                    ])
                )
            ).first()
        return None


# ===========================================================================
# TRANSPORT OFFERINGS (Catalog of available transport types)
# ===========================================================================

class TransportOffering(TransportBase):
    """Catalog of available transport offerings (vehicles/services)."""

    __tablename__ = "transport_offerings"

    __table_args__ = (
        Index("ix_offering_code", "code", unique=True),
        Index("ix_offering_active", "is_active", "is_deleted"),
        CheckConstraint("min_seats > 0", name="chk_offering_min_seats"),
        CheckConstraint("max_seats >= min_seats", name="chk_offering_max_ge_min"),
        CheckConstraint("default_seats >= min_seats AND default_seats <= max_seats",
                        name="chk_offering_default_valid"),
    )

    code = db.Column(db.String(50), nullable=False, unique=True, index=True)
    display_name = db.Column(db.String(100), nullable=False)
    min_seats = db.Column(db.Integer, nullable=False, default=1)
    max_seats = db.Column(db.Integer, nullable=False, default=1)
    default_seats = db.Column(db.Integer, nullable=False, default=1)
    booking_mode = db.Column(db.String(20), nullable=False, default="capacity")

    # Operational flags
    is_active = db.Column(db.Boolean, default=True, nullable=False, index=True)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False, index=True)

    # Metadata for vehicle eligibility
    offering_metadata = db.Column(JSONB, default=lambda: {})


# ===========================================================================
# DRIVER VEHICLE HISTORY (Track everything that happens)
# ===========================================================================

class DriverVehicleHistory(TransportBase):
    """Complete history of which driver drove which vehicle and when"""
    __tablename__ = "driver_vehicle_history"
    __table_args__ = (
        Index("ix_driver_vehicle_history_driver", "driver_id", "started_at"),
        Index("ix_driver_vehicle_history_vehicle", "vehicle_id", "started_at"),
        Index("ix_driver_vehicle_history_active", "ended_at"),
        Index(
            "ix_unique_active_vehicle",
            "vehicle_id",
            unique=True,
            postgresql_where=column("ended_at").is_(None),
        ),
    )
    # Who and What
    driver_id = db.Column(db.BigInteger, db.ForeignKey("driver_profiles.id"), nullable=False)
    vehicle_id = db.Column(db.BigInteger, db.ForeignKey("transport_vehicles.id"), nullable=False)

    # When
    started_at = db.Column(db.DateTime(timezone=True), nullable=False,
                           default=lambda: datetime.now(timezone.utc))
    ended_at = db.Column(db.DateTime(timezone=True), nullable=True)

    # Why did this assignment happen?
    assignment_reason = db.Column(db.String(50),
                                  nullable=False)  # 'shift_start', 'breakdown_replacement', 'reassignment', 'ownership_change'

    # What was the situation?
    notes = db.Column(db.Text)  # Any extra details

    # Who authorized this change?
    authorized_by = db.Column(db.BigInteger, db.ForeignKey("users.id"), nullable=True)  # admin, manager, etc.

    # For breakdown scenarios
    was_breakdown = db.Column(db.Boolean, default=False)
    breakdown_reason = db.Column(db.String(100))  # 'mechanical', 'accident', 'flat_tire', etc.
    replacement_vehicle_id = db.Column(db.BigInteger, db.ForeignKey("transport_vehicles.id"), nullable=True)

    # Relationships
    driver = relationship("DriverProfile", foreign_keys=[driver_id], back_populates="driving_history")
    vehicle = relationship("Vehicle", foreign_keys=[vehicle_id], back_populates="driving_history")
    replacement_vehicle = relationship("Vehicle", foreign_keys=[replacement_vehicle_id])
    authorizer = relationship("User", foreign_keys=[authorized_by])

# ===========================================================================
# BOOKINGS (Production)
# ===========================================================================

class Booking(TransportBase):
    """Booking with full audit trail and financial tracking"""
    __tablename__ = "transport_bookings"
    __table_args__ = (
        # Performance indexes
        Index("ix_booking_user", "user_id", "created_at"),
        Index("ix_booking_provider", "provider_type", "provider_id", "status"),
        Index("ix_booking_status", "status", "created_at"),
        Index("ix_booking_dates", "pickup_time", "created_at"),
        Index("ix_booking_reference", "booking_reference", unique=True),
        Index("ix_booking_event", "event_id", "created_at"),

        # Spatial reference indexes
        Index("ix_booking_pickup", "pickup_point"),
        Index("ix_booking_dropoff", "dropoff_point"),

        # Foreign keys
        ForeignKeyConstraint(
            ['user_id'], ['users.id'],
            ondelete='RESTRICT',
            name='fk_booking_user'
        ),
        ForeignKeyConstraint(
            ['assigned_driver_id'], ['driver_profiles.id'],
            ondelete='SET NULL',
            name='fk_booking_driver'
        ),

        # Business rules
        CheckConstraint(
            "pickup_time > created_at - INTERVAL '5 minutes'",
            name="ck_pickup_time_sane"
        ),
        # PICKUP-TIME-AUTHORITY-P1 (Phase B): permissive mode-aware contract.
        CheckConstraint(
            "pickup_mode IS NULL OR pickup_mode IN ('instant', 'scheduled')",
            name="ck_pickup_mode_valid"
        ),
        CheckConstraint(
            "pickup_mode IS NULL OR pickup_mode = 'instant' "
            "OR pickup_time IS NOT NULL",
            name="ck_pickup_time_mode_aware"
        ),
        CheckConstraint(
            "passenger_count > 0 AND passenger_count <= 100",
            name="chk_passenger_count"
        ),
        CheckConstraint(
            "base_price >= 0",
            name="chk_base_price_positive"
        ),
        CheckConstraint(
            "final_price >= 0",
            name="chk_final_price_positive"
        ),
        Index('ix_booking_idem', 'idempotency_key', unique=True,
              postgresql_where=db.text("idempotency_key IS NOT NULL")),
        # --- Permanent convention: valid booking statuses (additive) ---
        # Carried to the database by scripts/sync_check_constraints.py
        # (Alembic cannot autogenerate CHECK ADDs). Values are the
        # BookingStatus lowercase .value strings, including NO_MATCH.
        CheckConstraint(
            "status IN ('draft', 'pending_payment', 'confirmed', 'assigned', "
            "'driver_en_route', 'pickup_arrived', 'in_progress', 'completed', "
            "'cancelled', 'no_show', 'disputed', 'no_match')",
            name="ck_transport_bookings_status",
        ),
        # --- MATCH-01-owned: reason required iff terminal no_match (additive) ---
        # NOTE: written against plain VARCHAR status (post ENUM→String
        # conversion). The ::text cast is no longer needed and is dropped
        # so the model text matches the synced DB text exactly.
        CheckConstraint(
            "(status = 'no_match' AND no_match_reason IS NOT NULL"
            " AND no_match_reason IN ('no_supply', 'all_rejected'))"
            " OR (status != 'no_match' AND no_match_reason IS NULL)",
            name="chk_no_match_reason",
        ),
        # --- BOOKING-LIFECYCLE-PERSISTENCE (Stage 3B, additive only) ---
        # Nullable-safe uniqueness: at most one converted Booking per
        # request and per cycle; NULLs (every pre-3B row) never conflict.
        Index('ix_booking_ride_request', 'ride_request_id', unique=True,
              postgresql_where=db.text("ride_request_id IS NOT NULL")),
        Index('ix_booking_search_cycle', 'search_cycle_id', unique=True,
              postgresql_where=db.text("search_cycle_id IS NOT NULL")),
    )

    # Identification
    booking_reference = db.Column(db.String(50), unique=True, nullable=False)
    external_reference = db.Column(db.String(100))  # For external platforms

    # User
    user_id = db.Column(db.BigInteger, nullable=False)
    user_type = db.Column(db.String(20), default='fan')  # fan, vip, staff

    # Provider
    provider_type = db.Column(PgEnum(ProviderTypeEnum, name="providertype", create_type=False), nullable=False)
    provider_id = db.Column(db.BigInteger, nullable=True)

    # External platform integration
    external_platform = db.Column(db.String(50))  # uber, bolt, etc.
    external_booking_id = db.Column(db.String(100))
    external_confirmation_code = db.Column(db.String(100))

    # Service details
    service_type = db.Column(PgEnum(ServiceTypeEnum, name="servicetype", create_type=False), nullable=False)
    service_subtype = db.Column(db.String(50))

    # Trip details
    pickup_location = db.Column(JSONB, nullable=False)
    pickup_point = db.Column(JSONB)

    pickup_address = db.Column(db.Text)
    pickup_instructions = db.Column(db.Text)
    pickup_contact_name = db.Column(db.String(100))
    pickup_contact_phone = db.Column(db.String(20))

    dropoff_location = db.Column(JSONB, nullable=False)
    dropoff_point = db.Column(JSONB)
    dropoff_address = db.Column(db.Text)
    dropoff_instructions = db.Column(db.Text)
    dropoff_contact_name = db.Column(db.String(100))
    dropoff_contact_phone = db.Column(db.String(20))

    # Timing
    # PICKUP-TIME-AUTHORITY-P1 (Phase B): persisted at creation.
    pickup_mode = db.Column(db.String(20))
    request_received_at = db.Column(db.DateTime(timezone=True))
    pickup_time = db.Column(db.DateTime(timezone=True), nullable=True, index=True)
    pickup_estimated_time = db.Column(db.DateTime(timezone=True))
    pickup_actual_time = db.Column(db.DateTime(timezone=True))
    dropoff_estimated_time = db.Column(db.DateTime(timezone=True))
    dropoff_actual_time = db.Column(db.DateTime(timezone=True))

    # Duration and distance
    estimated_duration_minutes = db.Column(db.Integer)
    actual_duration_minutes = db.Column(db.Integer)
    estimated_distance_km = db.Column(db.Numeric(8, 2))
    actual_distance_km = db.Column(db.Numeric(8, 2))

    # Passengers and luggage
    passenger_count = db.Column(db.Integer, nullable=False, default=1)
    passenger_details = db.Column(JSONB, default=lambda: [])
    luggage_count = db.Column(db.Integer, default=0)
    luggage_details = db.Column(JSONB, default=lambda: [])

    # Special requirements
    special_requirements = db.Column(JSONB, default=lambda: {})
    accessibility_requirements = db.Column(JSONB, default=lambda: [])

    # Pricing and payment
    base_price = db.Column(db.Numeric(10, 2), nullable=False)
    surge_multiplier = db.Column(db.Numeric(3, 2), default=1.00)
    distance_price = db.Column(db.Numeric(10, 2), default=0.00)
    time_price = db.Column(db.Numeric(10, 2), default=0.00)

    # Fees and taxes
    platform_fee = db.Column(db.Numeric(10, 2), default=0.00)
    service_fee = db.Column(db.Numeric(10, 2), default=0.00)
    tax_amount = db.Column(db.Numeric(10, 2), default=0.00)
    toll_fees = db.Column(db.Numeric(10, 2), default=0.00)
    parking_fees = db.Column(db.Numeric(10, 2), default=0.00)

    # Discounts and promotions
    promotion_discount = db.Column(db.Numeric(10, 2), default=0.00)
    loyalty_discount = db.Column(db.Numeric(10, 2), default=0.00)
    voucher_discount = db.Column(db.Numeric(10, 2), default=0.00)

    # Final amounts
    subtotal = db.Column(db.Numeric(10, 2), nullable=False)
    total_amount = db.Column(db.Numeric(10, 2), nullable=False)
    final_price = db.Column(db.Numeric(10, 2), nullable=False)

    # Currency
    currency = db.Column(PgEnum(CurrencyEnum, name="currency", create_type=False), default=CurrencyEnum.USD, nullable=False)
    exchange_rate = db.Column(db.Numeric(10, 6), default=1.000000)

    # Payment tracking
    payment_status = db.Column(PgEnum(PaymentStatusEnum, name="paymentstatus", create_type=False), default=PaymentStatusEnum.PENDING, nullable=False)
    payment_method = db.Column(db.String(50))
    payment_gateway = db.Column(db.String(50))
    payment_gateway_reference = db.Column(db.String(100))
    payment_captured_at = db.Column(db.DateTime(timezone=True))

    # Wallet integration
    wallet_transaction_id = db.Column(db.String(128))
    wallet_balance_used = db.Column(db.Numeric(10, 2), default=0.00)
    idempotency_key = db.Column(db.String(128), nullable=True)

    # Status — permanent convention (ENUM→String reference implementation):
    # Python BookingStatus enum (application API) -> VARCHAR storage ->
    # PostgreSQL CHECK barrier. No PostgreSQL ENUM (AGENTS.md §14).
    # Stored strings are the enum's lowercase .value strings, so API/JSON,
    # templates, JS maps and member comparisons behave exactly as before.
    status = db.Column(db.String(30), default=BookingStatus.DRAFT.value, nullable=False)
    # --- MATCH-01-owned: terminal matching-failure reason (additive, nullable).
    # Required iff status == NO_MATCH; enforced by chk_no_match_reason below
    # AND by BookingService.mark_no_match at the app level (the CHECK only
    # bites after the owner runs the migration; the app guard holds before).
    # Values: 'no_supply' | 'all_rejected'. Never rider-rendered verbatim;
    # the rider template maps each reason to approved copy. ---
    no_match_reason = db.Column(db.String(30), nullable=True)
    cancellation_reason = db.Column(db.String(100))
    cancellation_reason_category = db.Column(db.String(50))  # safety, mismatch, rider_change, driver_requested, other
    cancellation_safety_flag = db.Column(db.Boolean, default=False, nullable=False, server_default="false")
    cancelled_stage = db.Column(db.String(50))  # booking status at time of cancellation
    cancellation_initiated_by = db.Column(db.String(20))  # user, driver, system, admin
    cancellation_fee = db.Column(db.Numeric(10, 2), default=0.00)

    # Assignment

    assigned_driver_id = db.Column(db.BigInteger)
    assigned_vehicle_id = db.Column(db.BigInteger, db.ForeignKey("transport_vehicles.id"))
    assigned_route_id = db.Column(db.BigInteger,db.ForeignKey("transport_scheduled_routes.id", ondelete='SET NULL'))

    assigned_route = relationship("ScheduledRoute", back_populates="bookings")

    # --- BOOKING-LIFECYCLE-PERSISTENCE (Stage 3B, additive only) ---
    # Conversion linkage: set exactly once when a RideRequest converts.
    # Nullable so every existing Booking row stays valid with both NULL.
    ride_request_id = db.Column(db.BigInteger, db.ForeignKey("transport_ride_requests.id", name="fk_transport_bookings_ride_request"), nullable=True)
    search_cycle_id = db.Column(db.BigInteger, db.ForeignKey("transport_search_cycles.id", name="fk_transport_bookings_search_cycle"), nullable=True)

    # Driver tracking
    driver_assigned_at = db.Column(db.DateTime(timezone=True))
    driver_en_route_at = db.Column(db.DateTime(timezone=True))
    driver_arrived_at = db.Column(db.DateTime(timezone=True))

    # Contingency handling
    is_contingency_triggered = db.Column(db.Boolean, default=False)
    original_provider_type = db.Column(db.String(20))
    original_provider_id = db.Column(db.BigInteger)
    reassignment_reason = db.Column(db.String(100))
    fallback_provider = db.Column(JSONB)

    # Group booking
    is_group_booking = db.Column(db.Boolean, default=False)
    group_booking_id = db.Column(db.String(50))
    group_leader_id = db.Column(db.BigInteger)
    group_size = db.Column(db.Integer, default=1)

    # Event Orchestration
    event_id = db.Column(db.BigInteger, nullable=True, index=True)
    event_participation_id = db.Column(db.BigInteger, nullable=True, index=True)

    # Insurance
    insurance_covered = db.Column(db.Boolean, default=False)
    insurance_provider = db.Column(db.String(100))
    insurance_policy_number = db.Column(db.String(100))

    # Metadata
    booking_metadata = db.Column(JSONB, default=lambda: {})
    audit_log = db.Column(JSONB, default=lambda: [])

    # Timestamps for lifecycle
    confirmed_at = db.Column(db.DateTime(timezone=True))
    completed_at = db.Column(db.DateTime(timezone=True))
    cancelled_at = db.Column(db.DateTime(timezone=True))
    archived_at = db.Column(db.DateTime(timezone=True))

    # Relationships
    user = relationship("User", backref="transport_bookings")
    driver = relationship(
        "DriverProfile",
        foreign_keys=[assigned_driver_id],
        backref="assigned_bookings"  # Change from "bookings" to avoid conflict
    )

    vehicle = relationship(
        "Vehicle",
        foreign_keys=[assigned_vehicle_id],
        backref="assigned_bookings"
    )
    # --- BOOKING-LIFECYCLE-PERSISTENCE (Stage 3B, additive only) ---
    # Back-link from a converted Booking to its originating request/cycle.
    ride_request = relationship("RideRequest", foreign_keys=[ride_request_id])
    search_cycle = relationship("SearchCycle", foreign_keys=[search_cycle_id])
    rating = relationship("Rating", back_populates="booking", uselist=False)
    incidents = relationship("TransportIncident", back_populates="booking")
    payments = relationship("BookingPayment", back_populates="booking")
    passengers = relationship(
        "TransportPassenger",
        back_populates="booking",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def generate_booking_reference(self):
        """Generate unique booking reference"""
        import secrets
        import string
        from datetime import datetime, timezone

        if not self.booking_reference:
            date_prefix = datetime.now().strftime('%y%m%d')
            random_part = ''.join(secrets.choice(string.ascii_uppercase + string.digits)
                                  for _ in range(6))
            self.booking_reference = f"TR{date_prefix}{random_part}"

        return self.booking_reference

    @property
    def is_upcoming(self):
        """Check if booking is upcoming.

        PICKUP-TIME-AUTHORITY-P1: NULL-safe (pickup_time becomes nullable
        in Deploy 2) and mode-aware — a live SCHEDULED booking whose
        server-authoritative pickup_time is not yet released still counts
        as upcoming. Live instant bookings need a pickup_time that has
        not gone stale.
        """
        live = (
            BookingStatus.CONFIRMED,
            BookingStatus.ASSIGNED,
            BookingStatus.DRIVER_EN_ROUTE,
            BookingStatus.PICKUP_ARRIVED,
            BookingStatus.IN_PROGRESS,
        )
        if self.status not in live:
            return False
        meta = self.booking_metadata or {}
        if (isinstance(meta, dict)
                and str(meta.get("booking_mode") or "").strip().lower() == "scheduled"):
            return True
        if self.pickup_time is None:
            return False
        return self.pickup_time > datetime.now(timezone.utc) - timedelta(minutes=2)

    @property
    def pickup_location_text(self):
        """Canonical text representation of pickup location.

        Handles both canonical snapshot (with display_name/identity_status)
        and legacy dict/string shapes. Returns None when empty so
        templates can use |default.
        """
        from app.transport.services.location_snapshot import (
            get_display_text,
            legacy_location_text,
        )
        loc = self.pickup_location
        if loc is None:
            return None
        if isinstance(loc, dict) and loc.get("latitude") is not None:
            # Canonical snapshot - use display logic with honest fallback
            return get_display_text(loc)
        # Legacy compatibility
        return legacy_location_text(loc)

    @property
    def dropoff_location_text(self):
        """Canonical text representation of dropoff location.

        See pickup_location_text for the same logic.
        """
        from app.transport.services.location_snapshot import (
            get_display_text,
            legacy_location_text,
        )
        loc = self.dropoff_location
        if loc is None:
            return None
        if isinstance(loc, dict) and loc.get("latitude") is not None:
            # Canonical snapshot - use display logic with honest fallback
            return get_display_text(loc)
        # Legacy compatibility
        return legacy_location_text(loc)

    @property
    def is_completed_successfully(self):
        """Check if booking was completed successfully"""
        return (
                self.status == BookingStatus.COMPLETED and
                self.payment_status == PaymentStatus.CAPTURED
        )

    def to_dict(self, include=None, exclude=None):
        """Booking serialization plus the legacy display alias.

        Templates (`bookings/show.html`, `bookings/index.html`) and
        external readers reference `scheduled_pickup_time`, which has
        never existed as a column. It is defined here — once — as the
        required `pickup_time` rendered ISO-8601 (same convention as
        every other datetime in the serializer output), so every
        consumer sees the key and `|datetimeformat|default('-')`
        degrades safely instead of raising UndefinedError.
        """
        data = super().to_dict(include=include, exclude=exclude)
        if ((include is None or "scheduled_pickup_time" in include)
                and not (exclude and "scheduled_pickup_time" in exclude)):
            pickup = getattr(self, "pickup_time", None)
            data["scheduled_pickup_time"] = (
                pickup.isoformat() if pickup is not None else None
            )
        return data


# ===========================================================================
# BOOKING LIFECYCLE INTEGRITY — Stage 3B persistence foundation
# (node BOOKING-LIFECYCLE-PERSISTENCE, Phase 1)
#
# A rider on-demand hailing request is a RideRequest, NOT a Booking. No
# Booking row or reference exists until successful driver acceptance and
# assignment; the canonical Booking created at conversion links back via
# Booking.ride_request_id / Booking.search_cycle_id.
#
# Persistence only: status transitions, dispatch, acceptance, conversion
# and recovery are owned by later lifecycle services, NOT by CHECK
# constraints here (no new PostgreSQL CHECK or ENUM types in this node).
# An exhausted SearchCycle never makes the parent RideRequest terminal; an
# explicit rider retry creates exactly one new cycle (no automatic retry).
# ===========================================================================

# --- Stage 3B lifecycle vocabularies (Python-only documentation of the
# intended values; enforced by later services, never by the database) ---
RIDE_REQUEST_STATUSES = frozenset({"searching", "converting", "converted", "cancelled"})
SEARCH_CYCLE_STATUSES = frozenset({"searching", "converting", "completed", "expired", "cancelled"})
# MATCH-01-owned public reasons live on the cycle, not the request.
# No third public reason may be added here.
SEARCH_CYCLE_TERMINAL_REASONS = frozenset({"no_supply", "all_rejected"})
OFFER_ATTEMPT_STATUSES = frozenset({
    "queued", "offered", "accepting", "declined", "timed_out",
    "skipped", "claim_failed", "won", "withdrawn",
})
# Predicates backing the partial unique indexes below.
ACTIVE_CYCLE_STATUSES = frozenset({"searching", "converting"})
ACTIONABLE_OFFER_STATUSES = frozenset({"offered", "accepting"})


class RideRequest(TransportBase):
    """Durable pre-Booking lifecycle entity for rider on-demand hailing.

    This row exists from commitment (authenticated owner; profile/KYC gate
    enforced by later services) through matching. A canonical Booking is
    created only on successful driver acceptance and assignment.
    """
    __tablename__ = "transport_ride_requests"
    __table_args__ = (
        Index("ix_riderequest_owner", "user_id", "created_at"),
        Index("ix_riderequest_status", "status", "is_deleted"),
        UniqueConstraint("user_id", "idempotency_key", name="uq_ride_request_owner_key"),
        ForeignKeyConstraint(
            ["user_id"], ["users.id"],
            ondelete="RESTRICT",
            name="fk_riderequest_user"
        ),
    )

    # Opaque external identifier (never the internal BIGINT id).
    public_id = db.Column(
        db.String(64), unique=True, nullable=False, index=True,
        default=lambda: str(uuid_lib.uuid4())
    )

    # Authenticated owner (System User Account).
    user_id = db.Column(db.BigInteger, nullable=False)

    # Idempotent creation: client-supplied key, unique per owner.
    idempotency_key = db.Column(db.String(128), nullable=False)

    # Canonical pickup/destination snapshots (same builder as Booking).
    pickup_location = db.Column(JSONB, nullable=False)
    dropoff_location = db.Column(JSONB, nullable=False)

    # Trip requirements.
    requested_pickup_time = db.Column(db.DateTime(timezone=True), nullable=True)
    # Reference existing PG enum type by name (create_type=False prevents CREATE TYPE in migrations)
    service_type = db.Column(
        PgEnum(ServiceTypeEnum, name="servicetype", create_type=False),
        nullable=False
    )
    vehicle_class = db.Column(db.String(30), nullable=False, default="comfort")
    passenger_count = db.Column(db.Integer, nullable=False, default=1)

    # Fare estimate + payment selection carried for later integration.
    fare_estimate_amount = db.Column(db.Numeric(10, 2), nullable=True)
    currency_code = db.Column(db.String(3), nullable=True)
    payment_method = db.Column(db.String(50), nullable=True)

    # Lifecycle state (string storage; later services own transitions).
    # searching | converting | converted | cancelled. An exhausted cycle
    # does NOT terminally close the request; retry opens a new cycle.
    status = db.Column(db.String(30), nullable=False, default="searching")
    cancelled_at = db.Column(db.DateTime(timezone=True), nullable=True)
    converted_at = db.Column(db.DateTime(timezone=True), nullable=True)

    # Minimal lifecycle metadata.
    request_metadata = db.Column(JSONB, default=lambda: {})

    # Relationships
    user = relationship("User", foreign_keys=[user_id])
    cycles = relationship(
        "SearchCycle",
        back_populates="ride_request",
        cascade="all, delete-orphan",
        order_by="SearchCycle.cycle_number",
    )


class SearchCycle(TransportBase):
    """One matching window of a parent RideRequest.

    Cycles are never silently reopened: a completed/expired/cancelled cycle
    stays terminal and an explicit rider retry creates exactly one new
    cycle (new cycle_number + new cycle_key).
    """
    __tablename__ = "transport_search_cycles"
    __table_args__ = (
        Index("ix_searchcycle_request", "ride_request_id", "status"),
        UniqueConstraint("ride_request_id", "cycle_number", name="uq_search_cycle_number"),
        UniqueConstraint("ride_request_id", "cycle_key", name="uq_search_cycle_key"),
        # One request cannot have competing active cycles. Partial unique
        # index (SQLAlchemy Index with a PostgreSQL predicate — never
        # conditional table-level UNIQUE syntax).
        Index(
            "uq_search_cycle_active",
            "ride_request_id",
            unique=True,
            postgresql_where=column("status").in_(["searching", "converting"]),
        ),
        ForeignKeyConstraint(
            ["ride_request_id"], ["transport_ride_requests.id"],
            ondelete="CASCADE",
            name="fk_searchcycle_request"
        ),
    )

    ride_request_id = db.Column(db.BigInteger, nullable=False)
    cycle_number = db.Column(db.Integer, nullable=False)
    cycle_key = db.Column(db.String(128), nullable=False)

    # searching | converting | completed | expired | cancelled.
    status = db.Column(db.String(30), nullable=False, default="searching")
    started_at = db.Column(db.DateTime(timezone=True), nullable=False,
                           default=lambda: datetime.now(timezone.utc))
    deadline = db.Column(db.DateTime(timezone=True), nullable=True)
    completed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    # Terminal MATCH-01 reason (cycle-scoped): no_supply | all_rejected.
    terminal_reason = db.Column(db.String(30), nullable=True)

    cycle_metadata = db.Column(JSONB, default=lambda: {})

    # Relationships
    ride_request = relationship("RideRequest", foreign_keys=[ride_request_id], back_populates="cycles")
    attempts = relationship(
        "OfferAttempt",
        back_populates="cycle",
        cascade="all, delete-orphan",
        order_by="OfferAttempt.attempt_number",
    )


class OfferAttempt(TransportBase):
    """Normalized per-driver attempt within one SearchCycle.

    Candidate/driver attempts are rows here, never an unbounded JSONB
    queue. Timeouts are recorded as timeouts, never rewritten as declines.
    """
    __tablename__ = "transport_offer_attempts"
    __table_args__ = (
        Index("ix_offerattempt_cycle", "cycle_id", "status"),
        Index("ix_offerattempt_driver", "driver_id", "status"),
        UniqueConstraint("cycle_id", "attempt_number", name="uq_offer_attempt_number"),
        # At most one actionable attempt per cycle (offered | accepting).
        # Terminal attempts keep their rows; a new attempt uses the next
        # attempt_number, so nothing is ever resurrected.
        Index(
            "uq_offer_attempt_actionable",
            "cycle_id",
            unique=True,
            postgresql_where=column("status").in_(["offered", "accepting"]),
        ),
        ForeignKeyConstraint(
            ["cycle_id"], ["transport_search_cycles.id"],
            ondelete="CASCADE",
            name="fk_offerattempt_cycle"
        ),
        ForeignKeyConstraint(
            ["driver_id"], ["driver_profiles.id"],
            ondelete="RESTRICT",
            name="fk_offerattempt_driver"
        ),
        ForeignKeyConstraint(
            ["vehicle_id"], ["transport_vehicles.id"],
            ondelete="RESTRICT",
            name="fk_offerattempt_vehicle"
        ),
    )

    cycle_id = db.Column(db.BigInteger, nullable=False)
    driver_id = db.Column(db.BigInteger, nullable=False)
    vehicle_id = db.Column(db.BigInteger, nullable=False)

    attempt_number = db.Column(db.Integer, nullable=False)
    candidate_rank = db.Column(db.Integer, nullable=True)

    # queued | offered | accepting | declined | timed_out | skipped |
    # claim_failed | won | withdrawn.
    status = db.Column(db.String(30), nullable=False, default="queued")
    offered_at = db.Column(db.DateTime(timezone=True), nullable=True)
    response_deadline = db.Column(db.DateTime(timezone=True), nullable=True)
    responded_at = db.Column(db.DateTime(timezone=True), nullable=True)

    # Bounded diagnostic facts (never an unbounded candidate queue).
    outcome_detail = db.Column(JSONB, default=lambda: {})

    # Relationships
    cycle = relationship("SearchCycle", foreign_keys=[cycle_id], back_populates="attempts")
    driver = relationship("DriverProfile", foreign_keys=[driver_id])
    vehicle = relationship("Vehicle", foreign_keys=[vehicle_id])


# ===========================================================================
# TRANSPORT PARTICIPANT (PASSENGER)
# ===========================================================================

class TransportPassenger(TransportBase):
    """A Transport passenger (participant) attached to a Booking.

    Follows the AFCON360 participant pattern used by Events and Accommodation:

        DOMAIN PARTICIPANT  ->  optional  ->  SYSTEM USER ACCOUNT (User)

    A passenger may exist WITHOUT a System User Account (accountless) using the
    name / email / phone snapshot columns. It becomes a System User only after
    the accountless passenger authenticates and performs a secure claim/link.

    The passenger is explicitly related to a Booking (its vehicle / slot).
    Capacity is a Transport-domain concern (see PassengerService.assign_vehicle).
    Booking ownership stays on the Booking itself (Booking.user_id = BOOKER).
    """
    __tablename__ = "transport_passengers"
    __table_args__ = (
        Index("ix_tp_booking", "booking_id", "status"),
        Index("ix_tp_user", "user_id", "status"),
        Index("ix_tp_vehicle", "assigned_vehicle_id", "status"),
        Index("ix_tp_claim_hash", "claim_token_hash", unique=True),
        ForeignKeyConstraint(
            ['booking_id'], ['transport_bookings.id'],
            ondelete='CASCADE',
            name='fk_tp_booking'
        ),
        ForeignKeyConstraint(
            ['user_id'], ['users.id'],
            ondelete='SET NULL',
            name='fk_tp_user'
        ),
        ForeignKeyConstraint(
            ['assigned_vehicle_id'], ['transport_vehicles.id'],
            ondelete='SET NULL',
            name='fk_tp_vehicle'
        ),
        ForeignKeyConstraint(
            ['claimed_by_user_id'], ['users.id'],
            ondelete='SET NULL',
            name='fk_tp_claimed_by'
        ),
    )

    public_id = db.Column(
        db.String(64), unique=True, nullable=False, index=True,
        default=lambda: str(uuid_lib.uuid4())
    )

    booking_id = db.Column(db.BigInteger, nullable=False)
    user_id = db.Column(db.BigInteger, nullable=True)
    assigned_vehicle_id = db.Column(db.BigInteger, nullable=True)

    # Cross-module event coordination reference (BIGINT, no db-level FK).
    # Set by TransportCoordinationContract when an EventAssignment reserves a
    # seat on this booking. Events never writes transport tables directly; the
    # value is a logical reference into app/events/models EventAssignment.
    event_assignment_id = db.Column(
        db.BigInteger, nullable=True, index=True,
        info={"id_kind": IDKind.CROSS_MODULE_REF},
    )

    # Source-side cross-module reference to an Accommodation booking
    # coordinated for this passenger (BIGINT, no db-level FK). Set only by the
    # Transport module when it coordinates a booked accommodation resource for
    # a transport passenger. The guest slot on the Accommodation side is
    # created by the Accommodation coordination contract (identity-keyed); this
    # column is the transport-owned reference back to that booking.
    accommodation_booking_id = db.Column(
        db.BigInteger, nullable=True, index=True,
        info={"id_kind": IDKind.CROSS_MODULE_REF},
    )

    name = db.Column(db.String(150))
    email = db.Column(db.String(255))
    phone = db.Column(db.String(30))

    status = db.Column(db.String(20), default=PassengerStatus.PENDING, nullable=False)
    seat_label = db.Column(db.String(20))

    claim_token_hash = db.Column(db.String(128), nullable=True)
    claim_token_expires_at = db.Column(db.DateTime(timezone=True), nullable=True)
    claim_token_consumed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    claimed_by_user_id = db.Column(db.BigInteger, nullable=True)
    claimed_at = db.Column(db.DateTime(timezone=True), nullable=True)

    passenger_metadata = db.Column(JSONB, default=lambda: {})

    # Relationships
    booking = relationship("Booking", back_populates="passengers")
    user = relationship("User", foreign_keys=[user_id], backref="transport_passengers")
    claimed_by = relationship("User", foreign_keys=[claimed_by_user_id])
    assigned_vehicle = relationship("Vehicle", foreign_keys=[assigned_vehicle_id])

    @property
    def is_accountless(self):
        """True when the passenger has no linked System User Account."""
        return self.user_id is None or self.status != PassengerStatus.LINKED

    @property
    def is_claimed(self):
        return self.status in (PassengerStatus.CLAIMED, PassengerStatus.LINKED)

    def link_to_user(self, user):
        """Bind this passenger to a System User Account (idempotent)."""
        self.user_id = user.id
        self.name = self.name or getattr(user, 'name', None)
        self.email = self.email or getattr(user, 'email', None)
        self.phone = self.phone or getattr(user, 'phone', None)
        self.status = PassengerStatus.LINKED
        return self


# ===========================================================================
# PAYMENT TRACKING
# ===========================================================================

class BookingPayment(TransportBase):
    """Detailed payment tracking for bookings"""
    __tablename__ = "transport_booking_payments"
    __table_args__ = (
        Index("ix_payment_booking", "booking_id", "payment_status"),
        Index("ix_payment_reference", "payment_reference", unique=True),
        Index("ix_payment_gateway", "payment_gateway", "gateway_transaction_id"),

        CheckConstraint(
            "amount > 0",
            name="chk_payment_amount_positive"
        ),
    )

    booking_id = db.Column(db.BigInteger, db.ForeignKey("transport_bookings.id"), nullable=False)
    payment_reference = db.Column(db.String(50), unique=True, nullable=False)

    # Amounts
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    currency = db.Column(PgEnum(CurrencyEnum, name="currency", create_type=False), nullable=False)
    exchange_rate = db.Column(db.Numeric(10, 6), default=1.000000)

    # Payment method
    payment_method = db.Column(db.String(50), nullable=False)  # card, wallet, cash, bank_transfer
    payment_method_details = db.Column(JSONB, default=lambda: {})

    # Canonical Wallet references. wallet_invoice_id points to the Wallet-owned
    # payment obligation; wallet_txn_id points to a canonical transaction only
    # after Wallet confirms a financial event. This transport row is a status
    # cache/reconciliation index, not a separate financial ledger.
    wallet_invoice_id = db.Column(
        UUID(as_uuid=True),
        db.ForeignKey(
            "wallet_marketplace_invoices.id",
            name="fk_transport_payment_wallet_invoice",
            ondelete="RESTRICT",
        ),
        nullable=True,
        index=True,
    )
    wallet_txn_id = db.Column(db.String(255), nullable=True, index=True)

    # Gateway integration
    payment_gateway = db.Column(db.String(50))
    gateway_transaction_id = db.Column(db.String(100))
    gateway_response = db.Column(JSONB)

    # Status
    payment_status = db.Column(PgEnum(PaymentStatusEnum, name="paymentstatus", create_type=False), nullable=False)
    failure_reason = db.Column(db.Text)
    retry_count = db.Column(db.Integer, default=0)

    # Timing
    initiated_at = db.Column(db.DateTime(timezone=True))
    authorized_at = db.Column(db.DateTime(timezone=True))
    captured_at = db.Column(db.DateTime(timezone=True))
    refunded_at = db.Column(db.DateTime(timezone=True))

    # Reconciliation
    is_reconciled = db.Column(db.Boolean, default=False)
    reconciled_at = db.Column(db.DateTime(timezone=True))
    reconciled_by = db.Column(db.BigInteger)

    # Relationships
    booking = relationship("Booking", back_populates="payments")

    def generate_payment_reference(self):
        """Generate unique payment reference"""
        import secrets
        import string

        if not self.payment_reference:
            random_part = ''.join(secrets.choice(string.ascii_uppercase + string.digits)
                                  for _ in range(10))
            self.payment_reference = f"PAY{random_part}"

        return self.payment_reference


# ===========================================================================
# RATINGS AND REVIEWS (Production)
# ===========================================================================

class Rating(TransportBase):
    """Detailed rating system with safety flags"""
    __tablename__ = "transport_ratings"
    __table_args__ = (
        UniqueConstraint("booking_id", name="uq_rating_booking"),
        Index("ix_rating_provider", "provider_type", "provider_id", "created_at"),
        Index("ix_rating_user", "user_id", "created_at"),

        CheckConstraint(
            "overall_rating >= 1 AND overall_rating <= 5",
            name="chk_rating_range"
        ),
    )

    booking_id = db.Column(db.BigInteger, db.ForeignKey("transport_bookings.id", ondelete='CASCADE'),nullable=False,
        unique=True
    )
    user_id = db.Column(db.BigInteger, db.ForeignKey("users.id", ondelete='CASCADE'), nullable=False)

    # Provider
    provider_type = db.Column(db.String(20), nullable=False)
    provider_id = db.Column(db.BigInteger, nullable=False)

    # Ratings (1-5 scale)
    overall_rating = db.Column(db.Integer, nullable=False)
    punctuality_rating = db.Column(db.Integer)
    vehicle_condition_rating = db.Column(db.Integer)
    driver_behavior_rating = db.Column(db.Integer)
    safety_rating = db.Column(db.Integer)
    value_for_money_rating = db.Column(db.Integer)

    # Safety flags (critical)
    felt_safe = db.Column(db.Boolean, nullable=False)
    safety_concern_reported = db.Column(db.Boolean, default=False)
    safety_concern_details = db.Column(db.Text)
    safety_incident_type = db.Column(db.String(50))

    # Review content
    review_title = db.Column(db.String(200))
    review_text = db.Column(db.Text)
    review_response = db.Column(db.Text)
    responded_at = db.Column(db.DateTime(timezone=True))
    responded_by = db.Column(db.BigInteger)

    # Moderation
    is_verified_booking = db.Column(db.Boolean, default=True)
    is_edited = db.Column(db.Boolean, default=False)
    edit_history = db.Column(JSONB, default=lambda: [])
    is_flagged = db.Column(db.Boolean, default=False)
    flag_reason = db.Column(db.String(100))

    # Metadata
    helpful_count = db.Column(db.Integer, default=0)
    report_count = db.Column(db.Integer, default=0)

    # Relationships
    booking = relationship("Booking", back_populates="rating")
    user = relationship("User", backref="transport_ratings_given")

    @property
    def requires_safety_review(self):
        """Check if rating requires safety review

        aspect ratings are optional, so safety_rating may be NULL: a missing
        score must not raise (None <= 2) and must not silently demand review.
        """
        return (
                self.safety_concern_reported or
                (self.safety_rating is not None and self.safety_rating <= 2) or
                not self.felt_safe
        )


# ===========================================================================
# SCHEDULED ROUTES (Production)
# ===========================================================================

class ScheduledRoute(TransportBase):
    """Production scheduled routes with real-time tracking"""
    __tablename__ = "transport_scheduled_routes"
    __table_args__ = (
        Index("ix_route_provider", "provider_type", "provider_id", "is_active"),
        Index("ix_route_departure", "next_departure", "is_active"),
        Index("ix_route_zone", "primary_zone", "route_type"),

        CheckConstraint(
            "vehicle_capacity > 0",
            name="chk_route_capacity_positive"
        ),
    )

    # Provider
    provider_type = db.Column(db.String(20), nullable=False)
    provider_id = db.Column(db.BigInteger, nullable=False)

    # Route details
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    route_type = db.Column(db.String(30), nullable=False)
    route_code = db.Column(db.String(20), unique=True, nullable=False)

    # Schedule
    schedule_pattern = db.Column(JSONB, nullable=False)
    timezone = db.Column(db.String(50), default='UTC')
    duration_minutes = db.Column(db.Integer)

    # Stops and path
    stops = db.Column(JSONB, nullable=False)
    path_coordinates = db.Column(JSONB)
    primary_zone = db.Column(db.String(50))

    # Capacity and pricing
    vehicle_capacity = db.Column(db.Integer, nullable=False)
    booked_seats = db.Column(db.Integer, default=0)
    available_seats = db.Column(db.Integer, default=0)

    price_per_seat = db.Column(db.Numeric(10, 2))
    is_free = db.Column(db.Boolean, default=False)

    # Real-time tracking
    next_departure = db.Column(db.DateTime(timezone=True))
    last_departure = db.Column(db.DateTime(timezone=True))
    current_vehicle_id = db.Column(db.BigInteger, db.ForeignKey("transport_vehicles.id", ondelete='SET NULL'))
    current_driver_id = db.Column(db.BigInteger, db.ForeignKey("driver_profiles.id", ondelete='SET NULL'))

    # Status
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    is_cancelled = db.Column(db.Boolean, default=False)
    cancellation_reason = db.Column(db.Text)

    # Metadata
    route_metadata = db.Column(JSONB, default=lambda: {})

    # Relationships
    bookings = relationship("Booking", back_populates="assigned_route")

    @property
    def is_full(self):
        """Check if route is fully booked"""
        return self.available_seats <= 0 if self.available_seats is not None else False

    def update_availability(self):
        """Update available seats count"""
        from app.extensions import db
        from sqlalchemy import func

        # Count confirmed bookings for this route
        confirmed_bookings = db.session.query(func.sum(Booking.passenger_count)).filter(
            Booking.assigned_route_id == self.id,
            Booking.status.in_([BookingStatus.CONFIRMED, BookingStatus.ASSIGNED])
        ).scalar() or 0

        self.booked_seats = confirmed_bookings
        self.available_seats = max(0, self.vehicle_capacity - confirmed_bookings)

    def can_accommodate(self, passenger_count: int) -> bool:
        """Check if route can accommodate additional passengers"""
        locked = db.session.execute(
            sa.select(ScheduledRoute)
            .where(ScheduledRoute.id == self.id)
            .with_for_update()
        ).scalar_one()
        confirmed = db.session.query(sa.func.sum(Booking.passenger_count)).filter(
            Booking.assigned_route_id == self.id,
            Booking.status.in_([BookingStatus.CONFIRMED, BookingStatus.ASSIGNED]),
            Booking.is_deleted == False,
        ).scalar() or 0
        return (locked.vehicle_capacity - confirmed) >= passenger_count


# ===========================================================================
# CONTINGENCY PLANS (Production)
# ===========================================================================

class ContingencyPlan(TransportBase):
    """Production contingency planning with fallback chains"""
    __tablename__ = "transport_contingency_plans"

    # Provider
    provider_type = db.Column(db.String(20), nullable=False)
    provider_id = db.Column(db.BigInteger, nullable=False)

    # Fallback chain configuration
    fallback_chain = db.Column(JSONB, nullable=False, default=lambda: [
        {'type': 'verified_network', 'priority': 1, 'timeout_minutes': 5},
        {'type': 'specific_provider', 'provider_id': None, 'priority': 2, 'timeout_minutes': 10},
        {'type': 'external_platform', 'platform': 'uber', 'priority': 3, 'timeout_minutes': 15}
    ])

    # Timeouts
    auto_release_minutes = db.Column(db.Integer, default=15)
    driver_response_timeout_minutes = db.Column(db.Integer, default=10)

    # External platform preferences
    external_platform_preferences = db.Column(
        JSONB,
        default=lambda: {'uber': 1, 'bolt': 2, 'in_driver': 3}
    )

    # Backup providers
    backup_provider_ids = db.Column(JSONB, default=lambda: [])

    # Price handling
    max_price_increase_percent = db.Column(db.Integer, default=20)
    platform_absorb_increase = db.Column(db.Boolean, default=True)

    # Notification settings
    notify_on_contingency = db.Column(db.Boolean, default=True)
    notify_users = db.Column(db.Boolean, default=True)
    notify_admins = db.Column(db.Boolean, default=True)

    # Status
    is_active = db.Column(db.Boolean, default=False, nullable=False)  # OFF by default
    last_activated = db.Column(db.DateTime(timezone=True))
    activation_count = db.Column(db.Integer, default=0)

    # Performance metrics
    success_rate = db.Column(db.Numeric(5, 2), default=0.00)
    average_resolution_minutes = db.Column(db.Integer, default=0)

    def get_next_fallback(self, current_step: int = 0):
        """Get next fallback in chain"""
        if current_step >= len(self.fallback_chain):
            return None

        return self.fallback_chain[current_step]

    def should_activate(self, booking, reason: str) -> bool:
        """Determine if contingency should activate"""
        from app.transport.services.settings_service import SettingsService

        # Check if feature is enabled
        if not SettingsService.is_feature_enabled('enable_contingency_plans'):
            return False

        # Check if plan is active
        if not self.is_active:
            return False

        # Check activation rules
        activation_rules = {
            'driver_no_show': True,
            'driver_cancellation': True,
            'vehicle_breakdown': True,
            'emergency': True,
            'delay_excessive': booking.delay_minutes > 30 if hasattr(booking, 'delay_minutes') else False
        }

        return activation_rules.get(reason, False)


# ===========================================================================
# DEMAND FORECASTING (Production)
# ===========================================================================

class DemandForecast(TransportBase):
    """AI/ML demand forecasting with confidence scoring"""
    __tablename__ = "transport_demand_forecasts"
    __table_args__ = (
        Index("ix_forecast_zone_time", "zone", "forecast_for", "time_slot"),
        Index("ix_forecast_accuracy", "model_version", "confidence_score"),
    )

    # Forecast target
    zone = db.Column(db.String(50), nullable=False, index=True)
    forecast_type = db.Column(db.String(30), nullable=False)  # daily, match_day, event, peak

    # Time window
    forecast_for = db.Column(db.DateTime(timezone=True), nullable=False)
    time_slot = db.Column(db.String(20), nullable=False)  # morning, afternoon, evening, night
    time_window_hours = db.Column(db.Integer, default=1)

    # Predictions
    expected_demand = db.Column(db.Integer, nullable=False)
    confidence_score = db.Column(db.Integer, nullable=False)  # 0-100
    confidence_interval_lower = db.Column(db.Integer)
    confidence_interval_upper = db.Column(db.Integer)

    # Recommendations
    suggested_supply = db.Column(db.Integer)
    suggested_price_multiplier = db.Column(db.Numeric(3, 2), default=1.00)
    recommended_action = db.Column(db.String(100))

    # Model information
    model_version = db.Column(db.String(50))
    model_parameters = db.Column(JSONB)
    training_data_range = db.Column(JSONB)

    # Influencing factors
    factors = db.Column(JSONB, default=lambda: {})
    weather_impact = db.Column(db.Numeric(5, 2))
    event_impact = db.Column(db.Numeric(5, 2))
    traffic_impact = db.Column(db.Numeric(5, 2))

    # Validation
    actual_demand = db.Column(db.Integer)
    prediction_error = db.Column(db.Numeric(5, 2))
    is_validated = db.Column(db.Boolean, default=False)
    validated_at = db.Column(db.DateTime(timezone=True))

    # Timestamps
    generated_at = db.Column(db.DateTime(timezone=True), nullable=False)
    valid_until = db.Column(db.DateTime(timezone=True), nullable=False)

    def is_current(self) -> bool:
        """Check if forecast is still valid"""
        from datetime import datetime, timezone
        return datetime.now(timezone.utc) < self.valid_until

    @property
    def accuracy_rating(self) -> str:
        """Get accuracy rating"""
        if not self.prediction_error:
            return 'unknown'

        error = abs(self.prediction_error)
        if error <= 10:
            return 'excellent'
        elif error <= 20:
            return 'good'
        elif error <= 30:
            return 'fair'
        else:
            return 'poor'


# ===========================================================================
# INCIDENTS & SAFETY (Production)
# ===========================================================================

class TransportIncident(TransportBase):
    """Production incident tracking with investigation workflow"""
    __tablename__ = "transport_incidents"
    __table_args__ = (
        Index("ix_incident_severity", "severity", "created_at"),
        Index("ix_incident_status", "status", "created_at"),
        Index("ix_incident_booking", "booking_id"),
    )

    # Incident identification
    incident_reference = db.Column(db.String(50), unique=True, nullable=False)
    booking_id = db.Column(db.BigInteger, db.ForeignKey("transport_bookings.id", ondelete='SET NULL'))


    # Classification
    incident_type = db.Column(db.String(50), nullable=False)
    incident_category = db.Column(db.String(50))  # safety, service, vehicle, payment
    severity = db.Column(PgEnum(IncidentSeverityEnum, name="incidentseverity", create_type=False), nullable=False)

    # Reporting
    reported_by = db.Column(db.String(20), nullable=False)  # user, driver, system, admin
    reported_by_id = db.Column(db.BigInteger)
    reported_via = db.Column(db.String(50))  # app, phone, email, dashboard

    # Details
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    location = db.Column(JSONB)
    occurred_at = db.Column(db.DateTime(timezone=True), nullable=False)

    # Involved parties
    user_id = db.Column(db.BigInteger, db.ForeignKey("users.id", ondelete='SET NULL'))
    driver_id = db.Column(db.BigInteger, db.ForeignKey("driver_profiles.id", ondelete='SET NULL'))
    vehicle_id = db.Column(db.BigInteger, db.ForeignKey("transport_vehicles.id", ondelete='SET NULL'))

    # Evidence
    photos = db.Column(JSONB, default=lambda: [])
    videos = db.Column(JSONB, default=lambda: [])
    documents = db.Column(JSONB, default=lambda: [])
    witness_details = db.Column(JSONB, default=lambda: [])

    # Investigation
    status = db.Column(db.String(20), default='reported', nullable=False)
    assigned_to = db.Column(db.BigInteger, db.ForeignKey("users.id"))#change to admin users.d when created later
    priority = db.Column(db.String(20), default='medium')

    investigation_notes = db.Column(db.Text)
    investigation_findings = db.Column(db.Text)
    root_cause = db.Column(db.String(200))

    # Resolution
    resolution = db.Column(db.String(50))
    resolution_details = db.Column(db.Text)
    resolved_at = db.Column(db.DateTime(timezone=True))
    resolved_by = db.Column(db.BigInteger)

    # Actions taken
    actions_taken = db.Column(JSONB, default=lambda: [])
    preventive_measures = db.Column(JSONB, default=lambda: [])

    # Follow-up
    requires_follow_up = db.Column(db.Boolean, default=False)
    follow_up_date = db.Column(db.DateTime(timezone=True))
    follow_up_notes = db.Column(db.Text)

    # Impact assessment
    financial_impact = db.Column(db.Numeric(10, 2))
    reputation_impact = db.Column(db.String(20))
    safety_impact = db.Column(db.String(20))

    # Compliance
    reported_to_authorities = db.Column(db.Boolean, default=False)
    authority_report_details = db.Column(JSONB)
    insurance_claimed = db.Column(db.Boolean, default=False)
    insurance_claim_details = db.Column(JSONB)

    # Relationships
    booking = relationship("Booking", back_populates="incidents")


    def generate_reference(self):
        """Generate unique incident reference"""
        import secrets
        import string

        if not self.incident_reference:
            random_part = ''.join(secrets.choice(string.ascii_uppercase + string.digits)
                                  for _ in range(8))
            self.incident_reference = f"INC{random_part}"

        return self.incident_reference

    @property
    def is_urgent(self):
        """Check if incident requires urgent attention"""
        return (
                self.severity in [IncidentSeverity.HIGH, IncidentSeverity.CRITICAL] or
                'safety' in self.incident_category or
                self.status == 'reported'
        )


# ===========================================================================
# SETTINGS (Production Admin Control)
# ===========================================================================

class TransportSetting(TransportBase):
    """Production settings with audit trail and validation"""
    __tablename__ = "transport_settings"
    __table_args__ = (
        UniqueConstraint("key", name="uq_setting_key"),
        Index("ix_setting_category", "category", "is_public"),
        Index("ix_setting_updated", "updated_at"),
    )

    key = db.Column(db.String(100), unique=True, nullable=False)
    value = db.Column(JSONB, nullable=False)

    # Metadata
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    category = db.Column(db.String(50), nullable=False)
    subcategory = db.Column(db.String(50))

    # Configuration
    data_type = db.Column(db.String(20), nullable=False)
    allowed_values = db.Column(JSONB)
    validation_rules = db.Column(JSONB)
    default_value = db.Column(JSONB)

    # Access control
    is_public = db.Column(db.Boolean, default=False)
    is_advanced = db.Column(db.Boolean, default=False)
    requires_permission = db.Column(db.String(100))

    # Operational
    requires_restart = db.Column(db.Boolean, default=False)
    requires_redeploy = db.Column(db.Boolean, default=False)
    can_be_overridden_env = db.Column(db.Boolean, default=True)

    # Audit
    last_modified_by = db.Column(db.BigInteger, db.ForeignKey("users.id"))
    modification_history = db.Column(JSONB, default=lambda: [])

    # Relationships
    modified_by_user = relationship("User", foreign_keys=[last_modified_by])

    @validates('value')
    def validate_value(self, key, value):
        """Validate setting value based on data type and rules"""
        from app.core.validators import validate_setting_value

        return validate_setting_value(
            value=value,
            data_type=self.data_type,
            allowed_values=self.allowed_values,
            validation_rules=self.validation_rules
        )

    def to_safe_dict(self):
        """Return safe representation (excludes sensitive data)"""
        safe_fields = ['key', 'name', 'description', 'category', 'subcategory',
                       'data_type', 'is_public', 'is_advanced']

        result = {field: getattr(self, field) for field in safe_fields}

        # Only include value if setting is public
        if self.is_public:
            result['value'] = self.value

        return result


# ===========================================================================
# ASSOCIATION TABLES
# ===========================================================================

organisation_drivers = db.Table(
    'organisation_drivers',
    db.Column('id', db.BigInteger, primary_key=True, autoincrement=True),
    db.Column('organisation_id', db.BigInteger,
              db.ForeignKey('organisation_transport_profiles.id', ondelete='CASCADE'),
              nullable=False),
    db.Column('driver_id', db.BigInteger,
              db.ForeignKey('driver_profiles.id', ondelete='CASCADE'),
              nullable=False),
    db.Column('role', db.String(50), default='driver'),
    db.Column('is_active', db.Boolean, default=True, nullable=False),
    db.Column('joined_at', db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)),
    db.Column('left_at', db.DateTime(timezone=True)),
    db.UniqueConstraint('organisation_id', 'driver_id', name='uq_org_driver'),
    Index('ix_org_drivers', 'organisation_id', 'driver_id', 'is_active')
)


# ===========================================================================
# DATABASE EVENTS
# ===========================================================================

@event.listens_for(DriverProfile, 'before_insert')
def generate_driver_code(mapper, connection, target):
    """Generate unique driver code before insert"""
    if not target.driver_code:
        import secrets
        import string

        # Format: DRV-XXXXXX
        random_part = ''.join(secrets.choice(string.ascii_uppercase + string.digits)
                              for _ in range(6))
        target.driver_code = f"DRV-{random_part}"


@event.listens_for(Booking, 'before_insert')
def set_booking_defaults(mapper, connection, target):
    """Set booking defaults before insert"""
    target.generate_booking_reference()

    # Calculate amounts if not set
    if target.subtotal is None:
        target.subtotal = target.base_price or Decimal('0.00')

    if target.total_amount is None:
        target.total_amount = target.subtotal

    if target.final_price is None:
        target.final_price = target.total_amount


@event.listens_for(TransportIncident, 'before_insert')
def set_incident_defaults(mapper, connection, target):
    """Set incident defaults before insert"""
    target.generate_reference()


# ===========================================================================
# HELPER FUNCTIONS
# ===========================================================================

def get_setting(key: str, default: Any = None) -> Any:
    """Get setting with caching and environment variable override"""
    from app.extensions import cache
    from flask import current_app
    import os

    # Check environment variable first (if allowed)
    env_key = f"TRANSPORT_{key.upper()}"
    if os.environ.get(env_key):
        try:
            # Try to parse as JSON first
            import json
            return json.loads(os.environ[env_key])
        except json.JSONDecodeError:
            # Return as string
            return os.environ[env_key]

    # Check cache
    cache_key = f"transport:setting:{key}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    # Get from database
    setting = TransportSetting.query.filter_by(key=key, is_deleted=False).first()
    if setting:
        value = setting.value

        # Cache with TTL based on category
        ttl = 300  # 5 minutes default
        if setting.category in ['security', 'payment']:
            ttl = 60  # 1 minute for sensitive settings

        cache.set(cache_key, value, timeout=ttl)
        return value

    # Return default
    return default


def update_setting(key: str, value: Any, modified_by: Optional[int] = None) -> bool:
    """Update setting with audit trail"""
    from app.extensions import cache, db

    setting = TransportSetting.query.filter_by(key=key, is_deleted=False).first()
    if not setting:
        return False

    # Store old value in history
    history_entry = {
        'old_value': setting.value,
        'new_value': value,
        'changed_at': datetime.now(timezone.utc).isoformat(),
        'changed_by': modified_by
    }

    if not setting.modification_history:
        setting.modification_history = [history_entry]
    else:
        setting.modification_history.append(history_entry)

    # Update setting
    setting.value = value
    setting.last_modified_by = modified_by

    try:
        # Log setting change in the same transaction as the setting write
        # (SUPPLY-00: audit row must precede the commit to persist).
        # (Governance repair: app.core.logging does
        # not exist, so every settings write previously raised here
        # AFTER committing and returned failure. The established audit
        # helper is app.utils.audit.)
        from app.utils.audit import audit_log
        audit_log(
            action='setting_updated',
            resource_type='transport_setting',
            resource_id=str(setting.id),
            details={'key': key, 'old_value': history_entry['old_value'], 'new_value': value},
            user_id=modified_by,
            db_session=db.session,
        )

        db.session.commit()

        # Invalidate cache
        cache.delete(f"transport:setting:{key}")

        return True
    except Exception as e:
        db.session.rollback()
        try:
            from flask import current_app as _current_app
            _current_app.logger.exception(f"Failed to update setting {key}: {e}")
        except Exception:
            pass
        return False


def init_transport_settings():
    """Initialize production settings with everything disabled by default"""
    from app.extensions import db

    production_settings = [
        # ========== MODULE CONTROL ==========
        {
            'key': 'transport_module_enabled',
            'value': True,
            'name': 'Transport Module',
            'description': 'Enable/disable entire transport module',
            'category': 'module',
            'subcategory': 'control',
            'data_type': 'boolean',
            'is_public': False,
            'is_advanced': False,
            'requires_restart': True,
            'default_value': True,
            'validation_rules': {'required': True}
        },
        {
            'key': 'environment',
            'value': 'development',
            'name': 'Environment',
            'description': 'Application environment',
            'category': 'module',
            'subcategory': 'control',
            'data_type': 'string',
            'allowed_values': ['development', 'staging', 'production'],
            'is_public': False,
            'is_advanced': True,
            'requires_restart': True,
            'default_value': 'development'
        },

        # ========== PROVIDER ONBOARDING ==========
        {
            'key': 'provider_onboarding_enabled',
            'value': True,
            'name': 'Provider Onboarding',
            'description': 'Enable new provider registration',
            'category': 'provider',
            'subcategory': 'onboarding',
            'data_type': 'boolean',
            'default_value': True
        },
        {
            'key': 'require_license_verification',
            'value': False,  # OFF in dev
            'name': 'License Verification',
            'description': 'Require driver license verification',
            'category': 'provider',
            'subcategory': 'verification',
            'data_type': 'boolean',
            'default_value': True,
            'requires_permission': 'provider:verify'
        },
        {
            'key': 'require_police_clearance',
            'value': False,  # OFF in dev
            'name': 'Police Clearance',
            'description': 'Require police clearance certificate',
            'category': 'provider',
            'subcategory': 'verification',
            'data_type': 'boolean',
            'default_value': True,
            'requires_permission': 'provider:verify'
        },
        {
            'key': 'require_insurance_verification',
            'value': False,  # OFF in dev
            'name': 'Insurance Verification',
            'description': 'Require vehicle insurance verification',
            'category': 'provider',
            'subcategory': 'verification',
            'data_type': 'boolean',
            'default_value': True,
            'requires_permission': 'provider:verify'
        },
        {
            'key': 'require_vehicle_verification_for_go_live',
            'value': False,  # OFF until vehicle registration requirements are finalised
            'name': 'Vehicle Verification for Go-Live',
            'description': 'Require the assigned vehicle to be insurance-verified and roadworthy before a driver can go online',
            'category': 'provider',
            'subcategory': 'verification',
            'data_type': 'boolean',
            'default_value': False,
            'is_public': False,
            'requires_permission': 'transport.settings'
        },
        {
            'key': 'auto_approve_providers',
            'value': True,  # ON in dev
            'name': 'Auto Approve Providers',
            'description': 'Auto-approve providers in development',
            'category': 'provider',
            'subcategory': 'approval',
            'data_type': 'boolean',
            'default_value': False
        },

        # ========== BOOKING SYSTEM ==========
        {
            'key': 'booking_system_enabled',
            'value': True,
            'name': 'Booking System',
            'description': 'Enable booking creation and management',
            'category': 'booking',
            'subcategory': 'control',
            'data_type': 'boolean',
            'default_value': True
        },
        {
            'key': 'instant_booking_enabled',
            'value': True,
            'name': 'Instant Booking',
            'description': 'Allow instant bookings without provider approval',
            'category': 'booking',
            'subcategory': 'workflow',
            'data_type': 'boolean',
            'default_value': True
        },
        {
            'key': 'group_booking_enabled',
            'value': True,
            'name': 'Group Booking',
            'description': 'Enable group booking functionality',
            'category': 'booking',
            'subcategory': 'features',
            'data_type': 'boolean',
            'default_value': True
        },
        {
            'key': 'max_group_size',
            'value': 50,
            'name': 'Maximum Group Size',
            'description': 'Maximum number of passengers per group booking',
            'category': 'booking',
            'subcategory': 'limits',
            'data_type': 'integer',
            'validation_rules': {'min': 1, 'max': 200},
            'default_value': 50
        },
        {
            'key': 'driver.location_ping_interval_seconds',
            'value': 120,
            'name': 'Driver location ping interval',
            'description': (
                'Seconds between driver location publishes. Must remain '
                'below the freshness TTL (300s) so drivers stay matchable.'
            ),
            'category': 'booking',
            'subcategory': 'driver_presence',
            'data_type': 'integer',
            'validation_rules': {'min': 30, 'max': 300},
            'default_value': 120,
        },

        # ========== PAYMENT PROCESSING ==========
        {
            'key': 'payment_processing_enabled',
            'value': False,  # OFF in dev
            'name': 'Payment Processing',
            'description': 'Enable real payment processing',
            'category': 'payment',
            'subcategory': 'control',
            'data_type': 'boolean',
            'default_value': False,
            'requires_permission': 'payment:process'
        },
        {
            'key': 'mock_payments_enabled',
            'value': True,  # ON in dev
            'name': 'Mock Payments',
            'description': 'Use mock payment system for testing',
            'category': 'payment',
            'subcategory': 'testing',
            'data_type': 'boolean',
            'default_value': True
        },
        {
            'key': 'platform_commission_percent',
            'value': 15.0,
            'name': 'Platform Commission',
            'description': 'Platform commission percentage',
            'category': 'payment',
            'subcategory': 'fees',
            'data_type': 'decimal',
            'validation_rules': {'min': 0, 'max': 50, 'precision': 2},
            'default_value': 15.0
        },

        # ========== SAFETY FEATURES ==========
        {
            'key': 'safety_features_enabled',
            'value': False,  # OFF in dev
            'name': 'Safety Features',
            'description': 'Enable safety features (SOS, live tracking, etc.)',
            'category': 'safety',
            'subcategory': 'control',
            'data_type': 'boolean',
            'default_value': False
        },
        {
            'key': 'live_tracking_enabled',
            'value': False,  # OFF in dev
            'name': 'Live Tracking',
            'description': 'Enable real-time vehicle tracking',
            'category': 'safety',
            'subcategory': 'tracking',
            'data_type': 'boolean',
            'default_value': False,
            'requires_permission': 'tracking:view'
        },
        {
            'key': 'sos_button_enabled',
            'value': False,  # OFF in dev
            'name': 'SOS Button',
            'description': 'Enable SOS emergency button',
            'category': 'safety',
            'subcategory': 'emergency',
            'data_type': 'boolean',
            'default_value': False
        },

        # ========== INTEGRATIONS ==========
        {
            'key': 'external_integrations_enabled',
            'value': False,  # OFF in dev
            'name': 'External Integrations',
            'description': 'Enable external platform integrations',
            'category': 'integrations',
            'subcategory': 'control',
            'data_type': 'boolean',
            'default_value': False
        },
        {
            'key': 'uber_integration_enabled',
            'value': False,  # OFF in dev
            'name': 'Uber Integration',
            'description': 'Enable Uber integration',
            'category': 'integrations',
            'subcategory': 'platforms',
            'data_type': 'boolean',
            'default_value': False
        },
        {
            'key': 'bolt_integration_enabled',
            'value': False,  # OFF in dev
            'name': 'Bolt Integration',
            'description': 'Enable Bolt integration',
            'category': 'integrations',
            'subcategory': 'platforms',
            'data_type': 'boolean',
            'default_value': False
        },

        # ========== INTELLIGENCE FEATURES ==========
        {
            'key': 'intelligence_features_enabled',
            'value': False,  # OFF in dev
            'name': 'Intelligence Features',
            'description': 'Enable AI/ML features',
            'category': 'intelligence',
            'subcategory': 'control',
            'data_type': 'boolean',
            'default_value': False,
            'is_advanced': True
        },
        {
            'key': 'demand_forecasting_enabled',
            'value': False,  # OFF in dev
            'name': 'Demand Forecasting',
            'description': 'Enable AI demand forecasting',
            'category': 'intelligence',
            'subcategory': 'forecasting',
            'data_type': 'boolean',
            'default_value': False,
            'is_advanced': True
        },
        {
            'key': 'dynamic_pricing_enabled',
            'value': False,  # OFF in dev
            'name': 'Dynamic Pricing',
            'description': 'Enable surge/dynamic pricing',
            'category': 'intelligence',
            'subcategory': 'pricing',
            'data_type': 'boolean',
            'default_value': False,
            'is_advanced': True
        },
        {
            'key': 'contingency_planning_enabled',
            'value': False,  # OFF in dev
            'name': 'Contingency Planning',
            'description': 'Enable automatic contingency handling',
            'category': 'intelligence',
            'subcategory': 'reliability',
            'data_type': 'boolean',
            'default_value': False,
            'is_advanced': True
        },

        # ========== NOTIFICATIONS ==========
        {
            'key': 'notifications_enabled',
            'value': False,  # OFF in dev
            'name': 'Notifications',
            'description': 'Enable email/SMS/push notifications',
            'category': 'notifications',
            'subcategory': 'control',
            'data_type': 'boolean',
            'default_value': False
        },
        {
            'key': 'mock_notifications_enabled',
            'value': True,  # ON in dev
            'name': 'Mock Notifications',
            'description': 'Log notifications instead of sending',
            'category': 'notifications',
            'subcategory': 'testing',
            'data_type': 'boolean',
            'default_value': True
        },

        # ========== PERFORMANCE ==========
        {
            'key': 'caching_enabled',
            'value': True,
            'name': 'Caching',
            'description': 'Enable Redis caching',
            'category': 'performance',
            'subcategory': 'caching',
            'data_type': 'boolean',
            'default_value': True
        },
        {
            'key': 'query_caching_ttl_minutes',
            'value': 5,
            'name': 'Query Cache TTL',
            'description': 'Query cache TTL in minutes',
            'category': 'performance',
            'subcategory': 'caching',
            'data_type': 'integer',
            'validation_rules': {'min': 1, 'max': 60},
            'default_value': 5
        },

        # ========== MONITORING ==========
        {
            'key': 'monitoring_enabled',
            'value': False,  # OFF in dev
            'name': 'Monitoring',
            'description': 'Enable application monitoring',
            'category': 'monitoring',
            'subcategory': 'control',
            'data_type': 'boolean',
            'default_value': False,
            'is_advanced': True
        },
        {
            'key': 'metrics_collection_enabled',
            'value': False,  # OFF in dev
            'name': 'Metrics Collection',
            'description': 'Enable collection of performance metrics',
            'category': 'monitoring',
            'subcategory': 'metrics',
            'data_type': 'boolean',
            'default_value': False,
            'is_advanced': True
        },

        # ========== SECURITY ==========
        {
            'key': 'rate_limiting_enabled',
            'value': False,  # OFF in dev
            'name': 'Rate Limiting',
            'description': 'Enable API rate limiting',
            'category': 'security',
            'subcategory': 'protection',
            'data_type': 'boolean',
            'default_value': False,
            'is_advanced': True
        },
        {
            'key': 'data_encryption_enabled',
            'value': False,  # OFF in dev
            'name': 'Data Encryption',
            'description': 'Enable encryption of sensitive data',
            'category': 'security',
            'subcategory': 'encryption',
            'data_type': 'boolean',
            'default_value': False,
            'is_advanced': True
        },
    ]

    try:
        for setting_data in production_settings:
            exists = TransportSetting.query.filter_by(
                key=setting_data['key'],
                is_deleted=False
            ).first()

            if not exists:
                setting = TransportSetting(**setting_data)
                db.session.add(setting)

        db.session.commit()
        print("✅ Production transport settings initialized")

    except Exception as e:
        db.session.rollback()
        print(f"⚠️  Could not initialize production settings: {e}")
        # Don't crash - settings will be created on first access


# ===========================================================================
# HELPER FUNCTIONS FOR DRIVER-VEHICLE MANAGEMENT
# ===========================================================================

def assign_driver_to_vehicle(driver, vehicle, reason='shift_start', authorized_by=None, notes=None):
    """
    Assign a driver to a vehicle and track it in history

    Scenarios:
    - Driver starts shift
    - Reassign driver to different vehicle
    - New driver takes over
    """
    from sqlalchemy import and_
    from datetime import datetime, timezone

    # Check if driver already has a vehicle
    current_driver_assignment = DriverVehicleHistory.query.filter(
        and_(
            DriverVehicleHistory.driver_id == driver.id,
            DriverVehicleHistory.ended_at == None
        )
    ).first()

    if current_driver_assignment:
        # End the current assignment
        current_driver_assignment.ended_at = datetime.now(timezone.utc)
        current_driver_assignment.notes = f"Ended for reassignment to vehicle {vehicle.id}"

    # Check if vehicle already has a driver
    current_vehicle_assignment = DriverVehicleHistory.query.filter(
        and_(
            DriverVehicleHistory.vehicle_id == vehicle.id,
            DriverVehicleHistory.ended_at == None
        )
    ).first()

    if current_vehicle_assignment:
        # End that driver's assignment to this vehicle
        current_vehicle_assignment.ended_at = datetime.now(timezone.utc)
        current_vehicle_assignment.notes = f"Driver {current_vehicle_assignment.driver_id} removed for new driver {driver.id}"

    # Create new assignment
    new_assignment = DriverVehicleHistory(
        driver_id=driver.id,
        vehicle_id=vehicle.id,
        started_at=datetime.now(timezone.utc),
        ended_at=None,
        assignment_reason=reason,
        notes=notes,
        authorized_by=authorized_by.id if authorized_by else None
    )

    db.session.add(new_assignment)

    db.session.commit()

    return new_assignment


def handle_vehicle_breakdown(driver, broken_vehicle, replacement_vehicle,
                             breakdown_reason, authorized_by=None, notes=None):
    """
    Handle a vehicle breakdown scenario

    Scenario:
    - Driver's vehicle breaks down
    - They need a replacement vehicle
    - Must track why the change happened
    """
    from datetime import datetime, timezone

    # End the current assignment with the broken vehicle
    current_assignment = DriverVehicleHistory.query.filter(
        and_(
            DriverVehicleHistory.driver_id == driver.id,
            DriverVehicleHistory.vehicle_id == broken_vehicle.id,
            DriverVehicleHistory.ended_at == None
        )
    ).first()

    if current_assignment:
        current_assignment.ended_at = datetime.now(timezone.utc)
        current_assignment.was_breakdown = True
        current_assignment.breakdown_reason = breakdown_reason
        current_assignment.notes = notes or f"Breakdown: {breakdown_reason}"

    # Check if replacement vehicle has a driver
    replacement_assignment = DriverVehicleHistory.query.filter(
        and_(
            DriverVehicleHistory.vehicle_id == replacement_vehicle.id,
            DriverVehicleHistory.ended_at == None
        )
    ).first()

    if replacement_assignment:
        # Remove the previous driver from this vehicle
        replacement_assignment.ended_at = datetime.now(timezone.utc)
        replacement_assignment.notes = f"Vehicle reassigned due to breakdown of vehicle {broken_vehicle.id}"

    # Assign driver to replacement vehicle
    new_assignment = DriverVehicleHistory(
        driver_id=driver.id,
        vehicle_id=replacement_vehicle.id,
        started_at=datetime.now(timezone.utc),
        ended_at=None,
        assignment_reason='breakdown_replacement',
        notes=f"Replacement for broken vehicle {broken_vehicle.id}. Reason: {breakdown_reason}",
        authorized_by=authorized_by.id if authorized_by else None,
        was_breakdown=True,
        breakdown_reason=breakdown_reason,
        replacement_vehicle_id=broken_vehicle.id
    )

    db.session.add(new_assignment)

    db.session.commit()

    return new_assignment


def get_driver_history(driver_id, days=30):
    """Get a driver's complete history for the last X days"""
    from datetime import datetime, timezone, timedelta, timezone
    from sqlalchemy import and_

    cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)

    history = DriverVehicleHistory.query.filter(
        and_(
            DriverVehicleHistory.driver_id == driver_id,
            DriverVehicleHistory.started_at >= cutoff_date
        )
    ).order_by(DriverVehicleHistory.started_at.desc()).all()

    return history


def get_vehicle_history(vehicle_id, days=30):
    """Get a vehicle's complete history for the last X days"""
    from datetime import datetime, timezone, timedelta, timezone
    from sqlalchemy import and_

    cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)

    history = DriverVehicleHistory.query.filter(
        and_(
            DriverVehicleHistory.vehicle_id == vehicle_id,
            DriverVehicleHistory.started_at >= cutoff_date
        )
    ).order_by(DriverVehicleHistory.started_at.desc()).all()

    return history


# ===========================================================================
# INITIALIZATION
# ===========================================================================

class ReservationState(str, Enum):
    """Reservation lifecycle states (Transport-owned)."""
    DRAFT = "draft"
    HELD = "held"
    RESERVED = "reserved"
    MATERIALIZED = "materialized"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class ReservationObligationState(str, Enum):
    """Reservation-side financial obligation status.

    Refund outcomes (REFUNDED, PARTIALLY_REFUNDED) are intentionally absent
    here. If they become necessary, they must be admitted only when the
    underlying BookingPayment lifecycle supports them. Wallet/Payment
    remains the authoritative owner of refund state.
    """
    UNPAID = "unpaid"
    DEPOSITED = "deposited"
    PAID = "paid"


# ===========================================================================
# TRANSPORT RESERVATION (D3 - TH-3-D3)
# ===========================================================================

class TransportReservation(TransportBase):
    """Transport reservation (D3 - TH-3-D3).

    Frozen boundaries:
        Reservation ≠ Booking ≠ Assignment ≠ Payment ≠ Execution

    State machine: DRAFT → HELD → RESERVED → MATERIALIZED → COMPLETED/CANCELLED/EXPIRED
    Obligation state: UNPAID → DEPOSITED → PAID

    Payment metadata recorded; Wallet/Payment owns actual money movement.
    """
    __tablename__ = "transport_reservations"
    __table_args__ = (
        Index("ix_reservation_reference", "reservation_reference", unique=True),
        UniqueConstraint("reserving_user_id", "idempotency_key", name="uq_reservation_idem"),
        Index(
            "ix_reservation_wallet_ref",
            "wallet_transaction_reference",
            unique=True,
            postgresql_where=sa.text("wallet_transaction_reference IS NOT NULL"),
        ),
        Index("ix_reservation_reserving_user", "reserving_user_id", "created_at"),
        Index("ix_reservation_state", "state", "created_at"),
        Index("ix_reservation_window", "window_start", "window_end"),
        Index("ix_reservation_provider", "provider_type", "provider_id", "offering_code"),
        Index("ix_reservation_organisation", "on_behalf_of_organisation_id"),
        CheckConstraint("window_end > window_start", name="chk_reservation_window"),
        CheckConstraint("required_quantity > 0", name="chk_reservation_quantity"),
    )

    reservation_reference = db.Column(db.String(50), nullable=False)
    idempotency_key = db.Column(db.String(128), nullable=False)
    request_fingerprint = db.Column(db.String(64), nullable=False)
    reserving_user_id = db.Column(db.BigInteger, db.ForeignKey("users.id"), nullable=False)
    on_behalf_of_organisation_id = db.Column(
        db.BigInteger, db.ForeignKey("organisations.id"), nullable=True
    )
    authority_evidence = db.Column(JSONB, default=lambda: {})
    event_id = db.Column(db.BigInteger, nullable=True, index=True)

    offering_code = db.Column(db.String(50), nullable=False, index=True)
    provider_type = db.Column(db.String(20), nullable=False)
    provider_id = db.Column(db.BigInteger, nullable=False)

    window_start = db.Column(db.DateTime(timezone=True), nullable=False)
    window_end = db.Column(db.DateTime(timezone=True), nullable=False)
    required_quantity = db.Column(db.Integer, nullable=False, default=1)
    mode = db.Column(db.String(20), nullable=False, default="capacity")

    state = db.Column(db.String(30), nullable=False, default="draft", index=True)
    obligation_state = db.Column(db.String(30), nullable=False, default="unpaid")

    # Payment metadata — D3 records; Wallet owns money.
    payment_method = db.Column(db.String(50), nullable=True)
    payment_timing = db.Column(db.String(30), nullable=True)
    commercial_policy_ref = db.Column(db.String(100), nullable=True)

    deposit_required = db.Column(db.Boolean, default=False, nullable=False)
    # Reservation-side obligation facts only; Wallet/Payment remains the
    # authoritative owner of money movement and transaction history.
    required_total_amount = db.Column(db.Numeric(10, 2), nullable=True)
    amount_received = db.Column(db.Numeric(10, 2), nullable=False, default=0, server_default="0")
    deposit_amount = db.Column(db.Numeric(10, 2), nullable=True)
    deposit_currency = db.Column(db.String(10), nullable=True)
    deposit_due_at = db.Column(db.DateTime(timezone=True), nullable=True)
    wallet_transaction_reference = db.Column(db.String(255), nullable=True)

    context_source = db.Column(db.String(50), nullable=True)
    context_ref = db.Column(db.String(100), nullable=True)

    policy_snapshot = db.Column(JSONB, default=lambda: {})
    reservation_metadata = db.Column(JSONB, default=lambda: {})
    audit_log = db.Column(JSONB, default=lambda: [])

    lines = relationship(
        "TransportReservationLine",
        back_populates="reservation",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class TransportReservationLine(TransportBase):
    """A single line item within a TransportReservation.

    One line per vehicle (specific mode) or per unit (capacity mode).
    """
    __tablename__ = "transport_reservation_lines"
    __table_args__ = (
        Index("ix_line_reservation", "reservation_id", "created_at"),
        Index("ix_line_vehicle", "vehicle_id", "state"),
        Index("ix_line_offering", "offering_code", "state"),
        CheckConstraint("vehicle_id IS NULL OR vehicle_id > 0", name="chk_line_vehicle_id"),
    )

    reservation_id = db.Column(db.BigInteger, db.ForeignKey("transport_reservations.id"), nullable=False)
    offering_code = db.Column(db.String(50), nullable=False)
    vehicle_id = db.Column(db.BigInteger, nullable=True)
    window_start = db.Column(db.DateTime(timezone=True), nullable=False)
    window_end = db.Column(db.DateTime(timezone=True), nullable=False)
    state = db.Column(db.String(30), nullable=False, default="held")
    line_metadata = db.Column(JSONB, default=lambda: {})

    # Relationships
    reservation = relationship(
        "TransportReservation",
        back_populates="lines",
        cascade="delete",
        foreign_keys=[reservation_id],
    )


# Provider offering supply declarations (TH-3-D3)
# -------------------------------
# Declared supply slices for capacity management.
# Invariant: no overlapping (provider_type, provider_id, offering_code) windows.
#

class ProviderOfferingSupply(TransportBase):
    """Declared supply slice for a provider/offering.

    Invariants:
      - (provider_type, provider_id, offering_code) window [start, end) must not overlap.
      - total_units > 0
    """
    __tablename__ = "provider_offering_supply"
    __table_args__ = (
        Index("ix_supply_provider_offering", "provider_type", "provider_id", "offering_code"),
        Index("ix_supply_window", "window_start", "window_end"),
        CheckConstraint("total_units > 0", name="chk_supply_total_positive"),
        CheckConstraint("window_end > window_start", name="chk_supply_window"),
    )

    provider_type = db.Column(db.String(20), nullable=False)
    provider_id = db.Column(db.BigInteger, nullable=False)
    offering_code = db.Column(db.String(50), nullable=False)
    window_start = db.Column(db.DateTime(timezone=True), nullable=False)
    window_end = db.Column(db.DateTime(timezone=True), nullable=False)
    total_units = db.Column(db.Integer, nullable=False)

    # Optional: link to a specific vehicle if this supply is vehicle-specific
    vehicle_id = db.Column(db.BigInteger, db.ForeignKey("transport_vehicles.id"), nullable=True)

    is_deleted = db.Column(db.Boolean, default=False, nullable=False, index=True)

    # Relationships
    vehicle = relationship("Vehicle", foreign_keys=[vehicle_id])


# ===========================================================================
# VEHICLE MARKETPLACE MODELS
# ===========================================================================

class MarketplaceListingStatus(str, Enum):
    """Marketplace listing lifecycle"""
    DRAFT = 'draft'
    ACTIVE = 'active'
    PAUSED = 'paused'
    FILLED = 'filled'
    EXPIRED = 'expired'
    CLOSED = 'closed'


class ApplicationStatus(str, Enum):
    """Driver vehicle application status workflow"""
    PENDING = 'pending'
    UNDER_REVIEW = 'under_review'
    APPROVED = 'approved'
    REJECTED = 'rejected'
    WITHDRAWN = 'withdrawn'
    EXPIRED = 'expired'


class VehicleMarketplaceListing(TransportBase):
    """Vehicle listed on marketplace seeking drivers"""
    __tablename__ = "vehicle_marketplace_listings"
    __table_args__ = (
        Index("ix_marketplace_vehicle", "vehicle_id", unique=True),
        Index("ix_marketplace_owner", "owner_id"),
        Index("ix_marketplace_status", "listing_status"),
        Index("ix_marketplace_active", "listing_status", "is_deleted"),
        Index("ix_marketplace_visibility", "visibility"),
        CheckConstraint(
            "driver_revenue_share_pct >= 0 AND driver_revenue_share_pct <= 100",
            name="chk_marketplace_revenue_pct"
        ),
    )

    # Core references
    vehicle_id = db.Column(db.BigInteger, db.ForeignKey("transport_vehicles.id"), unique=True, nullable=False)
    owner_id = db.Column(db.BigInteger, db.ForeignKey("users.id"), nullable=False)

    # Marketplace metadata
    listing_status = db.Column(
        SQLEnum(MarketplaceListingStatus),
        default=MarketplaceListingStatus.DRAFT,
        nullable=False,
        index=True
    )
    visibility = db.Column(db.String(20), default='public', nullable=False)

    # Driver requirements
    required_verification_tier = db.Column(
        PgEnum(VerificationTierEnum, name="verificationtier", create_type=False),
        default=VerificationTierEnum.BASIC_VERIFIED,
        nullable=False
    )
    required_service_types = db.Column(JSONB, default=lambda: [])
    required_vehicle_classes = db.Column(JSONB, default=lambda: [])
    min_experience_years = db.Column(db.Integer, default=0)
    min_rating = db.Column(db.Numeric(3, 2), default=0.00)

    # Compensation terms
    compensation_model = db.Column(
        PgEnum(CompensationModelEnum, name="compensationmodel", create_type=False),
        default=CompensationModel.REVENUE_SPLIT,
        nullable=False
    )
    driver_revenue_share_pct = db.Column(db.Numeric(5, 2), default=70.00, nullable=False)
    fixed_rental_amount = db.Column(db.Numeric(10, 2), nullable=True)
    rental_frequency = db.Column(db.String(20), nullable=True)

    # Operational preferences
    shift_preferences = db.Column(JSONB, default=lambda: {})
    max_hours_per_day = db.Column(db.Integer, default=12)
    allowed_zones = db.Column(JSONB, default=lambda: [])

    # Vehicle condition requirements
    min_vehicle_rating = db.Column(db.Numeric(3, 2), default=4.00)
    require_insurance_verified = db.Column(db.Boolean, default=True, nullable=False)
    require_roadworthiness = db.Column(db.Boolean, default=True, nullable=False)

    # Application settings
    auto_approve = db.Column(db.Boolean, default=False, nullable=False)
    max_applications = db.Column(db.Integer, default=10)
    application_deadline = db.Column(db.DateTime(timezone=True), nullable=True)

    # Display
    title = db.Column(db.String(100))
    description = db.Column(db.Text)
    highlights = db.Column(JSONB, default=lambda: [])
    cover_photo_url = db.Column(db.String(500))

    # Timestamps
    listed_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    filled_at = db.Column(db.DateTime(timezone=True), nullable=True)
    expires_at = db.Column(db.DateTime(timezone=True), nullable=True)

    # Relationships
    vehicle = relationship("Vehicle", foreign_keys=[vehicle_id], back_populates="marketplace_listing")
    owner = relationship("User", foreign_keys=[owner_id])
    applications = relationship("DriverVehicleApplication", back_populates="listing", cascade="all, delete-orphan")


class DriverVehicleApplication(TransportBase):
    """Driver applies to drive a marketplace vehicle"""
    __tablename__ = "driver_vehicle_applications"
    __table_args__ = (
        Index("ix_application_listing", "listing_id"),
        Index("ix_application_driver", "driver_id"),
        Index("ix_application_status", "status"),
        Index("ix_application_driver_listing", "driver_id", "listing_id", unique=True),
        CheckConstraint(
            "proposed_hours_per_week >= 0 AND proposed_hours_per_week <= 168",
            name="chk_application_hours"
        ),
    )

    # Core references
    listing_id = db.Column(db.BigInteger, db.ForeignKey("vehicle_marketplace_listings.id"), nullable=False)
    driver_id = db.Column(db.BigInteger, db.ForeignKey("driver_profiles.id"), nullable=False)
    driver_user_id = db.Column(db.BigInteger, db.ForeignKey("users.id"), nullable=False)

    # Application content
    cover_letter = db.Column(db.Text)
    proposed_schedule = db.Column(JSONB, default=lambda: {})
    proposed_hours_per_week = db.Column(db.Integer)
    expected_earnings = db.Column(db.Numeric(10, 2))

    # Documents
    license_copy_url = db.Column(db.String(500))
    cv_url = db.Column(db.String(500))
    references = db.Column(JSONB, default=lambda: [])

    # Status workflow
    status = db.Column(
        SQLEnum(ApplicationStatus),
        default=ApplicationStatus.PENDING,
        nullable=False,
        index=True
    )
    status_reason = db.Column(db.Text)

    # Review
    reviewed_by = db.Column(db.BigInteger, db.ForeignKey("users.id"), nullable=True)
    reviewed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    owner_notes = db.Column(db.Text)

    # Outcome
    approved_driver_id = db.Column(db.BigInteger, db.ForeignKey("driver_profiles.id"), nullable=True)
    contract_start_date = db.Column(db.DateTime(timezone=True), nullable=True)
    contract_end_date = db.Column(db.DateTime(timezone=True), nullable=True)
    contract_terms_accepted = db.Column(db.Boolean, default=False, nullable=False)
    terms_accepted_at = db.Column(db.DateTime(timezone=True), nullable=True)

    # Timestamps
    applied_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    expires_at = db.Column(db.DateTime(timezone=True), nullable=True)

    # Relationships
    listing = relationship("VehicleMarketplaceListing", back_populates="applications")
    driver = relationship("DriverProfile", foreign_keys=[driver_id])
    driver_user = relationship("User", foreign_keys=[driver_user_id])
    reviewer = relationship("User", foreign_keys=[reviewed_by])
    approved_driver = relationship("DriverProfile", foreign_keys=[approved_driver_id])


class VehicleContract(TransportBase):
    """Active contract between driver and vehicle owner"""
    __tablename__ = "vehicle_contracts"
    __table_args__ = (
        Index("ix_contract_vehicle", "vehicle_id"),
        Index("ix_contract_driver", "driver_id"),
        Index("ix_contract_owner", "owner_id"),
        Index("ix_contract_status", "status"),
        Index("ix_contract_active", "status", "is_deleted"),
        CheckConstraint(
            "driver_revenue_share_pct >= 0 AND driver_revenue_share_pct <= 100",
            name="chk_contract_revenue_pct"
        ),
    )

    # Core references
    vehicle_id = db.Column(db.BigInteger, db.ForeignKey("transport_vehicles.id"), nullable=False)
    driver_id = db.Column(db.BigInteger, db.ForeignKey("driver_profiles.id"), nullable=False)
    owner_id = db.Column(db.BigInteger, db.ForeignKey("users.id"), nullable=False)
    application_id = db.Column(db.BigInteger, db.ForeignKey("driver_vehicle_applications.id"), nullable=True)

    # Contract terms
    contract_type = db.Column(
        PgEnum(CompensationModelEnum, name="compensationmodel", create_type=False),
        default=CompensationModel.REVENUE_SPLIT,
        nullable=False
    )
    driver_revenue_share_pct = db.Column(db.Numeric(5, 2), default=70.00, nullable=False)
    fixed_rental_amount = db.Column(db.Numeric(10, 2), nullable=True)
    rental_frequency = db.Column(db.String(20), nullable=True)

    # Operational terms
    min_hours_per_week = db.Column(db.Integer, default=20)
    max_hours_per_week = db.Column(db.Integer, default=60)
    allowed_zones = db.Column(JSONB, default=lambda: [])
    shift_requirements = db.Column(JSONB, default=lambda: {})

    # Vehicle condition
    vehicle_condition_at_start = db.Column(JSONB)
    vehicle_condition_at_end = db.Column(JSONB, nullable=True)

    # Insurance & liability
    insurance_covered_by = db.Column(db.String(20), default='owner')
    liability_limit = db.Column(db.Numeric(12, 2))

    # Status
    status = db.Column(
        PgEnum(ContractStatusEnum, name="contractstatus", create_type=False),
        default=ContractStatus.PENDING_SIGNATURE,
        nullable=False,
        index=True
    )
    termination_reason = db.Column(db.String(100), nullable=True)

    # Dates
    start_date = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    end_date = db.Column(db.DateTime(timezone=True), nullable=True)
    actual_end_date = db.Column(db.DateTime(timezone=True), nullable=True)

    # Notice period
    notice_period_days = db.Column(db.Integer, default=7)
    notice_given_at = db.Column(db.DateTime(timezone=True), nullable=True)

    # Relationships
    vehicle = relationship("Vehicle", foreign_keys=[vehicle_id])
    driver = relationship("DriverProfile", foreign_keys=[driver_id])
    owner = relationship("User", foreign_keys=[owner_id])
    application = relationship("DriverVehicleApplication", foreign_keys=[application_id])

    # Earnings tracking
    total_driver_earnings = db.Column(db.Numeric(12, 2), default=0.00)
    total_owner_revenue = db.Column(db.Numeric(12, 2), default=0.00)
    last_settlement_date = db.Column(db.DateTime(timezone=True), nullable=True)


# ===========================================================================
# LOCATION LIFECYCLE (CCLI)
# ===========================================================================

class LocationLifecycleEvent(TransportBase):
    """Immutable lifecycle event for booking location.

    Each booking has two independent location lifecycles: pickup and dropoff.
    Events record the evolution from initial resolution through actual execution.
    """
    __tablename__ = "transport_location_lifecycle_events"
    __table_args__ = (
        Index("ix_lle_booking_endpoint", "booking_id", "endpoint"),
        Index("ix_lle_booking_endpoint_type", "booking_id", "endpoint", "event_type"),
        Index("ix_lle_parent", "parent_public_id"),
        Index("ix_lle_geo_obs", "geo_observation_public_id"),
        Index("ix_lle_transition", "transition_at"),
        CheckConstraint(
            "endpoint IN ('pickup', 'dropoff')",
            name="chk_lle_endpoint"
        ),
        CheckConstraint(
            "event_type IN ('BOOKING_LOCATION_SET', 'LOCATION_REFINED', 'ACTUAL_START', 'ACTUAL_END')",
            name="chk_lle_event_type"
        ),
        ForeignKeyConstraint(
            ["booking_id"], ["transport_bookings.id"],
            ondelete="CASCADE",
            name="fk_lle_booking"
        ),
        ForeignKeyConstraint(
            ["parent_public_id"], ["transport_location_lifecycle_events.public_id"],
            ondelete="SET NULL",
            name="fk_lle_parent"
        ),
        ForeignKeyConstraint(
            ["geo_observation_public_id"], ["geo_location_observations.public_id"],
            ondelete="SET NULL",
            name="fk_lle_geo_observation"
        ),
        ForeignKeyConstraint(
            ["actor_user_id"], ["users.id"],
            ondelete="SET NULL",
            name="fk_lle_actor"
        ),
        UniqueConstraint("public_id", name="uq_lle_public_id"),
    )

    public_id = db.Column(
        db.String(64),
        unique=True,
        nullable=False,
        index=True,
        default=lambda: str(uuid_lib.uuid4())
    )

    booking_id = db.Column(db.BigInteger, nullable=False)
    endpoint = db.Column(db.String(10), nullable=False)  # pickup | dropoff
    event_type = db.Column(db.String(30), nullable=False)  # BOOKING_LOCATION_SET | LOCATION_REFINED | ACTUAL_START | ACTUAL_END

    # Canonical 13-key snapshot — only for resolution/refinement events
    snapshot = db.Column(JSONB, nullable=True)

    # Refinement chain (same booking + same endpoint)
    parent_public_id = db.Column(db.String(64), nullable=True)

    # Reference to immutable GEO observation — only for actual execution events
    geo_observation_public_id = db.Column(db.String(64), nullable=True)

    # Actor who triggered this lifecycle event
    actor_user_id = db.Column(db.BigInteger, nullable=True)

    # When the lifecycle transition occurred
    transition_at = db.Column(db.DateTime(timezone=True), nullable=False,
                              default=lambda: datetime.now(timezone.utc))

    # Additional context: freshness, age_at_transition, reason, entrance_type, access_notes, etc.
    event_metadata = db.Column(JSONB, default=lambda: {})

    # Relationships
    booking = relationship("Booking", foreign_keys=[booking_id])
    parent = relationship(
        "LocationLifecycleEvent",
        remote_side="LocationLifecycleEvent.public_id",
        foreign_keys=[parent_public_id],
        backref="children"
    )
    geo_observation = relationship(
        "LocationObservation",
        primaryjoin="LocationLifecycleEvent.geo_observation_public_id==LocationObservation.public_id",
        foreign_keys=[geo_observation_public_id],
        viewonly=True
    )
    actor = relationship("User", foreign_keys=[actor_user_id])

    def to_dict(self, include: Optional[List[str]] = None, exclude: Optional[List[str]] = None):
        """Safe serialization with field control"""
        from app.core.serializers import ModelSerializer
        return ModelSerializer.serialize(self, include=include, exclude=exclude)


# ===========================================================================
# INITIALIZATION
# ===========================================================================

def init_transport_module():
    """Initialize transport module with production defaults.

    IMPORTANT: db.create_all() has been removed intentionally.
    Tables are managed exclusively by Alembic migrations (flask db upgrade).
    Calling db.create_all() alongside Alembic causes DuplicateTable /
    DuplicateIndex errors when migrations have already been applied.
    """
    try:
        # Initialize settings only — do NOT call db.create_all()
        init_transport_settings()
        print("🚀 Transport Module Settings Initialized")

    except Exception as e:
        print(f"⚠️  Transport module settings initialization warning: {e}")
        # Continue — settings will be created on first access

# Initialize on import if in development
if __name__ != "__main__":
    # We'll initialize via Flask app factory instead
    pass

# ---------------------------------------------------------------------------
# One-way Transport administrative override policy / application rollback fence
# ---------------------------------------------------------------------------
class TransportAdminOverridePolicy(db.Model):
    """Database-owned, one-way seal for finite Transport admin overrides.

    PostgreSQL triggers enforce the singleton and reject driver-profile writes
    from connections that cannot prove possession of the deployment token.
    """

    __tablename__ = "transport_admin_override_policy"
    __table_args__ = (
        db.CheckConstraint(
            "singleton_id = 1",
            name="ck_transport_admin_override_policy_singleton",
        ),
        db.CheckConstraint(
            "("
            "sealed = false AND sealed_at IS NULL AND sealed_by IS NULL "
            "AND approval_reference IS NULL AND lock_reason IS NULL "
            "AND app_token_hash IS NULL"
            ") OR ("
            "sealed = true AND sealed_at IS NOT NULL AND sealed_by IS NOT NULL "
            "AND approval_reference IS NOT NULL "
            "AND length(trim(approval_reference)) BETWEEN 1 AND 200 "
            "AND lock_reason IS NOT NULL "
            "AND length(trim(lock_reason)) BETWEEN 10 AND 500 "
            "AND length(app_token_hash) = 64"
            ")",
            name="ck_transport_admin_override_policy_seal_fields",
        ),
    )

    singleton_id = db.Column(db.SmallInteger, primary_key=True)
    sealed = db.Column(
        db.Boolean,
        nullable=False,
        default=False,
        server_default=sa.false(),
    )
    sealed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    sealed_by = db.Column(
        db.BigInteger,
        db.ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    approval_reference = db.Column(db.String(200), nullable=True)
    lock_reason = db.Column(db.String(500), nullable=True)
    app_token_hash = db.Column(db.String(64), nullable=True)
    inventory_snapshot = db.Column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=sa.text("'{}'::jsonb"),
    )

    def __repr__(self):
        return (
            "<TransportAdminOverridePolicy "
            f"singleton_id={self.singleton_id} sealed={self.sealed}>"
        )



class TransportAdminOverrideEvent(db.Model):
    """Append-only forensic ledger for every Transport admin override event.

    No FK to driver or actor: evidence survives deletion of either principal.
    PostgreSQL migration triggers reject UPDATE, DELETE and TRUNCATE.
    """

    __tablename__ = "transport_admin_override_events"
    __table_args__ = (
        db.UniqueConstraint(
            "event_uuid",
            name="uq_transport_admin_override_event_uuid",
        ),
        db.UniqueConstraint(
            "source_audit_id",
            name="uq_transport_admin_override_source_audit",
        ),
        db.Index(
            "ix_transport_admin_override_event_driver_type",
            "driver_id",
            "event_type",
            "id",
        ),
        db.CheckConstraint(
            "event_type IN ("
            "'grant', 'renew', 'legacy_transition', 'revoke', "
            "'expire', 'first_online', 'reminder_24h', 'normal_reactivation'"
            ")",
            name="ck_transport_admin_override_event_type",
        ),
        db.CheckConstraint(
            "duration_hours IS NULL OR duration_hours IN (24, 72, 168)",
            name="ck_transport_admin_override_event_duration",
        ),
    )

    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    event_uuid = db.Column(db.String(36), nullable=False)
    driver_id = db.Column(db.BigInteger, nullable=False)
    driver_code = db.Column(db.String(20), nullable=True)
    event_type = db.Column(db.String(32), nullable=False)
    grant_id = db.Column(db.String(128), nullable=True)
    actor_user_id = db.Column(db.BigInteger, nullable=True)
    purpose = db.Column(db.String(64), nullable=True)
    duration_hours = db.Column(db.SmallInteger, nullable=True)
    granted_at = db.Column(db.DateTime(timezone=True), nullable=True)
    expires_at = db.Column(db.DateTime(timezone=True), nullable=True)
    event_at = db.Column(db.DateTime(timezone=True), nullable=False)
    reason = db.Column(db.String(500), nullable=True)
    payload = db.Column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=sa.text("'{}'::jsonb"),
    )
    # Migration-only link to the prior generic audit event; intentionally no FK.
    source_audit_id = db.Column(db.BigInteger, nullable=True)

    def __repr__(self):
        return (
            "<TransportAdminOverrideEvent "
            f"id={self.id} driver_id={self.driver_id} event_type={self.event_type}>"
        )
