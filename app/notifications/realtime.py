# app/notifications/realtime.py
"""
Socket.IO namespace for real-time notifications.
Replaces polling with real-time WebSocket updates.
"""
from __future__ import annotations

from flask_socketio import Namespace, emit, join_room, leave_room
from flask_login import current_user
from flask import has_request_context, request
from app.extensions import socketio


class NotificationsNamespace(Namespace):
    """Socket.IO namespace for real-time notifications."""

    def on_connect(self):
        """Handle client connection."""
        if has_request_context() and current_user.is_authenticated:
            user_id = str(current_user.get_id())
            join_room(f"user_{user_id}")
            # Also join global notifications room
            join_room("notifications_global")
            emit('connected', {'status': 'ok', 'user_id': user_id})

    def on_disconnect(self):
        """Handle client disconnection."""
        if has_request_context() and current_user.is_authenticated:
            user_id = str(current_user.get_id())
            leave_room(f"user_{user_id}")
            leave_room("notifications_global")

    def on_subscribe(self, data):
        """Subscribe to module-specific notifications."""
        if not (has_request_context() and current_user.is_authenticated):
            return
        module = data.get('module')
        if module:
            join_room(f"module_{module}")

    def on_unsubscribe(self, data):
        """Unsubscribe from module notifications."""
        if not (has_request_context() and current_user.is_authenticated):
            return
        module = data.get('module')
        if module:
            leave_room(f"module_{module}")

    def on_mark_read(self, data):
        """Mark notification as read via Socket.IO."""
        if not (has_request_context() and current_user.is_authenticated):
            return
        from app.notifications.services import NotificationService
        notif_id = data.get('notification_id')
        if notif_id:
            NotificationService.mark_read(notif_id, current_user.id)
            # Emit updated count
            count = NotificationService.get_unread_count(current_user.id)
            emit('unread_count', {'count': count}, room=f"user_{current_user.get_id()}")

    def on_mark_all_read(self):
        """Mark all notifications as read via Socket.IO."""
        if not (has_request_context() and current_user.is_authenticated):
            return
        from app.notifications.services import NotificationService
        NotificationService.mark_all_read(current_user.id)
        emit('unread_count', {'count': 0}, room=f"user_{current_user.get_id()}")


def register_notifications_namespace(socketio_instance):
    """Register the notifications Socket.IO namespace."""
    socketio_instance.on_namespace(NotificationsNamespace('/ws/notifications'))


# Helper functions for emitting from services
def emit_notification(user_id: int, notification_data: dict):
    """Emit a new notification to a user's room."""
    try:
        socketio.emit('notification', notification_data, room=f"user_{user_id}")
    except Exception as e:
        # Don't fail the notification if real-time emit fails
        import logging
        logging.getLogger(__name__).debug(f"Socket.IO emit failed (non-critical): {e}")


def emit_unread_count(user_id: int, count: int):
    """Emit updated unread count to a user's room."""
    try:
        socketio.emit('unread_count', {'count': count}, room=f"user_{user_id}")
    except Exception as e:
        import logging
        logging.getLogger(__name__).debug(f"Socket.IO emit failed (non-critical): {e}")


def emit_module_notification(module: str, notification_data: dict):
    """Emit notification to all users subscribed to a module."""
    try:
        socketio.emit('notification', notification_data, room=f"module_{module}")
    except Exception as e:
        import logging
        logging.getLogger(__name__).debug(f"Socket.IO emit failed (non-critical): {e}")