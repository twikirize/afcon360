from datetime import datetime, timezone, date, timezone
import re
from sqlalchemy import (
    CheckConstraint,
    UniqueConstraint,
    Index,
    Column,
    BigInteger,
    String,
    Boolean,
    DateTime,
    Date,
    Integer,
    event,
    ForeignKey,
    Text,
    JSON,
)
from sqlalchemy.dialects.postgresql import ENUM as PgEnum
from sqlalchemy.orm import validates, relationship
from app.extensions import db
from app.models.base import BaseModel
from app.utils.id_kinds import IDKind

# Import application-level enum constants for validation
from app.utils.enums import (
    Gender,
    IDType,
    VerificationStatus,
    KYCLevel,
)

# ---------------------------
# UserProfile Table
# ---------------------------
class UserProfile(BaseModel):
    """
    Authoritative store for personal and KYC information.
    - Separated from User (login/auth)
    - Enforces immutability after verification
    - Validates inputs
    - Supports auditability
    - Provides safe serialization
    """
    __tablename__ = "user_profiles"
    __table_args__ = (
        # Updated constraint name to match new ID system logic
        UniqueConstraint("user_id", name="uq_userprofile_public_id"),
        UniqueConstraint("email", name="uq_userprofile_email"),  # global email uniqueness
        UniqueConstraint("phone_number", name="uq_userprofile_phone"),  # global phone uniqueness
        CheckConstraint("length(full_name) > 0", name="ck_full_name_not_empty"),
        Index("ix_userprofile_verification_kyc", "verification_status", "kyc_level"),
        Index("ix_userprofile_is_deleted", "is_deleted"),
        Index("ix_userprofile_email_phone", "email", "phone_number"),
    )

    # 🌍 External identity join
    # CRITICAL FIX: ForeignKey now points to users.public_id (the UUID string)
    user_id = Column(String(64), ForeignKey("users.public_id", ondelete="CASCADE"), nullable=False, unique=True,
                     index=True, info={"id_kind": IDKind.PUBLIC_ID})
    user = relationship("User", foreign_keys=[user_id], primaryjoin="UserProfile.user_id == User.public_id", back_populates="profile", uselist=False)

    # Personal info
    full_name = Column(String(128), nullable=False)
    date_of_birth = Column(Date, nullable=True)
    # Native PostgreSQL ENUM (gender_enum)
    gender = Column(PgEnum(Gender, name="gender_enum", create_type=False, values_callable=lambda c: [e.value for e in c]), nullable=True)
    nationality = Column(String(64), nullable=True)
    address = Column(String(256), nullable=True)
    city = Column(String(128), nullable=True)
    country = Column(String(64), nullable=True)
    phone_number = Column(String(32), nullable=True)
    email = Column(String(128), nullable=True)
    # User display preference only; never used for business scheduling.
    preferred_timezone = Column(String(64), nullable=True)

    # ── Fan / tournament identity (optional, tournament skin uses these) ──
    fan_team = Column(String(64), nullable=True, index=True)
    # Which AFCON team this user supports e.g. "Nigeria", "Ghana", "Uganda"
    # NULL means not declared. Not a role. Not a permission. Just a preference.

    display_name = Column(String(128), nullable=True)
    # Public-facing name shown on profile cards. Falls back to full_name if null.

    avatar_url = Column(String(512), nullable=True)
    # Profile photo URL. Stored externally (S3/Cloudinary). Null = use initials.

    bio = Column(Text, nullable=True)
    # Short personal description shown on public profile. Max 500 chars.

    # Identity documents
    # Native PostgreSQL ENUM (id_type_enum)
    id_type = Column(PgEnum(IDType, name="id_type_enum", create_type=False, values_callable=lambda c: [e.value for e in c]), nullable=True)
    id_number = Column(String(64), nullable=True, index=True)
    id_document_url = Column(String(512), nullable=True)
    id_document_mime = Column(String(64), nullable=True)
    id_document_size = Column(Integer, nullable=True)

    # Verification & workflow
    # Native PostgreSQL ENUM (verification_status_enum)
    verification_status = Column(
        PgEnum(VerificationStatus, name="verification_status_enum", create_type=False, values_callable=lambda c: [e.value for e in c]),
        nullable=False,
        default=VerificationStatus.PENDING.value,
        index=True,
    )
    rejected_reason = Column(String(256), nullable=True)
    verified_by = Column(String(64), nullable=True)
    last_reviewed_at = Column(DateTime(timezone=True), nullable=True)
    # Native PostgreSQL ENUM (kyc_level_enum)
    kyc_level = Column(
        PgEnum(KYCLevel, name="kyc_level_enum", create_type=False, values_callable=lambda c: [e.value for e in c]),
        nullable=False,
        default=KYCLevel.BASIC.value,
        index=True,
    )

    # Flags
    email_verified = Column(Boolean, default=False, nullable=False)
    phone_verified = Column(Boolean, default=False, nullable=False)
    profile_completed = Column(Boolean, default=False, nullable=False)

    # Soft delete
    is_deleted = Column(Boolean, default=False, nullable=False, )
    deleted_at = Column(DateTime(timezone=True), nullable=True)

    # Lifecycle tracking
    suspended_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)

    def __repr__(self):
        return f"<UserProfile id={self.id} user_id={self.user_id} full_name={self.full_name}>"

    # ---------------------------
    # Serialization
    # ---------------------------
    def to_dict(self):
        """Full internal serialization."""
        data = {}
        for col in self.__table__.columns:
            val = getattr(self, col.name)
            if isinstance(val, (datetime, date)):
                data[col.name] = val.isoformat()
            else:
                data[col.name] = val
        return data

    def public_dict(self):
        """Minimal PII for external use."""
        return {
            "full_name": self.full_name,
            "date_of_birth": self.date_of_birth.isoformat() if self.date_of_birth else None,
            "gender": self.gender,
            "nationality": self.nationality,
            "phone_number": self.phone_number,
            "email": self.email,
            "verification_status": self.verification_status,
            # LEGACY FIELD: UserProfile.kyc_level may not reflect canonical KYC tier.
            # Canonical tier is calculated via calculate_kyc_tier() from
            # verifications and documents. This field is for backward compatibility.
            "kyc_level": self.kyc_level,
        }

    def safe_dict(self):
        """Strict external serialization (no sensitive identity docs)."""
        return {
            "full_name": self.full_name,
            "verification_status": self.verification_status,
            # LEGACY FIELD: UserProfile.kyc_level may not reflect canonical KYC tier.
            # Canonical tier is calculated via calculate_kyc_tier() from
            # verifications and documents. This field is for backward compatibility.
            "kyc_level": self.kyc_level,
        }

    def get_completion_percentage(self):
        """
        Calculate profile completion percentage based on:
        - email_verified (20%)
        - phone_verified (20%)
        - full_name (20%)
        - address (20%)
        - city (10%)
        - country (10%)
        """
        percentage = 0

        # Check each component
        if self.email_verified:
            percentage += 20
        if self.phone_verified:
            percentage += 20
        if self.full_name and len(self.full_name.strip()) > 0:
            percentage += 20
        if self.address and len(self.address.strip()) > 0:
            percentage += 20
        if self.city and len(self.city.strip()) > 0:
            percentage += 10
        if self.country and len(self.country.strip()) > 0:
            percentage += 10

        return percentage

    def get_completion_breakdown(self):
        """
        Return a dictionary with completion status for each component.
        """
        return {
            'email_verified': {
                'completed': bool(self.email_verified),
                'weight': 20,
                'label': 'Email Verified'
            },
            'phone_verified': {
                'completed': bool(self.phone_verified),
                'weight': 20,
                'label': 'Phone Verified'
            },
            'full_name': {
                'completed': bool(self.full_name and len(self.full_name.strip()) > 0),
                'weight': 20,
                'label': 'Full Name'
            },
            'address': {
                'completed': bool(self.address and len(self.address.strip()) > 0),
                'weight': 20,
                'label': 'Address'
            },
            'city': {
                'completed': bool(self.city and len(self.city.strip()) > 0),
                'weight': 10,
                'label': 'City'
            },
            'country': {
                'completed': bool(self.country and len(self.country.strip()) > 0),
                'weight': 10,
                'label': 'Country'
            }
        }

    # ---------------------------
    # Verification / Admin
    # ---------------------------
    def mark_verified(self, reviewer: str):
        self.verification_status = VerificationStatus.VERIFIED.value
        self.rejected_reason = None
        self.verified_by = reviewer
        self.last_reviewed_at = datetime.now(timezone.utc)

    def mark_rejected(self, reviewer: str, reason: str):
        if not reason:
            raise ValueError("Rejection reason is required.")
        self.verification_status = VerificationStatus.REJECTED.value
        self.rejected_reason = reason
        self.verified_by = reviewer
        self.last_reviewed_at = datetime.now(timezone.utc)

    def suspend_account(self):
        self.verification_status = VerificationStatus.SUSPENDED.value
        self.suspended_at = datetime.now(timezone.utc)

    def reactivate_account(self):
        self.verification_status = VerificationStatus.PENDING.value
        self.suspended_at = None

    def request_reverification(self, fields: list):
        allowed_fields = {"address", "phone_number", "email"}
        if any(f not in allowed_fields for f in fields):
            raise ValueError("Only address, phone, or email can trigger re-verification.")
        self.verification_status = VerificationStatus.PENDING.value
        self.last_reviewed_at = None

    # ---------------------------
    # Validators
    # ---------------------------
    @validates("full_name")
    def validate_full_name(self, key, name):
        return name.strip() if name else name

    @validates("date_of_birth")
    def validate_date_of_birth(self, key, dob):
        if dob:
            if dob > date.today():
                raise ValueError("date_of_birth cannot be in the future.")
            if dob.year < 1900:
                raise ValueError("date_of_birth is unrealistic.")
        return dob

    @validates("gender")
    def validate_gender(self, key, gender):
        if gender and gender not in Gender.values():
            raise ValueError(f"Invalid gender. Must be one of: {Gender.values()}")
        return gender

    @validates("id_type")
    def validate_id_type(self, key, id_type):
        if id_type and id_type not in IDType.values():
            raise ValueError(f"Invalid id_type. Must be one of: {IDType.values()}")
        return id_type

    @validates("preferred_timezone")
    def validate_preferred_timezone(self, key, value):
        if value is None or not str(value).strip():
            return None
        from app.utils.time_policy import require_iana_timezone
        return require_iana_timezone(
            str(value).strip(), field="preferred_timezone"
        ).key

    @validates("email")
    def validate_email(self, key, email):
        if email and not re.match(r"[^@]+@[^@]+\.[^@]+", email):
            raise ValueError("Invalid email format.")
        return email.strip().lower() if email else email

    @validates("phone_number")
    def validate_phone(self, key, phone):
        if phone and not re.match(r"^\+?\d{7,15}$", phone):
            raise ValueError("Invalid phone number format.")
        return phone.strip().replace(" ", "") if phone else phone

    @validates("verification_status")
    def validate_verification_status(self, key, status):
        if status and status not in VerificationStatus.values():
            raise ValueError(f"Invalid verification_status. Must be one of: {VerificationStatus.values()}")
        return status

    @validates("kyc_level")
    def validate_kyc_level(self, key, level):
        if level and level not in KYCLevel.values():
            raise ValueError(f"Invalid kyc_level. Must be one of: {KYCLevel.values()}")
        return level


# ---------------------------
# Immutable change audit
# ---------------------------
class UserProfileAudit(BaseModel):
    """
    Tracks attempts to modify immutable fields after verification.
    """
    __tablename__ = "user_profile_audit"

    user_profile_id = Column(BigInteger, ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    field_name = Column(String(64), nullable=False)
    old_value = Column(Text, nullable=True)
    attempted_value = Column(Text, nullable=True)
    attempted_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    attempted_by_user_id = Column(BigInteger, nullable=True)

    user_profile = relationship("UserProfile", backref="audit_logs")


# ---------------------------
# Profile Change Request Model
# ---------------------------
class ProfileChangeRequest(BaseModel):
    """
    Tracks requests to change immutable profile fields after verification.

    Approval workflow:
    - Owner: can approve any request at any level
    - Super Admin: can approve any request except owner-level
    - Compliance Officer: can approve compliance-level requests only
    - All other roles: read-only, no approval power
    """
    __tablename__ = "profile_change_requests"

    user_profile_id = Column(
        BigInteger,
        ForeignKey("user_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    field_name = Column(String(64), nullable=False)
    old_value = Column(Text, nullable=True)
    requested_value = Column(Text, nullable=False)
    requested_by_user_id = Column(BigInteger, nullable=False)
    reason = Column(Text, nullable=True)

    # Approval levels
    requires_admin_approval = Column(Boolean, default=False, nullable=False)
    requires_compliance_approval = Column(Boolean, default=False, nullable=False)
    requires_super_admin_approval = Column(Boolean, default=False, nullable=False)
    requires_owner_approval = Column(Boolean, default=False, nullable=False)

    # Approval status
    admin_approved = Column(Boolean, default=False, nullable=False)
    admin_approved_by = Column(BigInteger, nullable=True)
    admin_approved_at = Column(DateTime(timezone=True), nullable=True)
    admin_approval_notes = Column(Text, nullable=True)

    compliance_approved = Column(Boolean, default=False, nullable=False)
    compliance_approved_by = Column(BigInteger, nullable=True)
    compliance_approved_at = Column(DateTime(timezone=True), nullable=True)
    compliance_approval_notes = Column(Text, nullable=True)

    super_admin_approved = Column(Boolean, default=False, nullable=False)
    super_admin_approved_by = Column(BigInteger, nullable=True)
    super_admin_approved_at = Column(DateTime(timezone=True), nullable=True)
    super_admin_approval_notes = Column(Text, nullable=True)

    owner_approved = Column(Boolean, default=False, nullable=False)
    owner_approved_by = Column(BigInteger, nullable=True)
    owner_approved_at = Column(DateTime(timezone=True), nullable=True)
    owner_approval_notes = Column(Text, nullable=True)

    # Status: pending, approved, rejected, applied, expired
    status = Column(
        String(20),
        nullable=False,
        default="pending",
        index=True,
    )
    approved_at = Column(DateTime(timezone=True), nullable=True)
    applied_at = Column(DateTime(timezone=True), nullable=True)
    applied_by = Column(BigInteger, nullable=True)
    rejected_at = Column(DateTime(timezone=True), nullable=True)
    rejected_by = Column(BigInteger, nullable=True)
    rejection_reason = Column(Text, nullable=True)

    # Relationships
    user_profile = relationship("UserProfile", backref="change_requests")

    # Audit trail
    audit_trail = Column(JSON, nullable=True, default=list)

    def add_audit_trail_entry(self, action: str, performed_by: int, notes: str = None):
        """Add an entry to the audit trail."""
        if self.audit_trail is None:
            self.audit_trail = []
        self.audit_trail.append(
            {
                "action": action,
                "performed_by": performed_by,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "notes": notes,
            }
        )

    def is_fully_approved(self) -> bool:
        """Check if all required approvals have been obtained."""
        if self.requires_owner_approval and not self.owner_approved:
            return False
        if self.requires_super_admin_approval and not self.super_admin_approved:
            return False
        if self.requires_admin_approval and not self.admin_approved:
            return False
        if self.requires_compliance_approval and not self.compliance_approved:
            return False
        return True

    def can_user_approve(self, user) -> bool:
        """
        Check if a user can approve this change request.

        Only Owner and Super Admin have full approval privileges.
        Compliance Officer can approve compliance-level approvals only.
        """
        from app.auth.roles import ROLE_OWNER, ROLE_SUPER_ADMIN, ROLE_COMPLIANCE_OFFICER

        if not user:
            return False

        role_names = user.role_names if hasattr(user, "role_names") else []

        # Owner can approve ANY request (highest authority)
        if user.is_app_owner() or ROLE_OWNER in role_names:
            return True

        # Super Admin can approve any request EXCEPT owner-level
        if ROLE_SUPER_ADMIN in role_names:
            if self.requires_owner_approval and not self.owner_approved:
                return False
            return True

        # Compliance Officer can only approve compliance-level approvals
        if ROLE_COMPLIANCE_OFFICER in role_names:
            if self.requires_compliance_approval and not self.compliance_approved:
                return True
            return False

        # All other roles (Admin, Moderator, Support, etc.) have NO approval power
        return False


# ---------------------------
# Event-based immutability enforcement + audit
# ---------------------------
@event.listens_for(UserProfile, "before_update")
def enforce_immutable_after_verification(mapper, connection, target):
    # Unverified profiles intentionally remain editable through normal
    # onboarding/profile routes. This listener is the verified-identity lock.
    verification_status = getattr(target.verification_status, "value", target.verification_status)
    if verification_status != "verified":
        return

    state = db.inspect(target)
    completion_history = state.attrs.profile_completed.history
    profile_completing = (
        completion_history.has_changes()
        and tuple(completion_history.deleted) == (False,)
        and tuple(completion_history.added) == (True,)
    )
    session = state.session
    correction = (
        session.info.get("identity_correction_authorization")
        if session is not None else None
    )
    approved_changes = (
        correction.get("changes")
        if isinstance(correction, dict) and isinstance(correction.get("changes"), dict)
        else {}
    )

    def _audit_compare(value):
        enum_value = getattr(value, "value", None)
        if enum_value is not None:
            return str(enum_value)
        if hasattr(value, "isoformat"):
            return value.isoformat()
        return "" if value is None else str(value)

    for field in IMMUTABLE_AFTER_VERIFICATION:
        history = state.attrs[field].history
        if not history.has_changes():
            continue

        attempted_value = history.added[0] if history.added else None
        approved_value = approved_changes.get(field)
        approved_by = correction.get("approved_by") if isinstance(correction, dict) else None
        requested_by = correction.get("requested_by") if isinstance(correction, dict) else None

        # The only exception is a one-flush authorization installed by
        # IdentityCorrectionService.apply_case after it independently validates
        # the case, approver, requester, original value, evidence and exact
        # requested value. The actor marker must match the approving actor.
        authorized_correction = (
            isinstance(correction, dict)
            and correction.get("expires_after_flush") is True
            and correction.get("profile_id") == target.id
            and isinstance(correction.get("case_id"), str)
            and bool(correction.get("case_id").strip())
            and isinstance(approved_by, int)
            and isinstance(requested_by, int)
            and approved_by > 0
            and requested_by > 0
            and approved_by != requested_by
            and approved_by == getattr(target, "_current_user_id", None)
            and field in approved_changes
            and _audit_compare(approved_value) == _audit_compare(attempted_value)
        )
        if authorized_correction:
            continue

        attempted_text = str(attempted_value) if attempted_value is not None else None
        old_value = str(history.deleted[0]) if history.deleted else None
        reason = f"{field} cannot be changed after verification."
        if profile_completing:
            reason += (
                " The False-to-True profile completion transition does not "
                "unlock verified identity fields."
            )

        connection.execute(
            UserProfileAudit.__table__.insert().values(  # type: ignore[attr-defined]
                user_profile_id=target.id,
                field_name=field,
                old_value=old_value,
                attempted_value=attempted_text,
                attempted_at=datetime.now(timezone.utc),
                attempted_by_user_id=getattr(target, "_current_user_id", None),
            )
        )

        from app.audit.forensic_audit import ForensicAuditService
        ForensicAuditService.log_blocked(
            entity_type="user_profile",
            entity_id=str(target.id),
            action=f"update_{field}",
            user_id=getattr(target, "_current_user_id", None),
            reason=reason,
            attempted_value=attempted_text,
            old_value=old_value,
        )

        raise ValueError(f"{field} cannot be changed after verification.")


# ---------------------------
# Helper Functions
# ---------------------------
def get_profile_by_user(user_or_public_id):
    """
    Safe UserProfile lookup. Always use this instead of
    UserProfile.query.filter_by(user_id=...) directly.
    Accepts a User object or a public_id UUID string.
    Never accepts a raw integer.
    """
    if isinstance(user_or_public_id, int):
        raise ValueError(
            f"get_profile_by_user() received integer {user_or_public_id}. "
            f"Pass user.public_id (UUID string) or a User object, never user.id."
        )
    public_id = (
        user_or_public_id.public_id
        if hasattr(user_or_public_id, 'public_id')
        else user_or_public_id
    )
    return UserProfile.query.filter_by(user_id=public_id).first()


def calculate_profile_completion(profile):
    """
    Calculate profile completion percentage.

    Args:
        profile: UserProfile instance

    Returns:
        int: Percentage (0-100)
    """
    if not profile:
        return 0

    # Define important fields to check
    important_fields = [
        'full_name', 'date_of_birth', 'gender',
        'nationality', 'address', 'phone_number', 'email'
    ]

    completed_fields = 0
    for field in important_fields:
        value = getattr(profile, field, None)
        if value:
            completed_fields += 1

    return int((completed_fields / len(important_fields)) * 100)


# Immutable fields after verification
IMMUTABLE_AFTER_VERIFICATION = {
    "full_name", "date_of_birth", "gender", "nationality",
    "id_type", "id_number", "id_document_url", "id_document_mime", "id_document_size",
}

if __name__ == '__main__':
    # Test that integer input is rejected
    try:
        get_profile_by_user(1)
        print("❌ FAILED - integer should have been rejected")
    except ValueError as e:
        print(f"✅ PASSED - integer correctly rejected: {e}")