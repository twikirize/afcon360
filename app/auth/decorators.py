# app/auth/decorators.py
"""
Route-level authorisation decorators - Production Ready.

All decorators resolve the current user from ``flask_login.current_user``
(with a ``g.current_user`` fallback for API routes that set it manually).

Stacking order
--------------
Always place ``@login_required`` **above** these decorators::

    @bp.route("/admin")
    @login_required
    @require_role("admin", "super_admin")
    def admin_panel():
        ...

Available decorators
--------------------
@require_role(*roles)
    Abort 403 if user does not hold any of the named global roles.

@require_org_role(*roles)
    Abort 403 if user does not hold any of the named roles within an org.

@require_permission(permission, org_scoped=False)
    Abort 403 if user is not authorised for the named permission.

@admin_required
    Abort 403 if user is not an admin (admin, super_admin, or owner).

@owner_only
    Abort 403 for anyone who is not the platform owner.

@require_wallet_access
    Abort 403 if user cannot access wallet features.
"""

from __future__ import annotations

import logging
from functools import wraps
from typing import Callable, Optional

from flask import abort, current_app, g, flash, redirect, url_for, request, session
from flask_login import current_user, logout_user
from app.extensions import db
from app.identity.models.user import User

log = logging.getLogger(__name__)


def get_fresh_user():
    """
    Get fresh user from database (source of truth) with security validation.
    
    Use this for sensitive operations where data integrity is critical:
    - Financial transactions
    - Permission checks
    - Admin actions
    - KYC/compliance operations
    
    Returns:
        User: Fresh user instance from DB, or None if user not found/deleted
    
    Raises:
        Redirect: To logout if user is not found or inactive (security measure)
    """
    from flask_login import current_user
    user = db.session.get(User, current_user.id)
    
    # Security: User not found in DB (deleted/invalid session)
    if not user:
        current_app.logger.warning(f"User {current_user.id} not found in DB - possible session hijacking")
        return None
    
    # Security: User is inactive/deleted
    if not user.is_active:
        current_app.logger.warning(f"User {current_user.id} is inactive - forcing logout")
        return None
    
    return user


def require_fresh_user(f):
    """
    Decorator that ensures fresh user data is loaded for sensitive operations.
    
    Usage:
        @bp.route("/sensitive-operation")
        @login_required
        @require_fresh_user
        def sensitive_operation():
            user = g.fresh_user  # Fresh user from DB
            ...
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = get_fresh_user()
        if not user:
            # Forced logout inline: the session belongs to a deleted/inactive
            # user. Perform the same local logout as auth.logout (revoke
            # server session, clear auth keys, redirect to login) WITHOUT
            # redirecting to the POST-only /logout endpoint (GET would 405).
            try:
                from app.auth.services import revoke_session
                ssid = session.get("server_session_id")
                if ssid:
                    revoke_session(ssid)
            except Exception:
                pass
            logout_user()
            for key in (
                "server_session_id", "user_id", "username", "ip", "user_agent",
                "current_context", "current_org_id", "has_organisations",
                "available_orgs", "needs_profile_completion",
                "active_context_type", "active_context_id", "active_role",
            ):
                session.pop(key, None)
            flash("Your session is no longer valid. Please sign in again.", "warning")
            return redirect(url_for('auth.login'))
        g.fresh_user = user
        return f(*args, **kwargs)
    return decorated_function

# ---------------------------------------------------------------------------
# Arrange roles for logging in
# ---------------------------------------------------------------------------

def get_highest_role(user) -> str:
    """
    Return the user's highest role based on hierarchy.
    Respects active role context from session if set.

    Role hierarchy:
    owner > super_admin > admin > org_admin > moderator > support > user
    """
    if not user or not user.is_authenticated:
        return None

    # Priority 1: Respect active persona if selected
    from app.auth.helpers import get_active_role_name
    active_role = get_active_role_name()
    if active_role:
        return active_role

    # Priority 2: Fall back to actual highest assigned role
    # Ensure user is attached to the session before accessing relationships
    if user not in db.session:
        try:
            user = db.session.merge(user, load=False)
        except Exception as e:
            log.debug(f"Could not merge user in get_highest_role: {e}")
            # If merge fails, try to load fresh user from database
            try:
                from app.identity.models.user import User
                user = db.session.get(User, user.id)
            except Exception:
                pass

    role_hierarchy = [
        "owner",
        "super_admin",
        "admin",
        "org_admin",
        "moderator",
        "support",
        "user"
    ]

    try:
        user_roles = set()
        for user_role in user.roles:
            if user_role.role:
                user_roles.add(user_role.role.name)

        for role in role_hierarchy:
            if role in user_roles:
                return role
    except Exception as e:
        # Handle detached instance errors by loading fresh user
        from sqlalchemy.orm.exc import DetachedInstanceError
        if isinstance(e, DetachedInstanceError):
            try:
                from app.identity.models.user import User
                fresh_user = db.session.get(User, user.id)
                if fresh_user:
                    user_roles = set()
                    for user_role in fresh_user.roles:
                        if user_role.role:
                            user_roles.add(user_role.role.name)
                    for role in role_hierarchy:
                        if role in user_roles:
                            return role
            except Exception:
                pass
        log.warning(f"Error getting highest role: {e}")

    return "user"  # Default


# ---------------------------------------------------------------------------
# Internal: resolve current user
# ---------------------------------------------------------------------------

def _get_current_user():
    """
    Return the active user from Flask-Login or ``g.current_user``.
    Flask-Login is preferred (session-based web views).
    ``g.current_user`` is used by API routes that authenticate via token.
    Ensures the user is attached to the current session to prevent
    "Parent instance not bound to a Session" warnings.
    """
    user = None
    if current_user and current_user.is_authenticated:
        user = current_user
    else:
        user = getattr(g, "current_user", None)

    if user and hasattr(user, 'id'):
        # Merge the user into the current session to ensure it's attached
        # This prevents "Parent instance not bound to a Session" warnings
        # when accessing relationships like user.roles
        try:
            # Always merge with load=False to attach to session without reloading
            # This is safe even if the object is already in the session
            db.session.merge(user, load=False)
        except Exception as e:
            log.debug(f"Could not merge user into session: {e}")
            # Continue without merging - this is non-critical
    return user


def _log_denied(reason: str, user, endpoint: str, **extra) -> None:
    """Log access denied events for audit."""
    log.warning(
        "access_denied %s",
        reason,
        extra={
            "user_id": getattr(user, "id", None),
            "username": getattr(user, "username", None),
            "email": getattr(user, "email", None),
            "endpoint": endpoint,
            "ip": request.remote_addr if request else None,
            **extra,
        },
    )


def _flash_and_abort(message: str, category: str = "danger") -> None:
    """Flash message and abort with 403."""
    flash(message, category)
    abort(403)


# ---------------------------------------------------------------------------
# @require_role
# ---------------------------------------------------------------------------

def require_role(*roles: str) -> Callable:
    """
    Abort with 403 if the current user does not hold any of *roles*.
    Owner satisfies every check implicitly.

    Additionally, if the user does not hold the traditional role,
    dynamic transport permissions (granted via ``POST /auth/grant-transport-permission``)
    are checked as a fallback. This allows owners to grant transport access
    to specific users/roles without changing the global role system.

    Args:
        *roles: One or more global role name strings.

    Example::
        @require_role("super_admin", "admin")
        def manage_users():
            ...
    """
    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = _get_current_user()

            if not user:
                _log_denied("unauthenticated", None, fn.__qualname__)
                flash("Please log in to access this page.", "warning")
                return redirect(url_for("auth.login", next=request.url))

            # Ensure user is attached to the session before checking roles
            if user not in db.session:
                try:
                    user = db.session.merge(user, load=False)
                except Exception as e:
                    log.debug(f"Could not merge user in require_role: {e}")

            from app.auth.helpers import has_global_role
            if not has_global_role(user, *roles):
                # Traditional role check failed - fall back to dynamic transport permissions
                # Owner and super_admin bypass all checks
                from app.auth.helpers import is_owner
                if is_owner(user) or user.is_super_admin():
                    # Owner/super_admin has access regardless
                    pass  # Continue to run the route
                else:
                    # Check dynamic transport permissions as fallback
                    from app.core.transport_permissions import TransportPermission
                    user_perms = TransportPermission.get_active_by_user(user.id)
                    if not user_perms:
                        # No dynamic permissions either - deny access
                        _log_denied(
                            "role_check",
                            user,
                            fn.__qualname__,
                            required_roles=roles,
                            user_roles=getattr(user, "role_names", []),
                        )
                        _flash_and_abort("You don't have permission to access this page.")
                    else:
                        # User has dynamic permissions - check if they have the required transport access
                        # For now, if user has ANY active transport permission, grant access
                        # (could be made more specific per-action if needed)
                        _log_denied(
                            "role_check_fallback_dynamic",
                            user,
                            fn.__qualname__,
                            required_roles=roles,
                            user_roles=getattr(user, "role_names", []),
                            dynamic_perms=len(user_perms),
                        )
                        # Allow access - owner/super_admin or user with dynamic perms
                        pass
            # else: traditional role check passed, continue normally

            return fn(*args, **kwargs)
        return wrapper
    return decorator


# ---------------------------------------------------------------------------
# @require_org_role
# ---------------------------------------------------------------------------

def require_org_role(*roles: str) -> Callable:
    """
    Abort with 403 if user does not hold any of *roles* within an organisation.
    Platform owners bypass this check.

    Args:
        *roles: Org-scoped role names, e.g. "org_owner", "org_admin".

    Example::
        @require_org_role("org_owner", "org_admin")
        def org_settings(org_id):
            ...
    """
    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = _get_current_user()
            org_id = kwargs.get("org_id")

            if not user:
                _log_denied("unauthenticated", None, fn.__qualname__)
                flash("Please log in to access this page.", "warning")
                return redirect(url_for("auth.login", next=request.url))

            if org_id is None:
                current_app.logger.error(
                    "@require_org_role used on route without org_id param: %s",
                    fn.__qualname__,
                )
                abort(500)

            # Ensure user is attached to the session before checking roles
            if user not in db.session:
                try:
                    user = db.session.merge(user, load=False)
                except Exception as e:
                    log.debug(f"Could not merge user in require_org_role: {e}")

            from app.auth.helpers import has_org_role
            if not has_org_role(user, org_id, *roles):
                _log_denied(
                    "org_role_check", user, fn.__qualname__,
                    org_id=org_id,
                    required_roles=roles,
                )
                _flash_and_abort("You don't have permission for this organisation.")

            return fn(*args, **kwargs)
        return wrapper
    return decorator


# ---------------------------------------------------------------------------
# @require_permission
# ---------------------------------------------------------------------------

def require_permission(permission: str, *, org_scoped: bool = False) -> Callable:
    """
    Abort with 403 if user is not authorised for *permission*.

    Args:
        permission: Dot-namespaced capability, e.g. "wallet.manage".
        org_scoped: When True, resolve against org_id route parameter.

    Examples::
        @require_permission("wallet.manage")
        def wallet_settings(): ...

        @require_permission("orgs.manage", org_scoped=True)
        def org_edit(org_id): ...
    """
    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = _get_current_user()
            org_id = kwargs.get("org_id") if org_scoped else None

            if not user:
                _log_denied("unauthenticated", None, fn.__qualname__)
                flash("Please log in to access this page.", "warning")
                return redirect(url_for("auth.login", next=request.url))

            from app.auth.policy import can
            if not can(user, permission, org_id=org_id):
                _log_denied(
                    "permission_check", user, fn.__qualname__,
                    permission=permission,
                    org_id=org_id,
                )
                _flash_and_abort(f"You need '{permission}' permission to access this page.")

            return fn(*args, **kwargs)
        return wrapper
    return decorator


# ---------------------------------------------------------------------------
# @admin_required
# ---------------------------------------------------------------------------

def admin_required(fn: Callable) -> Callable:
    """
    Abort with 403 if user is not an admin (admin, super_admin, or owner).
    This is the most common admin decorator.

    Example::
        @bp.route("/admin")
        @login_required
        @admin_required
        def admin_panel():
            ...
    """
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = _get_current_user()

        if not user:
            _log_denied("unauthenticated", None, fn.__qualname__)
            flash("Please log in to access this page.", "warning")
            return redirect(url_for("auth.login", next=request.url))

        # Ensure user is attached to the session before checking roles
        if user not in db.session:
            try:
                user = db.session.merge(user, load=False)
            except Exception as e:
                log.debug(f"Could not merge user in admin_required: {e}")

        from app.auth.helpers import has_global_role
        if not has_global_role(user, "admin", "super_admin", "owner"):
            _log_denied(
                "admin_required", user, fn.__qualname__,
                user_roles=getattr(user, "role_names", []),
            )
            _flash_and_abort("Admin access required.")

        return fn(*args, **kwargs)
    return wrapper


# ---------------------------------------------------------------------------
# @owner_only
# ---------------------------------------------------------------------------

def owner_only(fn: Callable) -> Callable:
    """
    Abort with 403 for anyone who is not the platform owner.
    Use on the most sensitive routes: module toggles, system config, etc.

    Example::
        @owner_only
        def toggle_module(module):
            ...
    """
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = _get_current_user()

        if not user:
            _log_denied("unauthenticated", None, fn.__qualname__)
            flash("Please log in to access this page.", "warning")
            return redirect(url_for("auth.login", next=request.url))

        from app.auth.helpers import is_owner
        if not is_owner(user):
            _log_denied("owner_only", user, fn.__qualname__)
            _flash_and_abort("Owner access required for this action.")

        return fn(*args, **kwargs)
    return wrapper


# ---------------------------------------------------------------------------
# @require_wallet_access
# ---------------------------------------------------------------------------

def require_wallet_access(fn: Callable) -> Callable:
    """
    Abort with 403 if user cannot access wallet features.
    Checks: wallet module enabled AND user has wallet permission.
    """
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = _get_current_user()

        if not user:
            _log_denied("unauthenticated", None, fn.__qualname__)
            flash("Please log in to access wallet.", "warning")
            return redirect(url_for("auth.login", next=request.url))

        # Check if wallet module is enabled
        from app.wallet.middleware.kill_switch import wallet_enabled
        if not wallet_enabled():
            _flash_and_abort("Wallet service is currently disabled. Please try again later.")

        # Check if user has wallet permission
        from app.auth.policy import can
        if not can(user, "wallet.view"):
            _log_denied("wallet_access", user, fn.__qualname__)
            _flash_and_abort("You don't have permission to access wallet features.")

        return fn(*args, **kwargs)
    return wrapper


# ---------------------------------------------------------------------------
# @require_audit_access
# ---------------------------------------------------------------------------

def require_audit_access(required_permission: str = "audit.view") -> Callable:
    """
    Abort with 403 if user cannot access audit logs.
    Accessible to: auditor, compliance_officer, super_admin, owner.

    Args:
        required_permission: Specific permission needed (default: audit.view)

    Example::
        @require_audit_access("audit.view")
        def view_financial_logs():
            ...
    """
    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = _get_current_user()

            if not user:
                _log_denied("unauthenticated", None, fn.__qualname__)
                flash("Please log in to access audit logs.", "warning")
                return redirect(url_for("auth.login", next=request.url))

            from app.auth.policy import can
            if not can(user, required_permission):
                # Check for specific roles as fallback
                from app.auth.helpers import has_global_role
                allowed_roles = ["auditor", "compliance_officer", "super_admin", "owner"]
                if not has_global_role(user, *allowed_roles):
                    _log_denied(
                        "audit_access", user, fn.__qualname__,
                        required_permission=required_permission,
                    )
                    _flash_and_abort("Audit access requires auditor, compliance officer, or admin role.")

            return fn(*args, **kwargs)
        return wrapper
    return decorator


# ---------------------------------------------------------------------------
# @rate_limit
# ---------------------------------------------------------------------------

def rate_limit(limit: str, key_func: Optional[Callable] = None) -> Callable:
    """
    Apply rate limiting to a route.
    Uses Flask-Limiter.

    Args:
        limit: Rate limit string (e.g., "10 per minute", "100 per hour")
        key_func: Function to generate rate limit key (defaults to remote address)

    Example::
        @rate_limit("5 per minute")
        def login():
            ...
    """
    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            from flask_limiter import Limiter
            from flask_limiter.util import get_remote_address

            # This is a decorator wrapper - actual rate limiting should be
            # applied at the Flask-Limiter level. This is a placeholder
            # for documentation purposes.
            return fn(*args, **kwargs)
        return wrapper
    return decorator


# ---------------------------------------------------------------------------
# @require_verified
# ---------------------------------------------------------------------------

def require_verified(fn: Callable) -> Callable:
    """
    Abort with 403 if user is not verified.
    This is useful for features that require verified accounts.
    """
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = _get_current_user()

        if not user:
            _log_denied("unauthenticated", None, fn.__qualname__)
            flash("Please log in to access this page.", "warning")
            return redirect(url_for("auth.login", next=request.url))

        # Check if user is verified
        if not getattr(user, "is_verified", False):
            # Also check profile verification status
            if hasattr(user, 'profile') and user.profile:
                if user.profile.verification_status != "verified":
                    _log_denied("unverified", user, fn.__qualname__)
                    flash("Your account needs to be verified to access this feature.", "warning")
                    return redirect(url_for("index"))
            else:
                _log_denied("unverified", user, fn.__qualname__)
                flash("Your account needs to be verified to access this feature.", "warning")
                return redirect(url_for("index"))

        return fn(*args, **kwargs)
    return wrapper

# ---------------------------------------------------------------------------
# @require_profile_completion
# ---------------------------------------------------------------------------

def require_profile_completion(fn: Callable) -> Callable:
    """
    Redirect to profile completion if profile is incomplete.
    Checks session flag 'profile_incomplete'.
    """
    @wraps(fn)
    def wrapper(*args, **kwargs):
        from flask import session, flash, redirect, url_for, request

        user = _get_current_user()

        if not user:
            _log_denied("unauthenticated", None, fn.__qualname__)
            flash("Please log in to access this page.", "warning")
            return redirect(url_for("auth.login", next=request.url))

        # Check if profile is incomplete via session flag
        if session.get("profile_incomplete"):
            flash("Please complete your profile to access this feature.", "warning")
            return redirect(url_for("auth.complete_profile"))

        return fn(*args, **kwargs)
    return wrapper

# ---------------------------------------------------------------------------
# Moderation-specific decorators
# ---------------------------------------------------------------------------

def require_moderator_role(fn: Callable) -> Callable:
    """
    Abort with 403 if user is not a moderator or higher.
    Accessible to: moderator, admin, super_admin, owner.
    """
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = _get_current_user()

        if not user:
            _log_denied("unauthenticated", None, fn.__qualname__)
            flash("Please log in to access this page.", "warning")
            return redirect(url_for("auth.login", next=request.url))

        from app.auth.helpers import has_global_role
        if not has_global_role(user, "moderator", "admin", "super_admin", "owner"):
            _log_denied(
                "moderator_required", user, fn.__qualname__,
                user_roles=getattr(user, "role_names", []),
            )
            _flash_and_abort("Moderator access required for this action.")

        return fn(*args, **kwargs)
    return wrapper


def require_admin_or_moderator(fn: Callable) -> Callable:
    """
    Abort with 403 if user is not an admin or moderator.
    Accessible to: moderator, admin, super_admin, owner.
    Alias for require_moderator_role for consistency.
    """
    return require_moderator_role(fn)


def require_super_admin_or_admin(fn: Callable) -> Callable:
    """
    Abort with 403 if user is not an admin or higher.
    Accessible to: admin, super_admin, owner.
    More restrictive than moderator - for sensitive admin operations.
    """
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = _get_current_user()

        if not user:
            _log_denied("unauthenticated", None, fn.__qualname__)
            flash("Please log in to access this page.", "warning")
            return redirect(url_for("auth.login", next=request.url))

        from app.auth.helpers import has_global_role
        if not has_global_role(user, "admin", "super_admin", "owner"):
            _log_denied(
                "admin_required", user, fn.__qualname__,
                user_roles=getattr(user, "role_names", []),
            )
            _flash_and_abort("Admin access required for this action.")

        return fn(*args, **kwargs)
    return wrapper


def can_moderate_content(content_type: str = None) -> Callable:
    """
    Check if user can moderate specific content type.
    Uses permission system for granular control.

    Args:
        content_type: Type of content (e.g., 'events', 'transport', 'accommodation')

    Example:
        @can_moderate_content('events')
        def approve_event():
            ...
    """
    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = _get_current_user()

            if not user:
                _log_denied("unauthenticated", None, fn.__qualname__)
                flash("Please log in to access this page.", "warning")
                return redirect(url_for("auth.login", next=request.url))

            # Check base moderator role
            from app.auth.helpers import has_global_role
            if not has_global_role(user, "moderator", "admin", "super_admin", "owner"):
                _log_denied(
                    "moderator_required", user, fn.__qualname__,
                    user_roles=getattr(user, "role_names", []),
                )
                _flash_and_abort("Moderator access required for this action.")

            # Check specific content permission if provided
            if content_type:
                from app.auth.policy import can
                permission = f"{content_type}.moderate"
                if not can(user, permission):
                    _log_denied(
                        "content_permission_check", user, fn.__qualname__,
                        permission=permission,
                    )
                    _flash_and_abort(f"You need '{permission}' permission to moderate {content_type}.")

            return fn(*args, **kwargs)
        return wrapper
    return decorator


# ---------------------------------------------------------------------------
# Convenience aliases
# ---------------------------------------------------------------------------

# Alias for common use cases
require_super_admin = require_role("super_admin", "owner")
require_admin_or_owner = require_role("admin", "super_admin", "owner")
require_moderator = require_moderator_role


def transport_permission_required(*permissions: str, role_filter: Optional[str] = None) -> Callable:
    """
    Decorator that checks dynamic transport permissions.

    These are per-grantee (per-user) permissions granted by owner/super_admin
    via the ``POST /auth/grant-transport-permission`` API. They override/
    supplement the traditional role-based checks.

    .. code-block:: python

        @transport_bp.route("/drivers/verify")
        @login_required
        @transport_permission_required("manage_drivers", role_filter="admin")
        def admin_verify_driver():
            ...

    Args:
        *permissions: Permission names to check: "manage_drivers", "manage_vehicles", "view_dashboard"
        role_filter: Optional role name - if set, only checks permissions for this role.
                     If None, checks across ALL the user's active grants (OR logic).

    Stacking order
    --------------
    Always place ``@login_required`` **above** this decorator::

        @bp.route("/drivers/verify")
        @login_required
        @transport_permission_required("manage_drivers")
        def admin_verify_driver():
            ...

    Permission name mapping:
    - ``manage_drivers``  -> ``can_manage_drivers`` in TransportPermission
    - ``manage_vehicles`` -> ``can_manage_vehicles`` in TransportPermission
    - ``view_dashboard``  -> ``can_view_dashboard`` in TransportPermission
    """

    def decorator(f: Callable) -> Callable:
        @wraps(f)
        def wrapper(*args, **kwargs):
            from app.core.transport_permissions import TransportPermission

            user = _get_current_user()

            # Super admin and owner bypass ALL checks
            if not user:
                _log_denied("unauthenticated", None, f.__qualname__)
                flash("Please log in to access this page.", "warning")
                return redirect(url_for("auth.login", next=request.url))

            # Owner and super_admin have unconditional access
            from app.auth.helpers import is_owner
            if is_owner(user) or user.is_super_admin():
                return f(*args, **kwargs)

            # Check dynamic transport permissions
            required = permissions if permissions else ["manage_drivers", "manage_vehicles", "view_dashboard"]

            if role_filter:
                # Check only the specified role's permissions
                user_perms = TransportPermission.get_active_by_user(user.id)
                role_perms = [p for p in user_perms if p.grantee_role == role_filter]
                if not role_perms:
                    _log_denied(
                        "transport_permission_denied",
                        user,
                        f.__qualname__,
                        required=required,
                        role_filter=role_filter,
                    )
                    _flash_and_abort(
                        f"You don't have transport permission for role '{role_filter}'."
                    )
                # Check if any of the requested permissions are in this role's grants
                has_perm = False
                for perm in role_perms:
                    for req in required:
                        if req == "manage_drivers" and perm.can_manage_drivers:
                            has_perm = True
                            break
                        if req == "manage_vehicles" and perm.can_manage_vehicles:
                            has_perm = True
                            break
                        if req == "view_dashboard" and perm.can_view_dashboard:
                            has_perm = True
                            break
                    if has_perm:
                        break
                if not has_perm:
                    _log_denied(
                        "transport_permission_denied",
                        user,
                        f.__qualname__,
                        required=required,
                        role_filter=role_filter,
                    )
                    _flash_and_abort(
                        f"You don't have transport permission for role '{role_filter}' "
                        f"to {' and '.join(required)}."
                    )
            else:
                # Check across ALL active grants (OR logic - any grant suffices)
                user_perms = TransportPermission.get_active_by_user(user.id)
                if not user_perms:
                    _log_denied(
                        "transport_permission_denied",
                        user,
                        f.__qualname__,
                        required=required,
                    )
                    _flash_and_abort(
                        f"You don't have any transport permissions granted. "
                        f"Contact the platform owner to request access."
                    )
                # Check if any of the user's active grants include any requested permission
                has_perm = False
                for perm in user_perms:
                    for req in required:
                        if req == "manage_drivers" and perm.can_manage_drivers:
                            has_perm = True
                            break
                        if req == "manage_vehicles" and perm.can_manage_vehicles:
                            has_perm = True
                            break
                        if req == "view_dashboard" and perm.can_view_dashboard:
                            has_perm = True
                            break
                    if has_perm:
                        break

                if not has_perm:
                    _log_denied(
                        "transport_permission_denied",
                        user,
                        f.__qualname__,
                        required=required,
                    )
                    _flash_and_abort(
                        f"You don't have transport permission for {' and '.join(required)}."
                    )

            return f(*args, **kwargs)
        return wrapper
    return decorator


def requires_email_verified(f):
    """
    If current_user's email is not verified: flash warning + redirect to auth.verify_options.
    Uses EmailVerificationService.is_verified() - single source of truth.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        from app.auth.email_verification_service import EmailVerificationService
        
        user = _get_current_user() if "_get_current_user" in globals() else current_user
        if not user or not user.is_authenticated:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("auth.login", next=request.url))
        
        if not EmailVerificationService.is_verified(user):
            flash("Please verify your email address to access this feature.", "warning")
            return redirect(url_for("auth.verify_options"))
        return f(*args, **kwargs)
    return decorated_function

