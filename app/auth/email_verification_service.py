"""
Single Source of Truth for Email Verification.

All code paths MUST use this service to check or set email verification status.
Never access User.email_verified, User.is_verified, or User.email_verified_at directly
for email verification logic.

This eliminates the "already verified / not verified" inconsistency where different
code paths read different fields.
"""

from datetime import datetime, timezone
from flask import current_app
from app.extensions import db
from app.models.base import BaseModel


class EmailVerificationService:
    """
    Canonical service for email verification state.
    
    Rules:
    - Email is verified IFF email_verified_at is not None (the timestamp is the source of truth)
    - email_verified (bool) and is_verified (bool) are derived and kept in sync
    - All writes go through mark_verified() to guarantee consistency
    - All reads go through is_verified() or the property on User
    """
    
    @staticmethod
    def is_verified(user) -> bool:
        """
        Check if user's email is verified.
        
        Single source of truth: email_verified_at timestamp.
        Returns True only if the timestamp exists (never None/False/0).
        """
        if not user:
            return False
        # The timestamp is the canonical source of truth
        return getattr(user, 'email_verified_at', None) is not None
    
    @staticmethod
    def is_verified_property(user) -> bool:
        """
        Property-style access for templates: user.email_is_verified
        Delegates to is_verified() for single source of truth.
        """
        return EmailVerificationService.is_verified(user)
    
    @staticmethod
    def mark_verified(user, commit: bool = True) -> bool:
        """
        Mark user's email as verified, syncing all related fields atomically.
        
        Sets:
        - email_verified_at = now (canonical timestamp)
        - email_verified = True (derived bool)
        - is_verified = True (general verification flag)
        
        Returns True if state changed, False if already verified.
        """
        if not user:
            return False
        
        # Already verified? Idempotent - return False (no change)
        if EmailVerificationService.is_verified(user):
            return False
        
        now = datetime.now(timezone.utc)
        user.email_verified_at = now
        user.email_verified = True
        user.is_verified = True
        
        # Audit log
        try:
            from app.audit.comprehensive_audit import AuditService
            AuditService.data_change(
                entity_type='user',
                entity_id=user.id,
                operation='email_verified',
                old_value={'email_verified_at': None},
                new_value={'email_verified_at': now.isoformat()},
                changed_by=user.id,
                ip_address=None,  # set by caller if needed
            )
        except Exception:
            current_app.logger.warning("Email verification audit log failed", exc_info=True)
        
        if commit:
            db.session.commit()
        
        return True
    
    @staticmethod
    def mark_unverified(user, commit: bool = True) -> bool:
        """
        Mark user's email as unverified (for account deletion, security reset).
        
        Clears:
        - email_verified_at = None (canonical timestamp)
        - email_verified = False (derived bool)
        - is_verified = False (general flag, unless other verifications exist)
        """
        if not user:
            return False
        
        if not EmailVerificationService.is_verified(user):
            return False
        
        user.email_verified_at = None
        user.email_verified = False
        # is_verified might be True for other reasons (phone, KYC), so only
        # set to False if no other verification exists
        if not getattr(user, 'phone_verified_at', None):
            user.is_verified = False
        
        if commit:
            db.session.commit()
        
        return True
    
    @staticmethod
    def get_verification_status(user) -> dict:
        """
        Get complete verification status for display/debugging.
        
        Returns dict with all verification fields and derived state.
        """
        if not user:
            return {
                'email_verified': False,
                'email_verified_at': None,
                'is_verified': False,
                'phone_verified': False,
                'phone_verified_at': None,
            }
        
        return {
            'email_verified': EmailVerificationService.is_verified(user),
            'email_verified_at': getattr(user, 'email_verified_at', None),
            'is_verified': getattr(user, 'is_verified', False),
            'phone_verified': getattr(user, 'phone_verified_at', None) is not None,
            'phone_verified_at': getattr(user, 'phone_verified_at', None),
        }


# ---------------------------------------------------------------------------
# Monkey-patch User model with a clean property (optional, for gradual migration)
# ---------------------------------------------------------------------------

def _patch_user_model():
    """Add email_is_verified property to User model for template access."""
    from app.identity.models.user import User
    
    if not hasattr(User, 'email_is_verified'):
        # Property that uses the single source of truth
        User.email_is_verified = property(EmailVerificationService.is_verified_property)
    
    if not hasattr(User, 'verification_status'):
        User.verification_status = property(EmailVerificationService.get_verification_status)


# Auto-patch on import
_patch_user_model()


# ---------------------------------------------------------------------------
# Decorator for views requiring email verification
# ---------------------------------------------------------------------------

from functools import wraps
from flask import flash, redirect, url_for
from flask_login import current_user


def require_email_verified(f):
    """
    Decorator: require user's email to be verified.
    Uses the single source of truth (EmailVerificationService.is_verified).
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('auth.login', next=request.url))
        
        if not EmailVerificationService.is_verified(current_user):
            flash('Please verify your email address to continue.', 'warning')
            return redirect(url_for('auth.verify_options'))
        
        return f(*args, **kwargs)
    return decorated_function


# ---------------------------------------------------------------------------
# Backward-compat helper for legacy code (use sparingly)
# ---------------------------------------------------------------------------

def legacy_email_verified(user) -> bool:
    """
    Legacy check used by old code paths.
    Delegates to the single source of truth.
    
    @deprecated Use EmailVerificationService.is_verified(user) instead.
    """
    return EmailVerificationService.is_verified(user)