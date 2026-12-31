"""
AFCON360 Notification Delivery Functions

Plain, context-free delivery functions for notification fan-outs that must not
run on the request thread. Each function re-fetches its domain record by the
internal id — an ORM instance bound to the originating request's session must
never be handed to another thread — and then delegates to NotificationService.

Consumed by:
  * app/notifications/dispatch.py  (background-thread fallback)
  * app/notifications/tasks.py     (Celery tasks)
"""

import logging

logger = logging.getLogger(__name__)


def deliver_kyc_submitted(user_id, kyc_record_id, idempotency_key=None):
    """Notify the submitter and the review team that a KYC submission arrived."""
    from app.extensions import db
    from app.kyc.models import KycRecord
    from app.notifications.services import NotificationService

    record = db.session.get(KycRecord, kyc_record_id) if kyc_record_id else None
    NotificationService.notify_kyc_submitted(
        user_id=user_id,
        kyc_record=record,
        idempotency_key=(
            idempotency_key or f"kyc-submitted:{kyc_record_id}"
        ),
    )


def deliver_kyc_approved(user_id, kyc_record_id, idempotency_key=None):
    """Notify the submitter and the review team that a KYC submission passed."""
    from app.extensions import db
    from app.kyc.models import KycRecord
    from app.notifications.services import NotificationService

    record = db.session.get(KycRecord, kyc_record_id) if kyc_record_id else None
    NotificationService.notify_kyc_approved(
        user_id=user_id,
        kyc_record=record,
        idempotency_key=(
            idempotency_key or f"kyc-approved:{kyc_record_id}"
        ),
    )


def deliver_driver_review_notification(notification_id):
    """Deliver a committed driver-review inbox row and opted-in external channels."""
    from app.extensions import db
    from app.notifications.models import Notification, NotificationStatus
    from app.notifications.services import NotificationService

    notification = db.session.get(Notification, int(notification_id))
    if notification is None:
        raise LookupError(f"Driver review notification {notification_id} not found")
    if notification.module != "transport":
        raise ValueError("Driver review notification must belong to Transport")

    context = dict(notification.context or {})
    channels = context.pop(
        "_driver_review_delivery_channels",
        ["in_app"],
    )
    if not isinstance(channels, list) or not channels:
        channels = ["in_app"]

    result = NotificationService.send(
        user_id=notification.user_id,
        notification_type=notification.type,
        title=notification.subject or "Transport driver review update",
        message=notification.body,
        data=context,
        channels=channels,
        link=notification.link,
        priority=notification.priority or "normal",
        module=notification.module,
        existing_notification=notification,
    )
    if result is None or result.status == NotificationStatus.FAILED:
        raise RuntimeError(
            f"Driver review notification {notification_id} remains undelivered"
        )
    return result
