"""Authenticated Firebase Cloud Messaging HTTP v1 delivery for native User devices.

FCM acknowledgement means the provider accepted a message. It does NOT prove
that Android displayed it or that the recipient opened it. The per-device
NotificationDelivery record therefore remains in the accepted state until a
future provider receipt/reconciliation integration can prove handset delivery.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from app.extensions import db
from app.notifications.models import (
    DeliveryStatus,
    NotificationDelivery,
    NotificationPushDevice,
)
from app.utils.security import decrypt_field

logger = logging.getLogger(__name__)

FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
FCM_SEND_URL = "https://fcm.googleapis.com/v1/projects/{project_id}/messages:send"
FCM_TIMEOUT = (3.05, 10)


class FCMConfigurationError(RuntimeError):
    """FCM credentials or project configuration are not available."""


def _service_account_path() -> Path:
    configured = str(os.getenv("GOOGLE_APPLICATION_CREDENTIALS") or "").strip()
    if not configured:
        raise FCMConfigurationError("fcm_service_account_not_configured")
    path = Path(configured).expanduser()
    if not path.is_file():
        raise FCMConfigurationError("fcm_service_account_file_missing")
    return path


def _load_credentials_and_project():
    """Load a server-side service account; never accept a legacy FCM server key."""
    path = _service_account_path()
    try:
        service_account_info = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FCMConfigurationError("fcm_service_account_file_invalid") from exc

    project_id = (
        str(os.getenv("FCM_PROJECT_ID") or "").strip()
        or str(service_account_info.get("project_id") or "").strip()
    )
    if not project_id or not service_account_info.get("client_email") or not service_account_info.get("private_key"):
        raise FCMConfigurationError("fcm_service_account_incomplete")

    try:
        from google.oauth2 import service_account
        credentials = service_account.Credentials.from_service_account_info(
            service_account_info,
            scopes=[FCM_SCOPE],
        )
    except Exception as exc:
        raise FCMConfigurationError("fcm_service_account_invalid") from exc

    return credentials, project_id


def fcm_configuration_available() -> bool:
    """Return whether the expected HTTP v1 service-account configuration exists."""
    try:
        _load_credentials_and_project()
        return True
    except FCMConfigurationError:
        return False


def _get_access_token(credentials) -> str:
    try:
        from google.auth.transport.requests import Request
        if not credentials.valid or credentials.expired or not credentials.token:
            credentials.refresh(Request())
        token = str(credentials.token or "").strip()
        if not token:
            raise FCMConfigurationError("fcm_access_token_missing")
        return token
    except FCMConfigurationError:
        raise
    except Exception as exc:
        raise FCMConfigurationError("fcm_access_token_unavailable") from exc


def _send_to_fcm(project_id: str, access_token: str, device_token: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Send one HTTP v1 request and return only safe, non-secret provider metadata."""
    try:
        message_payload = dict(payload.get("message") or {})
        message_payload["token"] = device_token
        request_payload = {"message": message_payload}
        response = requests.post(
            FCM_SEND_URL.format(project_id=project_id),
            headers={
                "Authorization": "Bearer " + access_token,
                "Accept": "application/json",
                "Content-Type": "application/json; charset=utf-8",
            },
            json=request_payload,
            timeout=FCM_TIMEOUT,
        )
    except requests.RequestException:
        return {
            "success": False,
            "error_code": "fcm_network_error",
            "response_code": None,
            "unregistered": False,
        }

    try:
        response_data = response.json()
    except (ValueError, AttributeError):
        response_data = {}

    if 200 <= int(response.status_code) < 300:
        message_id = response_data.get("name") if isinstance(response_data, dict) else None
        if isinstance(message_id, str) and message_id.startswith("projects/"):
            return {
                "success": True,
                "message_id": message_id[:255],
                "response_code": int(response.status_code),
                "error_code": None,
                "unregistered": False,
            }
        return {
            "success": False,
            "error_code": "fcm_response_missing_message_id",
            "response_code": int(response.status_code),
            "unregistered": False,
        }

    error_data = response_data.get("error", {}) if isinstance(response_data, dict) else {}
    provider_status = str(error_data.get("status") or "").upper()
    safe_code = "".join(ch for ch in provider_status if ch.isalnum() or ch in "._-")[:80]
    if not safe_code:
        safe_code = "http_" + str(int(response.status_code))
    return {
        "success": False,
        "error_code": "fcm_" + safe_code.lower(),
        "response_code": int(response.status_code),
        "unregistered": provider_status == "UNREGISTERED",
    }


def _notification_payload(notification, user_id: int) -> dict[str, Any]:
    from app.auth.mobile_api import _safe_native_notification_link, _user_notification_ref

    reference = _user_notification_ref(int(user_id), int(notification.id))
    link = _safe_native_notification_link(getattr(notification, "link", None))
    priority = str(getattr(notification, "priority", "normal") or "normal").lower()
    high_priority = priority in {"high", "urgent"}

    notification_type = getattr(notification, "type", None)
    data = {
        "notificationRef": reference,
        "module": str(getattr(notification, "module", None) or "system"),
        "type": str(getattr(notification_type, "value", notification_type) or "system_alert"),
        "link": link or "",
    }
    return {
        "message": {
            "notification": {
                "title": str(getattr(notification, "subject", None) or "Pamoja update")[:180],
                "body": str(getattr(notification, "body", None) or "You have a new Pamoja update.")[:1800],
            },
            "data": data,
            "android": {
                "priority": "HIGH" if high_priority else "NORMAL",
                "notification": {
                    "channel_id": "pamoja-updates",
                    "sound": "default",
                },
            },
        }
    }


def send_user_push_notification(notification, user_id: int) -> dict[str, Any]:
    """Send one logical notification to all active Android FCM registrations.

    A delivery row is retained per notification/device token hash. If a later
    attempt retries a partially failed fan-out, devices already acknowledged
    by FCM are skipped; failed devices can be retried without duplicate sends.
    The raw token is never written to a log or a delivery/audit column.
    """
    devices = (
        NotificationPushDevice.query
        .filter_by(
            user_id=int(user_id),
            platform="android",
            provider="fcm",
            is_active=True,
            is_deleted=False,
        )
        .all()
    )
    if not devices:
        return {
            "success": False,
            "error_code": "no_active_fcm_devices",
            "response_code": None,
        }

    try:
        credentials, project_id = _load_credentials_and_project()
        access_token = _get_access_token(credentials)
    except FCMConfigurationError as exc:
        return {
            "success": False,
            "error_code": str(exc),
            "response_code": None,
        }

    payload = _notification_payload(notification, int(user_id))
    accepted_count = 0
    failure_count = 0
    first_message_id = None
    highest_response_code = None

    for device in devices:
        token_hash = str(device.token_hash or "")
        if len(token_hash) != 64:
            device.deactivate()
            failure_count += 1
            continue

        delivery = (
            NotificationDelivery.query
            .filter_by(
                notification_id=int(notification.id),
                channel="push",
                provider="fcm",
                recipient=token_hash,
            )
            .order_by(NotificationDelivery.id.desc())
            .with_for_update()
            .first()
        )
        if delivery is not None and delivery.status == DeliveryStatus.ACCEPTED.value:
            accepted_count += 1
            first_message_id = first_message_id or delivery.provider_message_id
            continue

        encrypted_token = str(device.token_encrypted or "")
        device_token = decrypt_field(encrypted_token)
        # decrypt_field is legacy-compatible and returns its input on failure.
        # For device tokens we must fail closed rather than ever send ciphertext.
        if not device_token or device_token == encrypted_token:
            device.deactivate()
            if delivery is None:
                delivery = NotificationDelivery(
                    notification_id=int(notification.id),
                    channel="push",
                    provider="fcm",
                    recipient=token_hash,
                    attempts=1,
                )
                db.session.add(delivery)
            else:
                delivery.attempts = int(delivery.attempts or 0) + 1
            delivery.mark_failed("push_token_decryption_failed")
            failure_count += 1
            continue

        if delivery is None:
            delivery = NotificationDelivery(
                notification_id=int(notification.id),
                channel="push",
                provider="fcm",
                recipient=token_hash,
                attempts=0,
            )
            db.session.add(delivery)

        delivery.status = DeliveryStatus.SENDING.value
        delivery.attempts = int(delivery.attempts or 0) + 1
        db.session.flush()

        outcome = _send_to_fcm(project_id, access_token, device_token, payload)
        response_code = outcome.get("response_code")
        if response_code is not None:
            highest_response_code = max(int(response_code), int(highest_response_code or response_code))

        if outcome.get("success"):
            message_id = outcome.get("message_id")
            delivery.response_code = response_code
            delivery.mark_accepted(provider_message_id=message_id, provider="fcm")
            accepted_count += 1
            first_message_id = first_message_id or message_id
            device.last_seen_at = datetime.now(timezone.utc)
            continue

        error_code = str(outcome.get("error_code") or "fcm_delivery_failed")[:120]
        delivery.mark_failed(error_code, response_code=response_code)
        if outcome.get("unregistered"):
            device.deactivate()
        failure_count += 1

    db.session.flush()
    if failure_count:
        return {
            "success": False,
            "error_code": "fcm_partial_failure" if accepted_count else "fcm_delivery_failed",
            "response_code": highest_response_code,
            "external_id": first_message_id,
            "accepted_count": accepted_count,
            "failed_count": failure_count,
        }
    if not accepted_count:
        return {
            "success": False,
            "error_code": "fcm_no_accepted_devices",
            "response_code": highest_response_code,
            "accepted_count": 0,
        }
    return {
        "success": True,
        "external_id": first_message_id,
        "response_code": highest_response_code or 200,
        "accepted_count": accepted_count,
        "failed_count": 0,
        "provider_status": "accepted",
    }
