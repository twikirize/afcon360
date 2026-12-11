# app/transport/decorator.py
"""
Transport-specific decorators
"""
from functools import wraps
from flask import abort, redirect, url_for, flash, current_app, request
from flask_login import current_user

# -------------------------------
# Transport module decorator
# -------------------------------
def module_enabled_required(module_name):
    """
    Decorator to check if a module is enabled.
    Usage: @module_enabled_required("transport")
    """

    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            # Access config safely inside the request context
            # This runs when the route is actually called, not at import time
            module_flags = current_app.config.get("MODULE_FLAGS", {})

            if not module_flags.get(module_name, False):
                if current_user.is_authenticated:
                    if hasattr(current_user, 'has_global_role') and current_user.has_global_role('admin'):
                        flash(
                            f'{module_name.title()} module is disabled. '
                            f'Enable it from admin dashboard or set ENABLE_{module_name.upper()}=true in .env',
                            'warning'
                        )
                        return redirect(url_for('admin.super_dashboard'))
                    else:
                        flash(f'{module_name.title()} services are currently unavailable.', 'info')
                        return redirect(url_for('index'))
                else:
                    abort(404)

            return f(*args, **kwargs)

        return decorated_function

    return decorator

# Alias for routes.py
#module_enabled_required = transport_enabled_required

# -------------------------------
# Role decorator (example)
# -------------------------------
def role_required(role_name):
    """Require an authenticated user with the named global role.

    Delegates to app.auth.helpers.has_global_role, which correctly
    walks UserRole → Role.name, honors the owner bypass, and
    respects the active-role context. The previous body compared a
    role-name string against UserRole ORM objects, which is always
    True, so every decorated route redirected regardless of the
    caller's roles.
    """
    from app.auth.helpers import has_global_role

    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                flash("Please log in to continue.", "warning")
                return redirect(url_for("auth.login", next=request.url))
            if not has_global_role(current_user, role_name):
                flash("You do not have permission to access this page.", "danger")
                return redirect(url_for("transport.home"))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

# -------------------------------
# Rate limit decorator (example)
# -------------------------------
def rate_limit(key, per_minute=5):
    """
    Example rate limiter for transport routes.
    Connects to Flask-Limiter or custom logic.
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            # Add real rate limit logic here if needed
            return f(*args, **kwargs)
        return decorated_function
    return decorator

# -------------------------------
# Feature decorator
# -------------------------------
# Transport Admin Required
# -------------------------------
def transport_admin_required(f):
    """Restrict access to owner, super_admin, admin, or transport_admin roles."""
    from functools import wraps
    from flask import abort, redirect, url_for, flash
    from flask_login import current_user
    from app.auth.helpers import has_global_role

    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            abort(403)
        if not has_global_role(current_user, "owner", "super_admin", "admin", "transport_admin"):
            flash("You do not have permission to access this page.", "danger")
            return redirect(url_for("transport.home"))
        return f(*args, **kwargs)
    return decorated_function


# -------------------------------
# Transport review (operator) gate
# -------------------------------
# The people who may decide whether a driver or vehicle is legitimate.
# Driver approval, licence verification, certification and vehicle moderation
# were previously split across three inconsistent gates
# (``transport_admin_required``, ``role_required("admin")``, ``admin_required``),
# which left ``compliance_officer`` and ``moderator`` out of the transport admin
# pages entirely and ``transport_admin`` out of the licence-verification page.
TRANSPORT_REVIEWER_ROLES = (
    "owner",
    "super_admin",
    "admin",
    "transport_admin",
    "compliance_officer",
    "moderator",
)


def can_review_transport(user):
    """Whether ``user`` may record transport driver/vehicle review decisions.

    Single source of truth for the route guards below *and* for templates: a
    hidden button is never an authorization boundary, so every write re-checks
    this server-side.  Fails closed.
    """
    if user is None or not getattr(user, "is_authenticated", False):
        return False

    from app.auth.helpers import has_global_role

    try:
        return bool(has_global_role(user, *TRANSPORT_REVIEWER_ROLES))
    except Exception:
        return False


def transport_reviewer_required(f):
    """Restrict transport review consoles to the reviewer roles."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            abort(403)
        if not can_review_transport(current_user):
            flash("You do not have permission to review transport providers.", "danger")
            return redirect(url_for("transport.home"))
        return f(*args, **kwargs)
    return decorated_function


# -------------------------------
# Feature decorator
# -------------------------------
def transport_feature_enabled(feature_name):
    """Decorator factory for transport feature flags"""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            module_flags = current_app.config.get("MODULE_FLAGS", {})
            if not module_flags.get("transport", False):
                if current_user.is_authenticated:
                    flash('Transport module is disabled.', 'info')
                    return redirect(url_for('index'))
                else:
                    abort(404)
            return f(*args, **kwargs)
        return decorated_function
    return decorator
