# app/auth/roles.py
"""
Runtime role assignment and revocation utilities.

These functions are the write side of the RBAC system - they mutate the
database.  The read side (checking whether a user *has* a role) lives in
:mod:`app.auth.helpers`.

Global roles  →  persisted via :class:`~app.identity.models.user.UserRole`.
Org roles     →  persisted via :class:`~app.identity.models.organisation_member.OrgUserRole`.

All assignment functions are idempotent - calling them twice has no
additional effect.  All revocation functions return ``False`` gracefully
if the assignment did not exist.

Every mutation is audit-logged at ``INFO`` level with structured context.
"""

from __future__ import annotations

import logging
from typing import List, Optional

from app.auth.deletion_guard import authorize_deletion
from app.extensions import db
from app.identity.models.organisation_member import OrgUserRole, OrgRole, OrganisationMember
from app.identity.models.roles_permission import Role, get_or_create_role
from app.identity.models.user import UserRole
from app.utils.transactions import db_transaction

log = logging.getLogger(__name__)

DEFAULT_SCOPE = "global"
# ============================================================================
# ROLE CONSTANTS
# ============================================================================

# Global roles
ROLE_OWNER = "owner"
ROLE_SUPER_ADMIN = "super_admin"
ROLE_ADMIN = "admin"
ROLE_AUDITOR = "auditor"                     # NEW: read-only audit access
ROLE_COMPLIANCE_OFFICER = "compliance_officer"  # NEW: AML review access
ROLE_MODERATOR = "moderator"               # NEW: content moderation
ROLE_SUPPORT = "support"                   # NEW: customer support
ROLE_EVENT_ADMIN = "event_admin"           # NEW: platform event administration
ROLE_TRANSPORT_ADMIN = "transport_admin"     # NEW: transport management
ROLE_WALLET_ADMIN = "wallet_admin"         # Wallet administration and financial operations
ROLE_ACCOMMODATION_ADMIN = "accommodation_admin"  # NEW: accommodation management
ROLE_TOURISM_ADMIN = "tourism_admin"       # NEW: tourism management
ROLE_USER = "user"

# Org roles
ROLE_ORG_ADMIN = "org_admin"
ROLE_ORG_MEMBER = "org_member"
ROLE_ORG_OWNER = "org_owner"
ROLE_FINANCE_MANAGER = "finance_manager"

# All global roles (for reference)
ALL_GLOBAL_ROLES_LIST = [
    ROLE_OWNER,
    ROLE_SUPER_ADMIN,
    ROLE_ADMIN,
    ROLE_AUDITOR,
    ROLE_COMPLIANCE_OFFICER,
    ROLE_MODERATOR,
    ROLE_SUPPORT,
    ROLE_EVENT_ADMIN,
    ROLE_TRANSPORT_ADMIN,
    ROLE_WALLET_ADMIN,
    ROLE_ACCOMMODATION_ADMIN,
    ROLE_TOURISM_ADMIN,
    ROLE_USER,
]

# Role → permissions mapping
ROLE_PERMISSIONS = {
    ROLE_OWNER: ["audit.read", "audit.export", "audit.delete", "aml.review", "aml.resolve", "system.admin", "impersonate.any", "wallet.view", "wallet.manage", "wallet.approve_withdrawals", "wallet.marketplace_settlements.release"],
    ROLE_SUPER_ADMIN: ["audit.read", "audit.export", "aml.review", "system.admin", "events.manage", "events.approve", "events.analytics", "wallet.view", "wallet.manage", "wallet.approve_withdrawals", "wallet.marketplace_settlements.release"],
    ROLE_ADMIN: ["audit.read", "audit.export", "content.manage", "events.manage", "events.approve", "events.analytics", "wallet.view", "wallet.manage", "wallet.approve_withdrawals", "wallet.marketplace_settlements.release"],
    ROLE_AUDITOR: ["audit.read"],
    ROLE_COMPLIANCE_OFFICER: ["audit.read", "aml.review", "aml.resolve"],
    ROLE_MODERATOR: ["content.moderate", "audit.read"],
    ROLE_SUPPORT: ["support.tickets", "user.view", "audit.read"],
    ROLE_EVENT_ADMIN: [
        "events.manage",      # Create, edit, delete events
        "events.approve",     # Approve/reject events
        "events.analytics",   # View event analytics
        "events.staff.manage", # NEW: Manage event staff
        "events.tickets.manage", # NEW: Manage ticket types
        "events.export",      # NEW: Export attendee data
        "events.checkin",     # NEW: Check in attendees
    ],
    ROLE_TRANSPORT_ADMIN: ["transport.manage", "transport.analytics"],
    ROLE_WALLET_ADMIN: ["wallet.view", "wallet.manage", "transactions.view", "wallet.approve", "wallet.approve_withdrawals", "wallet.marketplace_settlements.release"],
    ROLE_ACCOMMODATION_ADMIN: ["accommodation.manage", "accommodation.approve"],
    ROLE_TOURISM_ADMIN: ["tourism.manage", "content.manage"],
    ROLE_USER: [],
    ROLE_ORG_OWNER: [
        'org.events.manage',
        'org.events.analytics',
        'org.events.staff.manage',
    ],
    ROLE_ORG_ADMIN: [
        'org.events.manage',
        'org.events.analytics',
    ],
    ROLE_FINANCE_MANAGER: [
        'org.events.finance.view',
    ],
}


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _get_role(name: str, scope: str) -> Role:
    """
    Fetch a role by name and scope, raising ``ValueError`` if not found.

    Intentionally strict - callers should always pass a valid, seeded
    role name.  If you see this error, run ``flask seed-roles``.
    """
    role = Role.query.filter_by(name=name, scope=scope).first()
    if not role:
        raise ValueError(
            f"Role {name!r} (scope={scope!r}) not found. "
            "Run `flask seed-roles` to seed the database."
        )
    return role


# ---------------------------------------------------------------------------
# Lookups
# ---------------------------------------------------------------------------

def get_role_by_name(name: str, scope: str = DEFAULT_SCOPE) -> Optional[Role]:
    """
    Return the ``Role`` with the given name and scope, or ``None``.

    Args:
        name:  Role name string, e.g. ``"admin"``.
        scope: ``"global"`` (default) or ``"org"``.
    """
    return Role.query.filter_by(name=name, scope=scope).first()


def list_roles(scope: str = DEFAULT_SCOPE) -> List[Role]:
    """
    Return all ``Role`` instances for *scope*, ordered by level ascending.

    Args:
        scope: ``"global"`` (default) or ``"org"``.
    """
    return (
        Role.query
        .filter_by(scope=scope)
        .order_by(Role.level.asc().nullslast())
        .all()
    )


# ---------------------------------------------------------------------------
# Global role assignment
# ---------------------------------------------------------------------------

def assign_global_role(
    user_id: int,
    role_name: str,
    *,
    assigned_by_id: Optional[int] = None,
) -> UserRole:
    """
    Assign a global role to a user.

    Idempotent - returns the existing ``UserRole`` if already assigned.

    Args:
        user_id:        Primary key of the target ``User``.
        role_name:      Name of the global role to assign.
        assigned_by_id: PK of the admin performing the action (for audit).

    Returns:
        The ``UserRole`` instance (new or existing).

    Raises:
        ValueError: If the role does not exist in the database.
    """
    role = _get_role(role_name, scope="global")

    existing = UserRole.query.filter_by(user_id=user_id, role_id=role.id).first()
    if existing:
        return existing

    with db_transaction(f"Assign global role '{role_name}' to user {user_id}"):
        ur = UserRole(
            user_id=user_id,
            role_id=role.id,
            assigned_by=assigned_by_id,
        )
        db.session.add(ur)
        _log_role_change(
            user_id=user_id,
            role_name=role_name,
            operation="assign_role",
            changed_by=assigned_by_id,
            extra_data={"action": "assign_global_role"},
        )
        return ur


def revoke_global_role(
    user_id: int,
    role_name: str,
    *,
    revoked_by_id: Optional[int] = None,
) -> bool:
    """
    Revoke a global role from a user.

    Guards:
        - Role removal is hard-deleted; the DB trigger on ``user_roles``
          requires the ``app.guard.authorized_deletion`` session flag, which
          :func:`authorize_deletion` sets for this transaction.
        - The ``owner`` role cannot be revoked from the last remaining
          owner.

    Args:
        user_id:       Primary key of the target ``User``.
        role_name:     Name of the role to revoke.
        revoked_by_id: PK of the admin performing the action (for audit).

    Returns:
        ``True`` if the role was found and removed, ``False`` if the user
        did not hold that role.

    Raises:
        ValueError: If the role does not exist in the database.
    """
    role = _get_role(role_name, scope="global")

    # Refuse to strip the owner role from the last remaining owner.
    if role.name == ROLE_OWNER:
        owner_count = (
            UserRole.query.join(Role, UserRole.role_id == Role.id)
            .filter(Role.name == ROLE_OWNER, Role.scope == "global")
            .count()
        )
        if owner_count <= 1:
            raise ValueError(
                "Cannot revoke the owner role from the last remaining owner."
            )

    ur = UserRole.query.filter_by(user_id=user_id, role_id=role.id).first()
    if not ur:
        return False

    with db_transaction(f"Revoke global role '{role_name}' from user {user_id}"):
        # The authorized-deletion session flag unblocks the DB trigger
        # (trg_guard_user_roles_delete) for this transaction only.
        authorize_deletion(db.session, actor=f"user:{revoked_by_id or 'script'}")
        db.session.delete(ur)
        _log_role_change(
            user_id=user_id,
            role_name=role_name,
            operation="revoke_role",
            changed_by=revoked_by_id,
            extra_data={"action": "revoke_global_role"},
        )
        return True


def _log_role_change(
    *,
    user_id: int,
    role_name: str,
    operation: str,
    changed_by: Optional[int],
    extra_data: Optional[dict] = None,
) -> None:
    """
    Persist a role assignment/revocation to both audit trails:

    - ``data_change_logs`` via ``DataChangeLog`` (existing forensic trail);
    - ``audit_logs`` via the canonical ``AuditLog`` model, using the
      instance-based ``log_instance()`` writer.  Actions ``assign_role`` /
      ``revoke_role`` are exactly what the owner role-audit page
      (``AuditService.get_role_management_audit_log``) reads, so this is
      what makes that admin surface show real production entries.

    Imported lazily to avoid a circular import at module load time.
    Canonical-audit failures are logged but never break the role mutation —
    the DataChangeLog write below is the pre-existing behaviour and stays.
    """
    from app.audit.comprehensive_audit import DataChangeLog
    from app.audit.models import AuditLog
    from app.identity.models.user import User

    DataChangeLog.log_change(
        entity_type="user_role",
        entity_id=str(user_id),
        operation=operation,
        old_value=None,
        new_value={"role": role_name},
        changed_by=changed_by or 0,
        extra_data=extra_data or {},
    )

    try:
        target_user = db.session.get(User, user_id)
        actor = db.session.get(User, changed_by) if changed_by else None
        # assign_role: role appears; revoke_role: role disappears.
        changes = (
            {"role": [role_name, None]}
            if operation == "revoke_role"
            else {"role": [None, role_name]}
        )
        AuditLog.log_instance(
            action=operation,
            target=target_user,
            actor=actor,
            changes=changes,
            meta=extra_data or {},
            db_session=db.session,
        )
    except Exception as exc:
        log.warning(
            "Canonical audit write failed for role %s (user_id=%s): %s",
            operation,
            user_id,
            exc,
        )


# ---------------------------------------------------------------------------
# Organisation role assignment
# ---------------------------------------------------------------------------

def assign_org_role(
    user_id: int,
    org_id: int,
    role_name: str,
    *,
    assigned_by_id: Optional[int] = None,
) -> OrgUserRole:
    """
    Assign an organisation-scoped role to a user.

    Resolves the per-organisation ``OrgRole`` instance (``org_roles``) for
    the target organisation and creates an ``OrgUserRole`` assignment
    referencing that instance's PK.

    If the organisation has not yet been provisioned with its standard role
    instances, this function provisions them on demand via
    :func:`~app.identity.services.organisation_role_provisioning.provision_organisation_roles`.

    Idempotent - returns the existing ``OrgUserRole`` if already assigned.

    Args:
        user_id:        Primary key of the target ``User``.
        org_id:         Primary key of the target ``Organisation``.
        role_name:      Name of the org role, e.g. ``"org_admin"``.
        assigned_by_id: PK of the admin performing the action (for audit).

    Returns:
        The ``OrgUserRole`` instance (new or existing).

    Raises:
        ValueError: If the user is not a member, the ``OrgRole`` cannot be
                    resolved, or the ``OrgRole`` does not belong to the
                    target organisation.
    """
    membership = OrganisationMember.query.filter_by(
        user_id=user_id,
        organisation_id=org_id,
    ).first()

    if not membership:
        raise ValueError(
            f"User {user_id} is not a member of organisation {org_id}. "
            "Add them as a member before assigning an org role."
        )

    # ------------------------------------------------------------------
    # Resolve the per-organisation OrgRole instance.
    # ------------------------------------------------------------------
    org_role = (
        OrgRole.query.filter_by(
            organisation_id=org_id,
            name=role_name,
        ).first()
    )

    if org_role is None:
        # Not provisioned yet - provision on demand.
        from app.identity.services.organisation_role_provisioning import (
            provision_organisation_roles,
        )
        from app.identity.models.organisation import Organisation

        organisation = db.session.get(Organisation, org_id)
        if organisation is None:
            raise ValueError(
                f"Organisation {org_id} not found."
            )
        provision_organisation_roles(
            organisation, roles={role_name}
        )
        db.session.expire_all()
        org_role = (
            OrgRole.query.filter_by(
                organisation_id=org_id,
                name=role_name,
            ).first()
        )

    if org_role is None:
        raise ValueError(
            f"Organisation role {role_name!r} could not be resolved "
            f"for organisation {org_id}."
        )

    # Organisation boundary: the resolved OrgRole must belong to the
    # target organisation.
    if org_role.organisation_id != org_id:
        raise ValueError(
            f"Organisation role {role_name!r} (org_role_id={org_role.id}) "
            f"belongs to organisation {org_role.organisation_id}, not "
            f"the requested organisation {org_id}."
        )

    # ------------------------------------------------------------------
    # Idempotent assignment.
    # ------------------------------------------------------------------
    existing = OrgUserRole.query.filter_by(
        organisation_member_id=membership.id,
        role_id=org_role.id,
    ).first()
    if existing:
        return existing

    with db_transaction(
        f"Assign org role '{role_name}' (org_role_id={org_role.id}) "
        f"to user {user_id} in org {org_id}"
    ):
        our = OrgUserRole(
            organisation_member_id=membership.id,
            role_id=org_role.id,
            assigned_by=assigned_by_id,
        )
        db.session.add(our)

    log.info(
        "org_role_assigned",
        extra={
            "user_id":     user_id,
            "org_id":      org_id,
            "org_role_id": org_role.id,
            "role":        role_name,
            "assigned_by": assigned_by_id,
        },
    )

    return our


def revoke_org_role(
    user_id: int,
    org_id: int,
    role_name: str,
    *,
    revoked_by_id: Optional[int] = None,
) -> bool:
    """
    Revoke an org-scoped role from a user.

    Resolves the per-organisation ``OrgRole`` instance (``org_roles``) for
    the target organisation and removes the ``OrgUserRole`` assignment
    referencing that instance's PK.

    Args:
        user_id:       Primary key of the target ``User``.
        org_id:        Primary key of the target ``Organisation``.
        role_name:     Name of the role to revoke.
        revoked_by_id: PK of the admin performing the action (for audit).

    Returns:
        ``True`` if the assignment was found and removed, ``False``
        if it did not exist or the ``OrgRole`` was not provisioned.

    Raises:
        ValueError: If the resolved ``OrgRole`` does not belong to the
                    target organisation.
    """
    membership = OrganisationMember.query.filter_by(
        user_id=user_id,
        organisation_id=org_id,
    ).first()

    if not membership:
        return False

    # ------------------------------------------------------------------
    # Resolve the per-organisation OrgRole instance.
    # ------------------------------------------------------------------
    org_role = OrgRole.query.filter_by(
        organisation_id=org_id,
        name=role_name,
    ).first()

    if org_role is None:
        return False

    if org_role.organisation_id != org_id:
        raise ValueError(
            f"Organisation role {role_name!r} (org_role_id={org_role.id}) "
            f"belongs to organisation {org_role.organisation_id}, not "
            f"the requested organisation {org_id}."
        )

    our = OrgUserRole.query.filter_by(
        organisation_member_id=membership.id,
        role_id=org_role.id,
    ).first()

    if not our:
        return False

    with db_transaction(
        f"Revoke org role '{role_name}' (org_role_id={org_role.id}) "
        f"from user {user_id} in org {org_id}"
    ):
        db.session.delete(our)

    log.info(
        "org_role_revoked",
        extra={
            "user_id":    user_id,
            "org_id":     org_id,
            "org_role_id": org_role.id,
            "role":       role_name,
            "revoked_by": revoked_by_id,
        },
    )

    return True
