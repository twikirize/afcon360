import logging
from . import BaseChannelHandler

logger = logging.getLogger(__name__)


class PushHandler(BaseChannelHandler):
    channel_name = "push"

    def validate_recipient(self, recipient: dict) -> bool:
        return bool(recipient.get("user_id"))

    def deliver(self, notification, recipient: dict) -> dict:
        user_id = recipient.get("user_id")
        if not user_id or not notification:
            return {"success": False, "error_code": "fcm_recipient_missing"}

        try:
            from app.notifications.fcm import send_user_push_notification
            result = send_user_push_notification(notification, int(user_id))
            if not result.get("success"):
                return {
                    "success": False,
                    "error_code": result.get("error_code") or "fcm_delivery_failed",
                    "response_code": result.get("response_code"),
                    "accepted_count": result.get("accepted_count", 0),
                    "failed_count": result.get("failed_count", 0),
                }
            return {
                "success": True,
                "external_id": result.get("external_id"),
                "response_code": result.get("response_code"),
                "provider_status": "accepted",
                "accepted_count": result.get("accepted_count", 0),
                "failed_count": result.get("failed_count", 0),
            }
        except Exception as exc:
            logger.exception(
                "FCM User push dispatch failed (notification_id=%s, exception_type=%s)",
                getattr(notification, "id", None),
                type(exc).__name__,
            )
            return {"success": False, "error_code": "fcm_dispatch_exception"}
