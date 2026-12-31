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
    idempotency_key = context.get("_driver_review_idempotency_key")
    if not idempotency_key:
        raise ValueError("Driver review notification is missing its logical idempotency key")

    # Resolve external delivery channels at send time and include only explicit
    # opt-ins. In-app remains mandatory and is backed by the committed inbox row.
    channels = ["in_app"]
    try:
        from app.notifications.preferences import PreferenceService

        notification_type = getattr(notification.type, "value", notification.type)
        enabled_channels = set(
            PreferenceService.get_enabled_channels(
                int(notification.user_id), str(notification_type)
            )
        )
        channels.extend(
            channel
            for channel in ("email", "push")
            if channel in enabled_channels
        )
    except Exception:
        logger.exception(
            "Could not resolve optional driver-review delivery preferences"
        )
    context["_driver_review_delivery_channels"] = channels
    notification.context = context

    # The inbox row itself is the in-app delivery. It was committed atomically
    # with the review decision, so do not route an in-app-only notice through
    # the external-channel preference gate (which may be opted out).
    if channels == ["in_app"]:
        if notification.status not in {
            NotificationStatus.DELIVERED,
            NotificationStatus.READ,
        }:
            notification.mark_delivered()
            db.session.commit()
        return notification

    # Let NotificationService find the pre-created transactional inbox row by
    # its recipient-scoped digest. This also lets it skip channels already
    # confirmed by a previous attempt, rather than sending duplicates.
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
        idempotency_key=idempotency_key,
    )
    if result is None or result.status == NotificationStatus.FAILED:
        raise RuntimeError(
            f"Driver review notification {notification_id} remains undelivered"
        )

    # A partially delivered row is retryable. NotificationService logs one
    # result per channel; retry attempts skip successful channels and retry
    # only channels whose latest attempt failed.
    from app.notifications.models import NotificationLog
    latest_by_channel = {}
    for log_row in (
        NotificationLog.query
        .filter_by(notification_id=notification.id)
        .order_by(NotificationLog.id.desc())
        .all()
    ):
        latest_by_channel.setdefault(log_row.channel, log_row.status)
    failed_channels = [
        channel for channel, status in latest_by_channel.items()
        if channel in channels and status != "success"
    ]
    if failed_channels:
        raise RuntimeError(
            "Driver review notification channels still failing: "
            + ", ".join(sorted(failed_channels))
        )
    return result
