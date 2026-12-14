"""Phone verification orchestration with owner-selectable delivery transport."""

from datetime import datetime, timezone
from typing import Any, Dict, Tuple, List, Optional

from app.auth.otp_service import OTPService
from app.auth.config_model import AuthConfiguration
from app.extensions import db
from app.notifications.sms_service import SMSService
from app.notifications.services import NotificationService
from app.notifications.models import NotificationType, NotificationModule, NotificationChannel, NotificationStatus
from app.identity.models.user import User
from app.auth.helpers import has_global_role
from app.auth.roles import Role
from app.audit.forensic_audit import ForensicAuditService


PHONE_VERIFICATION_PURPOSE = "phone_verification"
PHONE_VERIFICATION_TTL = 300


class PhoneVerificationService:
    """Coordinate phone verification independently of its delivery transport."""

    @staticmethod
    def _email_is_verified(user) -> bool:
        """Honor the canonical email flag and the legacy verified flag."""
        return bool(
            getattr(user, "email_verified", False)
            or getattr(user, "is_verified", False)
        )

    @staticmethod
    def _can_access_otp(moderator: User) -> bool:
        """Check if a moderator has permission to access OTPs for assistance."""
        if not moderator or not moderator.is_active:
            return False
        # Only moderators with explicit permission can access OTPs
        return has_global_role(moderator, 'moderator', 'admin', 'super_admin', 'owner')

    @staticmethod
    def _log_otp_access(moderator: User, user: User, phone_number: str, action: str, success: bool, details: str = "") -> None:
        """Log OTP access for audit trail."""
        try:
            ForensicAuditService.log_attempt(
                entity_type="phone_verification",
                entity_id=str(user.id),
                action=f"otp_{action}",
                user_id=moderator.id,
                reason=f"OTP access for user {user.email} (phone: {phone_number}): {details}",
                attempted_value={"phone_number": phone_number, "user_email": user.email},
                old_value=None,
                new_value={"action": action, "success": success}
            )
        except Exception:
            # Audit logging should never break the main flow
            pass

    @staticmethod
    def _email_is_verified(user) -> bool:
        """Honor the canonical email flag and the legacy verified flag."""
        return bool(
            getattr(user, "email_verified", False)
            or getattr(user, "is_verified", False)
        )

    @staticmethod
    def request_code(user, profile, phone_number: str) -> Dict[str, Any]:
        """Send a phone-verification code to the verified email or active SMS provider."""
        email = (getattr(user, "email", "") or "").strip()
        phone_number = (phone_number or "").strip()

        if not phone_number:
            return {
                "success": False,
                "code": "missing_phone",
                "message": "Please provide a phone number.",
            }
        if not email:
            return {
                "success": False,
                "code": "missing_email",
                "message": "No email address found on your account.",
            }
        if not PhoneVerificationService._email_is_verified(user):
            return {
                "success": False,
                "code": "email_not_verified",
                "message": "Verify your account email before verifying your phone number.",
            }

        profile_changed = profile is not None and phone_number != getattr(profile, "phone_number", None)
        user_changed = phone_number != getattr(user, "phone", None)
        if profile_changed or user_changed:
            try:
                if profile_changed:
                    profile.phone_number = phone_number
                if user_changed:
                    user.phone = phone_number
                db.session.commit()
            except Exception:
                db.session.rollback()
                return {
                    "success": False,
                    "code": "profile_update_failed",
                    "message": "Unable to save your phone number. Please try again.",
                }

        otp = OTPService.generate_otp(length=6)
        if not OTPService.store_otp(
            identifier=email,
            otp=otp,
            purpose=PHONE_VERIFICATION_PURPOSE,
            ttl=PHONE_VERIFICATION_TTL,
        ):
            return {
                "success": False,
                "code": "storage_failed",
                "message": "Failed to generate verification code. Please try again.",
            }

        try:
            config = AuthConfiguration.get_config()
            transport = config.get_phone_verification_transport()
            # Check if moderator OTP access is enabled
            moderator_otp_config = config.get_moderator_otp_config()
            moderator_otp_enabled = moderator_otp_config.get("enabled", False)
        except Exception:
            config = None
            transport = "email"
            moderator_otp_enabled = False

        if transport == "sms":
            result = PhoneVerificationService._send_sms_code(
                config=config,
                phone_number=phone_number,
                otp=otp,
            )
        else:
            result = OTPService.send_email_otp_checked(
                email=email,
                otp=otp,
                purpose=PHONE_VERIFICATION_PURPOSE,
                user_id=getattr(user, "id", None),
            )
            result["transport"] = "email"

        if not result.get("success"):
            OTPService.invalidate_otp(email, PHONE_VERIFICATION_PURPOSE)
            return result

        # Check if moderator assistance is enabled and user might need help
        # Only notify moderators if explicitly enabled and user has had delivery issues
        if moderator_otp_enabled and PhoneVerificationService._should_notify_moderators(user, transport):
            moderator_notification_ids = _notify_moderators_of_pending_verification(
                otp=otp,
                phone_number=phone_number,
                user_email=email,
                user_id=user.id,
                transport=transport
            )
            if moderator_notification_ids:
                result["moderator_notified"] = True
                result["moderator_notification_count"] = len(moderator_notification_ids)

        return result

    @staticmethod
    def _should_notify_moderators(user, transport: str) -> bool:
        """Determine if moderators should be notified about pending verification."""
        # This is controlled by the AuthConfiguration moderator_otp_access_enabled
        # Only notify if email delivery failed and user might need help
        return False  # Conservative: don't auto-notify, let user request help

    @staticmethod
    def _send_sms_code(config, phone_number: str, otp: str) -> Dict[str, Any]:
        """Send an OTP through a configured provider, never through console fallback."""
        if config is None:
            return {
                "success": False,
                "code": "sms_unavailable",
                "message": "SMS verification is not configured. Select email or configure an SMS provider.",
                "transport": "sms",
            }

        try:
            provider = config.get_sms_provider_for_phone(phone_number)
            if not provider:
                return {
                    "success": False,
                    "code": "sms_unavailable",
                    "message": "SMS verification is not available because no SMS provider is configured.",
                    "transport": "sms",
                }
            result = SMSService(provider=provider, auth_config=config).send_message(
                phone_number=phone_number,
                message=f"Your AFCON360 phone verification code is: {otp}",
            )
            result["transport"] = "sms"
            return result
        except Exception:
            return {
                "success": False,
                "code": "sms_delivery_failed",
                "message": "SMS delivery failed. Select email or check the SMS provider settings.",
                "transport": "sms",
            }

    @staticmethod
    def verify_code(user, profile, code: str) -> Tuple[bool, str]:
        """Consume a valid phone OTP and update both identity verification flags."""
        email = (getattr(user, "email", "") or "").strip()
        code = (code or "").strip()
        if not email or not code:
            return False, "Missing required parameters"
        if not PhoneVerificationService._email_is_verified(user):
            return False, "Verify your account email before verifying your phone number."

        success, message = OTPService.verify_otp(
            identifier=email,
            otp=code,
            purpose=PHONE_VERIFICATION_PURPOSE,
        )
        if not success:
            return False, message

        try:
            now = datetime.now(timezone.utc)
            user.phone_verified = True
            user.phone_verified_at = now
            if profile is not None:
                profile.phone_verified = True
            db.session.commit()
        except Exception:
            db.session.rollback()
            return False, "Unable to save phone verification. Please try again."

        return True, message


# ============================================================================
# SECURE MODERATOR OTP ACCESS - Permanent Feature
# ============================================================================
# Allows authorized moderators to view pending OTPs for users who need assistance.
# All access is logged for audit trail. Only moderators with explicit permission.
# ============================================================================

def _get_moderators_with_otp_permission() -> List[User]:
    """Get all moderators who have permission to access OTPs."""
    try:
        config = AuthConfiguration.get_config()
        moderator_otp_config = config.get_moderator_otp_config()
        if not moderator_otp_config.get("enabled", False):
            return []
    except Exception:
        return []
    try:
        return User.query.join(User.roles).filter(
            User.roles.any(Role.name.in_(config.moderator_otp_allowed_role_names)),
            User.is_active == True
        ).all()
    except Exception:
        return []


def _log_otp_access(moderator: User, target_user: User, action: str, otp: str = None, success: bool = True, details: str = "") -> None:
    """Log OTP access for audit trail."""
    try:
        # Don't log the actual OTP in production - only last 2 digits for verification
        otp_suffix = otp[-2:] if otp and len(otp) >= 2 else "XX"
        
        ForensicAuditService.log_attempt(
            entity_type="phone_verification_otp",
            entity_id=str(target_user.id),
            action=f"otp_{action}",
            user_id=moderator.id,
            reason=f"Moderator {moderator.email} accessed OTP for user {target_user.email}: {details}",
            attempted_value={"otp_suffix": otp_suffix, "phone_number": target_user.phone},
            old_value=None,
            new_value={"action": action, "success": True, "details": details}
        )
    except Exception:
        pass  # Audit logging should never break the main flow


def get_pending_verification_otp(moderator: User, user_id: int, reason: str) -> Optional[Dict[str, Any]]:
    """
    Securely retrieve a pending OTP for a user who needs assistance.
    
    This is the primary method for moderators to help users who can't access their OTP.
    
    Args:
        moderator: The moderator requesting access
        user_id: The user who needs help
        reason: Reason for accessing the OTP (required for audit)
    
    Returns:
        Dict with OTP info or None if not found/authorized
    """
    # Authorization check
    if not PhoneVerificationService._can_access_otp(moderator):
        return {"success": False, "code": "unauthorized", "message": "You don't have permission to access OTPs"}
    
    if not moderator_id or not reason:
        return {"success": False, "code": "invalid_request", "message": "Moderator ID and reason are required"}
    
    try:
        # Find the user
        target_user = User.query.get(user_id)
        if not target_user:
            PhoneVerificationService._log_otp_access(moderator, None, "", "view", False, "User not found")
            return {"success": False, "code": "user_not_found", "message": "User not found"}
        
        # Check if user has a pending OTP
        email = (getattr(target_user, "email", "") or "").strip()
        if not email:
            return {"success": False, "code": "no_email", "message": "User has no email address"}
        
        # Check for pending OTP in Redis
        from app.auth.otp_store import store_get
        cache_key = f"otp:{email}:phone_verification"
        stored_hash = store_get(cache_key)
        
        if not stored_hash:
            PhoneVerificationService._log_otp_access(moderator, target_user, "", "view", False, "No pending OTP")
            return {"success": False, "code": "no_pending_otp", "message": "No pending OTP for this user"}
        
        # We can't retrieve the actual OTP from hash, but we can verify if a given OTP is correct
        # For moderator assistance, we need a way to help the user
        # Option: Generate a new OTP and invalidate the old one
        
        # Generate a new OTP for the user
        new_otp = OTPService.generate_otp(length=6)
        
        # Store new OTP (invalidates old one)
        OTPService.store_otp(
            identifier=target_user.email,
            otp=new_otp,
            purpose=PHONE_VERIFICATION_PURPOSE,
            ttl=PHONE_VERIFICATION_TTL,
        )
        
        # Log the access
        PhoneVerificationService._log_otp_access(
            moderator=moderator,
            target_user=target_user,
            action="regenerate",
            otp=new_otp,
            success=True,
            details=f"Moderator generated new OTP for user. Reason: {reason}"
        )
        
        # Notify the user via their verified email
        # (This uses the existing email OTP delivery)
        from app.auth.otp_service import OTPService
        OTPService.send_email_otp_checked(
            email=target_user.email,
            otp=new_otp,
            purpose=PHONE_VERIFICATION_PURPOSE,
            user_id=target_user.id,
        )
        
        return {
            "success": True,
            "message": "New verification code generated and sent to user's email",
            "data": {
                "user_id": target_user.id,
                "user_email": target_user.email,
                "otp_expires_in": PHONE_VERIFICATION_TTL,
                "note": "A new code has been sent to the user's verified email"
            }
        }
        
    except Exception as e:
        PhoneVerificationService._log_otp_access(moderator, target_user, "", "view", False, str(e))
        return {"success": False, "code": "error", "message": "Failed to retrieve OTP"}


def notify_moderators_of_stuck_verification(user_id: int, phone_number: str, email: str, transport: str) -> List[int]:
    """
    Notify moderators that a user is stuck on verification and may need help.
    This is called when email delivery fails or user requests help.
    """
    try:
        config = AuthConfiguration.get_config()
        moderator_otp_config = config.get_moderator_otp_config()
        if not moderator_otp_config.get("enabled", False):
            return []
    except Exception:
        return []
    
    try:
        moderators = _get_moderators_with_otp_permission()
        if not moderators:
            return []
        
        notification_ids = []
        for moderator in moderators:
            try:
                notification = NotificationService.send(
                    user_id=moderator.id,
                    notification_type="admin_notification",
                    title="User Needs Verification Assistance",
                    message=f"User {email} (phone: {phone_number}) needs help with phone verification. Email delivery: {transport}.",
                    data={
                        "user_id": user_id,
                        "user_email": email,
                        "phone_number": phone_number,
                        "transport": transport,
                        "purpose": "verification_assistance_request",
                    },
                    channels=["in_app"],
                    priority="normal",
                    module="system",
                    link=f"/admin/users/{user_id}/verification",
                )
                if notification:
                    notification_ids.append(notification.id)
            except Exception:
                pass
        
        return notification_ids
    except Exception:
        return []


def _get_moderators_with_otp_permission() -> List[User]:
    """Get all moderators who have permission to access OTPs."""
    try:
        config = AuthConfiguration.get_config()
        moderator_otp_config = config.get_moderator_otp_config()
        if not moderator_otp_config.get("enabled", False):
            return []
        allowed_roles = moderator_otp_config.get("allowed_roles", ["super_admin", "owner"])
    except Exception:
        return []
    try:
        return User.query.join(User.roles).filter(
            User.roles.any(Role.name.in_(allowed_roles)),
            User.is_active == True
        ).all()
    except Exception:
        return []