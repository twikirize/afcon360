"""Time-bounded Transport administrative online overrides.

This service is the only authority for grant, renewal, revocation, expiry,
first-use recording and active-override evaluation. The grant-creation flag
remains OFF by default until the separately approved legacy inventory and
transition are complete. Before the permanent seal, flag-off preserves the
explicit legacy compatibility window and refuses new TTL mutations. After the
one-way DB seal, strict expiry remains mandatory even if the flag is switched
off; the flag then controls only whether new grants or renewals may be created.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import select, text
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.transport.models import ComplianceStatus, DriverProfile
from app.utils.exceptions import NotFoundError, ValidationError

logger = logging.getLogger(__name__)

OVERRIDE_ROLES = frozenset({
    "owner", "super_admin", "admin", "transport_admin", "moderator",
})
OVERRIDE_DURATIONS_HOURS = frozenset({24, 72, 168})
OVERRIDE_PURPOSES = frozenset({"system_verification_failure", "controlled_testing", "legacy_transition"})
BLOCKED_STATES = frozenset({"suspended", "revoked", "blacklisted"})
OVERRIDE_NODE = "SUPPLY-ADMIN-OVERRIDE-TTL-01"
OVERRIDE_PREFIX = "transport-admin-online-override"


class OverrideAuthorizationError(PermissionError):
    """The current authenticated actor is not authorized to manage overrides."""


class OverrideFeatureDisabledError(RuntimeError):
    """TTL management is safely disabled pending the legacy transition gate."""


class OverrideConflictError(RuntimeError):
    """The requested grant lifecycle transition conflicts with current state."""


def _utc_now(now: Optional[datetime] = None) -> datetime:
    value = now or datetime.now(timezone.utc)
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("override clock must return a timezone-aware datetime")
    return value.astimezone(timezone.utc)


def _parse_utc(value: Any) -> Optional[datetime]:
    """Parse only timezone-aware timestamps; naive values fail closed."""
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None
    else:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _value(value: Any) -> str:
    return str(getattr(value, "value", value) or "").strip().lower()


class AdminOnlineOverrideService:
    """Authoritative, transaction-aware administrative override lifecycle."""

    TTL_POLICY_SINGLETON_ID = 1

    @classmethod
    def ttl_enforcement_locked(cls) -> bool:
        """Read the dedicated, database-owned strict-TTL policy row.

        Missing policy state, a missing Flask app context, or an unreadable
        policy row all fail closed. This is separate from mutable SystemConfig.
        """
        try:
            from flask import g, has_app_context
            if not has_app_context():
                return True
            cache_key = "_transport_admin_override_ttl_enforcement_locked"
            cached = getattr(g, cache_key, None)
            if cached is not None:
                return bool(cached)
            from app.transport.models import TransportAdminOverridePolicy
            policy = (
                TransportAdminOverridePolicy.query
                .filter_by(singleton_id=cls.TTL_POLICY_SINGLETON_ID)
                .first()
            )
            locked = policy is None or bool(policy.sealed)
            setattr(g, cache_key, locked)
            return locked
        except Exception:
            logger.exception(
                "Could not read the Transport override policy singleton; failing closed"
            )
            return True

    @classmethod
    def _cache_ttl_enforcement_lock(cls, locked: bool) -> None:
        try:
            from flask import g, has_app_context
            if has_app_context():
                setattr(g, "_transport_admin_override_ttl_enforcement_locked", bool(locked))
        except RuntimeError:
            pass

    @staticmethod
    def ttl_mutations_enabled() -> bool:
        """Return whether administrators may create or renew time-bound grants."""
        try:
            from flask import current_app, has_app_context
            return bool(
                has_app_context()
                and current_app.config.get("TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED", False)
            )
        except RuntimeError:
            return False

    @classmethod
    def policy_connection_authenticated(cls) -> bool:
        """Check that this pooled connection proves the sealed deployment token."""
        try:
            from flask import current_app, has_app_context
            if not has_app_context():
                return False
            from app.transport.models import TransportAdminOverridePolicy
            policy = (
                TransportAdminOverridePolicy.query
                .filter_by(singleton_id=cls.TTL_POLICY_SINGLETON_ID)
                .first()
            )
            if policy is None:
                return False
            # The high-entropy secret is required only after the database
            # policy is sealed. Before that, the normal rollout flag governs
            # grant creation exactly as before.
            if policy.sealed is not True:
                return True
            token = str(
                current_app.config.get("TRANSPORT_OVERRIDE_POLICY_TOKEN") or ""
            ).strip()
            if len(token.encode("utf-8")) < 32:
                return False
            marker = db.session.execute(
                text(
                    "SELECT current_setting("
                    "'afcon360.transport_override_policy_token', true)"
                )
            ).scalar()
            return bool(
                marker
                and hmac.compare_digest(str(marker), token)
                and hmac.compare_digest(
                    hashlib.sha256(token.encode("utf-8")).hexdigest(),
                    str(policy.app_token_hash or ""),
                )
            )
        except Exception:
            logger.exception("Transport override policy token verification failed")
            return False

    @classmethod
    def ttl_management_available(cls) -> bool:
        """Whether grant/renew controls are enabled and DB token compatibility holds."""
        return bool(
            cls.ttl_mutations_enabled()
            and cls.policy_connection_authenticated()
        )

    @classmethod
    def ttl_enabled(cls) -> bool:
        """Return whether strict expiry semantics are active.

        The environment flag opens grant/renewal controls only after transition.
        The one-way DB seal independently keeps strict expiry semantics active
        after that flag is switched off or rolled back.
        """
        return bool(cls.ttl_mutations_enabled() or cls.ttl_enforcement_locked())

    @classmethod
    def require_ttl_enabled(cls) -> None:
        # Do not use ttl_enabled() here: a permanent expiry seal must not
        # accidentally re-enable creation of new grants when the grant flag
        # has been switched off.
        if not cls.ttl_mutations_enabled():
            raise OverrideFeatureDisabledError(
                "New time-bound grants and renewals are disabled. Strict expiry "
                "enforcement remains active after the permanent safety seal."
            )
        if cls.ttl_enforcement_locked() and not cls.policy_connection_authenticated():
            raise OverrideFeatureDisabledError(
                "This application connection does not have the deployment token "
                "required by the sealed Transport override policy."
            )

    @staticmethod
    def override_snapshot(driver: Any) -> dict:
        metadata = getattr(driver, "driver_metadata", None)
        if not isinstance(metadata, dict):
            return {}
        value = metadata.get("admin_online_override")
        return dict(value) if isinstance(value, dict) else {}

    @staticmethod
    def _blocked(driver: Any) -> bool:
        if not driver or bool(getattr(driver, "is_deleted", False)):
            return True
        return _value(getattr(driver, "compliance_status", None)) in BLOCKED_STATES

    @staticmethod
    def _has_finite_grant_fields(override: dict) -> bool:
        """Treat even empty finite-grant markers as evidence of a TTL record."""
        return any(
            key in override
            for key in (
                "grant_id", "granted_at", "expires_at", "duration_hours",
                "purpose", "legacy_transition",
            )
        )

    @staticmethod
    def _finite_grant_audit_exists(driver_id: int) -> bool:
        """Check immutable history for a grant, renewal or legacy transition."""
        from app.transport.models import TransportAdminOverrideEvent

        try:
            return (
                TransportAdminOverrideEvent.query
                .filter(
                    TransportAdminOverrideEvent.driver_id == int(driver_id),
                    TransportAdminOverrideEvent.event_type.in_([
                        "grant", "renew", "legacy_transition",
                    ]),
                )
                .order_by(TransportAdminOverrideEvent.id.desc())
                .first()
                is not None
            )
        except Exception:
            # An unavailable ledger is uncertainty: never reopen the legacy
            # indefinite compatibility path.
            logger.exception(
                "Could not verify immutable override event history for driver %s; failing closed",
                driver_id,
            )
            return True


    @staticmethod
    def _testing_mode() -> bool:
        try:
            from flask import current_app, has_app_context
            return bool(has_app_context() and current_app.config.get("TESTING", False))
        except RuntimeError:
            return False

    @staticmethod
    def _purpose(value: Any) -> str:
        purpose = str(value or "").strip().lower()
        if purpose not in {"system_verification_failure", "controlled_testing"}:
            raise ValidationError(
                "Choose a supported override purpose: system verification failure or controlled testing.",
                field="purpose",
            )
        if purpose == "controlled_testing" and not AdminOnlineOverrideService._testing_mode():
            raise ValidationError(
                "Controlled-testing overrides are allowed only when TESTING=True.",
                field="purpose",
            )
        return purpose

    @classmethod
    def _grant_metadata_error(cls, override: dict) -> Optional[str]:
        """Return a stable failure reason for malformed finite-grant metadata."""
        if not isinstance(override, dict):
            return "override_metadata_is_not_an_object"
        if override.get("enabled") is not True:
            return "enabled_flag_is_not_boolean_true"

        raw_grant_id = override.get("grant_id")
        if not isinstance(raw_grant_id, str):
            return "missing_grant_id"
        grant_id = raw_grant_id.strip()
        if not grant_id or len(grant_id) > 128:
            return "missing_or_invalid_grant_id"

        raw_reason = override.get("reason")
        if not isinstance(raw_reason, str):
            return "invalid_reason"
        reason = raw_reason.strip()
        if not 10 <= len(reason) <= 500:
            return "invalid_reason"

        raw_purpose = override.get("purpose")
        if not isinstance(raw_purpose, str):
            return "missing_or_invalid_purpose"
        purpose = raw_purpose.strip().lower()
        if purpose not in OVERRIDE_PURPOSES:
            return "missing_or_invalid_purpose"
        if purpose == "controlled_testing" and not cls._testing_mode():
            return "controlled_testing_grant_outside_test_mode"

        raw_grantor = override.get("by")
        if isinstance(raw_grantor, bool):
            return "invalid_grantor"
        if isinstance(raw_grantor, int):
            grantor_id = raw_grantor
        elif isinstance(raw_grantor, str) and raw_grantor.strip().isdigit():
            grantor_id = int(raw_grantor.strip())
        else:
            return "missing_or_invalid_grantor"
        if grantor_id <= 0:
            return "invalid_grantor"

        raw_duration = override.get("duration_hours")
        if isinstance(raw_duration, bool):
            return "invalid_duration"
        if isinstance(raw_duration, int):
            duration = raw_duration
        elif isinstance(raw_duration, str) and raw_duration.strip() in {"24", "72", "168"}:
            duration = int(raw_duration.strip())
        else:
            return "invalid_duration"
        if duration not in OVERRIDE_DURATIONS_HOURS:
            return "invalid_duration"

        granted_at = _parse_utc(override.get("granted_at") or override.get("at"))
        expires_at = _parse_utc(override.get("expires_at"))
        if granted_at is None:
            return "missing_or_invalid_grant_timestamp"
        if expires_at is None:
            return "missing_or_invalid_expiry"
        if expires_at != granted_at + timedelta(hours=duration):
            return "expiry_does_not_match_grant_duration"
        return None

    @classmethod
    def is_active(cls, driver: Any, *, now: Optional[datetime] = None) -> bool:
        """Return whether a valid override is active at this exact instant.

        The rollout flag controls new grants, not validity of finite grants
        already issued. Only old pre-TTL records with no finite markers retain
        compatibility while the separately approved inventory/transition runs.
        """
        override = cls.override_snapshot(driver)
        if override.get("enabled") is not True or cls._blocked(driver):
            return False

        if not cls._has_finite_grant_fields(override):
            # A stripped/corrupted JSON projection must not become an
            # indefinite legacy grant when durable audit proves it was finite.
            if cls._finite_grant_audit_exists(getattr(driver, "id", 0)):
                return False
            return not cls.ttl_enabled()

        if cls._grant_metadata_error(override):
            return False
        expires_at = _parse_utc(override.get("expires_at"))
        try:
            return _utc_now(now) < expires_at
        except (TypeError, ValueError):
            return False

    @classmethod
    def requires_normal_reactivation(
        cls, driver: Any, *, now: Optional[datetime] = None
    ) -> bool:
        """Block stale online state until a successful normal go-live transition.

        A later normal_go_live_at is the only way to re-enter supply after an
        override expires or is manually revoked. This makes the worker cleanup,
        not the enforcement boundary.
        """
        if cls.is_active(driver, now=now):
            return False

        raw_metadata = getattr(driver, "driver_metadata", None)
        if not isinstance(raw_metadata, dict) or "admin_online_override" not in raw_metadata:
            return False
        raw_override = raw_metadata.get("admin_online_override")
        if not isinstance(raw_override, dict):
            # Malformed override objects must never leave a driver matchable.
            return True
        override = dict(raw_override)
        has_override_history = bool(
            any(key in override for key in (
                "grant_id", "granted_at", "expires_at", "duration_hours",
                "purpose", "legacy_transition", "expired_at", "revoked_at",
                "at", "by", "reason",
            ))
            or ("enabled" in override and override.get("enabled") is not False)
        )
        if not has_override_history:
            return False

        # expires_at is the policy boundary; expired_at is the worker's
        # later cleanup timestamp. Comparing normal_go_live_at against
        # expired_at would incorrectly invalidate a valid normal reactivation
        # that occurred after expiry but before the delayed worker ran.
        terminal_at = (
            _parse_utc(override.get("revoked_at"))
            or _parse_utc(override.get("expires_at"))
            or _parse_utc(override.get("expired_at"))
            or _parse_utc(override.get("at"))
        )
        normal_at = _parse_utc(override.get("normal_go_live_at"))
        if terminal_at is not None and normal_at is not None and normal_at > terminal_at:
            return False
        return True

    @staticmethod
    def _reason(reason: Any) -> str:
        value = str(reason or "").strip()
        if not 10 <= len(value) <= 500:
            raise ValidationError(
                "A meaningful reason of 10–500 characters is required.",
                field="reason",
            )
        return value

    @staticmethod
    def _duration(value: Any) -> int:
        # Accept only exact integer choices (or their exact string values).
        # Never truncate a float such as 24.5 to a valid-looking 24-hour grant.
        if isinstance(value, bool):
            raise ValidationError("Choose exactly 24, 72, or 168 hours.", field="duration_hours")
        if isinstance(value, int):
            duration = value
        elif isinstance(value, str) and value.strip() in {"24", "72", "168"}:
            duration = int(value.strip())
        else:
            raise ValidationError("Choose exactly 24, 72, or 168 hours.", field="duration_hours")
        if duration not in OVERRIDE_DURATIONS_HOURS:
            raise ValidationError("Choose exactly 24, 72, or 168 hours.", field="duration_hours")
        return duration

    @classmethod
    def _authorized_actor(cls, actor):
        if actor is None:
            raise OverrideAuthorizationError("Authentication is required.")
        try:
            # SQLAlchemy keeps a mapped object's primary-key identity available
            # even after its session expires or detaches it. Avoid evaluating
            # Flask-Login's is_authenticated/is_active properties on mapped
            # objects: they may refresh a detached ORM instance before we can
            # reload and authorize it from persisted state.
            from sqlalchemy import inspect as sa_inspect
            actor_state = sa_inspect(actor, raiseerr=False)
            if actor_state is None:
                if not getattr(actor, "is_authenticated", False):
                    raise OverrideAuthorizationError("Authentication is required.")
                raw_actor_id = getattr(actor, "id", None)
            else:
                identity = getattr(actor_state, "identity", None)
                raw_actor_id = identity[0] if identity else None
            actor_id = int(raw_actor_id)
        except (TypeError, ValueError, AttributeError):
            raise OverrideAuthorizationError("Authenticated actor is invalid.")

        from app.identity.models.user import User

        # Refresh the persisted role relationships; a stale browser/session role
        # must not preserve authority after a role is removed. Role names alone
        # are insufficient: this control is restricted to global roles.
        fresh = (
            db.session.query(User)
            .options(joinedload(User.roles))
            .populate_existing()
            .filter(User.id == actor_id)
            .first()
        )
        if fresh is None or not getattr(fresh, "is_active", False):
            raise OverrideAuthorizationError("The authenticated actor is inactive.")
        if getattr(fresh, "is_deleted", False):
            raise OverrideAuthorizationError("The authenticated actor is unavailable.")

        global_roles = {
            str(getattr(getattr(user_role, "role", None), "name", "") or "").strip().lower()
            for user_role in (fresh.roles or [])
            if str(getattr(getattr(user_role, "role", None), "scope", "") or "").strip().lower() == "global"
        }
        active_role = None
        try:
            from flask import has_request_context, session
            if has_request_context():
                active_role = str(session.get("active_global_role") or "").strip().lower()
        except RuntimeError:
            active_role = None

        if active_role:
            # A currently selected but unauthorized role must not silently
            # elevate a different dormant global role.
            authorized_roles = {active_role} if active_role in global_roles else set()
        else:
            authorized_roles = global_roles

        if not (authorized_roles & OVERRIDE_ROLES):
            raise OverrideAuthorizationError(
                "Only global owner, super_admin, admin, transport_admin, or moderator "
                "may manage a Transport online override."
            )

        # Respect the trusted server-selected organisation context when one is
        # active. No request-supplied organisation id is used. Import failure
        # must not silently disable the organisation boundary.
        from app.transport.services.driver_review_service import DriverReviewService
        return fresh, DriverReviewService

    @classmethod
    def authorize_actor(cls, actor):
        """Public read-control check using the same service-level global-role gate."""
        fresh, _review_service = cls._authorized_actor(actor)
        return fresh

    @classmethod
    def _enforce_active_organisation(cls, driver, actor) -> None:
        """Apply the canonical Driver Review organisation boundary to override reads.

        Resolve the actor and their active global role again at the service
        boundary. The organisation is obtained only from trusted server-side
        context; request parameters cannot widen this driver lookup.
        """
        fresh_actor, review_service = cls._authorized_actor(actor)
        from app.transport.services.driver_review_service import (
            DriverReviewAuthorizationError,
        )
        try:
            review_service._enforce_active_organisation(driver, fresh_actor)
        except DriverReviewAuthorizationError as exc:
            raise OverrideAuthorizationError(str(exc)) from exc

    @classmethod
    def _assert_module_enabled(cls) -> None:
        try:
            from flask import current_app, has_app_context
            if has_app_context() and not current_app.config.get("MODULE_FLAGS", {}).get("transport", False):
                raise OverrideAuthorizationError("Transport module is disabled.")
        except RuntimeError:
            return

    @staticmethod
    def _audit(
        *,
        driver, actor_id: Optional[int], event: str, old_state: dict,
        new_state: dict, reason: Optional[str], now: datetime,
    ) -> None:
        from app.audit.comprehensive_audit import DataChangeLog
        from app.transport.models import TransportAdminOverrideEvent

        recorded_state = {
            **new_state,
            "driver_code": driver.driver_code,
            "actor_user_id": actor_id,
            "actor_type": "user" if actor_id is not None else "system",
            "reason": reason,
            "recorded_at": now.isoformat(),
        }
        DataChangeLog.log_change(
            entity_type="transport_driver",
            entity_id=str(driver.id),
            operation=f"driver_admin_online_override_{event}",
            old_value=old_state,
            new_value=recorded_state,
            changed_by=actor_id,
            extra_data={
                "workflow": OVERRIDE_NODE,
                "driver_code": driver.driver_code,
                "grant_id": new_state.get("grant_id") or old_state.get("grant_id"),
                "actor_type": "user" if actor_id is not None else "system",
            },
        )

        # Durable, transaction-local evidence. It deliberately has no FK to
        # the driver/user so deletion cannot cascade away grant history.
        projection = AdminOnlineOverrideService.override_snapshot(driver)
        grant_id = (
            new_state.get("grant_id")
            or old_state.get("grant_id")
            or projection.get("grant_id")
        )
        purpose = (
            new_state.get("purpose")
            or old_state.get("purpose")
            or projection.get("purpose")
        )
        duration_raw = (
            new_state.get("duration_hours")
            or old_state.get("duration_hours")
            or projection.get("duration_hours")
        )
        try:
            duration_hours = int(duration_raw) if duration_raw is not None else None
        except (TypeError, ValueError):
            duration_hours = None
        if isinstance(duration_raw, bool) or duration_hours not in (24, 72, 168):
            duration_hours = None

        granted_at = _parse_utc(
            new_state.get("granted_at")
            or new_state.get("at")
            or old_state.get("granted_at")
            or old_state.get("at")
            or projection.get("granted_at")
            or projection.get("at")
        )
        expires_at = _parse_utc(
            new_state.get("expires_at")
            or old_state.get("expires_at")
            or projection.get("expires_at")
        )
        event_at = _parse_utc(now.isoformat()) or now
        db.session.add(TransportAdminOverrideEvent(
            event_uuid=str(uuid.uuid4()),
            driver_id=int(driver.id),
            driver_code=str(driver.driver_code or "")[:20] or None,
            event_type=str(event),
            grant_id=str(grant_id)[:128] if grant_id else None,
            actor_user_id=int(actor_id) if actor_id is not None else None,
            purpose=str(purpose)[:64] if purpose else None,
            duration_hours=duration_hours,
            granted_at=granted_at,
            expires_at=expires_at,
            event_at=event_at,
            reason=str(reason)[:500] if reason is not None else None,
            payload={
                "old_state": old_state if isinstance(old_state, dict) else {},
                "new_state": recorded_state,
            },
        ))

    @classmethod
    def _fallback_admin_user_id(cls) -> Optional[int]:
        """Resolve one active platform Transport administrator for legacy fallback."""
        from app.identity.models.user import User, UserRole
        from app.identity.models.roles_permission import Role
        row = (
            db.session.query(User.id)
            .join(UserRole, UserRole.user_id == User.id)
            .join(Role, Role.id == UserRole.role_id)
            .filter(
                Role.scope == "global",
                Role.name.in_(tuple(OVERRIDE_ROLES)),
                User.is_active.is_(True),
                User.is_deleted.is_(False),
            )
            .order_by(Role.level.desc(), User.id.asc())
            .first()
        )
        return int(row[0]) if row else None

    @classmethod
    def _stage_notifications(
        cls, *, driver, event: str, grant: dict, reason: str,
        admin_user_ids: list[int], now: datetime, forced_offline: bool = False,
        allow_unavailable_recipients: bool = False,
    ) -> list:
        """Persist recipient notices in the business transaction.

        Grant/revoke/first-use operations require active recipients. Expiry and
        reminder workers may encounter deactivated accounts; they still commit
        the safety transition, leave an in-app row for any existing account,
        notify an active authorized administrator where possible, and audit
        unavailable recipients rather than blocking expiry.
        """
        from app.audit.comprehensive_audit import DataChangeLog
        from app.identity.models.user import User
        from app.transport.services.driver_review_service import DriverReviewService

        driver_user_id = int(driver.user_id) if getattr(driver, "user_id", None) else None
        driver_user = (
            User.query.filter_by(id=driver_user_id).first()
            if driver_user_id is not None else None
        )
        driver_account_active = bool(
            driver_user
            and getattr(driver_user, "is_active", False)
            and not getattr(driver_user, "is_deleted", False)
        )
        if not driver_account_active and not allow_unavailable_recipients:
            raise OverrideConflictError(
                "The driver account is unavailable; the override event cannot be notified."
            )

        requested_admin_ids = []
        for value in admin_user_ids:
            try:
                if value:
                    requested_admin_ids.append(int(value))
            except (TypeError, ValueError):
                continue
        requested_admin_ids = list(dict.fromkeys(requested_admin_ids))

        active_admin_ids = []
        if requested_admin_ids:
            active_admin_ids = [
                int(row[0])
                for row in db.session.query(User.id).filter(
                    User.id.in_(requested_admin_ids),
                    User.is_active.is_(True),
                    User.is_deleted.is_(False),
                ).all()
            ]

        missing_admin_ids = sorted(set(requested_admin_ids) - set(active_admin_ids))
        fallback_used = False
        if missing_admin_ids or not active_admin_ids:
            fallback_id = cls._fallback_admin_user_id()
            if fallback_id and fallback_id not in active_admin_ids:
                active_admin_ids.append(fallback_id)
                fallback_used = True
        if not active_admin_ids and not allow_unavailable_recipients:
            raise OverrideConflictError(
                "No active authorized Transport administrator is available "
                "to receive the required override notification."
            )

        recipients = []
        if driver_user is not None:
            recipients.append((driver_user_id, "driver"))
        recipients.extend((value, "admin") for value in active_admin_ids)
        unique = []
        seen = set()
        for user_id, recipient_kind in recipients:
            if user_id not in seen:
                unique.append((user_id, recipient_kind))
                seen.add(user_id)

        undeliverable = []
        if not driver_account_active:
            undeliverable.append("driver_account_unavailable")
        if missing_admin_ids:
            undeliverable.append("original_grantor_unavailable")
        if not active_admin_ids:
            undeliverable.append("no_active_authorized_admin_recipient")

        grant_id = str(
            grant.get("grant_id")
            or (
                "legacy-"
                + str(driver.driver_code)
                + "-"
                + hashlib.sha256(
                    str(grant.get("at") or grant.get("granted_at") or "unknown").encode("utf-8")
                ).hexdigest()[:16]
            )
        )
        expires_at = str(grant.get("expires_at") or "unknown / invalid")
        duration = grant.get("duration_hours")
        labels = {
            "grant": ("Temporary admin override granted", "Your driver account has a temporary administrative online override."),
            "renew": ("Temporary admin override renewed", "Your temporary administrative online override has been renewed."),
            "legacy_transition": ("Legacy override transition period started", "Your existing administrative override has entered a one-time transition grace period."),
            "first_online": ("Driver went online using an override", "The driver has gone online using the temporary administrative override."),
            "reminder_24h": ("Driver override expires in 24 hours", "The temporary administrative override is approaching its expiry."),
            "revoke": ("Temporary admin override revoked", "The temporary administrative override has been revoked."),
            "expire": ("Temporary admin override expired", "The temporary administrative override has expired."),
        }
        title, lead = labels[event]
        if event in {"grant", "renew", "legacy_transition"}:
            message = lead + f" Reason: {reason}. It expires at {expires_at} UTC."
        elif event == "first_online":
            message = lead + f" Reason: {reason}. The exception expires at {expires_at} UTC."
        elif event == "reminder_24h":
            message = lead + f" Reason: {reason}. Exact expiry: {expires_at} UTC."
        elif event == "revoke":
            message = lead + f" Reason: {reason}. Driver taken offline and unavailable."
        else:
            status_text = (
                "The driver has since reactivated through normal go-live requirements."
                if grant.get("normal_reactivated") else
                "The driver was taken offline and made unavailable."
                if forced_offline else
                "The driver is subject to the normal go-live requirements."
            )
            message = (
                lead
                + f" Original reason: {reason or 'No reason was recorded'}. "
                + f"Expiry: {expires_at} UTC. {status_text}"
            )

        notifications = []
        for user_id, recipient_kind in unique:
            recipient_title = title if recipient_kind == "driver" else f"{title}: {driver.driver_code}"
            link = (
                "/transport/driver-dashboard"
                if recipient_kind == "driver"
                else f"/transport/admin/drivers/{driver.driver_code}/detail"
            )
            idempotency_key = f"{OVERRIDE_PREFIX}:{grant_id}:{event}:user:{user_id}"
            account_unavailable = (
                recipient_kind == "driver" and not driver_account_active
            )
            notice = DriverReviewService._add_in_app_notification(
                user_id=user_id,
                notification_type=(
                    "system_alert" if recipient_kind == "driver"
                    else "admin_notification"
                ),
                title=recipient_title,
                message=message,
                link=link,
                idempotency_key=idempotency_key,
                data={
                    "event": f"transport_admin_override_{event}",
                    "driver_code": driver.driver_code,
                    "grant_id": grant_id,
                    "reason": reason,
                    "duration_hours": duration,
                    "purpose": grant.get("purpose"),
                    "expires_at": grant.get("expires_at"),
                    "forced_offline": bool(forced_offline),
                    "admin_recipient_fallback_used": fallback_used,
                    "unavailable_original_grantor": bool(missing_admin_ids),
                    "recipient_account_unavailable": account_unavailable,
                },
                priority="high" if event in {"grant", "revoke", "expire", "first_online"} else "normal",
            )
            if notice is not None and not account_unavailable:
                notifications.append(notice)

        if undeliverable:
            DataChangeLog.log_change(
                entity_type="transport_driver",
                entity_id=str(driver.id),
                operation="driver_admin_online_override_notification_recipient_unavailable",
                old_value=None,
                new_value={
                    "event": event,
                    "driver_code": driver.driver_code,
                    "grant_id": grant_id,
                    "undeliverable": undeliverable,
                    "requested_admin_user_ids": requested_admin_ids,
                    "active_admin_user_ids": active_admin_ids,
                    "recorded_at": now.isoformat(),
                },
                changed_by=None,
                extra_data={
                    "workflow": OVERRIDE_NODE,
                    "notification_event": event,
                    "undeliverable": undeliverable,
                },
            )
        return notifications

    @classmethod
    def _dispatch(cls, notifications) -> None:
        from app.transport.services.driver_review_service import DriverReviewService
        DriverReviewService.dispatch_notifications(notifications)

    @staticmethod
    def _invalidate(driver_id: int) -> None:
        try:
            from app.transport.services.provider_service import get_provider_service
            service = get_provider_service()
            service._invalidate_driver_caches(int(driver_id))
            service._invalidate_available_drivers_cache()
        except Exception:
            logger.exception(
                "Override state committed but cache invalidation failed for driver %s",
                driver_id,
            )

    @classmethod
    def _fresh_actor_and_scope(cls, actor, driver):
        fresh, review_service = cls._authorized_actor(actor)
        if review_service is not None:
            review_service._enforce_active_organisation(driver, fresh)
        return fresh

    @classmethod
    def transition(cls, **kwargs) -> dict:
        """Run one lifecycle transition and roll back every pre-commit failure."""
        try:
            return cls._transition(**kwargs)
        except Exception:
            db.session.rollback()
            raise

    @classmethod
    def _transition(
        cls, *, driver_code: str, action: str, actor,
        reason: Any, duration_hours: Any = None, purpose: Any = None,
        now: Optional[datetime] = None,
    ) -> dict:
        """Grant, renew or revoke one override and atomically persist audit/inbox."""
        cls._assert_module_enabled()
        # Always resolve the actor's current persisted global role before
        # evaluating feature gates or request semantics. This keeps the
        # service boundary authoritative even when rollout is disabled:
        # unauthorized callers must be denied as unauthorized, not receive
        # a feature-state response that can mask a missing permission.
        cls.authorize_actor(actor)
        action = str(action or "").strip().lower()
        if action not in {"grant", "renew", "revoke"}:
            raise ValidationError("Unsupported override action.", field="action")
        # New grants and renewals stay disabled until strict TTL cutover. A
        # separately authorized manual revocation remains available during
        # the inventory window so an administrator can safely end a legacy
        # indefinite exception before it is transitioned.
        if action in {"grant", "renew"}:
            cls.require_ttl_enabled()
        clean_reason = cls._reason(reason)

        duration = None
        clean_purpose = None
        if action in {"grant", "renew"}:
            duration = cls._duration(duration_hours)
            clean_purpose = cls._purpose(purpose)

        current_time = _utc_now(now)
        driver_query = DriverProfile.query.filter_by(
            driver_code=str(driver_code).strip(),
        )
        if action != "revoke":
            driver_query = driver_query.filter(DriverProfile.is_deleted.is_(False))
        driver = driver_query.with_for_update().first()
        if driver is None:
            raise NotFoundError(
                message="Driver not found.",
                resource_type="driver",
                resource_id=driver_code,
            )
        fresh_actor = cls._fresh_actor_and_scope(actor, driver)
        if cls._blocked(driver) and action in {"grant", "renew"}:
            raise ValidationError(
                "Deleted or blocked drivers cannot receive or renew an online override.",
                field="compliance_status",
            )

        metadata = dict(driver.driver_metadata or {})
        raw_old = metadata.get("admin_online_override")
        old = dict(raw_old) if isinstance(raw_old, dict) else (
            {"enabled": True, "malformed_original_type": type(raw_old).__name__}
            if raw_old is not None else {}
        )
        old_state = {
            "grant_id": old.get("grant_id"),
            "enabled": bool(old.get("enabled")),
            "expires_at": old.get("expires_at"),
            "is_online": bool(driver.is_online),
            "is_available": bool(driver.is_available),
        }
        old_active = cls.is_active(driver, now=current_time)
        old_expiry = _parse_utc(old.get("expires_at"))
        old_schema_valid = cls._grant_metadata_error(old) is None

        if action == "grant" and old_active:
            raise OverrideConflictError("An active override already exists; use explicit renewal.")
        if action in {"grant", "renew"} and old and old.get("enabled") is not False and not old_active:
            if not old_schema_valid:
                raise OverrideConflictError(
                    "An enabled legacy or malformed override requires the approved "
                    "read-only inventory and explicit transition before replacement."
                )
            if old_expiry is None or current_time < old_expiry:
                raise OverrideConflictError(
                    "The current enabled override is not a valid expired grant."
                )
            # Renewal after expiry is a new grant, not resurrection. Link the
            # new grant to the completed prior grant but calculate a new expiry.
            if action == "renew":
                action = "grant"

        if action == "renew" and not old_active:
            # No existing active grant means the requested renewal is a new grant.
            action = "grant"

        if action == "grant" and old and cls.requires_normal_reactivation(driver, now=current_time):
            raise OverrideConflictError(
                "The previous override is expired, revoked or malformed; the driver must "
                "complete normal go-live reactivation before a new exception can be granted."
            )

        if action == "revoke":
            # Revocation is the safe terminal action: permit it for any
            # non-terminal override projection, including malformed flags,
            # expired-but-not-yet-swept grants and blocked/deleted drivers.
            manual_revoke_candidate = bool(old) and old.get("enabled") is not False
            if not manual_revoke_candidate:
                raise OverrideConflictError("There is no active override to revoke.")
            grant = dict(old)
            grant.update({
                "enabled": False,
                "revoked_at": current_time.isoformat(),
                "revoked_by": int(fresh_actor.id),
                "revocation_reason": clean_reason,
                "normal_go_live_at": None,
            })
            metadata["admin_online_override"] = grant
            driver.driver_metadata = metadata
            driver.is_online = False
            driver.is_available = False
            db.session.add(driver)
            cls._audit(
                driver=driver, actor_id=int(fresh_actor.id), event="revoke",
                old_state=old_state,
                new_state={
                    "grant_id": grant.get("grant_id"),
                    "enabled": False,
                    "expires_at": grant.get("expires_at"),
                    "is_online": False,
                    "is_available": False,
                },
                reason=clean_reason, now=current_time,
            )
            admin_ids = [grant.get("by"), fresh_actor.id]
            if not grant.get("by"):
                fallback = cls._fallback_admin_user_id()
                if fallback:
                    admin_ids.append(fallback)
            notices = cls._stage_notifications(
                driver=driver, event="revoke", grant=grant,
                reason=clean_reason, admin_user_ids=admin_ids,
                now=current_time,
                forced_offline=True,
                allow_unavailable_recipients=True,
            )
            db.session.commit()
            cls._invalidate(driver.id)
            cls._dispatch(notices)
            return cls._result(driver, grant, action="revoke")

        previous_grant_id = old.get("grant_id") if old else None
        grant_id = str(uuid.uuid4())
        granted_at = current_time
        expires_at = granted_at + timedelta(hours=duration)
        grant = {
            "enabled": True,
            "grant_id": grant_id,
            "by": int(fresh_actor.id),
            "at": granted_at.isoformat(),
            "granted_at": granted_at.isoformat(),
            "reason": clean_reason,
            "purpose": clean_purpose,
            "duration_hours": duration,
            "expires_at": expires_at.isoformat(),
            "first_used_at": None,
            "previous_grant_id": previous_grant_id if action == "renew" else None,
            "legacy_transition": False,
        }
        metadata["admin_online_override"] = grant
        driver.driver_metadata = metadata
        # A grant is not a go-live command. Keep the driver explicitly offline;
        # the override only changes qualification for a later, separate action.
        driver.is_online = False
        driver.is_available = True
        db.session.add(driver)

        cls._audit(
            driver=driver, actor_id=int(fresh_actor.id), event=action,
            old_state=old_state,
            new_state={
                "grant_id": grant_id,
                "previous_grant_id": grant.get("previous_grant_id"),
                "enabled": True,
                "duration_hours": duration,
                "purpose": clean_purpose,
                "granted_at": granted_at.isoformat(),
                "expires_at": expires_at.isoformat(),
                "is_online": False,
                "is_available": True,
            },
            reason=clean_reason, now=current_time,
        )
        admin_ids = [fresh_actor.id, old.get("by") if action == "renew" else None]
        fallback = None
        if not fresh_actor.id:
            fallback = cls._fallback_admin_user_id()
            if fallback:
                admin_ids.append(fallback)
        notices = cls._stage_notifications(
            driver=driver, event=action, grant=grant,
            reason=clean_reason, admin_user_ids=admin_ids,
            now=current_time,
        )
        db.session.commit()
        cls._invalidate(driver.id)
        cls._dispatch(notices)
        return cls._result(driver, grant, action=action)

    @classmethod
    def inventory_legacy_overrides(cls, *, actor) -> dict:
        """Read-only, fail-closed inventory of every active-looking override."""
        cls._assert_module_enabled()
        fresh_actor, review_service = cls._authorized_actor(actor)

        from app.audit.comprehensive_audit import DataChangeLog
        from app.transport.models import DriverProfile, DriverVehicleHistory

        # Use the JSONB key-existence operator, not a boolean cast. It
        # catches malformed values while avoiding a full scan of profiles
        # that have never carried an override projection.
        rows = (
            DriverProfile.query
            .filter(DriverProfile.driver_metadata.has_key("admin_online_override"))
            .order_by(DriverProfile.driver_code.asc())
            .all()
        )
        counts = {
            "enabled_total": 0,
            "legacy_indefinite": 0,
            "malformed_timebound": 0,
            "malformed_enabled_flag": 0,
            "malformed_override_metadata": 0,
            "audit_projection_mismatch": 0,
            "finite_active": 0,
            "finite_expired": 0,
            "blocked": 0,
        }
        items = []
        for driver in rows:
            driver_metadata = getattr(driver, "driver_metadata", None)
            if not isinstance(driver_metadata, dict) or "admin_online_override" not in driver_metadata:
                continue

            raw_override = driver_metadata.get("admin_online_override")
            override = dict(raw_override) if isinstance(raw_override, dict) else {}
            if isinstance(raw_override, dict) and raw_override.get("enabled") is False:
                continue

            counts["enabled_total"] += 1
            metadata_error = None
            audit_projection_mismatch = False
            expires_at = _parse_utc(override.get("expires_at"))

            if not isinstance(raw_override, dict):
                category = "malformed_override_metadata"
                metadata_error = "override_metadata_is_not_an_object"
            elif override.get("enabled") is not True:
                category = "malformed_enabled_flag"
                metadata_error = "enabled_flag_is_not_boolean_true"
            else:
                finite_markers = cls._has_finite_grant_fields(override)
                finite_audit = cls._finite_grant_audit_exists(driver.id)
                audit_projection_mismatch = finite_audit and not finite_markers
                if audit_projection_mismatch:
                    category = "malformed_timebound"
                    metadata_error = "finite_grant_audit_without_finite_current_projection"
                    counts["audit_projection_mismatch"] += 1
                else:
                    metadata_error = cls._grant_metadata_error(override)
                    if metadata_error:
                        category = (
                            "legacy_indefinite"
                            if not finite_markers and not finite_audit
                            else "malformed_timebound"
                        )
                    elif expires_at is not None and _utc_now() >= expires_at:
                        category = "finite_expired"
                    else:
                        category = "finite_active"

            if review_service is not None:
                review_service._enforce_active_organisation(driver, fresh_actor)
            blocked = cls._blocked(driver)
            if blocked:
                counts["blocked"] += 1
            counts[category] += 1

            active_assignment_count = (
                db.session.query(DriverVehicleHistory.id)
                .filter(
                    DriverVehicleHistory.driver_id == driver.id,
                    DriverVehicleHistory.ended_at.is_(None),
                    DriverVehicleHistory.is_deleted.is_(False),
                )
                .count()
            )
            first_use_audit = (
                DataChangeLog.query.filter_by(
                    entity_type="transport_driver",
                    entity_id=str(driver.id),
                    operation="driver_admin_online_override_first_online",
                )
                .order_by(DataChangeLog.id.asc())
                .first()
            )
            try:
                original_grantor_id = int(override.get("by"))
            except (TypeError, ValueError):
                original_grantor_id = None

            items.append({
                "driver_code": driver.driver_code,
                "category": category,
                "metadata_error": metadata_error,
                "original_grantor_user_id": original_grantor_id,
                "original_grant_timestamp": override.get("at") or override.get("granted_at"),
                "original_reason": override.get("reason"),
                "current_online": bool(driver.is_online),
                "current_available": bool(driver.is_available),
                "compliance_status": _value(driver.compliance_status),
                "blocked_or_deleted": blocked,
                "active_vehicle_assignment_count": active_assignment_count,
                "organisation_ids": sorted(
                    review_service._driver_organisation_ids(driver)
                ),
                "first_use_established": first_use_audit is not None,
                "first_used_at": (
                    (first_use_audit.new_value or {}).get("first_used_at")
                    if first_use_audit is not None else None
                ),
                "existing_grant_id": override.get("grant_id"),
                "existing_expires_at": override.get("expires_at"),
            })

        return {
            "read_only": True,
            "ttl_feature_enabled": cls.ttl_mutations_enabled(),
            "ttl_enforcement_active": cls.ttl_enabled(),
            "counts": counts,
            "items": items,
        }

    @classmethod
    def seal_ttl_enforcement(
        cls, *, actor, approval_reference: Optional[str] = None,
        lock_reason: Optional[str] = None, apply: bool = False,
    ) -> dict:
        """One-way seal expiry under a DB lock shared with every driver write.

        The policy singleton is locked FOR UPDATE before inventory. The
        driver_profiles trigger takes FOR SHARE for all writes, so an update
        cannot cross the inventory/seal boundary unnoticed.
        """
        cls._assert_module_enabled()
        fresh_actor, _review_service = cls._authorized_actor(actor)

        global_roles = {
            str(getattr(getattr(item, "role", None), "name", "") or "").strip().lower()
            for item in (fresh_actor.roles or [])
            if str(getattr(getattr(item, "role", None), "scope", "") or "").strip().lower() == "global"
        }
        elevated_roles = {"owner", "super_admin"}
        if not (global_roles & elevated_roles):
            raise OverrideAuthorizationError(
                "Permanently sealing override expiry requires a global owner or super_admin."
            )
        try:
            from flask import has_request_context, session
            if has_request_context():
                active_role = str(session.get("active_global_role") or "").strip().lower()
                if active_role and active_role not in elevated_roles:
                    raise OverrideAuthorizationError(
                        "Select the owner or super_admin global role to seal override expiry."
                    )
        except RuntimeError:
            pass

        approval = str(approval_reference or "").strip()
        clean_reason = cls._reason(lock_reason) if apply else None
        if apply and (not approval or len(approval) > 200):
            raise ValidationError(
                "An approval reference of 1–200 characters is required.",
                field="approval_reference",
            )

        try:
            from flask import current_app
            configured_ttl = bool(
                current_app.config.get("TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED", False)
            )
        except RuntimeError:
            configured_ttl = False
        if not configured_ttl:
            raise OverrideFeatureDisabledError(
                "Enable TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED only after the reviewed "
                "legacy transition, then seal strict expiry."
            )
        try:
            from flask import current_app
            policy_token = str(
                current_app.config.get("TRANSPORT_OVERRIDE_POLICY_TOKEN") or ""
            ).strip()
        except RuntimeError:
            policy_token = ""
        if len(policy_token.encode("utf-8")) < 32:
            raise OverrideConflictError(
                "A deployment-managed TRANSPORT_OVERRIDE_POLICY_TOKEN of at least "
                "32 bytes is required before strict expiry can be sealed."
            )
        policy_token_hash = hashlib.sha256(
            policy_token.encode("utf-8")
        ).hexdigest()
        if db.engine.dialect.name != "postgresql":
            raise OverrideConflictError(
                "The permanent Transport override seal requires PostgreSQL row-lock and trigger enforcement."
            )

        from app.transport.models import TransportAdminOverridePolicy
        try:
            policy = (
                TransportAdminOverridePolicy.query
                .filter_by(singleton_id=cls.TTL_POLICY_SINGLETON_ID)
                .with_for_update()
                .populate_existing()
                .first()
            )
            if policy is None:
                raise OverrideConflictError(
                    "The Transport override policy singleton is missing; strict expiry cannot be sealed."
                )
            if policy.sealed is True:
                cls._cache_ttl_enforcement_lock(True)
                db.session.rollback()
                return {
                    "locked": True,
                    "already_locked": True,
                    "message": "Strict Transport override expiry is already permanently sealed.",
                }

            connection_token = db.session.execute(
                text(
                    "SELECT current_setting("
                    "'afcon360.transport_override_policy_token', true)"
                )
            ).scalar()
            if not connection_token or not hmac.compare_digest(
                str(connection_token), policy_token
            ):
                raise OverrideConflictError(
                    "The current PostgreSQL connection does not carry the configured "
                    "Transport policy token. Recycle the application DB pool after setting "
                    "TRANSPORT_OVERRIDE_POLICY_TOKEN before sealing."
                )

            inventory = cls.inventory_legacy_overrides(actor=fresh_actor)
            counts = inventory.get("counts") or {}
            unresolved_keys = (
                "legacy_indefinite",
                "malformed_timebound",
                "malformed_enabled_flag",
                "malformed_override_metadata",
                "audit_projection_mismatch",
            )
            unresolved = {
                key: int(counts.get(key, 0) or 0)
                for key in unresolved_keys
                if int(counts.get(key, 0) or 0) > 0
            }
            if unresolved:
                raise OverrideConflictError(
                    "Strict expiry cannot be sealed while enabled, malformed, or "
                    f"unverifiable overrides remain: {unresolved}. Resolve each record from the reviewed inventory."
                )

            if not apply:
                db.session.rollback()
                return {
                    "read_only": True,
                    "dry_run": True,
                    "eligible": True,
                    "locked": False,
                    "counts": counts,
                    "message": (
                        "Inventory is clean under the driver-write fence. An explicit "
                        "approval reference and reason are still required to seal strict expiry."
                    ),
                }

            sealed_at = datetime.now(timezone.utc)
            policy.sealed = True
            policy.sealed_at = sealed_at
            policy.sealed_by = int(fresh_actor.id)
            policy.approval_reference = approval
            policy.lock_reason = clean_reason
            policy.app_token_hash = policy_token_hash
            policy.inventory_snapshot = counts

            from app.audit.comprehensive_audit import DataChangeLog
            DataChangeLog.log_change(
                entity_type="transport_admin_override_policy",
                entity_id=str(cls.TTL_POLICY_SINGLETON_ID),
                operation="transport_admin_override_ttl_enforcement_locked",
                old_value={"sealed": False},
                new_value={
                    "sealed": True,
                    "sealed_at": sealed_at.isoformat(),
                    "sealed_by": int(fresh_actor.id),
                    "approval_reference": approval,
                    "reason": clean_reason,
                    "inventory_snapshot": counts,
                    "database_write_fence": "driver_profiles_sha256_token",
                },
                changed_by=int(fresh_actor.id),
                extra_data={"node": OVERRIDE_NODE, "one_way": True},
            )
            db.session.commit()
            cls._cache_ttl_enforcement_lock(True)
            return {
                "locked": True,
                "already_locked": False,
                "approval_reference": approval,
                "counts": counts,
                "rollback_requirement": (
                    "Recommended rollback floor: a policy-aware release based on PR #355 "
                    "or newer with the same deployment-managed TRANSPORT_OVERRIDE_POLICY_TOKEN. "
                    "After sealing, PostgreSQL verifies the token's SHA-256 hash before allowing "
                    "driver_profiles INSERT, UPDATE, DELETE or TRUNCATE. Recycle every application "
                    "DB pool after token provisioning or rotation. Token rotation requires an "
                    "approved DBA procedure; no application unlock exists. Do not downgrade this "
                    "migration or restore a pre-seal backup without approved disaster recovery. "
                    "Database superusers and table owners remain the ultimate trust boundary."
                ),
            }
        except Exception:
            db.session.rollback()
            raise

    @classmethod
    def transition_legacy_overrides(
        cls, *, driver_codes: list[str], actor,
        approval_reference: Optional[str] = None,
        transition_reason: Optional[str] = None,
        grace_hours: int = 168,
        apply: bool = False,
        now: Optional[datetime] = None,
    ) -> dict:
        """Plan or apply one explicitly approved, idempotent legacy conversion.

        The default is a read-only dry-run. Strict TTL mode must remain OFF
        until the separately approved legacy conversion and rollout gates pass.
        """
        cls._assert_module_enabled()
        fresh_actor, _review_service = cls._authorized_actor(actor)
        if cls.ttl_enabled():
            raise OverrideFeatureDisabledError(
                "Legacy transition must complete before strict TTL enforcement is enabled."
            )

        clean_codes = list(dict.fromkeys(
            str(code or "").strip()
            for code in (driver_codes or [])
            if str(code or "").strip()
        ))
        if not clean_codes:
            raise ValidationError(
                "Select one or more driver public codes from the reviewed inventory.",
                field="driver_codes",
            )

        duration = cls._duration(grace_hours)
        clean_transition_reason = (
            cls._reason(transition_reason) if transition_reason else None
        )
        clean_approval_reference = str(approval_reference or "").strip()
        if apply and not clean_approval_reference:
            raise ValidationError(
                "An explicit approval reference is required for legacy conversion.",
                field="approval_reference",
            )
        if apply and clean_transition_reason is None:
            raise ValidationError(
                "A documented transition reason is required for legacy conversion.",
                field="transition_reason",
            )

        current_time = _utc_now(now)
        from app.audit.comprehensive_audit import DataChangeLog
        from app.transport.models import DriverProfile

        # Include soft-deleted records so the operator receives an explicit
        # blocked/deleted disposition instead of a misleading "not found".
        query = DriverProfile.query.filter(
            DriverProfile.driver_code.in_(clean_codes),
        ).order_by(DriverProfile.driver_code.asc())
        if apply:
            query = query.with_for_update()
        drivers = query.all()
        found_codes = {driver.driver_code for driver in drivers}
        missing_codes = sorted(set(clean_codes) - found_codes)
        if missing_codes:
            raise NotFoundError(
                message="One or more selected legacy drivers were not found: "
                + ", ".join(missing_codes),
                resource_type="driver",
                resource_id=",".join(missing_codes),
            )

        plans = []
        staged_notifications = []
        for driver in drivers:
            if _review_service is not None:
                _review_service._enforce_active_organisation(driver, fresh_actor)
            override = cls.override_snapshot(driver)
            if override.get("enabled") is not True:
                raise OverrideConflictError(
                    f"{driver.driver_code} no longer has a strict boolean enabled override."
                )

            if override.get("legacy_transition") is True:
                if cls._grant_metadata_error(override) is not None:
                    raise OverrideConflictError(
                        f"{driver.driver_code} has a malformed prior transition and requires manual disposition."
                    )
                plans.append({
                    "driver_code": driver.driver_code,
                    "status": "already_transitioned",
                    "grant_id": override.get("grant_id"),
                    "expires_at": override.get("expires_at"),
                })
                continue

            # Any finite marker or historical finite-grant audit means this
            # is not safely convertible as an indefinite legacy exception.
            if (
                cls._has_finite_grant_fields(override)
                or cls._finite_grant_audit_exists(driver.id)
            ):
                raise OverrideConflictError(
                    f"{driver.driver_code} has finite-grant evidence or a damaged "
                    "finite projection; it requires manual disposition, not legacy conversion."
                )

            try:
                original_grantor_id = int(override.get("by"))
            except (TypeError, ValueError):
                original_grantor_id = None
            original_at = _parse_utc(override.get("at") or override.get("granted_at"))
            original_reason = str(override.get("reason") or "").strip()
            first_use_audit = (
                DataChangeLog.query.filter_by(
                    entity_type="transport_driver",
                    entity_id=str(driver.id),
                    operation="driver_admin_online_override_first_online",
                )
                .order_by(DataChangeLog.id.asc())
                .first()
            )
            first_used_at = (
                override.get("first_used_at")
                or (
                    (first_use_audit.new_value or {}).get("first_used_at")
                    if first_use_audit is not None else None
                )
            )
            if (
                original_grantor_id is None
                or original_at is None
                or not 10 <= len(original_reason) <= 500
            ):
                raise OverrideConflictError(
                    f"{driver.driver_code} has missing/invalid original grantor, timestamp or reason; "
                    "it requires explicit manual disposition and cannot be automatically converted."
                )
            if cls._blocked(driver):
                raise OverrideConflictError(
                    f"{driver.driver_code} is deleted or blocked and cannot be grandfathered."
                )

            grant_id = str(uuid.uuid4())
            expires_at = current_time + timedelta(hours=duration)
            grant = dict(override)
            grant.update({
                "enabled": True,
                # Preserve original by/at/reason; granted_at is the cutover
                # time used to calculate the one-time grace expiry.
                "grant_id": grant_id,
                "granted_at": current_time.isoformat(),
                "duration_hours": duration,
                "expires_at": expires_at.isoformat(),
                "first_used_at": first_used_at,
                "previous_grant_id": override.get("grant_id"),
                "legacy_transition": True,
                "purpose": "legacy_transition",
                "legacy_original_at": original_at.isoformat(),
                "legacy_transition_at": current_time.isoformat(),
                "legacy_transition_approved_by": int(fresh_actor.id),
                "legacy_transition_approval_reference": clean_approval_reference or None,
                "legacy_transition_reason": clean_transition_reason,
            })
            metadata_error = cls._grant_metadata_error(grant)
            if metadata_error:
                raise OverrideConflictError(
                    f"{driver.driver_code} transition plan is invalid: {metadata_error}."
                )

            plans.append({
                "driver_code": driver.driver_code,
                "status": "planned" if not apply else "converted",
                "grant_id": grant_id,
                "original_grantor_user_id": original_grantor_id,
                "original_at": original_at.isoformat(),
                "granted_at": current_time.isoformat(),
                "expires_at": expires_at.isoformat(),
                "duration_hours": duration,
                "driver_remains_online_during_grace": bool(driver.is_online),
                "approval_reference": clean_approval_reference or None,
            })
            if not apply:
                continue

            old_state = {
                "grant_id": override.get("grant_id"),
                "enabled": True,
                "at": override.get("at"),
                "expires_at": override.get("expires_at"),
                "is_online": bool(driver.is_online),
                "is_available": bool(driver.is_available),
            }
            metadata = dict(driver.driver_metadata or {})
            metadata["admin_online_override"] = grant
            driver.driver_metadata = metadata
            cls._audit(
                driver=driver,
                actor_id=int(fresh_actor.id),
                event="legacy_transition",
                old_state=old_state,
                new_state={
                    "grant_id": grant_id,
                    "legacy_transition": True,
                    "legacy_original_at": original_at.isoformat(),
                    "legacy_transition_at": current_time.isoformat(),
                    "duration_hours": duration,
                    "expires_at": expires_at.isoformat(),
                    "approval_reference": clean_approval_reference,
                    "transition_reason": clean_transition_reason,
                    "is_online": bool(driver.is_online),
                    "is_available": bool(driver.is_available),
                },
                reason=clean_transition_reason,
                now=current_time,
            )
            staged_notifications.extend(cls._stage_notifications(
                driver=driver,
                event="legacy_transition",
                grant=grant,
                reason=(
                    f"Original grant reason: {original_reason}. "
                    f"Transition reason: {clean_transition_reason}"
                ),
                admin_user_ids=[original_grantor_id, fresh_actor.id],
                now=current_time,
                allow_unavailable_recipients=True,
            ))

        if apply:
            db.session.commit()
            for driver in drivers:
                cls._invalidate(driver.id)
            cls._dispatch(staged_notifications)
        else:
            db.session.rollback()

        return {
            "applied": bool(apply),
            "dry_run": not bool(apply),
            "approval_reference": clean_approval_reference or None,
            "grace_hours": duration,
            "transition_started_at": current_time.isoformat(),
            "items": plans,
        }

    @staticmethod
    def _result(driver, grant: dict, *, action: str) -> dict:
        return {
            "success": True,
            "message": f"Driver override {action} completed.",
            "driver_code": driver.driver_code,
            "data": {
                "action": action,
                "grant_id": grant.get("grant_id"),
                "enabled": bool(grant.get("enabled")),
                "duration_hours": grant.get("duration_hours"),
                "granted_at": grant.get("granted_at") or grant.get("at"),
                "expires_at": grant.get("expires_at"),
                "reason": grant.get("reason"),
                "purpose": grant.get("purpose"),
                "first_used_at": grant.get("first_used_at"),
                "status": (
                    "active" if grant.get("enabled") else
                    "revoked" if grant.get("revoked_at") else
                    "expired" if grant.get("expired_at") else
                    "inactive"
                ),
                "is_online": bool(driver.is_online),
                "is_available": bool(driver.is_available),
            },
        }

    @classmethod
    def record_first_online_transition(
        cls, *, driver, was_online: bool, is_online: bool,
        now: Optional[datetime] = None,
    ) -> list:
        """Record the first real offline -> online use under one active grant."""
        if (
            was_online
            or not is_online
            or not cls.is_active(driver, now=now)
        ):
            return []
        override = cls.override_snapshot(driver)
        if override.get("first_used_at"):
            return []

        current_time = _utc_now(now)
        old_state = {
            "grant_id": override.get("grant_id"),
            "first_used_at": None,
            "is_online": False,
        }
        override["first_used_at"] = current_time.isoformat()
        metadata = dict(driver.driver_metadata or {})
        metadata["admin_online_override"] = override
        driver.driver_metadata = metadata
        cls._audit(
            driver=driver, actor_id=int(driver.user_id),
            event="first_online",
            old_state=old_state,
            new_state={
                "grant_id": override.get("grant_id"),
                "grantor_user_id": (
                    int(override["by"])
                    if str(override.get("by") or "").isdigit()
                    else None
                ),
                "first_used_at": current_time.isoformat(),
                "is_online": True,
            },
            reason=override.get("reason"), now=current_time,
        )
        return cls._stage_notifications(
            driver=driver, event="first_online", grant=override,
            reason=str(override.get("reason") or ""),
            admin_user_ids=[override.get("by")],
            now=current_time,
            allow_unavailable_recipients=True,
        )

    @classmethod
    def record_normal_go_live(cls, driver, *, now: Optional[datetime] = None) -> bool:
        """Clear the reactivation hold after the normal go-live gate succeeds."""
        if not cls.requires_normal_reactivation(driver, now=now):
            return False
        override = cls.override_snapshot(driver)
        override["normal_go_live_at"] = _utc_now(now).isoformat()
        metadata = dict(driver.driver_metadata or {})
        metadata["admin_online_override"] = override
        driver.driver_metadata = metadata
        return True

    @classmethod
    def _expire_one(cls, driver, *, now: datetime) -> tuple[bool, list]:
        raw_metadata = getattr(driver, "driver_metadata", None)
        if not isinstance(raw_metadata, dict) or "admin_online_override" not in raw_metadata:
            return False, []
        raw_override = raw_metadata.get("admin_online_override")
        malformed_object = not isinstance(raw_override, dict)
        override = dict(raw_override) if isinstance(raw_override, dict) else {}
        enabled_value = override.get("enabled")
        if enabled_value is False:
            return False, []
        strict_mode = cls.ttl_enabled()
        finite_markers = cls._has_finite_grant_fields(override)
        finite_audit = bool(
            enabled_value is True
            and not finite_markers
            and cls._finite_grant_audit_exists(driver.id)
        )
        if enabled_value is not True and not strict_mode and not finite_markers:
            # Legacy compatibility is limited to the exact old JSON boolean
            # true projection. Malformed truthy strings are never active.
            return False, []
        if enabled_value is True and not strict_mode and not finite_markers and not finite_audit:
            # A genuinely old indefinite record is left for explicit review.
            return False, []
        if malformed_object:
            override = {
                "enabled": True,
                "reason": "Malformed override metadata",
            }
        expires_at = _parse_utc(override.get("expires_at"))
        metadata_error = (
            "override_metadata_is_not_an_object"
            if malformed_object else
            "finite_grant_audit_without_finite_current_projection"
            if finite_audit else
            "enabled_flag_is_not_boolean_true"
            if enabled_value is not True else
            cls._grant_metadata_error(override)
        )
        invalid_expiry = expires_at is None
        # A structurally invalid grant fails closed immediately, even when an
        # otherwise parseable expiry lies in the future. This also gives the
        # worker a durable terminal event instead of leaving a dead grant
        # enabled forever.
        if metadata_error is None and expires_at is not None and now < expires_at:
            return False, []
        current_id = str(override.get("grant_id") or "")
        if not current_id:
            # Malformed/legacy grant: strict mode fails closed, but retains the
            # original record for the separately authorized legacy conversion.
            current_id = "legacy-unverifiable"

        old_online = bool(driver.is_online)
        old_available = bool(driver.is_available)
        normal_at = _parse_utc(override.get("normal_go_live_at"))
        normal_reactivated = bool(
            normal_at and expires_at and normal_at > expires_at
            and old_online and old_available
        )
        reason = str(override.get("reason") or "No recorded reason")
        override["enabled"] = False
        override["expired_at"] = now.isoformat()
        if metadata_error:
            override["expiry_failure_reason"] = metadata_error
        elif invalid_expiry:
            override["expiry_failure_reason"] = "missing_or_invalid_expiry"
        override["normal_reactivated"] = normal_reactivated
        if not normal_reactivated:
            driver.is_online = False
            driver.is_available = False
        metadata = dict(driver.driver_metadata or {})
        metadata["admin_online_override"] = override
        driver.driver_metadata = metadata

        old_state = {
            "grant_id": override.get("grant_id"),
            "enabled": True,
            "expires_at": override.get("expires_at"),
            "is_online": old_online,
            "is_available": old_available,
        }
        cls._audit(
            driver=driver, actor_id=None, event="expire",
            old_state=old_state,
            new_state={
                "grant_id": override.get("grant_id"),
                "enabled": False,
                "expired_at": now.isoformat(),
                "expiry_failure_reason": override.get("expiry_failure_reason"),
                "normal_reactivated": normal_reactivated,
                "is_online": bool(driver.is_online),
                "is_available": bool(driver.is_available),
            },
            reason=reason, now=now,
        )
        admin_ids = [override.get("by")]
        if not override.get("by"):
            fallback = cls._fallback_admin_user_id()
            if fallback:
                admin_ids.append(fallback)
        notices = cls._stage_notifications(
            driver=driver, event="expire", grant=override,
            reason=reason, admin_user_ids=admin_ids,
            now=now, forced_offline=not normal_reactivated,
            allow_unavailable_recipients=True,
        )
        db.session.add(driver)
        return True, notices

    @classmethod
    def run_expiry_sweep(cls, *, now: Optional[datetime] = None) -> dict:
        """Expire due grants and issue one 24-hour warning under a PG advisory lock."""
        from sqlalchemy import text

        # Continue expiring finite grants even while the creation flag is OFF.
        current_time = _utc_now(now)
        lock_connection = db.engine.connect()
        lock_acquired = False
        lock_key = 4_706_066_343_280_751_691
        notifications = []
        stats = {
            "scanned": 0,
            "expired": 0,
            "reminders": 0,
            "errors": 0,
            "skipped": 0,
        }
        try:
            if lock_connection.dialect.name == "postgresql":
                lock_acquired = bool(
                    lock_connection.execute(
                        text("SELECT pg_try_advisory_lock(:lock_key)"),
                        {"lock_key": lock_key},
                    ).scalar()
                )
                if not lock_acquired:
                    stats["skipped"] = 1
                    return stats

            from app.transport.models import DriverProfile

            due_query = DriverProfile.query.filter(
                DriverProfile.is_deleted.is_(False),
                DriverProfile.driver_metadata.has_key("admin_online_override"),
            )
            driver_ids = [int(row[0]) for row in due_query.with_entities(DriverProfile.id).all()]
            stats["scanned"] = len(driver_ids)

            for driver_id in driver_ids:
                try:
                    driver = (
                        DriverProfile.query.filter_by(id=driver_id, is_deleted=False)
                        .with_for_update()
                        .first()
                    )
                    if driver is None:
                        continue
                    # Expiry takes precedence over reminders, including malformed
                    # expiry data which must fail closed once cutover is enabled.
                    expired, expire_notices = cls._expire_one(driver, now=current_time)
                    if expired:
                        db.session.commit()
                        cls._invalidate(driver_id)
                        notifications.extend(expire_notices)
                        stats["expired"] += 1
                        cls._dispatch(expire_notices)
                        continue

                    override = cls.override_snapshot(driver)
                    duration = override.get("duration_hours")
                    expiry = _parse_utc(override.get("expires_at"))
                    if (
                        duration in (72, 168)
                        and expiry is not None
                        and current_time < expiry
                        and current_time >= expiry - timedelta(hours=24)
                        and not override.get("reminder_24h_sent_at")
                    ):
                        old_state = {
                            "grant_id": override.get("grant_id"),
                            "reminder_24h_sent_at": None,
                        }
                        override["reminder_24h_sent_at"] = current_time.isoformat()
                        metadata = dict(driver.driver_metadata or {})
                        metadata["admin_online_override"] = override
                        driver.driver_metadata = metadata
                        cls._audit(
                            driver=driver, actor_id=None, event="reminder_24h",
                            old_state=old_state,
                            new_state={
                                "grant_id": override.get("grant_id"),
                                "reminder_24h_sent_at": current_time.isoformat(),
                                "expires_at": override.get("expires_at"),
                            },
                            reason=str(override.get("reason") or ""), now=current_time,
                        )
                        admin_ids = [override.get("by")]
                        if not override.get("by"):
                            fallback = cls._fallback_admin_user_id()
                            if fallback:
                                admin_ids.append(fallback)
                        reminders = cls._stage_notifications(
                            driver=driver, event="reminder_24h", grant=override,
                            reason=str(override.get("reason") or ""),
                            admin_user_ids=admin_ids, now=current_time,
                            allow_unavailable_recipients=True,
                        )
                        db.session.commit()
                        notifications.extend(reminders)
                        cls._dispatch(reminders)
                        stats["reminders"] += 1
                except Exception:
                    db.session.rollback()
                    logger.exception(
                        "Admin online override expiry sweep failed for driver %s",
                        driver_id,
                    )
                    stats["errors"] += 1
            return stats
        finally:
            if lock_acquired:
                try:
                    lock_connection.execute(
                        text("SELECT pg_advisory_unlock(:lock_key)"),
                        {"lock_key": lock_key},
                    )
                finally:
                    lock_connection.close()
            else:
                lock_connection.close()
