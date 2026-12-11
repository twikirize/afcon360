# app/identity/user.py
#
# =============================================================================
# AFCON360 SYSTEM USER ACCOUNT - Core Identity Model
# =============================================================================
# 
# This file defines the System User Account - the persistent platform identity.
#
# TERMINOLOGY (CRITICAL):
#   User = AFCON360 System User Account = Core Identity
#         - Internal identifier: User.id (BIGINT) - for DB relations/FKs only
#         - External identifier: User.public_id (UUID string) - for URLs/APIs
#
# DO NOT CONFUSE WITH:
#   AccountModel = Financial Account (app/wallet/models/ledger.py)
#         - Used for money/ledger operations
#         - Owned by User (one-to-one relationship via User.wallet)
#         - Relationship: User → AccountModel (via wallet property)
#
# The relationship is NOT 1:1:
#   One System User Account (User) may have ONE Financial Account (AccountModel)
#   One Financial Account belongs to ONE User (or Organisation/Platform)
#
# Never write: User.account = AccountModel (they are conceptually different)
# =============================================================================
import json
import uuid as uuid_lib
from datetime import datetime, timezone, timedelta
from typing import List, Optional
from sqlalchemy import (
    Column, BigInteger, String, Boolean, DateTime, ForeignKey, JSON,
    Index, UniqueConstraint, CheckConstraint, event, Text, select, false
)
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship, validates
from werkzeug.security import generate_password_hash, check_password_hash
from app.extensions import db
from app.models.base import ProtectedModel
from app.utils.id_kinds import IDKind
from flask_login import UserMixin
from flask import current_app
# KycRecord is imported via string reference in the relationship
# No direct import to avoid circular imports


# --------------------------------------
# User Model (Core Identity)
# --------------------------------------
class User(UserMixin, ProtectedModel):
    """
    Enterprise user with Dual ID System:
    - id:        BIGINT (internal, for database relations/Foreign Keys and joins only - never expose)
    - public_id: String(64) UUID (external, for APIs/URLs/Flask-Login sessions)
    # Rule: if a human sees it → public_id. If only DB sees it → id
    """
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("email", name="uq_user_email"),
        UniqueConstraint("phone", name="uq_user_phone"),
        # Database-level guarantee that no code path can store a malformed or
        # non-normalised address. The application layer
        # (app/auth/email_validation.py) does the full validation - syntax,
        # disposable/role blocking and MX lookup - this is defence in depth.
        CheckConstraint(
            r"email ~ '^[^@[:space:]]+@[^@[:space:]]+\.[A-Za-z]{2,}$'"
            r" AND email = lower(email)",
            name="ck_users_email_format",
        ),
        Index("ix_user_email", "email"),
        Index("ix_user_phone", "phone"),
        Index("ix_user_is_deleted", "is_deleted"),
        Index("ix_user_public_id", "public_id"),
    )

    # EXTERNAL ID (UUID) - Use for ALL public exposure, URLs, Flask-Login sessions
    public_id = Column(
        String(64), unique=True, nullable=False, index=True,
        default=lambda: str(uuid_lib.uuid4()),
        info={"id_kind": IDKind.PUBLIC_ID}
    )

    username = Column(String(80), nullable=True, index=True)
    email = Column(String(255), unique=True, nullable=False)
    phone = Column(String(32), unique=True, nullable=True)
    password_hash = Column(String(512), nullable=False)
    password_changed_at = Column(DateTime(timezone=True), nullable=True)
    password_expires_at = Column(DateTime(timezone=True), nullable=True)

    # Lifecycle flags
    is_verified = Column(Boolean, default=False, nullable=False)
    email_verified = Column(Boolean, default=False, nullable=True, server_default='f')
    phone_verified = Column(Boolean, default=False, nullable=True, server_default='f')
    email_verified_at = Column(DateTime(timezone=True), nullable=True)
    phone_verified_at = Column(DateTime(timezone=True), nullable=True)
    activated_at = Column(DateTime(timezone=True), nullable=True)
    is_deleted = Column(Boolean, default=False, nullable=False, )
    deleted_at = Column(DateTime(timezone=True), nullable=True, index=True)
    is_active = Column(Boolean, default=False, nullable=False)
    locked_until = Column(DateTime(timezone=True), nullable=True)
    last_login = Column(DateTime(timezone=True), nullable=True)
    mfa_enabled = Column(Boolean, default=False, nullable=False)

    # Agent (Authorized Cash Agent) flags - agents ARE users with this flag set.
    is_agent = Column(Boolean, default=False, server_default=false(), nullable=False, index=True)
    agent_code = Column(String(32), nullable=True, unique=True, index=True)

    # Transaction PIN (hashed) + anti-brute-force fields
    transaction_pin_hash = Column(String(512), nullable=True)
    transaction_pin_failed_attempts = Column(BigInteger, default=0, nullable=False)
    transaction_pin_locked_until = Column(DateTime(timezone=True), nullable=True, index=True)

    # KYC / login state
    kyc_level = Column(BigInteger, default=0, nullable=False)
    failed_logins = Column(BigInteger, default=0, nullable=False)

    # Security recovery fields
    security_question = Column(String(255), nullable=True)
    security_answer_hash = Column(String(255), nullable=True)
    recovery_code = Column(String(255), nullable=True)

    # Protected account fields (for executives, security personnel)
    is_protected = Column(Boolean, default=False, nullable=False, index=True)
    protection_reason = Column(String(255), nullable=True)  # "Executive", "Security", "Compliance"
    can_be_deleted_by = Column(String(50), nullable=True, default="owner_only")  # "owner_only" or "secops_approval"

    # Emergency Access Tracking (for break-glass procedures)
    emergency_access_granted = Column(DateTime(timezone=True), nullable=True)  # When emergency access was granted
    emergency_access_granted_by = Column(BigInteger, ForeignKey('users.id'), nullable=True)  # Who granted it
    emergency_access_reason = Column(String(255), nullable=True)  # Why access was granted
    emergency_access_expires = Column(DateTime(timezone=True), nullable=True)  # When access expires

    # Default organisation - use_alter=True prevents circular dependency on table creation
    default_org_id = Column(
        BigInteger,
        ForeignKey(
            "organisations.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_users_default_org_id"
        ),
        nullable=True,
        index=True
    )

    # ---------------------------
    # Relationships
    # ---------------------------
    profile = relationship(
        "UserProfile",
        primaryjoin="foreign(UserProfile.user_id) == User.public_id",
        back_populates="user",
        uselist=False
    )
    default_org = relationship(
        "Organisation",
        foreign_keys=[default_org_id],
        back_populates="default_users",
        lazy="joined"
    )
    organisations = relationship(
        "OrganisationMember", back_populates="user", cascade="all, delete-orphan"
    )
    roles = relationship(
        "UserRole", back_populates="user",
        cascade="all, delete-orphan", foreign_keys="UserRole.user_id",
        lazy="joined"  # ← add this
    )

    sessions = relationship("Session", back_populates="user", cascade="all, delete-orphan")
    mfa_secrets = relationship("MFASecret", back_populates="user", cascade="all, delete-orphan")
    kyc_records = relationship(
        "KycRecord",                        # String reference to avoid circular imports
        foreign_keys="[KycRecord.user_id]",
        back_populates="user",
        cascade="all, delete-orphan"
    )
    verifications = relationship(
        "IndividualVerification",           # Short name - safer than full module path
        back_populates="user",
        cascade="all, delete-orphan",
        foreign_keys="IndividualVerification.user_id",
        lazy="joined"
    )
    documents = relationship(
        "IndividualKYCDocument", back_populates="user", cascade="all, delete-orphan"
    )
    wallet = relationship(
        "AccountModel",
        primaryjoin="and_(User.id == foreign(AccountModel.user_id), AccountModel.owner_type == 'user')",
        foreign_keys="[AccountModel.user_id]",
        uselist=False,
        # BOUNDARY: User ↔ AccountModel relationship
        # User = AFCON360 System User Account (core identity, Dual ID: id/public_id)
        # AccountModel = Financial Account (ledger, balances, money operations)
        # One User may have ONE AccountModel (or none); AccountModel belongs to ONE User
        # NEVER serialize User.id in API responses — always use User.public_id
        # NEVER treat User.account as equivalent to AccountModel — they are different concepts
        # Wallet/payment eligibility is checked via WalletService, NOT in identity checks
    )
    controllers = relationship(
        "OrganisationController",
        back_populates="user",
        cascade="all, delete-orphan",
        foreign_keys="[OrganisationController.user_id]"
    )
    
    # Emergency access grantor relationship
    emergency_access_grantor = relationship('User', foreign_keys=[emergency_access_granted_by], remote_side='User.id')

    # ---------------------------
    # Dual ID Helpers
    # ---------------------------
    @property
    def external_id(self):
        """Use for URLs, APIs, any public exposure."""
        return self.public_id

    @property
    def private_id(self):
        """Use for internal database relations only."""
        return self.id

    def get_id_for_fk(self):
        """Explicit helper - foreign key usage (internal BIGINT)."""
        return self.id

    def get_id_for_url(self):
        """Explicit helper - URL/public usage (UUID string)."""
        return self.public_id

    @property
    def email_is_verified(self) -> bool:
        """Canonical email-verification flag.

        Both ``email_verified_at`` (timestamp) and ``email_verified`` (bool) are
        considered. The timestamp is the primary source of truth for audit/history,
        while the boolean provides a quick flag. Either being set means verified.
        """
        return (self.email_verified_at is not None) or (self.email_verified is True)

    @property
    def display_name(self) -> str:
        """Canonical human-facing name for this user.

        Precedence:
          1. UserProfile.display_name   (explicit public choice)
          2. UserProfile.full_name      (legal name)
          3. User.username              (login handle — last resort)
          4. User.email                 (technical fallback)
          5. "Unknown"

        Use this EVERYWHERE a human-visible name is needed.

        Never read `username` directly for UI display — it may be
        a system-generated handle (e.g. 'f03c_plain_abc123').

        UserProfile is joined by User.public_id, so a User without
        a profile will fall through to username / email.
        """
        profile = getattr(self, "profile", None)
        if profile is not None:
            if profile.display_name:
                return profile.display_name
            if profile.full_name:
                return profile.full_name
        return self.username or self.email or "Unknown"

    @property
    def legal_name(self) -> Optional[str]:
        """KYC/legal name from the verified profile, if one is present.

        Use this for identity-critical surfaces where someone must be shown
        the name on their verified identity document (e.g. a rider seeing
        their assigned driver). Unlike ``display_name`` this never prefers a
        self-chosen nickname over the legal name.
        """
        profile = getattr(self, "profile", None)
        if profile is not None and profile.full_name:
            return profile.full_name
        return None

    @classmethod
    def get_by_public_id(cls, public_uuid: str):
        """Find user by public UUID - use this in all API endpoints."""
        return cls.query.filter_by(public_id=public_uuid).first()

    @classmethod
    def get_by_private_id(cls, internal_id: int):
        """Find user by internal BIGINT - use this for DB-only operations."""
        return db.session.get(cls, internal_id)

    # ---------------------------
    # Flask-Login integration
    # ---------------------------
    def get_id(self):
        """
        Returns public_id (UUID string) for Flask-Login session tracking.
        Flask-Login will store and reload using this value, so it must
        match what user_loader queries on - query by public_id, NOT by id.

        Ensure your user_loader looks like:
            @login_manager.user_loader
            def load_user(public_id):
                return User.get_by_public_id(public_id)
        """
        return str(self.public_id)

    # ---------------------------
    # Password helpers
    # ---------------------------
    def set_password(self, password: str, changed_by_user_id: int = None):
        """
        Hash the password and schedule an audit entry.
        The actual audit is performed after the User row is persisted,
        guaranteeing a non‑NULL ``entity_id``.
        """
        # Hash the password and update timestamps
        self.password_hash = generate_password_hash(password)
        self.password_changed_at = datetime.now(timezone.utc)
        self.password_expires_at = datetime.now(timezone.utc) + timedelta(days=90)

        # Store pending audit information on the instance.
        # It will be consumed by the ``after_insert`` listener defined later.
        self._pending_password_audit = {
            "changed_by_user_id": changed_by_user_id,
        }

    # ---------------------------
    # Transaction PIN helpers
    # ---------------------------
    def set_transaction_pin(self, pin: str, session=None):
        """Set (or reset) the user's 4-6 digit transaction PIN.

        Stores a secure hash and resets failure counters.
        """
        if not pin or not isinstance(pin, str) or not pin.isdigit() or len(pin) not in (4, 5, 6):
            raise ValueError("PIN must be a 4-6 digit numeric string")

        # reuse werkzeug password hashing for PINs
        self.transaction_pin_hash = generate_password_hash(pin)
        self.transaction_pin_failed_attempts = 0
        self.transaction_pin_locked_until = None

        # Persist if session provided
        if session:
            session.add(self)
        return True

    def verify_transaction_pin(self, pin: str, session=None) -> bool:
        """Verify the provided transaction PIN.

        Returns True when correct. On incorrect attempts increments counter and
        may lock the PIN for a configurable window.
        """
        from flask import current_app
        if not self.transaction_pin_hash:
            # No PIN set - caller may decide to allow or disallow
            return False

        # If locked, prevent verification
        if self.transaction_pin_locked_until and datetime.now(timezone.utc) < self.transaction_pin_locked_until:
            return False

        if check_password_hash(self.transaction_pin_hash, pin):
            # Successful verification - reset counters
            self.transaction_pin_failed_attempts = 0
            self.transaction_pin_locked_until = None
            if session:
                session.add(self)
            return True

        # Failed attempt
        self.transaction_pin_failed_attempts = (self.transaction_pin_failed_attempts or 0) + 1
        max_attempts = current_app.config.get('TRANSACTION_PIN_MAX_ATTEMPTS', 5)
        lock_minutes = current_app.config.get('TRANSACTION_PIN_LOCK_MINUTES', 15)

        if self.transaction_pin_failed_attempts >= max_attempts:
            self.transaction_pin_locked_until = datetime.now(timezone.utc) + timedelta(minutes=lock_minutes)

        if session:
            session.add(self)

        return False

    def verify_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    @staticmethod
    def _normalise_security_answer(answer: str) -> str:
        """Canonical form used for new recovery-answer hashes."""
        return answer.strip().lower()

    def set_security_answer(self, answer: str) -> None:
        """Store a recovery answer using a salted, deliberately slow hash."""
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("A non-empty security answer is required")
        normalised = self._normalise_security_answer(answer)
        self.security_answer_hash = generate_password_hash(
            normalised, method="scrypt"
        )

    def verify_security_answer(self, answer: str) -> bool:
        """Verify a recovery answer and upgrade every supported legacy format.

        Historical writers stored either SHA-256(answer) or
        SHA-256(answer.lower()). New records use salted Werkzeug scrypt hashes.
        A successful verification transparently upgrades the stored value.
        The caller's transaction persists that upgrade together with its
        password reset or identity-verification operation.
        """
        if not self.security_answer_hash or not isinstance(answer, str):
            return False

        normalised = self._normalise_security_answer(answer)
        if not normalised:
            return False

        stored_hash = self.security_answer_hash
        # Accept scrypt hashes written by both the first MFA/security branch
        # (case-preserving) and the canonical lowercase writer.
        try:
            if (
                check_password_hash(stored_hash, normalised)
                or check_password_hash(stored_hash, answer.strip())
            ):
                return True
        except (TypeError, ValueError):
            # Historical unsalted SHA-256 digests are not Werkzeug hashes.
            pass

        import hashlib
        import hmac
        import re

        if not re.fullmatch(r"[0-9a-fA-F]{64}", stored_hash):
            return False

        legacy_candidates = {
            answer,
            answer.strip(),
            answer.lower(),
            answer.strip().lower(),
        }
        matches = []
        for legacy_candidate in legacy_candidates:
            digest = hashlib.sha256(legacy_candidate.encode("utf-8")).hexdigest()
            matches.append(hmac.compare_digest(digest.lower(), stored_hash.lower()))

        if not any(matches):
            return False

        self.security_answer_hash = generate_password_hash(
            normalised, method="scrypt"
        )
        return True

    # ---------------------------
    # Login helpers
    # ---------------------------
    def record_failed_login(self, session):
        self.failed_logins += 1
        if self.failed_logins >= 5:
            self.locked_until = datetime.now(timezone.utc) + timedelta(minutes=15)
        session.add(self)

    def reset_failed_login(self, session):
        self.failed_logins = 0
        self.locked_until = None
        session.add(self)

    def is_locked(self):
        return self.locked_until and datetime.now(timezone.utc) < self.locked_until

    def requires_mfa(self):
        return current_app.config.get("ENABLE_MFA", False) and self.mfa_enabled

    # ---------------------------
    # Compliance helpers
    # ---------------------------
    def is_fully_verified(self):
        latest = max(self.verifications, key=lambda v: v.requested_at, default=None)
        return latest and latest.status == "verified" and (
            not latest.expires_at or latest.expires_at >= datetime.now(timezone.utc)
        )

    def has_partial_verification(self):
        latest = max(self.verifications, key=lambda v: v.requested_at, default=None)
        return latest and latest.status in ["pending", "manual_review"]

    @property
    def kyc_verified(self) -> bool:
        """Check if user has a verified KYC record."""
        if not self.verifications:
            return False
        latest = max(self.verifications, key=lambda v: v.requested_at, default=None)
        return latest and latest.status == "verified" and (
            not latest.expires_at or latest.expires_at >= datetime.now(timezone.utc)
        )

    @property
    def role_names(self) -> list[str]:
        return [ur.role.name for ur in self.roles if ur.role]

    @property
    def role(self) -> str:
        """Return the user's highest privilege global role.
        
        Uses the global role hierarchy: owner > super_admin > admin > moderator > support > user
        Respects active role context if set in session.
        """
        try:
            from app.auth.helpers import get_active_role_name, ROLE_HIERARCHY
            active_role = get_active_role_name()
            if active_role and active_role in self.role_names:
                return active_role
        except Exception:
            pass
        
        # Return highest privilege role from hierarchy
        for role_name in ROLE_HIERARCHY:
            if role_name in self.role_names:
                return role_name
        return "user"

    def is_app_owner(self) -> bool:
        return "owner" in self.role_names

    def is_super_admin(self) -> bool:
        return self.is_app_owner() or "super_admin" in self.role_names

    def has_global_role(self, *role_names: str) -> bool:
        """
        Check if user has any of the specified global roles.
        
        DEPRECATED: This method now delegates to helpers.has_global_role()
        which respects the active role context (session["active_global_role"]).
        
        For new code, prefer:
        - policy.can(user, permission) for permission checks
        - helpers.has_global_role(user, *role_names) for context-aware role checks
        - context.can_in_context(user, permission) for context-aware permission checks
        
        This maintains backward compatibility while ensuring consistent
        context-aware authorization semantics.
        """
        try:
            from app.auth.helpers import has_global_role as helpers_has_global_role
            return helpers_has_global_role(self, *role_names)
        except Exception as e:
            current_app.logger.error(f"RBAC Error for user {self.public_id}: {e}")
            return False

    # ---------------------------
    # Organisation role helpers
    # ---------------------------
    def has_org_role(self, org_id: int, *role_names: str) -> bool:
        for membership in self.organisations:
            if membership.organisation_id != org_id:
                continue
            for our in membership.roles:
                if our.role.name in role_names:
                    return True
        return False

    def is_org_owner(self, org_id: int) -> bool:
        return self.has_org_role(org_id, "org_owner")

    def has_org_permission(self, org_id: int, permission: str) -> bool:
        if self.is_org_owner(org_id):
            return True
        ROLE_PERMISSION_MAP = {
            "org_admin": {"manage_members", "manage_resources"},
            "org_moderator": {"manage_members"},
        }
        for membership in self.organisations:
            if membership.organisation_id != org_id:
                continue
            for our in membership.roles:
                perms = ROLE_PERMISSION_MAP.get(our.role.name, set())
                if permission in perms:
                    return True
        return False

    # ---------------------------
    # Organization Audit helpers
    # ---------------------------
    @staticmethod
    def audit_org_member_added(org_id: int, user_id: int, added_by: int, role_names: list):
        """Audit organization member addition"""
        from app.audit.comprehensive_audit import AuditService
        from flask import request

        try:
            AuditService.data_change(
                entity_type="organisation_member",
                entity_id=f"{org_id}-{user_id}",
                operation="add",
                old_value=None,
                new_value={
                    "organisation_id": org_id,
                    "user_id": user_id,
                    "roles": role_names
                },
                changed_by=added_by,
                ip_address=request.remote_addr if request else None,
                user_agent=request.user_agent.string if request and request.user_agent else None,
                extra_data={
                    "added_by": added_by,
                    "role_names": role_names
                }
            )
        except Exception as e:
            import logging
            logging.error(f"Failed to audit organization member addition: {e}")

    @staticmethod
    def audit_org_member_removed(org_id: int, user_id: int, removed_by: int, reason: str = None):
        """Audit organization member removal"""
        from app.audit.comprehensive_audit import AuditService
        from flask import request

        try:
            AuditService.data_change(
                entity_type="organisation_member",
                entity_id=f"{org_id}-{user_id}",
                operation="remove",
                old_value={"organisation_id": org_id, "user_id": user_id},
                new_value=None,
                changed_by=removed_by,
                ip_address=request.remote_addr if request else None,
                user_agent=request.user_agent.string if request and request.user_agent else None,
                extra_data={
                    "removed_by": removed_by,
                    "reason": reason
                }
            )
        except Exception as e:
            import logging
            logging.error(f"Failed to audit organization member removal: {e}")

    @staticmethod
    def audit_org_role_assigned(org_id: int, user_id: int, role_name: str, assigned_by: int):
        """Audit organization role assignment"""
        from app.audit.comprehensive_audit import AuditService
        from flask import request

        try:
            AuditService.data_change(
                entity_type="organisation_role",
                entity_id=f"{org_id}-{user_id}-{role_name}",
                operation="assign",
                old_value=None,
                new_value={
                    "organisation_id": org_id,
                    "user_id": user_id,
                    "role_name": role_name
                },
                changed_by=assigned_by,
                ip_address=request.remote_addr if request else None,
                user_agent=request.user_agent.string if request and request.user_agent else None,
                extra_data={
                    "assigned_by": assigned_by
                }
            )
        except Exception as e:
            import logging
            logging.error(f"Failed to audit organization role assignment: {e}")

    @staticmethod
    def audit_org_role_revoked(org_id: int, user_id: int, role_name: str, revoked_by: int, reason: str = None):
        """Audit organization role revocation"""
        from app.audit.comprehensive_audit import AuditService
        from flask import request

        try:
            AuditService.data_change(
                entity_type="organisation_role",
                entity_id=f"{org_id}-{user_id}-{role_name}",
                operation="revoke",
                old_value={"organisation_id": org_id, "user_id": user_id, "role_name": role_name},
                new_value=None,
                changed_by=revoked_by,
                ip_address=request.remote_addr if request else None,
                user_agent=request.user_agent.string if request and request.user_agent else None,
                extra_data={
                    "revoked_by": revoked_by,
                    "reason": reason
                }
            )
        except Exception as e:
            import logging
            logging.error(f"Failed to audit organization role revocation: {e}")

    def __repr__(self):
        return (
            f"<User public_id={self.public_id} "
            f"username={self.username}>"
        )

    # ---------------------------
    # Admin Impersonation Audit
    # ---------------------------
    @staticmethod
    def audit_admin_impersonation_start(admin_id: int, target_user_id: int, reason: str = None):
        """Audit when admin starts impersonating another user"""
        from app.audit.comprehensive_audit import AuditService
        from flask import request

        try:
            AuditService.security(
                event_type="admin_impersonation_start",
                severity="WARNING",
                description=f"Admin {admin_id} started impersonating user {target_user_id}",
                user_id=admin_id,
                ip_address=request.remote_addr if request else None,
                user_agent=request.user_agent.string if request and request.user_agent else None,
                extra_data={
                    "target_user_id": target_user_id,
                    "reason": reason,
                    "impersonation_started_at": datetime.now(timezone.utc).isoformat()
                }
            )
        except Exception as e:
            import logging
            logging.error(f"Failed to audit admin impersonation start: {e}")

    @staticmethod
    def audit_admin_impersonation_end(admin_id: int, target_user_id: int, duration_seconds: float):
        """Audit when admin stops impersonating another user"""
        from app.audit.comprehensive_audit import AuditService
        from flask import request

        try:
            AuditService.security(
                event_type="admin_impersonation_end",
                severity="INFO",
                description=f"Admin {admin_id} stopped impersonating user {target_user_id}",
                user_id=admin_id,
                ip_address=request.remote_addr if request else None,
                user_agent=request.user_agent.string if request and request.user_agent else None,
                extra_data={
                    "target_user_id": target_user_id,
                    "duration_seconds": duration_seconds,
                    "impersonation_ended_at": datetime.now(timezone.utc).isoformat()
                }
            )
        except Exception as e:
            import logging
            logging.error(f"Failed to audit admin impersonation end: {e}")

    # ---------------------------
    # MFA Audit helpers
    # ---------------------------
    def enable_mfa(self, mfa_type: str, enabled_by_user_id: int = None):
        """Enable MFA with audit logging"""
        from app.audit.comprehensive_audit import AuditService
        from flask import request

        old_mfa_enabled = self.mfa_enabled
        self.mfa_enabled = True

        # Log MFA enablement
        try:
            AuditService.data_change(
                entity_type="user",
                entity_id=self.id,
                operation="mfa_enabled",
                old_value={"mfa_enabled": old_mfa_enabled},
                new_value={"mfa_enabled": True, "mfa_type": mfa_type},
                changed_by=enabled_by_user_id or self.id,
                ip_address=request.remote_addr if request else None,
                user_agent=request.user_agent.string if request and request.user_agent else None,
                extra_data={
                    "mfa_type": mfa_type,
                    "enabled_by_self": enabled_by_user_id is None or enabled_by_user_id == self.id
                }
            )
        except Exception as e:
            import logging
            logging.error(f"Failed to audit MFA enablement: {e}")
        # Invalidate user cache after MFA change
        try:
            from app.extensions import cache
            cache.delete(f"user:{self.public_id}")
        except Exception:
            pass

    def disable_mfa(self, disabled_by_user_id: int = None, reason: str = None):
        """Disable MFA with audit logging"""
        from app.audit.comprehensive_audit import AuditService
        from flask import request

        old_mfa_enabled = self.mfa_enabled
        self.mfa_enabled = False

        # Log MFA disablement
        try:
            AuditService.data_change(
                entity_type="user",
                entity_id=self.id,
                operation="mfa_disabled",
                old_value={"mfa_enabled": old_mfa_enabled},
                new_value={"mfa_enabled": False},
                changed_by=disabled_by_user_id or self.id,
                ip_address=request.remote_addr if request else None,
                user_agent=request.user_agent.string if request and request.user_agent else None,
                extra_data={
                    "reason": reason,
                    "disabled_by_self": disabled_by_user_id is None or disabled_by_user_id == self.id
                }
            )
        except Exception as e:
            import logging
            logging.error(f"Failed to audit MFA disablement: {e}")
        # Invalidate user cache after MFA change
        try:
            from app.extensions import cache
            cache.delete(f"user:{self.public_id}")
        except Exception:
            pass

    # ---------------------------
    # Tenure-based Protection Methods
    # ---------------------------
    def can_be_deleted_by_user(self, acting_user) -> tuple[bool, str]:
        """
        Check if this user can be deleted by the acting user based on tenure and protection rules.
        
        Returns:
            (can_delete, reason)
        """
        from datetime import datetime, timezone, timedelta
        from app.auth.helpers import is_owner, is_system_admin
        
        # Check protected account status
        if self.is_protected:
            if self.can_be_deleted_by == "owner_only" and not is_owner(acting_user):
                return False, "Protected account - only owner can delete"
            elif self.can_be_deleted_by == "secops_approval" and not is_owner(acting_user):
                return False, "Protected account - requires security operations approval"
        
        # Check tenure-based protections
        if self.created_at:
            account_age = datetime.now(timezone.utc) - self.created_at
            if account_age < timedelta(days=7):
                return False, "Account too new (less than 7 days old)"
        
        # Check admin tenure protection
        if self.has_global_role("admin", "super_admin"):
            # Get the role assignment date (this would need to be tracked in UserRole model)
            # For now, use account creation date as proxy
            if self.created_at:
                admin_tenure = datetime.now(timezone.utc) - self.created_at
                if admin_tenure > timedelta(days=30):
                    if not is_owner(acting_user):
                        return False, "Admin tenure protection (30+ days) - requires owner approval"
        
        # Self-deletion protection
        if acting_user and acting_user.id == self.id:
            return False, "Cannot delete your own account"
        
        return True, "Deletion allowed"

    def can_be_suspended_by_user(self, acting_user) -> tuple[bool, str]:
        """
        Check if this user can be suspended by the acting user.
        
        Returns:
            (can_suspend, reason)
        """
        from app.auth.helpers import is_owner, is_system_admin, has_global_role
        
        # Protected accounts cannot be suspended by non-owners
        if self.is_protected and not is_owner(acting_user):
            return False, "Protected account - only owner can suspend"
        
        # Users cannot suspend themselves
        if acting_user and acting_user.id == self.id:
            return False, "Cannot suspend your own account"
        
        # Only owner can suspend other admins/super_admins
        if has_global_role(self, "admin", "super_admin") and not is_owner(acting_user):
            return False, "Only owner can suspend admin-level accounts"
        
        return True, "Suspension allowed"

    def requires_approval_for_deletion(self) -> bool:
        """Check if account requires approval for deletion based on tenure/role."""
        from datetime import datetime, timezone, timedelta
        
        # New accounts (< 7 days) require approval
        if self.created_at:
            account_age = datetime.now(timezone.utc) - self.created_at
            if account_age < timedelta(days=7):
                return True
        
        # Long-tenured admins (> 30 days) require approval
        if self.has_global_role("admin", "super_admin") and self.created_at:
            admin_tenure = datetime.now(timezone.utc) - self.created_at
            if admin_tenure > timedelta(days=30):
                return True
        
        # Protected accounts always require approval
        if self.is_protected:
            return True
        
        return False

    # ---------------------------
    # Validators
    # ---------------------------
    @validates("email")
    def validate_email(self, key, email):
        if email and not isinstance(email, str):
            raise ValueError("Email must be a string")

        # Canonicalise through the shared normaliser so Gmail dot/plus aliases
        # can never create duplicate accounts, and the stored value always
        # satisfies the ck_users_email_format constraint.
        if email:
            try:
                from app.auth.email_validation import normalize_email
                new_email = normalize_email(email)
            except Exception:
                new_email = email.strip().lower()
        else:
            new_email = email

        # Audit email change if it's different
        if hasattr(self, 'email') and self.email and new_email != self.email:
            from app.audit.comprehensive_audit import AuditService
            from flask import request

            try:
                AuditService.data_change(
                    entity_type="user",
                    entity_id=self.id,
                    operation="email_change",
                    old_value={"email": self.email},
                    new_value={"email": new_email},
                    changed_by=self.id,
                    ip_address=request.remote_addr if request else None,
                    user_agent=request.user_agent.string if request and request.user_agent else None,
                    extra_data={"email_changed": True}
                )
            except Exception as e:
                import logging
                logging.error(f"Failed to audit email change: {e}")
            # Invalidate user cache after email change
            try:
                from app.extensions import cache
                cache.delete(f"user:{self.public_id}")
            except Exception:
                pass

        return new_email

    @validates("phone")
    def validate_phone(self, key, phone):
        if phone and not isinstance(phone, str):
            raise ValueError("Phone must be a string")

        new_phone = phone.strip().replace(" ", "") if phone else phone

        # Audit phone change if it's different
        if hasattr(self, 'phone') and self.phone and new_phone != self.phone:
            from app.audit.comprehensive_audit import AuditService
            from flask import request

            try:
                AuditService.data_change(
                    entity_type="user",
                    entity_id=self.id,
                    operation="phone_change",
                    old_value={"phone": self.phone},
                    new_value={"phone": new_phone},
                    changed_by=self.id,
                    ip_address=request.remote_addr if request else None,
                    user_agent=request.user_agent.string if request and request.user_agent else None,
                    extra_data={"phone_changed": True}
                )
            except Exception as e:
                import logging
                logging.error(f"Failed to audit phone change: {e}")
            # Invalidate user cache after phone change
            try:
                from app.extensions import cache
                cache.delete(f"user:{self.public_id}")
            except Exception:
                pass

        return new_phone


# ---------------------------
# Duplicate Check (pre-DB)
# ---------------------------
def check_user_duplicates(connection, target, is_update=False):
    """
    Pre-flight uniqueness check before insert/update.

    The DB UniqueConstraints are the final safety net (and handle race conditions).
    This function catches duplicates early to give friendlier error messages.

    For updates: excludes the current record's own id so a user can save
    without changing their email/phone and not trigger a false positive.
    """
    users_table = User.__table__

    def verify(column, value, label):
        if not value:
            return
        query = select(users_table.c.id).where(column == value)
        if is_update and target.id:
            # Exclude the current record - don't flag a user's own existing values
            query = query.where(users_table.c.id != target.id)
        result = connection.execute(query).first()
        if result:
            raise ValueError(f"Duplicate {label} found: {value}")

    verify(users_table.c.email,     target.email,     "email")
    verify(users_table.c.username,  target.username,  "username")
    verify(users_table.c.phone,     target.phone,     "phone")
    verify(users_table.c.public_id, target.public_id, "public_id")


@event.listens_for(User, "before_insert")
def user_before_insert(mapper, connection, target):
    if not target.public_id:
        target.public_id = str(uuid_lib.uuid4())
    check_user_duplicates(connection, target, is_update=False)


@event.listens_for(User, "after_insert")
def user_after_insert_audit_password_change(mapper, connection, target):
    """
    After a new User row is inserted, emit the password‑change audit
    (if ``set_password`` was called before the INSERT).
    """
    pending = getattr(target, "_pending_password_audit", None)
    if not pending:
        return

    # Perform the audit now that ``target.id`` (the internal PK) is available.
    from app.audit.comprehensive_audit import AuditService, DataChangeLog
    from flask import request

    try:
        AuditService.data_change(
            entity_type="user",
            entity_id=target.id,
            operation="password_change",
            old_value={"password_changed_at": str(target.password_changed_at)},
            new_value={"password_changed_at": str(datetime.now(timezone.utc))},
            changed_by=pending.get("changed_by_user_id") or target.id,
            ip_address=request.remote_addr if request else None,
            user_agent=request.user_agent.string if request and request.user_agent else None,
            extra_data={
                "password_changed": True,
                "changed_by_self": pending.get("changed_by_user_id") is None
                or pending.get("changed_by_user_id") == target.id,
            },
        )
    except Exception as e:
        import logging
        logging.error(f"Failed to audit password change (after insert): {e}")
    finally:
        # Clean up the temporary attribute so it does not leak to later sessions.
        if hasattr(target, "_pending_password_audit"):
            delattr(target, "_pending_password_audit")


@event.listens_for(User, "before_update")
def user_before_update(mapper, connection, target):
    check_user_duplicates(connection, target, is_update=True)


# --------------------------------------
# UserRole
# --------------------------------------
class UserRole(ProtectedModel):
    __tablename__ = "user_roles"

    user_id = Column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True
    )
    role_id = Column(
        BigInteger, ForeignKey("roles.id", ondelete="CASCADE"),
        nullable=False, index=True
    )
    assigned_by = Column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, index=True
    )
    assigned_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    user = relationship(
        "User", foreign_keys=[user_id], back_populates="roles", lazy="joined"
    )
    assigned_by_user = relationship("User", foreign_keys=[assigned_by], lazy="joined")
    role = relationship("Role", foreign_keys=[role_id], back_populates="user_roles", lazy="joined")

    __table_args__ = (
        UniqueConstraint("user_id", "role_id", name="uq_user_role"),
    )

    def __repr__(self):
        return f"<UserRole>"


# --------------------------------------
# MFASecret
# --------------------------------------
class MFASecret(ProtectedModel):
    __tablename__ = "mfa_secrets"

    user_id = Column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True
    )
    mfa_type = Column(String(32), nullable=False, index=True)
    secret = Column(String(1024), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False, index=True)
    
    # Enhanced MFA fields
    backup_codes = Column(Text, nullable=True)  # Encrypted JSON backup codes
    device_name = Column(String(100), nullable=True)
    last_used = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    user = relationship("User", back_populates="mfa_secrets", lazy="joined")

    TOTP_ENCRYPTED_PREFIX = "enc:v1:"

    def set_totp_secret(self, plaintext_secret: str) -> None:
        """Encrypt a TOTP secret at rest using the application Fernet key."""
        if not isinstance(plaintext_secret, str) or not plaintext_secret.strip():
            raise ValueError("A non-empty TOTP secret is required")
        from app.utils.security import _get_fernet

        token = _get_fernet().encrypt(plaintext_secret.strip().encode("utf-8")).decode("ascii")
        self.secret = self.TOTP_ENCRYPTED_PREFIX + token

    def get_totp_secret(self) -> str:
        """Read an encrypted TOTP secret, or return a legacy plaintext value.

        Legacy values remain readable for backwards compatibility. They are
        encrypted and written back only after a valid TOTP code is presented.
        Invalid ciphertext fails closed; it is never treated as plaintext.
        """
        stored = self.secret or ""
        if not stored.startswith(self.TOTP_ENCRYPTED_PREFIX):
            if not stored:
                raise ValueError("TOTP secret is empty")
            return stored

        from app.utils.security import _get_fernet
        try:
            token = stored[len(self.TOTP_ENCRYPTED_PREFIX):]
            return _get_fernet().decrypt(token.encode("ascii")).decode("utf-8")
        except Exception as exc:
            raise ValueError("TOTP secret could not be decrypted with the configured encryption key") from exc

    @property
    def totp_secret_is_encrypted(self) -> bool:
        return bool(
            self.secret and self.secret.startswith(self.TOTP_ENCRYPTED_PREFIX)
        )

    __table_args__ = (
        UniqueConstraint("user_id", "mfa_type", name="uq_mfa_user_type"),
    )
    
    def generate_backup_codes(self, count: int = 10) -> List[str]:
        """Generate backup codes."""
        import secrets
        return [secrets.token_hex(4).upper() for _ in range(count)]
    
    def store_backup_codes(self, backup_codes: List[str]):
        """Store encrypted backup codes."""
        from app.utils.security import _get_fernet
        encrypted_codes = _get_fernet().encrypt(json.dumps(backup_codes).encode()).decode()
        self.backup_codes = encrypted_codes
    
    def get_backup_codes(self) -> List[str]:
        """Get decrypted backup codes."""
        if not self.backup_codes:
            return []
        
        from app.utils.security import _get_fernet
        try:
            decrypted = _get_fernet().decrypt(self.backup_codes.encode()).decode()
            return json.loads(decrypted)  # Convert string back to list
        except Exception:
            return []
    
    def verify_backup_code(self, code: str) -> bool:
        """Verify and consume backup code."""
        backup_codes = self.get_backup_codes()
        if code in backup_codes:
            backup_codes.remove(code)
            self.store_backup_codes(backup_codes)
            self.last_used = datetime.now(timezone.utc)
            return True
        return False

    @validates("mfa_type")
    def validate_type(self, key, value):
        allowed = ("totp", "sms", "webauthn")
        if value not in allowed:
            raise ValueError(f"mfa_type must be one of {allowed}")
        return value

    def __repr__(self):
        return f"<MFASecret type={self.mfa_type}>"


# --------------------------------------
# Session
# --------------------------------------
class Session(ProtectedModel):
    __tablename__ = "sessions"

    session_id = Column(String(128), unique=True, nullable=False, index=True, info={"id_kind": IDKind.EXTERNAL_STRING_ID})
    user_id = Column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True
    )
    device_id = Column(String(128), index=True, info={"id_kind": IDKind.EXTERNAL_STRING_ID})
    ip = Column(String(64), index=True)
    user_agent = Column(String(512))
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True, index=True)
    revoked_reason = Column(String(255))

    user = relationship("User", back_populates="sessions", lazy="joined")

    def __repr__(self):
        return f"<Session session_id={self.session_id}>"


# --------------------------------------
# APIKey
# --------------------------------------
class APIKey(ProtectedModel):
    __tablename__ = "api_keys"

    key_id = Column(String(64), nullable=False, index=True, info={"id_kind": IDKind.EXTERNAL_STRING_ID})
    key_hash = Column(String(512), nullable=False)
    owner_type = Column(String(32), nullable=False)
    owner_id = Column(BigInteger, nullable=False)
    scopes = Column(JSON, nullable=False, default=dict)
    revoked_at = Column(DateTime(timezone=True), nullable=True, index=True)

    __table_args__ = (
        UniqueConstraint("key_id", "owner_type", name="uq_apikey_keyid_ownertype"),
        Index("ix_apikey_owner_type_owner_id", "owner_type", "owner_id"),
    )

    def __repr__(self):
        return f"<APIKey key_id={self.key_id} owner_type={self.owner_type}>"

    @classmethod
    def create_with_audit(cls, key_id: str, key_hash: str, owner_type: str, owner_id: int,
                         scopes: dict, created_by: int = None):
        """Create API key with audit logging"""
        from app.audit.comprehensive_audit import AuditService
        from flask import request

        api_key = cls(
            key_id=key_id,
            key_hash=key_hash,
            owner_type=owner_type,
            owner_id=owner_id,
            scopes=scopes
        )

        # Log API key creation
        try:
            AuditService.data_change(
                entity_type="api_key",
                entity_id=key_id,
                operation="create",
                old_value=None,
                new_value={
                    "owner_type": owner_type,
                    "owner_id": owner_id,
                    "scopes": scopes
                },
                changed_by=created_by or owner_id,
                ip_address=request.remote_addr if request else None,
                user_agent=request.user_agent.string if request and request.user_agent else None,
                extra_data={
                    "key_id": key_id,
                    "created_by_self": created_by is None or created_by == owner_id
                }
            )
        except Exception as e:
            import logging
            logging.error(f"Failed to audit API key creation: {e}")

        return api_key

    def revoke_with_audit(self, revoked_by: int = None, reason: str = None):
        """Revoke API key with audit logging"""
        from app.audit.comprehensive_audit import AuditService
        from flask import request

        old_revoked_at = self.revoked_at
        self.revoked_at = datetime.now(timezone.utc)

        # Log API key revocation
        try:
            AuditService.data_change(
                entity_type="api_key",
                entity_id=self.key_id,
                operation="revoke",
                old_value={"revoked_at": old_revoked_at},
                new_value={"revoked_at": self.revoked_at.isoformat()},
                changed_by=revoked_by or self.owner_id,
                ip_address=request.remote_addr if request else None,
                user_agent=request.user_agent.string if request and request.user_agent else None,
                extra_data={
                    "reason": reason,
                    "owner_type": self.owner_type,
                    "owner_id": self.owner_id,
                    "revoked_by_self": revoked_by is None or revoked_by == self.owner_id
                }
            )
        except Exception as e:
            import logging
            logging.error(f"Failed to audit API key revocation: {e}")

