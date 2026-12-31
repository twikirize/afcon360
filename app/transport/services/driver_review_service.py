"""Canonical Transport driver-onboarding review workflow.

All driver review mutations pass through this service so route families cannot
silently diverge in authorization, lifecycle semantics, audit, or notifications.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select

from app.extensions import db
from app.transport.models import (
    ComplianceStatus,
    DriverProfile,
    VerificationTier,
)
from app.utils.exceptions import NotFoundError, ValidationError

logger = logging.getLogger(__name__)

REVIEW_PERMISSION = "transport.driver_review"
REVIEW_ROLES = frozenset({
    "owner", "super_admin", "admin", "transport_admin", "moderator",
})
REVIEW_ACTIONS = frozenset({
    "approve", "reject", "request_clarification",
    "suspend", "reinstate", "flag",
})
DRIVER_NOTIFICATION_TYPES = {
    "approve": "driver_approved",
    "reject": "driver_rejected",
    "request_clarification": "driver_clarification_requested",
    "suspend": "driver_suspended",
    "reinstate": "driver_reinstated",
}
PENDING_REVIEW_STATES = frozenset({"pending_review", "under_review"})
FLAG_PRIORITIES = frozenset({"low", "normal", "medium", "high", "critical"})


class DriverReviewAuthorizationError(PermissionError):
    """Raised when the actor does not hold the dedicated review capability."""


class DriverReviewService:
    """Single authority for Transport driver review and reviewer alerts."""

    @staticmethod
    def _value(value) -> str:
        return str(getattr(value, "value", value) or "").strip().lower()

    @staticmethod
    def _notification_digest(key: str, user_id: int) -> str:
        material = chr(0).join((
            "notification-v1", f"user:{int(user_id)}", str(key).strip()
        ))
        return hashlib.sha256(material.encode("utf-8")).hexdigest()

    @classmethod
    def _authorize(cls, actor) -> None:
        from app.auth.policy import can

        if not actor or not getattr(actor, "is_authenticated", True):
            raise DriverReviewAuthorizationError("Authentication is required.")
        if not can(actor, REVIEW_PERMISSION):
            raise DriverReviewAuthorizationError(
                f"You need '{REVIEW_PERMISSION}' permission to review drivers."
            )

    @staticmethod
    def _driver_organisation_ids(driver) -> set[int]:
        from app.transport.models import organisation_drivers

        from app.transport.models import OrganisationTransportProfile

        rows = (
            db.session.query(OrganisationTransportProfile.organisation_id)
            .join(
                organisation_drivers,
                organisation_drivers.c.organisation_id == OrganisationTransportProfile.id,
            )
            .filter(
                organisation_drivers.c.driver_id == driver.id,
                organisation_drivers.c.is_active.is_(True),
                organisation_drivers.c.left_at.is_(None),
            )
            .all()
        )
        return {int(row[0]) for row in rows if row[0] is not None}

    @classmethod
    def _enforce_active_organisation(cls, driver) -> None:
        """A reviewer operating inside an organisation may only review its fleet."""
        try:
            from flask import has_request_context
            from app.auth.helpers import get_current_context

            if not has_request_context():
                return
            context_type, active_org_id = get_current_context()
        except Exception:
            return

        if context_type != "organization" or not active_org_id:
            return

        organisation_ids = cls._driver_organisation_ids(driver)
        if int(active_org_id) not in organisation_ids:
            raise DriverReviewAuthorizationError(
                "This driver does not belong to the active organisation."
            )

    @classmethod
    def _add_in_app_notification(
        cls, *, user_id: int, notification_type: str, title: str,
        message: str, link: str, idempotency_key: str,
        data: Optional[dict] = None, priority: str = "normal",
    ) -> bool:
        """Add a durable in-app inbox row without committing the caller's transaction."""
        from app.notifications.models import (
            Notification, NotificationChannel, NotificationModule,
            NotificationStatus,
        )

        digest = cls._notification_digest(idempotency_key, user_id)
        existing = db.session.query(Notification.id).filter_by(
            idempotency_key=digest
        ).first()
        if existing:
            return False

        now = datetime.now(timezone.utc)
        db.session.add(Notification(
            user_id=int(user_id),
            type=str(notification_type),
            module=NotificationModule.TRANSPORT.value,
            channel=NotificationChannel.IN_APP.value,
            context=data or {},
            subject=title[:255],
            body=message,
            priority=priority,
            status=NotificationStatus.DELIVERED.value,
            sent_at=now,
            delivered_at=now,
            idempotency_key=digest,
            is_read=False,
            is_important=priority in {"high", "critical"},
            link=link[:512],
        ))
        return True

    @classmethod
    def _add_review_audit(
        cls, *, driver, actor, action: str, old_state: dict,
        new_state: dict, reason: Optional[str], now: datetime,
        flag_id: Optional[int] = None,
    ) -> None:
        from app.audit.comprehensive_audit import DataChangeLog

        DataChangeLog.log_change(
            entity_type="transport_driver",
            entity_id=str(driver.id),
            operation=f"driver_review_{action}",
            old_value=old_state,
            new_value={
                **new_state,
                "action": action,
                "actor_user_id": int(actor.id),
                "reason": reason,
                "flag_id": flag_id,
                "recorded_at": now.isoformat(),
                "driver_code": driver.driver_code,
            },
            changed_by=int(actor.id),
            extra_data={
                "workflow": "DRIVER-REVIEW-WORKFLOW-01",
                "driver_code": driver.driver_code,
            },
        )

    @classmethod
    def _assert_go_live_eligible(cls, driver) -> None:
        """Use the existing authoritative KYC/licence/go-live evaluator."""
        from app.transport.services.go_live_service import can_go_live

        checklist = can_go_live(driver)
        # Driver onboarding approval and reinstatement do not substitute for
        # vehicle onboarding. A driver may be approved while a vehicle is
        # still awaiting assignment/verification; the normal go-live endpoint
        # continues to enforce both vehicle checks before the driver can go
        # online. All driver-level KYC, licence and certification checks remain
        # mandatory here.
        vehicle_checks = {"vehicle", "vehicle_verification"}
        failures = [
            item.hint or item.label
            for item in checklist.checks
            if item.required and not item.ok and item.key not in vehicle_checks
        ]
        if failures:
            raise ValidationError(
                message=(
                    "Driver cannot be approved or reinstated until the existing "
                    "go-live requirements are satisfied."
                ),
                details=failures,
                code="DRIVER_REVIEW_NOT_ELIGIBLE",
            )

    @classmethod
    def act(
        cls,
        *,
        driver_code: str,
        action: str,
        actor,
        reason: Optional[str] = None,
        priority: str = "medium",
    ) -> dict:
        """Execute one review action and commit state, audit, flag and inbox together."""
        cls._authorize(actor)
        action = str(action or "").strip().lower()
        if action not in REVIEW_ACTIONS:
            raise ValidationError("Unsupported driver review action.")

        reason = str(reason or "").strip()
        needs_reason = action in {
            "reject", "request_clarification", "suspend", "reinstate", "flag"
        }
        if needs_reason and not reason:
            raise ValidationError(
                message="A reason or clarification message is required.",
                field="reason",
            )
        if len(reason) > 2000:
            raise ValidationError("The review reason must be 2,000 characters or fewer.")

        priority = str(priority or "medium").strip().lower()
        if action == "flag" and priority not in FLAG_PRIORITIES:
            raise ValidationError("Choose a valid flag priority.", field="priority")

        try:
            driver = (
                DriverProfile.query.filter_by(
                    driver_code=driver_code, is_deleted=False
                ).with_for_update().first()
            )
            if driver is None:
                raise NotFoundError(
                    message="Driver not found.",
                    resource_type="driver",
                    resource_id=driver_code,
                )
            cls._enforce_active_organisation(driver)

            current_status = cls._value(driver.compliance_status)
            current_tier = cls._value(driver.verification_tier)
            metadata = (
                dict(driver.driver_metadata)
                if isinstance(driver.driver_metadata, dict) else {}
            )
            review_meta = dict(metadata.get("driver_review") or {})
            clarification = dict(review_meta.get("clarification") or {})
            now = datetime.now(timezone.utc)

            old_state = {
                "compliance_status": current_status,
                "verification_tier": current_tier,
                "is_online": bool(driver.is_online),
                "is_available": bool(driver.is_available),
            }
            flag_id = None

            if action == "approve":
                if current_status not in PENDING_REVIEW_STATES:
                    raise ValidationError(
                        "Only pending or under-review applications can be approved."
                    )
                # Evaluate projected approved state through the real gate. This
                # never turns supply online and never bypasses KYC or licence checks.
                driver.compliance_status = ComplianceStatus.APPROVED
                driver.verification_tier = VerificationTier.PLATFORM_VERIFIED
                cls._assert_go_live_eligible(driver)
                review_meta["last_decision"] = {
                    "action": action, "reason": None, "at": now.isoformat(),
                    "by": int(actor.id),
                }
                if clarification:
                    clarification["open"] = False
                    review_meta["clarification"] = clarification

            elif action == "reject":
                if current_status not in PENDING_REVIEW_STATES:
                    raise ValidationError(
                        "Only pending or under-review applications can be rejected."
                    )
                driver.compliance_status = ComplianceStatus.REVOKED
                driver.verification_tier = VerificationTier.PENDING
                review_meta["rejection"] = {
                    "reason": reason, "at": now.isoformat(), "by": int(actor.id),
                }

            elif action == "request_clarification":
                if current_status not in PENDING_REVIEW_STATES:
                    raise ValidationError(
                        "Clarification can only be requested for an application under review."
                    )
                if clarification.get("open"):
                    raise ValidationError(
                        "There is already an open clarification request for this driver."
                    )
                driver.compliance_status = ComplianceStatus.PENDING_REVIEW
                clarification = {
                    "message": reason,
                    "requested_at": now.isoformat(),
                    "requested_by": int(actor.id),
                    "open": True,
                }
                review_meta["clarification"] = clarification

            elif action == "suspend":
                if current_status != "approved":
                    raise ValidationError("Only an approved driver can be suspended.")
                driver.compliance_status = ComplianceStatus.SUSPENDED
                driver.is_online = False
                driver.is_available = False
                review_meta["suspension"] = {
                    "reason": reason, "at": now.isoformat(), "by": int(actor.id),
                }

            elif action == "reinstate":
                if current_status != "suspended":
                    raise ValidationError("Only a suspended driver can be reinstated.")
                # Temporarily project the approved state only while evaluating
                # go-live. Failure rolls the entire unit of work back.
                driver.compliance_status = ComplianceStatus.APPROVED
                cls._assert_go_live_eligible(driver)
                driver.is_online = False
                driver.is_available = False
                review_meta["reinstatement"] = {
                    "reason": reason, "at": now.isoformat(), "by": int(actor.id),
                }

            elif action == "flag":
                from app.admin.models.moderation import ContentFlag

                sla_hours = {
                    "critical": 4, "high": 12, "medium": 24,
                    "normal": 72, "low": 72,
                }[priority]
                flag = ContentFlag(
                    entity_type="transport_driver",
                    entity_id=int(driver.id),
                    content_type="driver",
                    category="driver_review",
                    reason=reason,
                    priority=priority,
                    severity=priority,
                    status="open",
                    detection_source="human",
                    flagged_by=int(actor.id),
                    sla_due_at=now + timedelta(hours=sla_hours),
                    extra_data={"driver_code": driver.driver_code},
                )
                db.session.add(flag)
                db.session.flush()
                flag_id = int(flag.id)

            if action != "flag":
                review_meta["last_decision"] = {
                    "action": action,
                    "reason": reason or None,
                    "at": now.isoformat(),
                    "by": int(actor.id),
                }
                metadata["driver_review"] = review_meta
                driver.driver_metadata = metadata

            new_state = {
                "compliance_status": cls._value(driver.compliance_status),
                "verification_tier": cls._value(driver.verification_tier),
                "is_online": bool(driver.is_online),
                "is_available": bool(driver.is_available),
            }
            cls._add_review_audit(
                driver=driver, actor=actor, action=action,
                old_state=old_state, new_state=new_state,
                reason=reason or None, now=now, flag_id=flag_id,
            )

            notification_type = DRIVER_NOTIFICATION_TYPES.get(action)
            if notification_type:
                titles = {
                    "approve": "Driver application approved",
                    "reject": "Driver application not approved",
                    "request_clarification": "More information is needed",
                    "suspend": "Driver account suspended",
                    "reinstate": "Driver account reinstated",
                }
                messages = {
                    "approve": "Your Pamoja driver application has been approved. Complete any remaining driver and vehicle requirements before going online.",
                    "reject": f"Your Pamoja driver application was not approved. Reason: {reason}",
                    "request_clarification": f"Please update your driver application: {reason}",
                    "suspend": f"Your Pamoja driver account has been suspended. Reason: {reason}",
                    "reinstate": f"Your Pamoja driver account has been reinstated. Reason: {reason}. You remain offline until you use the normal availability process.",
                }
                cls._add_in_app_notification(
                    user_id=driver.user_id,
                    notification_type=notification_type,
                    title=titles[action],
                    message=messages[action],
                    link="/user/dashboard",
                    idempotency_key=(
                        f"driver-review:{driver.driver_code}:{action}:"
                        f"{now.isoformat()}"
                    ),
                    data={
                        "driver_code": driver.driver_code,
                        "action": action,
                        "reason": reason or None,
                    },
                    priority="high" if action in {"reject", "suspend"} else "normal",
                )

            db.session.commit()
            return {
                "success": True,
                "action": action,
                "driver_code": driver.driver_code,
                "compliance_status": cls._value(driver.compliance_status),
                "flag_id": flag_id,
            }
        except Exception:
            db.session.rollback()
            raise

    @classmethod
    def add_submission_reviewer_notifications(cls, driver) -> int:
        """Queue in-app alerts for active holders of transport.driver_review.

        Call inside the driver-registration transaction, before its commit. When
        the driver belongs to an organisation, specialist reviewers must be
        active members of that organisation; platform reviewers remain eligible.
        """
        from app.identity.models.organisation_member import OrganisationMember
        from app.identity.models.roles_permission import (
            Permission, Role, RolePermission,
        )
        from app.identity.models.user import User, UserRole
        from app.transport.models import organisation_drivers

        if cls._value(driver.compliance_status) not in PENDING_REVIEW_STATES:
            return 0

        from app.transport.models import OrganisationTransportProfile

        org_rows = (
            db.session.query(OrganisationTransportProfile.organisation_id)
            .join(
                organisation_drivers,
                organisation_drivers.c.organisation_id == OrganisationTransportProfile.id,
            )
            .filter(
                organisation_drivers.c.driver_id == driver.id,
                organisation_drivers.c.is_active.is_(True),
                organisation_drivers.c.left_at.is_(None),
            )
            .all()
        )
        org_ids = {int(row[0]) for row in org_rows if row[0] is not None}

        query = (
            db.session.query(User)
            .join(UserRole, UserRole.user_id == User.id)
            .join(Role, Role.id == UserRole.role_id)
            .join(RolePermission, RolePermission.role_id == Role.id)
            .join(Permission, Permission.id == RolePermission.permission_id)
            .filter(
                Role.scope == "global",
                Permission.name == REVIEW_PERMISSION,
                User.is_active.is_(True),
                User.id != driver.user_id,
            )
            .distinct()
        )
        if org_ids:
            members = db.session.query(OrganisationMember.user_id).filter(
                OrganisationMember.organisation_id.in_(org_ids),
                OrganisationMember.is_active.is_(True),
            )
            # Core platform reviewers can act cross-organisation; specialist
            # reviewers must hold an active membership in this driver's org.
            query = query.filter(
                db.or_(
                    Role.name.in_(("owner", "super_admin", "admin")),
                    User.id.in_(members),
                )
            )

        recipients = query.all()
        link = f"/admin/moderator/transport/driver/{driver.driver_code}"
        count = 0
        for recipient in recipients:
            created = cls._add_in_app_notification(
                user_id=recipient.id,
                notification_type="admin_notification",
                title="Driver application awaiting review",
                message=(
                    f"Driver application {driver.driver_code} has been submitted "
                    "and is awaiting Transport review."
                ),
                link=link,
                idempotency_key=f"driver-review-submitted:{driver.driver_code}",
                data={
                    "event": "driver_review_submitted",
                    "driver_code": driver.driver_code,
                },
                priority="high",
            )
            count += int(created)
        return count

    @classmethod
    def history(cls, driver_id: int, limit: int = 100):
        """Return persisted successful review/flag events for a driver."""
        from app.audit.comprehensive_audit import DataChangeLog

        safe_limit = max(1, min(int(limit or 100), 200))
        return (
            DataChangeLog.query.filter_by(
                entity_type="transport_driver",
                entity_id=str(driver_id),
            )
            .filter(DataChangeLog.operation.like("driver_review_%"))
            .order_by(DataChangeLog.created_at.desc())
            .limit(safe_limit)
            .all()
        )

    @classmethod
    def review_metadata(cls, driver) -> dict:
        metadata = (
            driver.driver_metadata
            if isinstance(driver.driver_metadata, dict) else {}
        )
        return dict(metadata.get("driver_review") or {})
