#app/transport/notification_services.py
"""
AFCON360 Transport Module - Notification Service
Handles notifications for transport events
"""

from datetime import datetime, timezone
from typing import Dict, List, Optional, Any, Tuple
from flask import current_app
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.transport.models import Booking, DriverProfile, BookingStatus
from app.utils.exceptions import ValidationError, NotFoundError
from app.utils.monitoring import monitor_endpoint, record_metric


class NotificationService:
    """Service for sending transport notifications"""

    @staticmethod
    @monitor_endpoint("send_booking_notification")
    def send_booking_notification(booking_id: int,
                                  notification_type: str,
                                  data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Send notification for booking events

        Args:
            booking_id: ID of booking
            notification_type: Type of notification
            data: Additional notification data

        Returns:
            Notification result
        """
        try:
            booking = db.session.get(Booking, booking_id)
            if not booking:
                raise NotFoundError(
                    message="Booking not found",
                    resource_type="booking",
                    resource_id=booking_id
                )

            # Determine recipients and message based on notification type
            recipients = []
            message_template = ""
            notification_data = data or {}

            if notification_type == 'booking_created':
                recipients = [booking.user_id]
                message_template = "We received your ride request #{booking_reference} and are finding your driver. Pickup at {pickup_time}."

            elif notification_type == 'driver_assigned':
                if booking.assigned_driver_id:
                    recipients = [booking.user_id, booking.assigned_driver_id]
                    message_template = "Driver {driver_name} has been assigned to your booking #{booking_reference}."

            elif notification_type == 'driver_arriving':
                recipients = [booking.user_id]
                message_template = "Your driver is arriving in approximately {eta_minutes} minutes."

            elif notification_type == 'booking_completed':
                recipients = [booking.user_id]
                if booking.assigned_driver_id:
                    recipients.append(booking.assigned_driver_id)
                message_template = "Booking #{booking_reference} has been completed. Fare: ${final_price}."

            elif notification_type == 'booking_cancelled':
                recipients = [booking.user_id]
                if booking.assigned_driver_id:
                    recipients.append(booking.assigned_driver_id)
                message_template = "Booking #{booking_reference} has been cancelled. Reason: {cancellation_reason}."

            elif notification_type == 'driver_cancelled':
                # The rider is the only recipient: assigned_driver_id is a
                # DriverProfile id, not a user id, and the cancelling driver
                # already knows. Driver accountability lives on the booking
                # metadata and the dispatch_release audit row.
                recipients = [booking.user_id]
                message_template = (
                    "Your driver cancelled booking #{booking_reference} "
                    "before pickup. Search again to find another driver."
                )

            # Format message
            message = NotificationService._format_message(
                template=message_template,
                booking=booking,
                extra_data=notification_data
            )

            # Send notifications
            results = []
            for recipient_id in recipients:
                result = NotificationService._send_to_recipient(
                    recipient_id=recipient_id,
                    message=message,
                    notification_type=notification_type,
                    booking_id=booking_id,
                    booking_reference=booking.booking_reference,
                )
                results.append(result)

            # Record metrics
            record_metric(
                'notification_sent',
                tags={
                    'notification_type': notification_type,
                    'booking_status': booking.status,
                    'recipient_count': len(recipients)
                },
                value=1
            )

            return {
                'success': True,
                'message': 'Notifications sent successfully',
                'data': {
                    'booking_id': booking_id,
                    'notification_type': notification_type,
                    'recipients': recipients,
                    'results': results
                }
            }

        except (NotFoundError, ValidationError) as e:
            raise
        except Exception as e:
            current_app.logger.error(f"Error sending notification: {e}", exc_info=True)
            return {
                'success': False,
                'message': f"Error sending notification: {str(e)}",
                'data': {'booking_id': booking_id, 'notification_type': notification_type}
            }

    @staticmethod
    @monitor_endpoint("send_driver_notification")
    def send_driver_notification(driver_id: int,
                                 notification_type: str,
                                 data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Send notification to driver"""
        try:
            driver = db.session.get(DriverProfile, driver_id)
            if not driver:
                raise NotFoundError(
                    message="Driver not found",
                    resource_type="driver",
                    resource_id=driver_id
                )

            # Determine message based on notification type
            message_template = ""
            notification_data = data or {}

            if notification_type == 'new_booking':
                # Driver offer ping (DRIVER-OFFER-UX-REPAIR-1): pickup AND
                # drop-off plus the booking reference, so the driver can
                # understand the request before accepting. Fare stays on
                # the offer card (the estimate surface); the inbox ping
                # must not become a parallel fare record.
                message_template = (
                    "New ride request {booking_reference}: "
                    "{pickup_location} → {dropoff_location}."
                )

            elif notification_type == 'booking_accepted':
                message_template = "You have accepted booking #{booking_code}."

            elif notification_type == 'booking_completed':
                message_template = "Booking #{booking_code} completed. You earned ${earnings}."

            elif notification_type == 'status_change':
                message_template = "Your driver status has been changed to {status}."

            elif notification_type == 'payment_received':
                message_template = "Payment of ${amount} received for booking #{booking_code}."

            # Format message
            message = message_template.format(**notification_data)

            # Driver offer pings carry the PUBLIC booking reference ONLY
            # (1D contract): no internal Booking.id exists on this path,
            # so context holds booking_reference and NO booking_id key.
            # Link targets the Driver Workspace — the rider booking page
            # is booker-ownership guarded and would 403 the driver.
            booking_ref = notification_data.get("booking_reference")
            result = NotificationService._send_to_recipient(
                recipient_id=driver_id,
                message=message,
                notification_type=notification_type,
                booking_reference=booking_ref,
                is_driver=True,
                link="/transport/driver-dashboard",
                extra_data={
                    "booking_reference": booking_ref,
                    "pickup_location": notification_data.get("pickup_location"),
                    "dropoff_location": notification_data.get("dropoff_location"),
                } if booking_ref else None,
            )

            return {
                'success': True,
                'message': 'Driver notification sent',
                'data': {
                    'driver_id': driver_id,
                    'notification_type': notification_type,
                    'result': result
                }
            }

        except NotFoundError:
            raise
        except Exception as e:
            current_app.logger.error(f"Error sending driver notification: {e}", exc_info=True)
            return {
                'success': False,
                'message': f"Error sending notification: {str(e)}",
                'data': {'driver_id': driver_id, 'notification_type': notification_type}
            }

    @staticmethod
    def send_email(to: str, subject: str, body: str, link: str = None) -> Dict[str, Any]:
        """Send a transactional email through the shared Owner-managed provider.

        This best-effort compatibility entry point intentionally delegates to
        the unified EmailHandler so web and Celery use identical credentials.
        """
        if not to or "@" not in to:
            return {
                'success': False,
                'response_code': 400,
                'response_body': 'invalid_recipient',
                'error_code': 'invalid_recipient',
            }

        from types import SimpleNamespace
        from app.notifications.channel_handlers.email import EmailHandler

        notification = SimpleNamespace(
            id=None,
            type="system_alert",
            subject=subject or "AFCON360 notification",
            body=body or "",
            context={},
            link=link,
            user_id=None,
            email=to,
        )
        try:
            result = EmailHandler().deliver(
                notification,
                {'email': to, 'user_id': None},
            )
            return {
                'success': bool(result.get('success')),
                'response_code': result.get('response_code', 502),
                'response_body': result.get('response_body', 'email_delivery_failed'),
                'error_code': result.get('error_code'),
            }
        except Exception as exc:
            current_app.logger.error(
                "Transactional email failed (exception_type=%s)",
                type(exc).__name__,
            )
            return {
                'success': False,
                'response_code': 502,
                'response_body': 'email_delivery_failed',
                'error_code': 'email_delivery_failed',
            }

    @staticmethod
    def _format_message(template: str, booking: Booking,
                        extra_data: Dict[str, Any]) -> str:
        """Format notification message"""
        # The stored value is always a technical instant. For new bookings,
        # notifications use the original pickup wall time and the location's
        # IANA zone; legacy bookings without provenance are explicitly labelled UTC.
        pickup_schedule = (booking.booking_metadata or {}).get("pickup_schedule") or {}
        if pickup_schedule.get("local_datetime") and pickup_schedule.get("timezone_name"):
            try:
                from datetime import datetime
                local_pickup = datetime.fromisoformat(pickup_schedule["local_datetime"])
                pickup_time_display = (
                    f"{local_pickup.strftime('%I:%M %p')} "
                    f"{pickup_schedule.get('utc_offset') or ''} "
                    f"({pickup_schedule['timezone_name']})"
                ).strip()
            except (TypeError, ValueError):
                pickup_time_display = (
                    booking.pickup_time.strftime('%I:%M %p UTC')
                    if booking.pickup_time else ''
                )
        else:
            pickup_time_display = (
                booking.pickup_time.strftime('%I:%M %p UTC')
                if booking.pickup_time else ''
            )

        # Prepare template data
        template_data = {
            'booking_reference': booking.booking_reference,
            'pickup_time': pickup_time_display,
            'pickup_location': booking.pickup_location.get('address', '') if isinstance(booking.pickup_location,
                                                                                        dict) else str(
                booking.pickup_location),
            'final_price': float(booking.final_price) if booking.final_price else float(
                booking.base_price) if booking.base_price else 0.0,
            'cancellation_reason': booking.cancellation_reason or 'unknown'
        }

        # Add driver info if available
        if booking.assigned_driver_id:
            driver = db.session.get(DriverProfile, booking.assigned_driver_id)
            if driver and driver.user:
                # User has no ``name`` attribute; use the KYC/legal name then
                # fall back to the canonical display name. Previously this
                # raised AttributeError and silently dropped driver details.
                template_data['driver_name'] = (
                    getattr(driver.user, 'legal_name', None)
                    or getattr(driver.user, 'display_name', None)
                    or 'Driver'
                )

        # Add extra data
        template_data.update(extra_data)

        # Format message
        return template.format(**template_data)

    @staticmethod
    def _send_to_recipient(recipient_id: int, message: str,
                           notification_type: str,
                           booking_id: Optional[int] = None,
                           booking_reference: Optional[str] = None,
                           is_driver: bool = False,
                           link: Optional[str] = None,
                           extra_data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Send a notification to a recipient via the DURABLE notification
        path (TH-3-D2): the canonical app.notifications service persists an
        inbox record (module=transport) instead of only logging.

        Fail-safe by design: if the durable path is unavailable the
        notification degrades to a log line and never raises, so a broken
        notification transport can never roll back the business operation
        that triggered it.

        ID semantics (1D) — precise, no Any, the two are NOT interchangeable:
          * ``booking_id`` (Optional[int]) is the internal ``Booking.id``
            (BigInteger). Only booking-event callers pass it; the
            ``Notification`` model has no ``booking_id`` column — it lands
            in the durable ``context`` payload as ``context['booking_id']``.
          * ``booking_reference`` (Optional[str]) is the PUBLIC
            ``Booking.booking_reference``. It lands in ``context`` as
            ``context['booking_reference']`` (via ``extra_data`` or this
            explicit parameter) and is the only identifier a driver ever
            sees.
          * Driver offer pings (``send_driver_notification`` /
            ``new_booking``) carry the PUBLIC reference ONLY: no internal
            ``Booking.id`` is passed, so ``context`` holds
            ``booking_reference`` and NO ``booking_id`` key at all. This
            matches the repository transport convention
            (``send_transport_notification`` stores the ref string; the
            ``*_transport_payloads`` tests forbid internal ids in
            transport payloads).
          * Booking-event callers (``send_booking_notification``) pass
            BOTH: internal id + public reference, each under its own key.
        """
        try:
            from app.notifications.services import NotificationService as DurableService
            from app.notifications.models import (
                NotificationType,
                NotificationModule,
            )

            type_map = {
                'driver_assigned': NotificationType.DRIVER_ASSIGNED,
                'booking_created': NotificationType.BOOKING_CONFIRMED,
                'booking_confirmed': NotificationType.BOOKING_CONFIRMED,
                'booking_cancelled': NotificationType.BOOKING_CANCELLED,
                'cancelled': NotificationType.BOOKING_CANCELLED,
                'driver_cancelled': NotificationType.BOOKING_UPDATE,
                # Driver offer ping: an offer is not an assignment, so
                # the explicit existing BOOKING_UPDATE (not the
                # fallthrough, not DRIVER_ASSIGNED). No new enum value:
                # ck_notifications_type enumerates allowed values, so a
                # new type would require a migration.
                'new_booking': NotificationType.BOOKING_UPDATE,
            }
            notification_type_enum = type_map.get(
                notification_type, NotificationType.BOOKING_UPDATE
            )

            # Resolve the actual user id (a driver recipient references a
            # DriverProfile; everyone else is already a user id).
            user_id = recipient_id
            if is_driver:
                profile = db.session.get(DriverProfile, recipient_id)
                user_id = profile.user_id if profile else None
            if not user_id:
                return {
                    'success': False,
                    'error': 'no resolvable user for recipient',
                }

            payload = {
                'recipient_id': recipient_id,
                'is_driver': is_driver,
                'transport_type': notification_type,
            }
            # Internal id ONLY when a real one was supplied (booking-event
            # path). Driver offer pings pass none, so context carries NO
            # booking_id key — never a ref string masquerading as an id.
            if booking_id is not None:
                payload['booking_id'] = booking_id
            if booking_reference is not None:
                payload['booking_reference'] = booking_reference
            if extra_data:
                for key, value in extra_data.items():
                    payload.setdefault(key, value)
            send_kwargs: Dict[str, Any] = {
                "user_id": user_id,
                "notification_type": notification_type_enum,
                "title": f"Transport {notification_type.replace('_', ' ').title()}",
                "message": message,
                "data": payload,
                "channels": ['in_app'],
                "module": NotificationModule.TRANSPORT,
            }
            if link:
                send_kwargs["link"] = link
            record = DurableService.send(**send_kwargs)

            if record is None:
                current_app.logger.warning(
                    "Durable notification suppressed for %s -> %s",
                    notification_type, user_id,
                )

            return {
                'success': True,
                'channels': ['in_app'],
                'notification_id': f"{getattr(record, 'id', '') or 'n/a'}",
            }
        except Exception as e:
            current_app.logger.error(
                f"Error delivering durable notification to {recipient_id}: {e}",
                exc_info=True,
            )
            return {
                'success': False,
                'channels': ['logged_fallback'],
                'error': str(e),
            }

    @staticmethod
    @monitor_endpoint("send_bulk_notifications")
    def send_bulk_notifications(recipient_ids: List[int],
                                message: str,
                                notification_type: str) -> Dict[str, Any]:
        """Send bulk notifications"""
        try:
            results = []

            for recipient_id in recipient_ids:
                result = NotificationService._send_to_recipient(
                    recipient_id=recipient_id,
                    message=message,
                    notification_type=notification_type
                )
                results.append({
                    'recipient_id': recipient_id,
                    'success': result['success']
                })

            success_count = sum(1 for r in results if r['success'])

            return {
                'success': True,
                'data': {
                    'total_recipients': len(recipient_ids),
                    'successful': success_count,
                    'failed': len(recipient_ids) - success_count,
                    'results': results
                }
            }

        except Exception as e:
            current_app.logger.error(f"Error sending bulk notifications: {e}", exc_info=True)
            return {
                'success': False,
                'message': f"Error sending bulk notifications: {str(e)}",
                'data': {'total_recipients': len(recipient_ids)}
            }

# ------------------------
# Singleton getter (module-level)
# ------------------------
from threading import Lock

_notification_service_instance = None
_notification_service_lock = Lock()

def get_notification_service():
    """Singleton getter for NotificationService"""
    global _notification_service_instance
    if _notification_service_instance is None:
        with _notification_service_lock:
            if _notification_service_instance is None:
                _notification_service_instance = NotificationService()
    return _notification_service_instance

