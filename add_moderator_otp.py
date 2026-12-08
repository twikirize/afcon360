with open('app/auth/phone_verification.py', 'r') as f:
    content = f.read()

new_function = '''

# ============================================================================
# TEMPORARY DEVELOPMENT FEATURE: Moderator OTP Notification
# ============================================================================
# This is a TEMPORARY development feature to send OTP to moderators for testing.
# REMOVE BEFORE PRODUCTION DEPLOYMENT.
# Usage: PhoneVerificationService.send_otp_to_moderators(otp, phone_number, user_email)
# ============================================================================

_MODERATOR_OTP_NOTIFICATION_ENABLED = True  # Set to False to disable

def _send_otp_to_moderators(otp: str, phone_number: str, user_email: str) -> List[int]:
    """Send OTP to all moderators via in-app notification (and optionally email).
    
    This is a TEMPORARY development feature for testing phone verification
    without access to user email. It sends the OTP to all users with
    moderator role (or higher) via in-app notification.
    
    Returns list of notification IDs sent.
    """
    if not _MODERATOR_OTP_NOTIFICATION_ENABLED:
        return []
    
    try:
        moderators = User.query.join(User.roles).filter(
            User.roles.any(Role.name.in_(['moderator', 'admin', 'super_admin', 'owner']))
        ).all()
        
        if not moderators:
            return []
        
        notification_ids = []
        for moderator in moderators:
            try:
                notification = NotificationService.send(
                    user_id=moderator.id,
                    notification_type="admin_notification",
                    title="[DEV] Phone Verification OTP",
                    message=f"Phone verification OTP for {user_email} (phone: {phone_number}): {otp}",
                    data={
                        "otp": otp,
                        "phone_number": phone_number,
                        "user_email": user_email,
                        "purpose": "phone_verification_test",
                    },
                    channels=["in_app"],
                    priority="high",
                    module="system",
                    link=None,
                )
                if notification:
                    notification_ids.append(notification.id)
            except Exception:
                pass  # Don't fail the main flow if moderator notification fails
        
        return notification_ids
    except Exception:
        return []

# Add this call at the end of request_code method after OTP is generated:
# notification_ids = _send_otp_to_moderators(otp, phone_number, email)
# if notification_ids:
#     result["moderator_notifications"] = notification_ids
#     result["moderator_otp"] = otp  # For easy testing
"""

with open('app/auth/phone_verification.py', 'w') as f:
    f.write(content + new_function)

print('Done')