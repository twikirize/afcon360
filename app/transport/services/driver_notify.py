# app/transport/services/driver_notify.py
"""
Transport driver notification emitter.

One place that turns a review decision or eligibility change into a durable
``Notification`` row (module='transport'). The read path is already in place
(driver dashboard card, bell, inbox page, mobile API); this module is the
write path for everything the review console, the go-live checklist and the
expiry sweep produce.

Design rules:

1. A notification failure must NEVER undo a committed review decision or
   eligibility change. Every public entry point swallows exceptions, logs
   them and returns a dict with ``success=False``. The caller decides
   whether to surface the failure.

2. Transport recipients are ``DriverProfile`` objects; the notification
   system needs ``users.id``. Every emitter resolves ``profile.user_id``
   before calling ``NotificationService.send``. A missing ``user_id`` is
   reported as a failure, not silently swallowed.

3. Eligibility transitions emit only on a flip. ``driver_metadata``
   carries the last-seen ``go_live_notice.ready`` marker; a re-save with
   identical state emits nothing. ``driver_metadata`` must be
   **reassigned, not mutated** (JSON mutation trap: in-place edits to a
   JSONB column are not detected by SQLAlchemy's change tracker, so the
   row is never marked dirty and the marker never persists).

4. Deep links point at the page that explains the event:
   - Decision events -> /transport/driver/go-live-checklist
   - Eligibility events -> /transport/driver/go-live-checklist
   - Expiry events -> /transport/driver/go-live-checklist#licence-update
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from flask import current_app

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Routing table (plan section D).
#
# Each entry is (channels, priority, force_external). ``in_app`` is always
# included; external channels are added only when the event is actionable
# and the user has opted in (the central delivery-zone policy at
# ``app/notifications/services.py:_resolve_delivery_zone`` still gates
# email/sms on UserNotificationPreference). Push is deliberately excluded:
# ``PushHandler.deliver()`` is a stub that logs and returns success without
# sending, so push would record false deliveries.
# ---------------------------------------------------------------------------
_DRIVER_DECISION_CHANNELS: List[str] = ["in_app", "email"]
_DRIVER_DECISION_CHANNELS_IN_APP_ONLY: List[str] = ["in_app"]
_VEHICLE_DECISION_CHANNELS: List[str] = ["in_app", "email"]
_EXPIRY_CHANNELS: List[str] = ["in_app", "email"]

# Map of action verb -> (NotificationType, title, body_template, channels,
# priority, force_external, link). ``body_template`` is a Python format
# string with ``{reason}`` and ``{driver_code}`` placeholders; the
# operator's ``reason`` becomes the body so the driver reads the same text
# the audit trail holds.
_DRIVER_ACTION_ROUTING: Dict[str, Dict[str, Any]] = {
    "approve": {
        "type": "driver_approved",
        "title": "Your driver profile has been approved",
        "body": "The review team approved your driver profile. {reason}",
        "channels": _DRIVER_DECISION_CHANNELS,
        "priority": "high",
        "force_external": True,
        "link": "/transport/driver/go-live-checklist",
    },
    "reject": {
        "type": "driver_rejected",
        "title": "Your driver profile was not approved",
        "body": "The review team could not approve your driver profile. {reason}",
        "channels": _DRIVER_DECISION_CHANNELS,
        "priority": "high",
        "force_external": True,
        "link": "/transport/driver/go-live-checklist",
    },
    "clarify": {
        "type": "driver_clarification_requested",
        "title": "The review team needs more information",
        "body": "The review team has asked for clarification on your profile. {reason}",
        "channels": _DRIVER_DECISION_CHANNELS,
        "priority": "high",
        "force_external": True,
        "link": "/transport/driver/go-live-checklist",
    },
    "suspend": {
        "type": "driver_suspended",
        "title": "Your driver profile has been suspended",
        "body": "The review team suspended your driver profile. {reason}",
        "channels": _DRIVER_DECISION_CHANNELS,
        "priority": "high",
        "force_external": True,
        "link": "/transport/driver/go-live-checklist",
    },
    "reinstate": {
        "type": "driver_reinstated",
        "title": "Your driver profile has been reinstated",
        "body": "The review team reinstated your driver profile. {reason}",
        "channels": _DRIVER_DECISION_CHANNELS,
        "priority": "high",
        "force_external": True,
        "link": "/transport/driver/go-live-checklist",
    },
    "verify_licence": {
        "type": "driver_license_verified",
        "title": "Your driver licence has been verified",
        "body": "The review team marked your driver licence as verified.",
        "channels": _DRIVER_DECISION_CHANNELS_IN_APP_ONLY,
        "priority": "normal",
        "force_external": False,
        "link": "/transport/driver/go-live-checklist",
    },
    "unverify_licence": {
        "type": "driver_license_unverified",
        "title": "Your driver licence verification was revoked",
        "body": "The review team removed the verified mark from your driver licence. {reason}",
        "channels": _DRIVER_DECISION_CHANNELS_IN_APP_ONLY,
        "priority": "normal",
        "force_external": False,
        "link": "/transport/driver/go-live-checklist",
    },
    "set_tier": {
        "type": "driver_certification_changed",
        "title": "Your driver certification has changed",
        "body": "Your driver certification tier has been updated. {reason}",
        "channels": _DRIVER_DECISION_CHANNELS_IN_APP_ONLY,
        "priority": "normal",
        "force_external": False,
        "link": "/transport/driver/go-live-checklist",
    },
}

_VEHICLE_ACTION_ROUTING: Dict[str, Dict[str, Any]] = {
    "approve": {
        "type": "vehicle_approved",
        "title": "Your vehicle has been approved",
        "body": "The review team approved your vehicle {plate}.",
        "channels": _VEHICLE_DECISION_CHANNELS,
        "priority": "normal",
        "force_external": False,
        "link": "/transport/driver/go-live-checklist",
    },
    "reject": {
        "type": "vehicle_rejected",
        "title": "Your vehicle was not approved",
        "body": "The review team could not approve your vehicle {plate}. {reason}",
        "channels": _VEHICLE_DECISION_CHANNELS,
        "priority": "high",
        "force_external": True,
        "link": "/transport/driver/go-live-checklist",
    },
    "suspend": {
        "type": "vehicle_suspended",
        "title": "Your vehicle has been suspended",
        "body": "The review team suspended your vehicle {plate}. {reason}",
        "channels": _VEHICLE_DECISION_CHANNELS,
        "priority": "high",
        "force_external": True,
        "link": "/transport/driver/go-live-checklist",
    },
    "clarify": {
        "type": "vehicle_clarification_requested",
        "title": "The review team needs more information about your vehicle",
        "body": "The review team asked for clarification on your vehicle {plate}. {reason}",
        "channels": _VEHICLE_DECISION_CHANNELS,
        "priority": "high",
        "force_external": True,
        "link": "/transport/driver/go-live-checklist",
    },
    "reactivate": {
        "type": "vehicle_approved",
        "title": "Your vehicle has been reactivated",
        "body": "The review team reactivated your vehicle {plate}.",
        "channels": _VEHICLE_DECISION_CHANNELS,
        "priority": "normal",
        "force_external": False,
        "link": "/transport/driver/go-live-checklist",
    },
}


def _send(user_id: int, *, notification_type: str, title: str,
          body: str, channels: List[str], priority: str,
          force_external: bool, link: str,
          data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Call the durable NotificationService and swallow any failure.

    Returns ``{'success': True, 'notification_id': ...}`` on success and
    ``{'success': False, 'error': ...}`` on any exception. The caller
    never raises.
    """
    try:
        from app.notifications.services import NotificationService
        from app.notifications.models import NotificationType, NotificationModule

        record = NotificationService.send(
            user_id=user_id,
            notification_type=NotificationType(notification_type),
            title=title,
            message=body,
            data=data or {},
            channels=channels,
            priority=priority,
            force_external=force_external,
            module=NotificationModule.TRANSPORT,
            link=link,
        )
        if record is None:
            # NotificationService.send() returns None for TWO unrelated reasons:
            # the recipient opted out of this channel, and an internal failure
            # (constraint violation, delivery error, ...). It logs the real cause
            # but does not distinguish them in the return value, so claiming
            # "suppressed_by_preference" here would send an operator hunting for
            # a preference that was never set. Report it honestly instead.
            current_app.logger.warning(
                "driver_notify not delivered type=%s user_id=%s "
                "(preference opt-out or internal send failure - see "
                "app.notifications.services logs)",
                notification_type, user_id,
            )
            return {"success": False, "error": "not_delivered"}
        return {"success": True, "notification_id": getattr(record, "id", None)}
    except Exception as exc:  # pragma: no cover - failure isolation
        current_app.logger.warning(
            "driver_notify send failed type=%s user_id=%s: %s",
            notification_type, user_id, exc, exc_info=True,
        )
        return {"success": False, "error": str(exc)}


def _resolve_driver_user_id(profile) -> Optional[int]:
    """Return the ``users.id`` for a DriverProfile, or ``None``."""
    if profile is None:
        return None
    user_id = getattr(profile, "user_id", None)
    return int(user_id) if user_id is not None else None


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------

def notify_review_decision(profile, action: str, reason: str = "") -> Dict[str, Any]:
    """Send a notification for a driver review decision.

    ``action`` is one of the keys in ``_DRIVER_ACTION_ROUTING``. Unknown
    actions are logged and return ``success=False`` without raising.
    """
    user_id = _resolve_driver_user_id(profile)
    if not user_id:
        logger.warning(
            "notify_review_decision: no user_id for profile %s",
            getattr(profile, "id", None),
        )
        return {"success": False, "error": "no_user_id"}

    route = _DRIVER_ACTION_ROUTING.get(action)
    if route is None:
        logger.info(
            "notify_review_decision: no routing for action=%s (profile %s)",
            action, getattr(profile, "id", None),
        )
        return {"success": False, "error": "unknown_action"}

    body = route["body"].format(
        reason=reason.strip() if reason else "",
        driver_code=getattr(profile, "driver_code", "") or "",
    ).strip()
    return _send(
        user_id=user_id,
        notification_type=route["type"],
        title=route["title"],
        body=body,
        channels=route["channels"],
        priority=route["priority"],
        force_external=route["force_external"],
        link=route["link"],
        data={
            "driver_profile_id": getattr(profile, "id", None),
            "action": action,
            "reason": (reason or "")[:500],
        },
    )


def notify_vehicle_decision(vehicle, linked_driver, action: str,
                            reason: str = "") -> Dict[str, Any]:
    """Notify the driver assigned to ``vehicle`` about a vehicle decision.

    ``linked_driver`` is the DriverProfile returned by
    ``_vehicle_linked_driver(vehicle)`` (may be ``None``).
    """
    user_id = _resolve_driver_user_id(linked_driver)
    if not user_id:
        # No driver assigned to the vehicle -> nothing to notify.
        return {"success": False, "error": "no_linked_driver"}

    route = _VEHICLE_ACTION_ROUTING.get(action)
    if route is None:
        logger.info(
            "notify_vehicle_decision: no routing for action=%s (vehicle %s)",
            action, getattr(vehicle, "id", None),
        )
        return {"success": False, "error": "unknown_action"}

    plate = getattr(vehicle, "license_plate", "") or ""
    body = route["body"].format(
        plate=plate,
        reason=reason.strip() if reason else "",
    ).strip()
    return _send(
        user_id=user_id,
        notification_type=route["type"],
        title=route["title"],
        body=body,
        channels=route["channels"],
        priority=route["priority"],
        force_external=route["force_external"],
        link=route["link"],
        data={
            "vehicle_id": getattr(vehicle, "id", None),
            "driver_profile_id": getattr(linked_driver, "id", None),
            "action": action,
            "reason": (reason or "")[:500],
        },
    )


def record_eligibility_transition(profile) -> Dict[str, Any]:
    """Emit DRIVER_ELIGIBLE / DRIVER_NOT_ELIGIBLE on a readiness flip.

    Compares the current ``can_go_live(profile).ready`` against the marker
    stored at ``driver_metadata["go_live_notice"]["ready"]``. Emits the
    matching event only when the boolean flipped, then rewrites the marker.
    ``driver_metadata`` is **reassigned** (not mutated) so SQLAlchemy's
    change tracker sees the write.

    Returns ``{'success': True, 'emitted': <type|None>, 'ready': bool}``
    or ``{'success': False, 'error': ...}`` on failure.
    """
    user_id = _resolve_driver_user_id(profile)
    if not user_id:
        return {"success": False, "error": "no_user_id"}

    try:
        from app.transport.services.go_live_service import can_go_live
        ready = bool(can_go_live(profile).ready)
    except Exception as exc:
        logger.warning(
            "record_eligibility_transition: can_go_live failed for profile %s: %s",
            getattr(profile, "id", None), exc, exc_info=True,
        )
        return {"success": False, "error": "can_go_live_failed"}

    metadata = dict(getattr(profile, "driver_metadata", None) or {})
    notice = dict(metadata.get("go_live_notice") or {})
    previous = notice.get("ready")

    emitted = None
    if previous is None:
        # First observation: record the marker but do not emit, because
        # there is no "flip" to report. The next transition will emit.
        notice["ready"] = ready
        notice["since"] = datetime.now(timezone.utc).isoformat()
    elif previous != ready:
        notice["ready"] = ready
        notice["since"] = datetime.now(timezone.utc).isoformat()
        if ready:
            emitted = "driver_eligible"
            _send(
                user_id=user_id,
                notification_type="driver_eligible",
                title="You are eligible to go online",
                body=(
                    "Every required check has passed. You can now go online "
                    "from your dashboard and start receiving rides."
                ),
                channels=["in_app", "email"],
                priority="high",
                force_external=True,
                link="/transport/driver/go-live-checklist",
                data={"driver_profile_id": getattr(profile, "id", None)},
            )
        else:
            emitted = "driver_not_eligible"
            _send(
                user_id=user_id,
                notification_type="driver_not_eligible",
                title="You are no longer eligible to go online",
                body=(
                    "One or more required checks now fail. Review your "
                    "go-live checklist to see what needs attention."
                ),
                channels=["in_app", "email"],
                priority="high",
                force_external=True,
                link="/transport/driver/go-live-checklist",
                data={"driver_profile_id": getattr(profile, "id", None)},
            )

    if emitted is not None or previous is None:
        # Rewrite the marker. Reassignment is required: in-place mutation
        # of a JSONB column is invisible to SQLAlchemy's unit-of-work, so
        # the row would never be marked dirty and the marker would never
        # persist.
        metadata["go_live_notice"] = notice
        profile.driver_metadata = metadata

    return {"success": True, "emitted": emitted, "ready": ready}


def notify_document_expiring(profile_or_vehicle, document_kind: str,
                             expiry_date, *, user_id: int,
                             driver_profile_id: Optional[int] = None,
                             expired: bool = False) -> Dict[str, Any]:
    """Notify about a licence / insurance / roadworthiness expiry event.

    ``document_kind`` is one of ``license``, ``insurance``,
    ``roadworthiness``. ``expired`` distinguishes an already-lapsed licence
    (DRIVER_LICENSE_EXPIRED, a hard stop that also drives not-eligible) from
    one still inside the alert window (DRIVER_LICENSE_EXPIRING). Vehicle
    documents only ever use the expiring-soon type.
    """
    if not user_id:
        return {"success": False, "error": "no_user_id"}

    expiry_str = (
        expiry_date.strftime("%d %b %Y") if hasattr(expiry_date, "strftime")
        else str(expiry_date)
    )
    if document_kind == "license" and expired:
        return _send(
            user_id=user_id,
            notification_type="driver_license_expired",
            title="Your driver licence has expired",
            body=(f"Your driver licence expired on {expiry_str}. "
                  "You cannot go online until a valid licence is on file."),
            channels=_EXPIRY_CHANNELS,
            priority="high",
            force_external=True,
            link="/transport/driver/go-live-checklist#licence-update",
            data={
                "driver_profile_id": driver_profile_id,
                "document_kind": document_kind,
                "expiry": expiry_str,
                "expired": True,
            },
        )
    if document_kind == "license":
        return _send(
            user_id=user_id,
            notification_type="driver_license_expiring",
            title="Your driver licence is expiring soon",
            body=f"Your driver licence expires on {expiry_str}. Renew it before it lapses.",
            channels=_EXPIRY_CHANNELS,
            priority="normal",
            force_external=True,
            link="/transport/driver/go-live-checklist#licence-update",
            data={
                "driver_profile_id": driver_profile_id,
                "document_kind": document_kind,
                "expiry": expiry_str,
            },
        )
    # Vehicle documents
    label = {
        "insurance": "vehicle insurance",
        "roadworthiness": "vehicle roadworthiness certificate",
    }.get(document_kind, document_kind)
    return _send(
        user_id=user_id,
        notification_type="vehicle_document_expiring",
        title=f"Your {label} is expiring soon",
        body=f"Your {label} expires on {expiry_str}. Renew it before it lapses.",
        channels=_EXPIRY_CHANNELS,
        priority="normal",
        force_external=True,
        link="/transport/driver/go-live-checklist",
        data={
            "driver_profile_id": driver_profile_id,
            "document_kind": document_kind,
            "expiry": expiry_str,
        },
    )
