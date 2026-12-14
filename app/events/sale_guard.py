# app/events/sale_guard.py
"""
Admin kill-switch + per-event sale mode for high-demand onsales.

Redis holds the live global/per-event switch. The event database remains the
authority for event records, but does not contain this operational override.
When Redis is unavailable we fail closed rather than accidentally reopening a
paused event or treating an unverified kill-switch state as "open".
"""

from functools import wraps

from flask import current_app, jsonify, request

from app.extensions import redis_client

VALID_MODES = frozenset({"open", "waitlist_only", "paused", "closed"})

_GLOBAL_KEY = "events:global_sale_mode"
_EVENT_KEY = "event:sale_mode:{event_id}"
_REDIS_UNAVAILABLE = object()


def _client():
    return getattr(redis_client, "optional_cache_client", redis_client)


def _read_key(key: str):
    client = _client()
    if client is None:
        return _REDIS_UNAVAILABLE
    try:
        value = client.get(key)
    except Exception:
        return _REDIS_UNAVAILABLE
    if value is None:
        return None
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    return value


def _write_key(key: str, mode: str) -> bool:
    client = _client()
    if client is None:
        return False
    try:
        if mode == "open":
            client.delete(key)
        else:
            client.setex(key, 86400, mode)
        return True
    except Exception:
        current_app.logger.error(
            "Could not persist event sale mode; Redis is unavailable"
        )
        return False


def global_sale_mode() -> str:
    value = _read_key(_GLOBAL_KEY)
    if value in VALID_MODES:
        return value
    if value is _REDIS_UNAVAILABLE:
        # An explicitly configured emergency policy can be used when present.
        configured = current_app.config.get("EVENTS_SALE_MODE")
        return configured if configured in VALID_MODES else "closed"
    configured = current_app.config.get("EVENTS_SALE_MODE", "open")
    return configured if configured in VALID_MODES else "closed"


def event_sale_mode(event_id: int) -> str:
    value = _read_key(_EVENT_KEY.format(event_id=event_id))
    if value in VALID_MODES:
        return value
    if value is _REDIS_UNAVAILABLE:
        return "closed"
    return "open"


def set_global_sale_mode(mode: str) -> None:
    if mode not in VALID_MODES:
        raise ValueError("invalid sale mode")
    if not _write_key(_GLOBAL_KEY, mode):
        raise RuntimeError("Could not save the global event sale mode because Redis is unavailable")


def set_event_sale_mode(event_id: int, mode: str) -> None:
    if mode not in VALID_MODES:
        raise ValueError("invalid sale mode")
    if not _write_key(_EVENT_KEY.format(event_id=event_id), mode):
        raise RuntimeError("Could not save the event sale mode because Redis is unavailable")


def sale_guard(view):
    """Block reserve/confirm when the global or per-event sale mode is not open."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        identifier = kwargs.get("identifier") or (args[0] if args else None)
        mode = global_sale_mode()
        event = None
        if identifier is not None:
            from app.events.models import Event

            event = (
                Event.query.filter_by(slug=identifier).first()
                or Event.query.filter_by(public_id=str(identifier)).first()
            )
        if event is not None and mode == "open":
            mode = event_sale_mode(event.id)

        if mode == "open":
            return view(*args, **kwargs)

        if mode == "waitlist_only":
            return (
                jsonify(
                    {
                        "error": "high_demand",
                        "message": (
                            "High demand - join the waitlist to be notified when "
                            "more tickets are released."
                        ),
                        "sale_mode": mode,
                    }
                ),
                409,
            )

        return (
            jsonify(
                {
                    "error": "sale_unavailable",
                    "message": (
                        "Ticket sales are temporarily unavailable. Please try "
                        "again shortly."
                    ),
                    "sale_mode": mode,
                }
            ),
            503,
        )

    return wrapper
