# app/auth/routes.py
"""
Authentication routes: register, verify, login, logout, password reset, MFA.
Optimized for lazy loading.
"""

from __future__ import annotations

import secrets
import time
import json
import logging
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlparse, urljoin
from flask import (Blueprint, current_app, flash, jsonify, make_response, redirect, render_template, request, session, url_for,)
from flask_login import current_user, login_required, login_user, logout_user

from app.auth.decorators import require_role, require_fresh_user  # noqa: F401
from app.core.transport_permissions import TransportPermission
from app.extensions import db, limiter
from app.profile.models import get_profile_by_user

# Standardized blueprint name: auth
auth_bp = Blueprint("auth", __name__, url_prefix="")
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Security Helpers
# ---------------------------------------------------------------------------

def _verify_mfa_token(user, token: str, backup_code: bool = False) -> bool:
    """
    Verify MFA token for user with enhanced functionality.
    
    SECURITY: Used for owner login MFA requirement.
    
    Args:
        user: User model instance
        token: MFA code from user
        backup_code: Whether this is a backup code verification
        
    Returns:
        True if token valid, False otherwise
    """
    if not token:
        return False
    
    try:
        from app.identity.models.user import MFASecret
        
        # Get active MFA secret
        # AFCON360's verified login factor is TOTP. SMS is not yet a
        # completed login verifier, so never select it or accept a custom fallback.
        mfa_secret = MFASecret.query.filter_by(
            user_id=user.id,
            mfa_type='totp',
            is_active=True,
        ).first()
        
        if not mfa_secret:
            return False
        
        # Check if it's a backup code
        if backup_code or len(token) == 8:
            if mfa_secret.verify_backup_code(token.upper()):
                mfa_secret.last_used = datetime.now(timezone.utc)
                db.session.commit()
                return True
            return False
        
        # Verify TOTP token
        if mfa_secret.mfa_type == 'totp':
            import pyotp
            plaintext_secret = mfa_secret.get_totp_secret()
            totp = pyotp.TOTP(plaintext_secret)
            if totp.verify(token, valid_window=1):
                verified_at = datetime.now(timezone.utc)
                # Transparently encrypt historical plaintext secrets after
                # the owner proves possession with a valid current code.
                if not mfa_secret.totp_secret_is_encrypted:
                    mfa_secret.set_totp_secret(plaintext_secret)
                mfa_secret.last_used = verified_at
                from app.auth.security_policy import record_totp_proof
                record_totp_proof(user, verified_at, secret=plaintext_secret, commit=False)
                db.session.commit()
                return True
        
        # SMS verification (placeholder)
        elif mfa_secret.mfa_type == 'sms':
            # Implement SMS verification logic here
            return False
        
        return False
        
    except ImportError:
        # MFA must never fall back to a private, non-standard algorithm.
        current_app.logger.critical("pyotp is required for MFA verification but is unavailable")
        return False
    except Exception:
        current_app.logger.exception("MFA verification error")
        return False


def _owner_has_active_totp(user) -> bool:
    """Return whether an active TOTP secret exists, without assuming it was used."""
    from app.identity.models.user import MFASecret

    try:
        return MFASecret.query.filter_by(
            user_id=user.id,
            mfa_type="totp",
            is_active=True,
        ).first() is not None
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Could not inspect active owner TOTP enrollment")
        return False


def _begin_owner_mfa_setup(user, provisional_session_id=None) -> None:
    """Issue a 10-minute, password-verified TOTP enrollment capability only."""
    if provisional_session_id:
        try:
            from app.auth.sessions import revoke_session
            revoke_session(provisional_session_id)
        except Exception:
            current_app.logger.exception("Failed to revoke provisional owner session")

    session.clear()
    session["pending_owner_mfa_setup_user"] = user.public_id
    session["pending_owner_mfa_setup_expires_at"] = int(time.time()) + 600
    session.permanent = True
    _rotate_session_id()


def _rotate_session_id():
    """Rotate the Flask-Session SID after a successful authentication so a
    pre-login (attacker-supplied) session id cannot be fixed on the user.

    flask_session 0.8.0 provides SessionInterface.regenerate(); login_user()
    mutates the pre-auth session in place and — without rotation — the raw SID
    (SESSION_USE_SIGNER=False) survives unchanged across the anonymous ->
    authenticated transition (session fixation). BACKLOG:1179 [D2].
    """
    try:
        interface = current_app.session_interface
        if hasattr(interface, "regenerate"):
            interface.regenerate(session)
    except Exception:
        current_app.logger.exception("session_id_regenerate_failed")


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Native User -> browser session handoff
# ---------------------------------------------------------------------------

@auth_bp.get("/auth/mobile-handoff")
def mobile_web_handoff_page():
    """Render the same-origin page that redeems a fragment-only handoff code."""
    response = make_response(render_template("auth/mobile_handoff.html"))
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@auth_bp.post("/auth/mobile-handoff/exchange")
@limiter.limit("12 per minute")
def mobile_web_handoff_exchange():
    """Consume a native grant and replace only this browser's current login."""
    data = request.get_json(silent=True) or {}
    code = data.get("handoff_code")
    if not isinstance(code, str) or not 40 <= len(code) <= 128:
        response = jsonify({
            "success": False,
            "code": "invalid_web_handoff",
            "message": "This Pamoja sign-in link is invalid or has expired. Start again from the app.",
        })
        response.status_code = 400
        response.headers["Cache-Control"] = "no-store"
        return response

    # The production public origin is configured, not inferred from an
    # arbitrary Host header. Invalid/unconfigured hosts never affect a browser
    # login or consume the grant.
    try:
        from app.auth.mobile_web_handoff import (
            consume_mobile_web_handoff,
            trusted_request_origin,
        )

        origin = trusted_request_origin()
    except ValueError:
        response = jsonify({
            "success": False,
            "code": "untrusted_web_origin",
            "message": "This Pamoja website origin is not trusted. Your current browser account has not been changed.",
        })
        response.status_code = 403
        response.headers["Cache-Control"] = "no-store"
        return response
    except Exception:
        current_app.logger.exception("Pamoja website handoff origin is unavailable")
        response = jsonify({
            "success": False,
            "code": "web_handoff_unavailable",
            "message": "Secure sign-in is temporarily unavailable. Your current browser account has not been changed.",
        })
        response.status_code = 503
        response.headers["Cache-Control"] = "no-store"
        return response

    # Consume and revalidate the native grant BEFORE touching the browser
    # session. Invalid, expired, replayed, revoked or unavailable grants leave
    # the browser's existing account and session data untouched.
    try:
        grant = consume_mobile_web_handoff(code, origin)
    except Exception:
        current_app.logger.exception("Pamoja website handoff redemption unavailable")
        response = jsonify({
            "success": False,
            "code": "web_handoff_unavailable",
            "message": "Secure sign-in is temporarily unavailable. Your current browser account has not been changed.",
        })
        response.status_code = 503
        response.headers["Cache-Control"] = "no-store"
        return response

    if not grant:
        response = jsonify({
            "success": False,
            "code": "invalid_web_handoff",
            "message": "This Pamoja sign-in link is invalid or has expired. Your current browser account has not been changed.",
        })
        response.status_code = 401
        response.headers["Cache-Control"] = "no-store"
        return response

    # Flask-Session's regenerate() is mandatory. Snapshot the current session
    # so a rotation failure restores User B's browser state, including its SID.
    interface = current_app.session_interface
    regenerate = getattr(interface, "regenerate", None)
    if not callable(regenerate):
        response = jsonify({
            "success": False,
            "code": "web_session_rotation_unavailable",
            "message": "Secure website sign-in is temporarily unavailable. Your current browser account has not been changed.",
        })
        response.status_code = 503
        response.headers["Cache-Control"] = "no-store"
        return response

    previous_session_values = dict(session)
    previous_session_sid = getattr(session, "sid", None)
    try:
        # Make an otherwise empty anonymous session non-empty so
        # Flask-Session 0.8.0 regenerates it too.
        session["_pamoja_handoff_rotation"] = secrets.token_urlsafe(12)
        regenerate(session)
        session.pop("_pamoja_handoff_rotation", None)
    except Exception:
        try:
            session.clear()
            session.update(previous_session_values)
            if previous_session_sid is not None:
                session.sid = previous_session_sid
            session.modified = True
        except Exception:
            current_app.logger.exception("Pamoja browser session snapshot restoration failed")
        current_app.logger.exception("Pamoja browser session identifier rotation failed")
        response = jsonify({
            "success": False,
            "code": "web_session_rotation_failed",
            "message": "Secure website sign-in could not be completed. Your current browser account has not been changed.",
        })
        response.status_code = 503
        response.headers["Cache-Control"] = "no-store"
        return response

    previous_browser_user_public_id = (
        getattr(current_user, "public_id", None)
        if getattr(current_user, "is_authenticated", False)
        else None
    )
    user = grant["user"]

    # This terminates only the current browser session. It does not revoke
    # User B's other browser/device sessions or the native User A session.
    logout_user()
    session.clear()
    # Clear a prior remember-cookie so it cannot restore User B on the next
    # browser request. The new User A login is explicitly non-remembered.
    session["_remember"] = "clear"

    try:
        # This establishes browser authentication but is not a fresh MFA
        # proof; sensitive actions continue to require the canonical step-up.
        authenticated = login_user(user, remember=False, fresh=False)
    except Exception:
        session.clear()
        current_app.logger.exception("Pamoja browser handoff login failed")
        response = jsonify({
            "success": False,
            "code": "web_handoff_login_failed",
            "message": "Pamoja could not finish signing in this browser. Please open the page again from the app.",
        })
        response.status_code = 503
        response.headers["Cache-Control"] = "no-store"
        return response

    if not authenticated:
        session.clear()
        response = jsonify({
            "success": False,
            "code": "web_handoff_login_rejected",
            "message": "This account cannot sign in to Pamoja at the moment.",
        })
        response.status_code = 403
        response.headers["Cache-Control"] = "no-store"
        return response

    # Never log the one-time code or native bearer/refresh credentials.
    try:
        from app.audit.comprehensive_audit import AuditService

        AuditService.security(
            event_type="native_web_handoff_redeemed",
            severity="INFO",
            description="Native User account established a browser session",
            user_id=getattr(user, "id", None),
            ip_address=request.remote_addr,
            user_agent=request.headers.get("User-Agent"),
            extra_data={
                "previous_browser_user_public_id": previous_browser_user_public_id,
                "native_session_fingerprint": grant.get("native_session_fingerprint"),
                "next_path": grant["next_path"],
                "web_session_fresh": False,
            },
        )
    except Exception:
        current_app.logger.exception("Pamoja native website handoff audit failed")

    response = jsonify({
        "success": True,
        "data": {"next_path": grant["next_path"]},
    })
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response, 200


# Post-login redirect helper
# ---------------------------------------------------------------------------

def _dashboard_for_user(user) -> str:
    """
    Return the URL for this user's home dashboard based on their
    HIGHEST-PRIVILEGE role (role hierarchy aware) and current context.

    RULE: If the user has NOT completed onboarding, redirect to the
    onboarding landing page regardless of roles.
    """

    # Re-resolve an explicitly selected workspace before legacy role routing.
    # The legacy branches remain as a compatibility fallback during migration.
    try:
        from app.auth.context import get_active_context

        active_context = get_active_context(user)
        if active_context.type.value != "personal" and active_context.workspace_url:
            return active_context.workspace_url
    except Exception as exc:
        current_app.logger.debug("Canonical context redirect unavailable: %s", exc)
    
    # STEP 2: Owner check
    if hasattr(user, 'is_app_owner') and callable(user.is_app_owner):
        try:
            if user.is_app_owner():
                return url_for("admin.owner.dashboard")
        except Exception as e:
            current_app.logger.warning(f"Error calling is_app_owner(): {e}")

    # STEP 3: Build role set
    role_names = set()
    try:
        if hasattr(user, 'roles'):
            for user_role in user.roles:
                if hasattr(user_role, 'role') and user_role.role:
                    role_names.add(user_role.role.name)
                elif hasattr(user_role, 'name'):
                    role_names.add(user_role.name)
        if hasattr(user, 'role_names'):
            try:
                names = user.role_names
                if isinstance(names, (list, set, tuple)):
                    role_names.update(names)
            except Exception:
                pass
    except Exception as e:
        current_app.logger.warning(f"Error getting user roles: {e}")

    # STEP 4: Owner role in names
    owner_roles = {'owner', 'app_owner', 'system_owner', 'platform_owner'}
    if any(owner_role in role_names for owner_role in owner_roles):
        return url_for("admin.owner.dashboard")

    # STEP 5: Org context
    from flask import session
    current_context = session.get("current_context", "individual")
    current_org_id = session.get("current_org_id")

    if current_context == "organization" and current_org_id:
        try:
            from app.auth.context import _organisation_public_id_to_slug
            return url_for("org.dashboard", org_id=_organisation_public_id_to_slug(current_org_id))
        except:
            pass

    # STEP 6: System admin roles
    if "super_admin" in role_names or "admin" in role_names:
        return url_for("admin.super_dashboard")

    if "org_admin" in role_names:
        try:
            return url_for("auth.select_organization")
        except:
            pass

    if "moderator" in role_names:
        try:
            return url_for("moderator.dashboard")
        except:
            return url_for("index")

    if "support" in role_names:
        try:
            return url_for("support.dashboard")
        except:
            return url_for("index")

    # STEP 7: New specialized admin roles
    if "event_manager" in role_names:
        try:
            return url_for("admin.event_manager_dashboard")
        except:
            return url_for("index")

    if "transport_admin" in role_names:
        try:
            return url_for("admin.transport_admin_dashboard")
        except:
            return url_for("index")

    if "wallet_admin" in role_names:
        try:
            return url_for("admin.wallet_admin_dashboard")
        except:
            return url_for("index")

    if "accommodation_admin" in role_names:
        try:
            return url_for("accommodation.admin_dashboard")
        except:
            return url_for("index")

    if "tourism_admin" in role_names:
        try:
            return url_for("admin.tourism_admin_dashboard")
        except:
            return url_for("index")

    if "org_member" in role_names:
        try:
            return url_for("admin.org_member_dashboard")
        except:
            return url_for("index")

    if "auditor" in role_names:
        try:
            return url_for("admin.role_dashboard", role_name="auditor")
        except:
            return url_for("index")

    if "compliance_officer" in role_names:
        try:
            return url_for("admin.role_dashboard", role_name="compliance_officer")
        except:
            return url_for("index")

    # STEP 7: Check for driver profile
    try:
        from app.transport.models import DriverProfile, VerificationTier
        driver = DriverProfile.query.filter_by(user_id=user.id).first()
        if driver and driver.verification_tier == VerificationTier.PLATFORM_VERIFIED:
            # P1 context recovery: the dashboard requires an active
            # Driver context, which a fresh login never has. Establish
            # the single eligible Driver context through the same
            # switch service (same eligibility validation) as the UI
            # path, so the redirect target below is reachable. Any
            # failure (including multiple eligible contexts, which need
            # an explicit user choice) falls through to the default
            # dashboard below — never a dead-end 403.
            try:
                from app.auth.context import (
                    ContextType as _CT,
                    get_available_contexts,
                    switch_context as _select_context,
                )
                _driver_ctx = [
                    c for c in get_available_contexts(user)
                    if c.type == _CT.DRIVER
                ]
                if len(_driver_ctx) == 1:
                    _select_context(user, {
                        "type": "driver",
                        "public_id": _driver_ctx[0].public_id,
                        "role": _driver_ctx[0].role,
                    })
                    return url_for("transport.driver_dashboard")
            except Exception:
                pass
    except Exception:
        pass

    # STEP 8: Event organiser role
    if "event_manager" in role_names:
        try:
            return url_for("events.my_events")
        except:
            pass

    # STEP 9: Default fan dashboard
    try:
        return url_for("user.dashboard")
    except:
        return url_for("index")

# ---------------------------------------------------------------------------
# Security helpers
# ---------------------------------------------------------------------------

def _ct_delay() -> None:
    """Constant-time delay."""
    time.sleep(0.050 + secrets.randbelow(51) / 1000.0)

def generate_csrf_token():
    """Generate a CSRF token."""
    if '_csrf_token' not in session:
        session['_csrf_token'] = secrets.token_urlsafe(32)
    return session['_csrf_token']


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

@auth_bp.route("/register", methods=["GET", "POST"], endpoint="register")
@limiter.limit("10 per minute")
def register():
    # Lazy imports
    from app.auth.validators import validate_registration
    from app.auth.services import register_user
    from app.auth.registration_policy import email_verification_required
    from app.auth.pending_registration import start_pending_registration

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password =  request.form.get("password") or ""
        email    = (request.form.get("email")    or "").strip() or None
        security_question = (request.form.get("security_question") or "").strip() or None
        security_answer = (request.form.get("security_answer") or "").strip() or None

        def _rerender(**extra):
            return render_template("register.html",
                                   username=username,
                                   email=email,
                                   security_question=security_question,
                                   security_answer=security_answer,
                                   **extra)

        # Owner-controlled toggle (Auth Settings page) decides whether an
        # email + OTP is mandatory for every new account.
        require_email_verification = email_verification_required()

        phone = (request.form.get("phone") or "").strip() or None

        if require_email_verification and not email:
            flash("Email is required for registration.", "danger")
            return _rerender()

        # If email is not provided, security question and answer become required
        if not email:
            if not security_question:
                flash("Security question is required when email is not provided.", "danger")
                return _rerender()
            if not security_answer:
                flash("Security answer is required when email is not provided.", "danger")
                return _rerender()
            if len(security_answer) < 2:
                flash("Security answer must be at least 2 characters long.", "danger")
                return _rerender()

        if len(username) > 64 or len(password) > 128 or (email and len(email) > 255):
            flash("Input exceeds maximum length.", "danger")
            return _rerender()

        ok, msg = validate_registration(username, password, email)
        if not ok:
            flash(msg, "danger")
            return _rerender()

        # ------------------------------------------------------------------
        # Verified path: prove the inbox BEFORE creating any database row.
        # ------------------------------------------------------------------
        if email and require_email_verification:
            result = start_pending_registration(
                username=username,
                password=password,
                email=email,
                ip=request.remote_addr,
                user_agent=request.headers.get("User-Agent", ""),
                extra={"phone": phone} if phone else None,
            )

            if not result.success:
                if result.suggestion:
                    flash(f"{result.message}", "warning")
                else:
                    flash(result.message, "danger")
                return _rerender(email_suggestion=result.suggestion)

            # Hold only the opaque token server-side; no credentials in session.
            session["pending_registration_token"] = result.token
            session["pending_registration_email"] = result.email

            if result.debug_otp:
                flash(f"[DEV] Your verification code is {result.debug_otp}", "info")

            flash(result.message, "success")
            return redirect(url_for("auth.verify_signup"))

        # ------------------------------------------------------------------
        # Unverified path (owner toggle off, or no-email + security question).
        # ------------------------------------------------------------------
        try:
            # Pass security_question and security_answer to register_user
            result = register_user(
                username=username,
                password=password,
                email=email,
                security_question=security_question,
                security_answer=security_answer,
                phone=phone,
                ip_address=request.remote_addr,
                user_agent=request.headers.get("User-Agent", ""),
            )
        except ValueError as exc:
            db.session.rollback()
            current_app.logger.warning("registration_rejected", extra={"reason": str(exc), "username": username})
            flash(str(exc) or "Invalid registration details.", "warning")
            return _rerender()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("registration_backend_error")
            flash("Registration is temporarily unavailable.", "danger")
            return _rerender()

        # Check if email was provided
        if not email:
            # Handle recovery code from register_user result
            recovery_code = None
            # Try to get recovery code from result
            if hasattr(result, 'recovery_code'):
                recovery_code = result.recovery_code
            elif isinstance(result, dict) and 'recovery_code' in result:
                recovery_code = result['recovery_code']
            elif getattr(result, "_recovery_code", None):
                recovery_code = result._recovery_code
            else:
                # If register_user doesn't provide a recovery code, generate a placeholder
                # In a real implementation, this should be handled by the service
                recovery_code = secrets.token_urlsafe(16)

            flash(f"Registration successful! Since no email was provided, please save your recovery code: {recovery_code}", "warning")
        else:
            flash("Registration successful! You can now log in.", "success")

        return redirect(url_for("auth.login"))

    from config import APP_NAME
    return render_template("register.html", app_name=APP_NAME)


# ---------------------------------------------------------------------------
# Signup email verification (OTP) - account is created only on success
# ---------------------------------------------------------------------------

@auth_bp.route("/verify-signup", methods=["GET", "POST"], endpoint="verify_signup")
@limiter.limit("20 per hour", methods=["POST"])
def verify_signup():
    """
    Confirm the 6-digit code emailed during registration.

    The user record is created here - and only here - once the OTP proves the
    address is real and reachable.
    """
    from app.auth.pending_registration import (
        get_pending_registration,
        verify_pending_registration,
    )

    token = session.get("pending_registration_token")
    if not token:
        flash("Please start by creating your account.", "info")
        return redirect(url_for("auth.register"))

    pending = get_pending_registration(token)

    if request.method == "GET":
        if not pending:
            flash("Your verification session expired. Please sign up again.", "warning")
            session.pop("pending_registration_token", None)
            session.pop("pending_registration_email", None)
            return redirect(url_for("auth.register"))

        return render_template(
            "auth/verify_signup.html",
            email=pending.get("email"),
            expires_in=max(0, int(pending.get("expires_at", 0) - time.time())),
        )

    # POST - check the submitted code
    code = (request.form.get("code") or "").strip()

    result = verify_pending_registration(
        token,
        code,
        ip=request.remote_addr,
        user_agent=request.headers.get("User-Agent", ""),
    )

    if not result.success:
        if result.code in ("expired", "too_many_attempts"):
            session.pop("pending_registration_token", None)
            flash(result.message, "danger")
            return redirect(url_for("auth.register"))

        flash(result.message, "danger")
        return render_template(
            "auth/verify_signup.html",
            email=session.get("pending_registration_email"),
            remaining_attempts=result.remaining_attempts,
        )

    # Success - the account now exists and is verified.
    session.pop("pending_registration_token", None)
    session.pop("pending_registration_email", None)

    current_app.logger.info(
        "Signup verified and account created for %s", result.user.public_id
    )

    if result.already_existed:
        flash("Your email is already verified. Please log in.", "info")
    else:
        flash("Email verified! Your account has been created. You can now log in.", "success")

    return redirect(url_for("auth.login"))


@auth_bp.route("/verify-signup/resend", methods=["POST"], endpoint="resend_signup_otp")
@limiter.limit("5 per hour")
def resend_signup_otp():
    """Send a fresh signup OTP (supports the client-side silent resync)."""
    from app.auth.pending_registration import restart_pending_registration

    token = session.get("pending_registration_token")
    wants_json = request.accept_mimetypes.best == "application/json" or request.is_json

    result = restart_pending_registration(token=token, ip=request.remote_addr)

    if wants_json:
        status = 200 if result.success else (429 if result.retry_after else 400)
        return jsonify({
            "success": result.success,
            "message": result.message,
            "code": result.code,
            "retry_after": result.retry_after,
            "debug_otp": result.debug_otp,
        }), status

    if not result.success:
        flash(result.message, "danger")
        if result.code == "expired":
            return redirect(url_for("auth.register"))
        return redirect(url_for("auth.verify_signup"))

    if result.debug_otp:
        flash(f"[DEV] Your verification code is {result.debug_otp}", "info")
    flash(result.message, "success")
    return redirect(url_for("auth.verify_signup"))


@auth_bp.route("/verify-signup/keep-alive", methods=["POST"], endpoint="signup_keep_alive")
@limiter.limit("60 per hour")
def signup_keep_alive():
    """
    Extend the pending-registration TTL while the user is actively verifying.

    Called by the verification page on focus/typing so an engaged user is never
    timed out mid-entry, up to a hard lifetime ceiling.
    """
    from app.auth.pending_registration import touch_pending_registration

    token = session.get("pending_registration_token")
    if not token:
        return jsonify({"success": False, "code": "no_session"}), 400

    extended, seconds_left = touch_pending_registration(token)
    return jsonify({
        "success": extended,
        "expires_in": seconds_left,
    })



# ---------------------------------------------------------------------------
# Email verification (legacy token-based)
# ---------------------------------------------------------------------------

@auth_bp.route("/verify", methods=["GET"], endpoint="verify")
@limiter.limit("30 per hour")
def verify():
    from app.auth.services import verify_email
    token = request.args.get("token")
    token = token[:128] if token else None
    if not token or not verify_email(token):
        flash("Invalid or expired verification link.", "danger")
        return redirect(url_for("auth.login"))

    flash("Email verified. You can now log in.", "success")
    return redirect(url_for("auth.login"))

# ---------------------------------------------------------------------------
# Email verification via OTP code
# ---------------------------------------------------------------------------

@auth_bp.route("/verify-email", methods=["GET", "POST"], endpoint="verify_email_code")
@login_required
@limiter.limit("10 per hour")
@require_fresh_user
def verify_email_code():
    """
    Verify email using 6-digit OTP code.

    GET renders the code-entry form (so a clicked "verify" link / push
    notification no longer hits a 405). POST validates the submitted code.
    """
    from app.auth.email import verify_email_code as verify_code, send_verification_email
    from app.auth.email_verification_service import EmailVerificationService
    from app.identity.models.user import User

    if request.method == "GET":
        user = db.session.get(User, current_user.id)
        email = getattr(user, "email", None) if user else None
        
        # If user was redirected from login due to unverified email,
        # automatically send a new verification email
        if session.get("requires_email_verification"):
            if user and user.email and not EmailVerificationService.is_verified(user):
                send_verification_email(user)
                flash("A new verification code has been sent to your email.", "info")
            session.pop("requires_email_verification", None)
        
        return render_template("auth/verify_email.html", email=email)

    code = request.form.get("code", "").strip()

    if not code or len(code) != 6 or not code.isdigit():
        flash("Please enter a valid 6-digit code.", "danger")
        return redirect(request.referrer or url_for("index"))

    # Verify the code
    success, message = verify_code(current_user.id, code)

    if success:
        flash(message, "success")
        # Update session if needed
        session["email_verified"] = True
        # When email verification was initiated from the phone onboarding
        # gate, resume that step now that the account email is verified.
        phone_resume = session.pop("post_email_verification_redirect", None)
        if phone_resume:
            return redirect(phone_resume)
    else:
        flash(message, "danger")

    return redirect(request.referrer or url_for("index"))

# ---------------------------------------------------------------------------
# Phone verification via OTP code
# ---------------------------------------------------------------------------

@auth_bp.route("/verify-phone", methods=["GET", "POST"], endpoint="verify_phone")
@login_required
@limiter.limit("10 per hour")
@require_fresh_user
def verify_phone():
    """
    Verify phone number using the owner-selected OTP delivery transport.
    """
    from app.auth.phone_verification import PhoneVerificationService
    from app.auth.config_model import AuthConfiguration
    from app.auth.email_verification_service import EmailVerificationService
    from app.profile.models import get_profile_by_user

    profile = get_profile_by_user(current_user.public_id)
    phone_number = (
        (getattr(profile, "phone_number", "") if profile else "")
        or getattr(current_user, "phone", "")
        or ""
    )
    user_email = getattr(current_user, 'email', '') or ''

    if request.method == "GET":
        if not user_email:
            flash("No email address found on your account. Cannot start phone verification.", "danger")
            return redirect(url_for("profile.edit_profile"))
        try:
            phone_verification_transport = AuthConfiguration.get_config().get_phone_verification_transport()
        except Exception:
            phone_verification_transport = "email"
        return render_template(
            "auth/verify_phone.html",
            phone_number=phone_number,
            email=user_email,
            email_verified=EmailVerificationService.is_verified(current_user),
            phone_verified=bool(getattr(current_user, "phone_verified", False)),
            phone_code_sent=bool(session.get("phone_verification_code_sent")),
            phone_verification_transport=phone_verification_transport,
        )

    code = request.form.get("code", "").strip()
    if not code or len(code) != 6 or not code.isdigit():
        flash("Please enter a valid 6-digit code.", "danger")
        return redirect(request.referrer or url_for("index"))

    # While SMS is disabled, this OTP is delivered to the already-verified
    # account email. This records the platform's interim phone-verification
    # status; it does not independently prove possession of the phone handset.
    # Canonical name collection/verification remains in profile and KYC flows.
    success, message = PhoneVerificationService.verify_code(
        user=current_user,
        profile=profile,
        code=code,
    )

    if success:
        if AuthConfiguration._sms_delivery_enabled():
            flash("Phone number verified successfully!", "success")
        else:
            flash(
                "Phone verification completed using the code sent to your verified email. "
                "This interim step does not independently confirm access to the phone handset.",
                "success",
            )
        session["phone_verified"] = True
        session.pop("phone_verification_code_sent", None)
        return redirect(url_for("profile.account_overview"))
    else:
        flash(f"Invalid or expired verification code: {message}", "danger")

    return redirect(request.referrer or url_for("index"))

@auth_bp.route("/resend-verification", methods=["GET"], endpoint="resend_verification")
@login_required
@limiter.limit("5 per hour")
def resend_verification():
    """Resend a verification email to the current user."""
    from app.auth.email import send_verification_email
    from app.auth.email_verification_service import EmailVerificationService

    if not current_user.is_authenticated:
        return redirect(url_for("auth.login"))

    if EmailVerificationService.is_verified(current_user):
        flash("Your email is already verified.", "info")
        return redirect(request.referrer or url_for("profile.account_overview"))

    if not getattr(current_user, "email", None):
        flash("No email address is set on your account.", "danger")
        return redirect(request.referrer or url_for("profile.account_overview"))

    if send_verification_email(current_user):
        flash("Verification email resent. Please check your inbox.", "success")
        phone_verify_path = url_for("auth.verify_phone")
        if request.referrer and phone_verify_path in request.referrer:
            session["post_email_verification_redirect"] = phone_verify_path
        else:
            session.pop("post_email_verification_redirect", None)
    else:
        flash("Unable to resend verification email at this time. Please contact support.", "danger")

    return redirect(url_for("auth.verify_email_code"))

@auth_bp.route("/deactivate-account", endpoint="deactivate_account")
@login_required
def deactivate_account():
    from app.auth.services import activate_user

    if activate_user(str(current_user.public_id), active=False, actor_id=str(current_user.public_id)):
        logout_user()
        flash("Your account has been deactivated.", "info")
        return redirect(url_for("auth.login"))

    flash("Unable to deactivate your account. Please contact support.", "danger")
    return redirect(request.referrer or url_for("profile.account_overview"))

@auth_bp.route("/delete-account", endpoint="delete_account")
@login_required
def delete_account():
    return redirect(url_for("mobile_apps_delete_account"))

@auth_bp.route("/send-phone-verification", methods=["POST"], endpoint="send_phone_verification")
@login_required
@limiter.limit("5 per hour")
def send_phone_verification():
    """
    Send a phone-verification OTP through the owner-selected transport.
    If a new phone number is provided and differs from the profile, update the profile first.
    """
    from app.auth.phone_verification import PhoneVerificationService
    from app.profile.models import get_profile_by_user

    phone_number = request.form.get("phone_number", "").strip()

    if not phone_number:
        profile = get_profile_by_user(current_user.public_id)
        phone_number = (
            (getattr(profile, "phone_number", "") if profile else "")
            or getattr(current_user, "phone", "")
            or ""
        )
        if not phone_number:
            flash("Please provide a phone number.", "danger")
            return redirect(url_for("auth.verify_phone"))

    user_email = getattr(current_user, 'email', '') or ''
    if not user_email:
        flash("No email address found on your account. Cannot send verification code.", "danger")
        return redirect(request.referrer or url_for("auth.verify_phone"))

    profile = get_profile_by_user(current_user.public_id)
    # A failed resend must not leave the previous successful-send UI state
    # visible as though a fresh code had just been delivered.
    session.pop("phone_verification_code_sent", None)
    result = PhoneVerificationService.request_code(
        user=current_user,
        profile=profile,
        phone_number=phone_number,
    )

    if result.get('success'):
        session["phone_verification_code_sent"] = True
        if result.get('transport') == 'sms':
            flash(f"Verification code sent by SMS to {phone_number}.", "success")
        else:
            flash(f"Verification code sent to your email ({user_email}).", "success")
        if result.get('debug_otp'):
            flash(f"[DEV] Your verification code is {result['debug_otp']}", "info")
    else:
        flash(f"Failed to send verification code: {result.get('message', 'Unknown error')}", "danger")

    return redirect(request.referrer or url_for("auth.verify_phone"))


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------
def is_safe_url(target):
    host_url = request.host_url
    ref_url = urlparse(host_url)
    test_url = urlparse(urljoin(host_url, target))
    return test_url.scheme in ("http", "https") and ref_url.netloc == test_url.netloc

@auth_bp.route("/login", methods=["GET", "POST"], endpoint="login")
@limiter.limit("5 per minute", methods=["POST"])
@limiter.limit("30 per minute", methods=["GET"])
@limiter.limit("3 per 15 minutes", key_func=lambda: request.remote_addr, methods=["POST"])
def login():
    from app.auth.services import authenticate_user, AuthResult, start_server_session
    from app.extensions import redis_client
    # Shared IP throttle is best-effort during Redis outage; per-account
    # lockout remains authoritative in PostgreSQL. Use the fast client so a
    # missing broker/cache cannot stall a login request for 30 seconds.
    login_rate_client = getattr(redis_client, "optional_cache_client", redis_client)

    if request.method == "POST":
        # Do not carry a successful second-factor marker between login attempts.
        # It is set again only after this request verifies MFA for these credentials.
        session.pop("mfa_verified", None)
        session.pop("mfa_verified_at", None)
        session.pop("mfa_verified_method", None)
        session.pop("pending_mfa_user_id", None)

        username   = (request.form.get("username") or "").strip()[:64]
        email      = (request.form.get("email") or "").strip()[:64]
        identifier = username or email
        password   = (request.form.get("password") or "")[:128]
        ip         = request.remote_addr
        user_agent = request.headers.get("User-Agent", "")

        # Honeypot field - if filled, it's a bot
        if request.form.get("website"):
            current_app.logger.warning(f"Honeypot triggered from IP: {ip}")
            _ct_delay()
            flash("Invalid username or password.", "danger")
            return render_template("login.html", username=identifier, show_captcha=True)

        # Check IP-based rate limit
        ip_key = f"login_ip:{ip}"
        try:
            ip_attempts = login_rate_client.get(ip_key) if login_rate_client is not None else None
            if ip_attempts and int(ip_attempts) >= 3:
                ttl = login_rate_client.ttl(ip_key)
                minutes = max(1, ttl // 60 + 1)
                current_app.logger.warning(f"IP rate limit exceeded: {ip} ({ip_attempts} attempts)")
                flash(f"Too many attempts from this IP. Try again in {minutes} minute(s).", "danger")
                return render_template("login.html", username=identifier, show_captcha=True)
        except Exception:
            pass  # Redis unavailable, continue without IP check

        # Progressive delay based on failed attempts from this IP
        try:
            if ip_attempts and int(ip_attempts) >= 2:
                delay = min(2 ** int(ip_attempts), 30)  # 4s, 8s, 16s, 30s max
                current_app.logger.info(f"Progressive delay {delay}s for IP: {ip}")
                import time
                time.sleep(delay)
        except Exception:
            pass

        try:
            result, payload = authenticate_user(
                identifier=identifier,
                password=password,
                ip=ip,
                user_agent=user_agent,
            )
        except Exception:
            current_app.logger.exception("login_backend_error")
            _ct_delay()
            flash("Login is temporarily unavailable.", "danger")
            return render_template("login.html", username=identifier)

        if result == AuthResult.MFA_REQUIRED:
            user = payload["user"]

            # Mandatory owner MFA is specifically TOTP. If a legacy owner has
            # only an unsupported/never-verified method, allow only the limited
            # password-verified enrollment path; do not issue an authenticated
            # session and do not accept the unsupported method as proof.
            if user.is_app_owner():
                from app.auth.security_policy import owner_mfa_required
                if owner_mfa_required() and not _owner_has_active_totp(user):
                    _begin_owner_mfa_setup(user)
                    flash(
                        "Complete authenticator setup before signing in to your owner account.",
                        "warning",
                    )
                    return redirect(url_for("auth.setup_mfa"))

            # First step: valid credentials + MFA enabled. Present the
            # challenge; the same form re-submits username/password +
            # mfa_code together (consistent with the owner inline-MFA flow).
            mfa_code = (request.form.get("mfa_code") or "").strip()[:16]

            if not mfa_code:
                session["pending_mfa_user_id"] = user.id
                return render_template(
                    "login.html",
                    username=identifier,
                    require_mfa=True,
                    mfa_type=payload.get("mfa_type", "totp"),
                )

            # Second step: verify the submitted TOTP / backup code. Credentials
            # were re-validated by authenticate_user() in this same request, so
            # a valid code for this exact user is sufficient to complete login.
            if not _verify_mfa_token(user, mfa_code):
                current_app.logger.warning(f"MFA verification failed for {user.public_id}")
                flash("Invalid MFA code. Please try again.", "danger")
                return render_template(
                    "login.html",
                    username=identifier,
                    require_mfa=True,
                    mfa_type=payload.get("mfa_type", "totp"),
                )

            # MFA confirmed: start the server session and let the standard
            # SUCCESS branch below complete the owner/non-owner login setup.
            session["mfa_verified"] = True
            session["mfa_verified_at"] = datetime.now(timezone.utc).isoformat()
            session["mfa_verified_method"] = "backup" if len(mfa_code) == 8 else "totp"
            session.pop("pending_mfa_user_id", None)
            session_id = start_server_session(user.public_id, ip, user_agent)
            db.session.commit()
            result = AuthResult.SUCCESS
            payload = {"user": user, "session_id": session_id}

        if result == AuthResult.LOCKED:
            user = payload["user"]
            locked_until = getattr(user, "locked_until", None)
            if locked_until:
                if locked_until.tzinfo is None:
                    locked_until = locked_until.replace(tzinfo=timezone.utc)
                remaining = locked_until - datetime.now(timezone.utc)
                minutes = int(remaining.total_seconds() / 60) + 1
                flash(f"Account locked due to too many failed attempts. Try again in {minutes} minute(s).", "danger")
            else:
                flash("Account locked due to too many failed attempts. Try again later.", "danger")
            return render_template("login.html", username=identifier)

        if result == AuthResult.INVALID_CREDENTIALS:
            user = payload.get("user")
            if user:
                failed = getattr(user, "failed_logins", 0)
                remaining = max(0, 5 - failed)
                if remaining > 0:
                    flash(f"Invalid username or password. {remaining} attempt(s) remaining before lockout.", "danger")
                else:
                    flash("Invalid username or password. Account will be locked.", "danger")
            else:
                flash("Invalid username or password.", "danger")
            return render_template("login.html", username=identifier)

        if result == AuthResult.NOT_FOUND:
            flash("Invalid username or password.", "danger")
            return render_template("login.html", username=identifier)

        if result == AuthResult.INACTIVE:
            flash("This account has been deactivated. Please contact support.", "danger")
            return render_template("login.html", username=identifier)

        if result == AuthResult.SUCCESS:
            user       = payload["user"]
            session_id = payload["session_id"]

            # Check if account is active
            if not getattr(user, "is_active", True):
                flash("Please activate your account before logging in.", "warning")
                return render_template("auth/login.html", username=identifier)

            # Enforce owner MFA before any branch can create an authenticated
            # session, including the email-verification redirect below.
            owner_mfa_enforced = False
            if user.is_app_owner():
                from app.auth.security_policy import owner_mfa_required
                owner_mfa_enforced = owner_mfa_required()
                if owner_mfa_enforced and not _owner_has_active_totp(user):
                    current_app.logger.warning(
                        "Owner login requires authenticator enrollment or re-verification: %s",
                        user.public_id,
                    )
                    _begin_owner_mfa_setup(user, provisional_session_id=session_id)
                    flash(
                        "Your owner account must enrol and verify an authenticator before sign-in can continue.",
                        "warning",
                    )
                    return redirect(url_for("auth.setup_mfa"))

                if owner_mfa_enforced and not getattr(user, "mfa_enabled", False):
                    # The secret was previously verified, but the user flag is
                    # inconsistent. Correct it and require a fresh login so the
                    # normal MFA challenge runs before access is granted.
                    user.mfa_enabled = True
                    db.session.commit()
                    try:
                        from app.auth.sessions import revoke_session
                        revoke_session(session_id)
                    except Exception:
                        current_app.logger.exception("Failed to revoke inconsistent owner session")
                    session.clear()
                    flash("Authenticator enrollment is confirmed. Sign in again using your TOTP code.", "info")
                    return redirect(url_for("auth.login"))

                if owner_mfa_enforced and not session.get("mfa_verified"):
                    current_app.logger.warning(
                        "Owner login blocked because mandatory MFA was not completed: %s",
                        user.public_id,
                    )
                    try:
                        from app.auth.sessions import revoke_session
                        revoke_session(session_id)
                    except Exception:
                        current_app.logger.exception("Failed to revoke owner session without MFA proof")
                    session.clear()
                    flash("Enter the current authenticator code to finish signing in.", "danger")
                    return redirect(url_for("auth.login"))

            # Enforce email verification if required by configuration
            require_verification = current_app.config.get("REQUIRE_EMAIL_VERIFICATION", False)
            if require_verification and not getattr(user, "email_verified", False):
                # Allow login but mark session as requiring verification
                # User will be redirected to verification page after login
                login_user(user, remember="remember" in request.form)
                # Create device session for long-lived tracking
                from app.auth.sessions import start_device_session
                device_sid = start_device_session(user, ip, user_agent)
                if device_sid:
                    session["device_session_id"] = device_sid
                session["requires_email_verification"] = True
                flash("Please verify your email address to continue. A verification code has been sent to your email.", "warning")
                return redirect(url_for("auth.verify_email_code"))

            # SECURITY: Owner login with optional MFA (configurable)
            if user.is_app_owner():
                # Check if MFA is required for owners (configurable in settings)
                require_mfa = owner_mfa_enforced
                
                if require_mfa:
                    # Owners MUST have MFA enabled when requirement is active
                    if not getattr(user, 'mfa_enabled', False):
                        current_app.logger.warning(f"Owner {user.public_id} attempted login without MFA enabled (MFA required)")
                        flash("Owner accounts require Multi-Factor Authentication. Please set up MFA.", "danger")
                        return redirect(url_for("auth.setup_mfa"))
                    
                    # Verify MFA token for owners
                    mfa_code = request.form.get('mfa_code')
                    if not mfa_code:
                        flash("MFA code is required for owner login", "danger")
                        return redirect(url_for("auth.login"))
                    
                    # Validate MFA token (skip when the MFA_REQUIRED flow above already verified it)
                    if not session.get("mfa_verified") and not _verify_mfa_token(user, mfa_code):
                        current_app.logger.warning(f"Failed MFA attempt for owner {user.public_id}")
                        flash("Invalid MFA code. Please try again.", "danger")
                        return redirect(url_for("auth.login"))
                    
                    # MFA passed - track in session
                    session["mfa_verified"] = True
                else:
                    # MFA not required, but check if user has it enabled anyway
                    if getattr(user, 'mfa_enabled', False):
                        # User has MFA - verify it for extra security even when not required
                        mfa_code = request.form.get('mfa_code')
                        if mfa_code and not session.get("mfa_verified") and not _verify_mfa_token(user, mfa_code):
                            flash("Invalid MFA code. Please try again.", "danger")
                            return redirect(url_for("auth.login"))
                        # If no MFA code provided but user has MFA, we'll still allow login
                        # (this maintains backward compatibility while encouraging MFA use)
                
                # Proceed with login
                login_user(user, remember="remember" in request.form)
                # Create device session for long-lived tracking
                from app.auth.sessions import start_device_session
                device_sid = start_device_session(user, ip, user_agent)
                if device_sid:
                    session["device_session_id"] = device_sid
                current_app.logger.warning(
                    f"LOGIN_USER session_id={user.get_id()}"
                )

                # Set up session for owner
                require_mfa = owner_mfa_enforced
                session.update({
                    "server_session_id": session_id,
                    "user_id": user.public_id,
                    "username": user.username,
                    "ip": ip,
                    "user_agent": user_agent,
                    "current_context": "individual",
                    "current_org_id": None,
                    "kyc_tier": 3,  # Highest tier for owners
                    "kyc_tier_name": "owner",
                    "kyc_limits": {},
                    "kyc_missing_reqs": [],
                    "kyc_verification_id": None,
                    "kyc_verification_status": "verified",
                    "mfa_verified": session.get("mfa_verified", False),  # Track actual MFA verification
                    "mfa_required": require_mfa,  # Track if MFA was required
                })

                mfa_status = "with MFA" if session.get("mfa_verified") else "(MFA not required)"
                current_app.logger.info(f"Owner {user.public_id} logged in successfully {mfa_status}")
                flash("Welcome back, owner!", "success")

                # Redirect to owner dashboard
                next_page = request.args.get("next") or session.pop("next_url", None)
                if not next_page or not is_safe_url(next_page):
                    next_page = url_for("admin.owner.dashboard")
                _rotate_session_id()
                return redirect(next_page)

            # Use public_id explicitly since get_profile_by_user expects a string UUID
            profile = get_profile_by_user(user.public_id)

            # If no profile exists or profile is not completed, set flag but allow login
            # Profile completion is now optional, but some features may require it
            if not profile or not profile.profile_completed:
                session["profile_incomplete"] = True
                # Don't flash a message here to avoid interrupting the login flow
                # Users will see the message when they try to access features that require profile completion
            else:
                # Clear any existing incomplete flag
                session.pop("profile_incomplete", None)

            # Check verification status if profile exists and is completed
            if profile and profile.verification_status == "pending":
                flash("Your profile is pending verification. Some features may be limited.", "warning")
            elif profile and profile.verification_status == "rejected":
                flash("Your profile verification was rejected. Please update your information.", "danger")
                # Don't log them in if verification is rejected?
                # For now, we'll let them login but show a warning
            elif profile and profile.verification_status == "suspended":
                flash("Your account is suspended. Please contact support.", "danger")
                logout_user()
                return redirect(url_for("auth.login"))

            login_user(user, remember="remember" in request.form)
            # Create device session for long-lived tracking
            from app.auth.sessions import start_device_session
            device_sid = start_device_session(user, ip, user_agent)
            if device_sid:
                session["device_session_id"] = device_sid
            current_app.logger.warning(
                f"LOGIN_USER session_id={user.get_id()}"
            )

            # Calculate KYC tier and limits
            from app.auth.kyc_compliance import calculate_kyc_tier, get_user_limits

            kyc_info = calculate_kyc_tier(user.id)
            user_limits = get_user_limits(user.id)

            session.update({
                "server_session_id": session_id,
                "user_id":           user.public_id,
                "username":          user.username,
                "ip":                ip,
                "user_agent":        user_agent,
                "current_context":   "individual",  # Default to individual context
                "current_org_id":    None,          # No organization selected by default
                "kyc_tier":          kyc_info["tier"],
                "kyc_tier_name":     kyc_info["tier_name"],
                "kyc_limits":        user_limits,
                "kyc_missing_reqs":  kyc_info.get("missing_requirements", []),
                "kyc_verification_id": kyc_info.get("verification_id"),
                "kyc_verification_status": kyc_info.get("verification_status"),
            })

            # Check if user has organization memberships
            if hasattr(user, 'organisations') and user.organisations:
                active_orgs = []
                for membership in user.organisations:
                    if not membership.is_deleted and membership.is_active:
                        # Get organization name safely
                        org_name = "Unknown Organization"
                        if hasattr(membership, 'organisation') and membership.organisation:
                            org_name = getattr(membership.organisation, 'name', f"Organization {membership.organisation_id}")

                        active_orgs.append({
                            "org_id": membership.organisation_id,
                            "org_name": org_name,
                            "membership_id": membership.id
                        })

                if active_orgs:
                    session["has_organisations"] = True
                    # Store organization info for quick switching
                    session["available_orgs"] = active_orgs

                    # Memberships are exposed for explicit context switching.
                    # Do not silently enter an organisation on login.

            next_page = request.args.get("next") or session.pop("next_url", None)
            if next_page and not is_safe_url(next_page):
                next_page = None

            # Uniform post-login context resolution: select the highest-priority
            # eligible context even when ?next= overrides the landing URL, so
            # guarded destinations (e.g. driver workspace) stay reachable.
            # Any failure keeps login working via the legacy role resolver.
            landing_url = None
            try:
                from app.auth.context import (
                    resolve_default_context,
                    switch_context,
                )
                descriptor, landing_url = resolve_default_context(user)
                if descriptor is not None and not session.get("active_context_type"):
                    switch_context(user, {
                        "type": descriptor.type.value,
                        "public_id": descriptor.public_id,
                        "role": descriptor.role,
                    })
            except Exception:
                landing_url = None
                current_app.logger.exception(
                    "default_context_resolution_failed user_id=%s", user.id
                )

            if not next_page:
                next_page = landing_url
            if not next_page:
                next_page = _dashboard_for_user(user)

            _rotate_session_id()
            return redirect(next_page)

        # Audit failed login attempt
        from app.audit.comprehensive_audit import AuditService, AuditSeverity
        AuditService.security(
            event_type="failed_login_attempt",
            severity=AuditSeverity.WARNING,
            description=f"Failed login attempt for identifier: {identifier}",
            user_id=None,  # Unknown user
            ip_address=ip,
            user_agent=user_agent,
            extra_data={
                "identifier": identifier,
                "failed_attempts": result.value if hasattr(result, 'value') else "unknown"
            }
        )

        # Increment IP-based attempt counter
        try:
            ip_key = f"login_ip:{ip}"
            if login_rate_client is None:
                raise RuntimeError("Shared Redis unavailable for IP throttling")
            pipe = login_rate_client.pipeline()
            pipe.incr(ip_key)
            pipe.expire(ip_key, 900)  # 15 minutes
            pipe.execute()
        except Exception:
            pass

        # Get current IP attempts after increment
        ip_attempts = 0
        try:
            val = login_rate_client.get(f"login_ip:{ip}") if login_rate_client is not None else None
            if val:
                ip_attempts = int(val)
        except Exception:
            pass

        # Determine remaining attempts before security check (max 3)
        remaining = max(0, 3 - ip_attempts)
        show_captcha = remaining == 0

        _ct_delay()
        if remaining > 0:
            flash(f"Invalid username or password. {remaining} attempt(s) remaining before security check.", "danger")
        else:
            flash("Invalid username or password. Security check required.", "danger")
        return render_template("login.html", username=identifier, show_captcha=show_captcha)

    from config import APP_NAME
    return render_template("login.html", app_name=APP_NAME)


@auth_bp.route("/change-username", methods=["GET"], endpoint="change_username")
@login_required
def change_username():
    """Redirect missing username-change endpoint to profile edit."""
    return redirect(url_for("profile.edit_profile"))


@auth_bp.route("/change-password", methods=["GET"], endpoint="change_password")
@login_required
def change_password():
    """Redirect missing password-change endpoint to reset request."""
    return redirect(url_for("auth.reset_request"))


# ---------------------------------------------------------------------------
# Logout
# ---------------------------------------------------------------------------

@auth_bp.route("/logout", methods=["POST"], endpoint="logout")
@login_required
def logout():
    from app.auth.services import revoke_session
    from app.auth.sessions import revoke_device_session
    ssid = session.get("server_session_id")
    dsid = session.get("device_session_id")
    try:
        if ssid:
            revoke_session(ssid)
    except Exception:
        pass
    try:
        if dsid:
            revoke_device_session(dsid, user_id=current_user.id, reason="logout")
    except Exception:
        pass

    logout_user()
    # Clear all session data
    keys_to_clear = [
        "server_session_id", "device_session_id", "user_id", "username", "ip", "user_agent",
        "current_context", "current_org_id", "has_organisations",
        "available_orgs", "needs_profile_completion",
        "active_context_type", "active_context_id", "active_role",
    ]
    for key in keys_to_clear:
        session.pop(key, None)

    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))


# ---------------------------------------------------------------------------
# Password reset
# ---------------------------------------------------------------------------

@auth_bp.route("/reset/request", methods=["GET", "POST"], endpoint="reset_request")
@limiter.limit("10 per hour")
def reset_request():
    from app.identity.models.user import User
    from app.auth.services import request_password_reset

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()[:64]
        user     = User.query.filter_by(username=username).first()

        if user and user.email:
            request_password_reset(user)

        flash("If that account exists, a reset link has been sent.", "info")
        return redirect(url_for("auth.login"))

    return render_template("reset_request.html")

# ---------------------------------------------------------------------------
# Password recovery without email (using security question) - Step 1: Username entry
# ---------------------------------------------------------------------------

@auth_bp.route("/recover", methods=["GET", "POST"], endpoint="recover")
@limiter.limit("5 per hour")
def recover():
    """Password recovery for users without email - Step 1: Enter username."""
    from app.auth.services import initiate_password_recovery

    if request.method == "GET":
        return render_template("auth/recover_request.html")

    # POST request: submit username
    username = (request.form.get("username") or "").strip()[:64]

    if not username:
        flash("Please enter your username.", "danger")
        return render_template("auth/recover_request.html", username=username)

    success, result = initiate_password_recovery(username)

    if not success:
        # Don't reveal too much information
        flash("If the account exists and has a security question configured, you will be able to reset your password.", "info")
        return render_template("auth/recover_request.html", username=username)

    # Store username in session for the next step
    session["recovery_username"] = username
    session["recovery_attempts"] = 0

    return render_template("auth/recover_question.html",
                          username=username,
                          security_question=result["security_question"])

# ---------------------------------------------------------------------------
# Password recovery without email (using security question) - Step 2: Verify security question
# ---------------------------------------------------------------------------

@auth_bp.route("/recover/verify", methods=["POST"], endpoint="recover_verify")
@limiter.limit("5 per hour")
def recover_verify():
    """Password recovery for users without email - Step 2: Verify security question and reset password."""
    from app.auth.services import verify_security_answer_and_reset_password

    # Check if we have a username in session
    username = session.get("recovery_username")
    if not username:
        flash("Recovery session expired. Please start over.", "danger")
        return redirect(url_for("auth.recover"))

    # Check rate limiting
    attempts = session.get("recovery_attempts", 0)
    if attempts >= 5:
        flash("Too many attempts. Please try again later.", "danger")
        session.pop("recovery_username", None)
        session.pop("recovery_attempts", None)
        return redirect(url_for("auth.recover"))

    answer = (request.form.get("answer") or "").strip()
    new_password = request.form.get("new_password") or ""
    confirm_password = request.form.get("confirm_password") or ""

    # Validate inputs
    if not answer:
        flash("Please provide an answer to your security question.", "danger")
        return render_template("auth/recover_question.html",
                              username=username,
                              security_question="[Hidden for security]")

    if not new_password or len(new_password) < 10:
        flash("Password must be at least 10 characters long.", "danger")
        return render_template("auth/recover_question.html",
                              username=username,
                              security_question="[Hidden for security]")

    if new_password != confirm_password:
        flash("Passwords do not match.", "danger")
        return render_template("auth/recover_question.html",
                              username=username,
                              security_question="[Hidden for security]")

    # Verify answer and reset password
    success, error_message = verify_security_answer_and_reset_password(
        username, answer, new_password
    )

    if success:
        # Clear session data
        session.pop("recovery_username", None)
        session.pop("recovery_attempts", None)

        flash("Password has been reset successfully. You can now log in with your new password.", "success")
        return redirect(url_for("auth.login"))
    else:
        # Increment attempt counter
        session["recovery_attempts"] = attempts + 1
        remaining_attempts = 5 - (attempts + 1)

        if remaining_attempts > 0:
            flash(f"Incorrect answer. {remaining_attempts} attempts remaining.", "danger")
        else:
            flash("Too many incorrect attempts. Please try again later.", "danger")
            session.pop("recovery_username", None)
            session.pop("recovery_attempts", None)
            return redirect(url_for("auth.recover"))

        return render_template("auth/recover_question.html",
                              username=username,
                              security_question="[Hidden for security]")


# ---------------------------------------------------------------------------
# Operating Context Switching
# ---------------------------------------------------------------------------

@auth_bp.route("/switch-context", methods=["POST"])
@auth_bp.route("/switch-context/<context>", methods=["POST"])
@login_required
def switch_context(context=None):
    """
    Select one already-authorised operating context.

    The path parameter is retained only as a POST compatibility shape. The
    request body is the canonical contract and is validated by the resolver.
    Flask-WTF's application-wide CSRF protection rejects missing/invalid tokens
    before this function executes.
    """
    from app.auth.context import (
        ContextRequest,
        ContextSwitchError,
        get_active_context,
        switch_context as select_context,
    )
    from app.audit.forensic_audit import ForensicAuditService

    logger.info("Context switch request received: user=%s path=%s", current_user.public_id, request.path)
    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    payload = payload or {}
    if context and not payload.get("type"):
        payload["type"] = context
    if not payload.get("id") and not payload.get("public_id"):
        payload["id"] = payload.get("org_id") or payload.get("event_id")
    if not payload.get("role") and context in ("individual", "personal"):
        payload["role"] = "user"

    previous = get_active_context(current_user)
    requested_type = payload.get("type") or "unknown"
    requested_id = payload.get("public_id", payload.get("id"))
    audit_details = {
        "previous_context": previous.to_dict(),
        "requested_context": {
            "type": str(requested_type),
            "public_id": str(requested_id) if requested_id else None,
            "role": payload.get("role"),
        },
    }
    audit_id = ForensicAuditService.log_attempt(
        entity_type="operating_context",
        entity_id=str(requested_id or current_user.public_id),
        action="switch",
        user_id=current_user.id,
        details=audit_details,
        ip_address=request.remote_addr,
        user_agent=request.user_agent.string,
    )

    wants_json = request.is_json or request.accept_mimetypes.best == "application/json"
    try:
        normalized = ContextRequest.from_value(payload)
        if normalized.type.value != "personal" and not normalized.role:
            raise ContextSwitchError("role is required for a non-personal context")
        selected = select_context(current_user, normalized)
    except (ContextSwitchError, ValueError) as exc:
        ForensicAuditService.log_blocked(
            entity_type="operating_context",
            entity_id=str(requested_id or current_user.public_id),
            action="switch",
            user_id=current_user.id,
            reason=str(exc),
            attempted_value=json.dumps(audit_details, default=str),
            ip_address=request.remote_addr,
            user_agent=request.user_agent.string,
        )
        if wants_json:
            return jsonify({"success": False, "error": "Invalid or unassigned context"}), 400
        flash("That operating context is unavailable.", "danger")
        return redirect(url_for("user.dashboard"))

    ForensicAuditService.log_completion(
        audit_id,
        result_details={"context": selected.to_dict()},
    )
    # A context switch must enter the selected workspace.  The browser sends
    # the current page as ``next`` for compatibility, but that is commonly
    # ``/user/dashboard`` and must not override the resolved destination.
    target = selected.workspace_url
    if not target:
        target = payload.get("next")
    if not target or not is_safe_url(target):
        target = url_for("user.dashboard")
    if wants_json:
        logger.info("Context switch completed: user=%s type=%s public_id=%s role=%s redirect=%s", current_user.public_id, selected.type.value, selected.public_id, selected.role, target)
        return jsonify({"success": True, "context": selected.to_dict(), "redirect": target})
    return redirect(target)


# ---------------------------------------------------------------------------
# Global Role Switching
# ---------------------------------------------------------------------------

@auth_bp.route("/switch-role", methods=["GET", "POST"])
@login_required
def switch_role():
    """
    UI and handler for switching between multiple global roles.
    Allows a user to 'act as' a lower privilege role for testing or focused work.
    """
    from app.auth.helpers import switch_global_role, get_active_role_name
    from app.identity.models.roles_permission import Role

    # GET: Render the role selection page
    if request.method == "GET":
        # Get all global roles assigned to this user
        # user.roles is joined-loaded and contains UserRole objects
        available_roles = [ur.role for ur in current_user.roles if ur.role and ur.role.is_global]
        
        # Sort by level (owner=1, super_admin=2, etc.)
        available_roles.sort(key=lambda r: r.level or 999)

        return render_template(
            "auth/switch_role.html",
            roles=available_roles,
            active_role=get_active_role_name()
        )

    # POST: Process the switch request
    role_name = request.form.get("role_name")
    
    # Handle the 'Reset' case explicitly if provided
    if not role_name or role_name.lower() in ['all', 'reset', 'default']:
        role_name = None

    success, message = switch_global_role(role_name)
    
    if success:
        flash(message, "success")
        # Redirect to dashboard or previous page
        return redirect(url_for("user.dashboard"))
    else:
        flash(message, "danger")
        return redirect(url_for("auth.switch_role"))

# ---------------------------------------------------------------------------
# Organization Selection
# ---------------------------------------------------------------------------

@auth_bp.route("/select-organization", methods=["GET"], endpoint="select_organization")
@login_required
def select_organization():
    """Page to select which organization to act as."""
    from flask import session, render_template

    user = current_user
    active_orgs = []

    if hasattr(user, 'organisations') and user.organisations:
        active_orgs = [org for org in user.organisations if not org.is_deleted and org.is_active]

    return render_template("select_organization.html",
                          organizations=active_orgs,
                          current_context=session.get("current_context", "individual"),
                          current_org_id=session.get("current_org_id"))

# ---------------------------------------------------------------------------
# Profile Completion
# ---------------------------------------------------------------------------

@auth_bp.route("/complete-profile", methods=["GET", "POST"], endpoint="complete_profile")
@login_required
def complete_profile():
    """Complete an unverified/missing profile, or route verified identities to correction."""
    from flask import (
        current_app,
        session,
        render_template,
        redirect,
        url_for,
        request,
        flash,
    )
    from app.profile.models import UserProfile, get_profile_by_user
    from app.extensions import db

    user = current_user
    profile = get_profile_by_user(user.public_id)

    # Verification status, not profile_completed or name presentation, is
    # authoritative. A verified account must never re-enter the generic
    # completion form to change an immutable identity field.
    profile_status = (
        getattr(profile.verification_status, "value", profile.verification_status)
        if profile else None
    )
    verified_profile = bool(profile and profile_status == "verified")
    if verified_profile:
        verified_name_captured = bool((profile.full_name or "").strip())

        # Repair only the stale completion flag when the canonical verified
        # name is present. Never rewrite identity fields here.
        if verified_name_captured and not profile.profile_completed:
            profile.profile_completed = True
            db.session.commit()

        if verified_name_captured:
            session.pop("profile_incomplete", None)

        flash(
            "Your verified identity details are locked. Use the correction "
            "request process to ask for a change.",
            "info",
        )
        if "profile.identity_corrections" in current_app.view_functions:
            return redirect(url_for("profile.identity_corrections"))
        return redirect(url_for("profile.edit_profile"))

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        phone_number = request.form.get("phone_number", "").strip()

        if not full_name:
            flash("Full name is required.", "danger")
            return render_template("kyc/complete_profile.html")

        if not profile:
            # Create a new profile if it doesn't exist.
            profile = UserProfile(user_id=user.public_id)
            db.session.add(profile)

        profile.full_name = full_name
        if phone_number:
            profile.phone_number = phone_number
        profile.profile_completed = True

        # Update the legacy KYC-level mirror only; canonical KYC qualification
        # is still derived from verification records and documents.
        from app.identity.models.user import User

        db_user = User.query.filter_by(id=user.id).first()
        if db_user and hasattr(db_user, "kyc_level"):
            db_user.kyc_level = 2

        db.session.commit()

        session.pop("profile_incomplete", None)
        flash(
            "Profile completed successfully! You've been upgraded to KYC Tier 2 "
            "and can now access booking features.",
            "success",
        )
        return redirect(url_for("user.dashboard"))

    return render_template("kyc/complete_profile.html")


# ---------------------------------------------------------------------------
# Enhanced MFA Routes
# ---------------------------------------------------------------------------

_PENDING_TOTP_SESSION_KEY = "pending_totp_enrollment_enc"


def _store_pending_totp_enrollment(payload: dict) -> None:
    """Encrypt pending authenticator material before placing it in server-side session storage."""
    from app.utils.security import _get_fernet

    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    token = _get_fernet().encrypt(encoded).decode("ascii")
    session[_PENDING_TOTP_SESSION_KEY] = token
    # Do not retain or accept the former plaintext session representation.
    session.pop("pending_totp_enrollment", None)


def _load_pending_totp_enrollment():
    """Decrypt the short-lived pending authenticator material; fail closed on corruption."""
    from app.utils.security import _get_fernet

    token = session.get(_PENDING_TOTP_SESSION_KEY)
    if not isinstance(token, str) or not token:
        return None
    try:
        decoded = _get_fernet().decrypt(token.encode("ascii"))
        payload = json.loads(decoded.decode("utf-8"))
        return payload if isinstance(payload, dict) else None
    except Exception:
        session.pop(_PENDING_TOTP_SESSION_KEY, None)
        current_app.logger.warning("Pending TOTP enrollment could not be decrypted; requiring setup again")
        return None


def _clear_pending_totp_enrollment() -> None:
    session.pop(_PENDING_TOTP_SESSION_KEY, None)
    session.pop("pending_totp_enrollment", None)


def _mfa_enrollment_identity():
    """Resolve an authenticated user or a short-lived password-verified owner."""
    from app.identity.models.user import User

    if current_user.is_authenticated:
        return current_user, False

    public_id = session.get("pending_owner_mfa_setup_user")
    expires_at = session.get("pending_owner_mfa_setup_expires_at")
    try:
        expired = not expires_at or time.time() > float(expires_at)
    except (TypeError, ValueError):
        expired = True
    if not public_id or expired:
        session.pop("pending_owner_mfa_setup_user", None)
        session.pop("pending_owner_mfa_setup_expires_at", None)
        return None, False

    user = User.query.filter_by(
        public_id=public_id,
        is_active=True,
        is_deleted=False,
    ).first()
    if not user or not user.is_app_owner():
        session.pop("pending_owner_mfa_setup_user", None)
        session.pop("pending_owner_mfa_setup_expires_at", None)
        return None, False
    return user, True


@auth_bp.route('/mfa/setup')
@limiter.limit("10 per hour")
def mfa_setup():
    """Render TOTP enrollment for an authenticated user or verified owner login."""
    target_user, preauth_owner = _mfa_enrollment_identity()
    if not target_user:
        flash('Please sign in before setting up an authenticator.', 'warning')
        return redirect(url_for('auth.login'))

    from app.identity.models.user import MFASecret
    existing = MFASecret.query.filter_by(
        user_id=target_user.id, mfa_type='totp', is_active=True
    ).first()
    replacing_existing = False
    if existing:
        from app.auth.security_policy import recent_session_mfa_proof
        if not current_user.is_authenticated or not recent_session_mfa_proof():
            if preauth_owner:
                flash('An authenticator is already enrolled. Sign in with its current code or a one-time backup code.', 'info')
                session.pop("pending_owner_mfa_setup_user", None)
                session.pop("pending_owner_mfa_setup_expires_at", None)
                return redirect(url_for('auth.login'))
            flash('To replace your authenticator, sign in again using its current code or a one-time backup code.', 'warning')
            return redirect(url_for('auth.mfa_status'))
        replacing_existing = True

    return render_template(
        'auth/mfa_setup.html',
        preauth_owner=preauth_owner,
        replacing_existing=replacing_existing,
    )


# Backwards compatible alias for templates that still link to auth.setup_mfa
auth_bp.add_url_rule('/mfa/setup', endpoint='setup_mfa', view_func=mfa_setup)


@auth_bp.route('/mfa/enable', methods=['POST'])
@limiter.limit("5 per hour")
def mfa_enable():
    """Generate pending TOTP credentials; do not mark MFA enabled yet."""
    import base64
    import io
    import qrcode
    import pyotp

    target_user, preauth_owner = _mfa_enrollment_identity()
    if not target_user:
        return jsonify({'success': False, 'error': 'Sign-in or owner enrollment session expired.'}), 401
    if current_user.is_authenticated and not session.get('_fresh'):
        return jsonify({'success': False, 'error': 'Please sign in again before changing MFA.'}), 401

    from app.identity.models.user import MFASecret
    existing = MFASecret.query.filter_by(
        user_id=target_user.id, mfa_type='totp', is_active=True
    ).first()
    if existing:
        from app.auth.security_policy import recent_session_mfa_proof
        if not current_user.is_authenticated or not recent_session_mfa_proof():
            return jsonify({
                'success': False,
                'error': 'Sign in again using your current authenticator or a one-time backup code before replacing it.',
            }), 403

    device_name = (request.form.get('device_name') or 'Primary Device').strip()[:100]
    secret = pyotp.random_base32()
    backup_codes = MFASecret(
        user_id=target_user.id, mfa_type='totp', secret=secret
    ).generate_backup_codes()

    # Pending credentials live only in the server-side session until the user
    # proves possession by entering a valid code from the authenticator app.
    _store_pending_totp_enrollment({
        'user_public_id': target_user.public_id,
        'secret': secret,
        'device_name': device_name or 'Primary Device',
        'backup_codes': backup_codes,
        'expires_at': int(time.time()) + 600,
        'preauth_owner': bool(preauth_owner),
    })

    totp_uri = pyotp.TOTP(secret).provisioning_uri(
        name=target_user.email or target_user.public_id,
        issuer_name='AFCON360',
    )
    qr = qrcode.QRCode(version=1, box_size=7, border=4)
    qr.add_data(totp_uri)
    qr.make(fit=True)
    image_buffer = io.BytesIO()
    qr.make_image(fill_color='black', back_color='white').save(image_buffer, format='PNG')
    qr_data_uri = 'data:image/png;base64,' + base64.b64encode(image_buffer.getvalue()).decode('ascii')

    return jsonify({
        'success': True,
        'qr_code': qr_data_uri,
        'secret': secret,
        'backup_codes': backup_codes,
        'expires_in': 600,
    })


@auth_bp.route('/mfa/confirm', methods=['POST'])
@limiter.limit("5 per 5 minutes")
def mfa_confirm():
    """Verify TOTP possession, then persist and activate the authenticator."""
    import pyotp

    target_user, preauth_owner = _mfa_enrollment_identity()
    if not target_user:
        return jsonify({'success': False, 'error': 'Sign-in or owner enrollment session expired.'}), 401
    if current_user.is_authenticated and not session.get('_fresh'):
        return jsonify({'success': False, 'error': 'Please sign in again before changing MFA.'}), 401

    pending = _load_pending_totp_enrollment()
    if not isinstance(pending, dict):
        return jsonify({'success': False, 'error': 'Start authenticator setup again.'}), 400

    try:
        expired = time.time() > float(pending.get('expires_at') or 0)
    except (TypeError, ValueError):
        expired = True
    if (
        pending.get('user_public_id') != target_user.public_id
        or expired
        or bool(pending.get('preauth_owner')) != bool(preauth_owner)
    ):
        _clear_pending_totp_enrollment()
        return jsonify({'success': False, 'error': 'Authenticator setup expired. Start again.'}), 400

    payload = request.get_json(silent=True) or {}
    code = (request.form.get('code') or payload.get('code') or '').strip()
    if not code or not pyotp.TOTP(pending['secret']).verify(code, valid_window=1):
        return jsonify({'success': False, 'error': 'The authenticator code is invalid. Enter the current code shown in your app.'}), 400

    from app.identity.models.user import MFASecret
    mfa_secret = MFASecret.query.filter_by(
        user_id=target_user.id, mfa_type='totp'
    ).first()
    if mfa_secret is not None and mfa_secret.is_active:
        from app.auth.security_policy import recent_session_mfa_proof
        if not current_user.is_authenticated or not recent_session_mfa_proof():
            return jsonify({
                'success': False,
                'error': 'Your recent MFA verification has expired. Sign in again before replacing the authenticator.',
            }), 403
    if mfa_secret is None:
        mfa_secret = MFASecret(
            user_id=target_user.id,
            mfa_type='totp',
            secret=pending['secret'],
            device_name=pending['device_name'],
            is_active=True,
        )
        mfa_secret.set_totp_secret(pending['secret'])
        db.session.add(mfa_secret)
    else:
        mfa_secret.set_totp_secret(pending['secret'])
        mfa_secret.device_name = pending['device_name']
        mfa_secret.is_active = True

    mfa_secret.store_backup_codes(pending.get('backup_codes') or [])
    verified_at = datetime.now(timezone.utc)
    mfa_secret.last_used = verified_at
    from app.auth.security_policy import record_totp_proof
    record_totp_proof(target_user, verified_at, secret=pending['secret'], commit=False)
    target_user.mfa_enabled = True
    if not preauth_owner:
        # This session has now proved possession of its newly enrolled factor.
        session["mfa_verified"] = True
        session["mfa_verified_at"] = datetime.now(timezone.utc).isoformat()
        session["mfa_verified_method"] = "totp"
    target_user.enable_mfa('totp', enabled_by_user_id=target_user.id)
    db.session.add(target_user)
    db.session.commit()

    _clear_pending_totp_enrollment()
    if preauth_owner:
        session.pop('pending_owner_mfa_setup_user', None)
        session.pop('pending_owner_mfa_setup_expires_at', None)
        session.pop('mfa_verified', None)
        return jsonify({
            'success': True,
            'message': 'Authenticator verified and enabled. Sign in again with your password and authenticator code.',
            'next_url': url_for('auth.login'),
        })

    return jsonify({
        'success': True,
        'message': 'Authenticator verified and enabled.',
        'next_url': url_for('auth.mfa_status'),
    })


@auth_bp.route('/mfa/status')
@login_required
def mfa_status():
    """Show MFA enrollment status without exposing authenticator secrets."""
    from app.identity.models.user import MFASecret
    mfa_secrets = MFASecret.query.filter_by(user_id=current_user.id).all()
    active_totp = next(
        (
            record for record in mfa_secrets
            if record.mfa_type == 'totp' and record.is_active
        ),
        None,
    )
    backup_code_count = (
        len(active_totp.get_backup_codes()) if active_totp is not None else 0
    )
    return render_template(
        'auth/mfa_status.html',
        mfa_secrets=mfa_secrets,
        backup_code_count=backup_code_count,
        new_backup_codes=None,
        owner_backup_codes_operator_only=current_user.is_app_owner(),
    )


@auth_bp.route('/mfa/backup-codes/regenerate', methods=['POST'])
@login_required
@limiter.limit("3 per hour")
def mfa_regenerate_backup_codes():
    """Rotate backup codes for non-owner accounts after an inline TOTP proof."""
    from app.identity.models.user import MFASecret
    from app.auth.services import generate_backup_codes
    from app.utils.audit import audit_log

    if current_user.is_app_owner():
        audit_log(
            "owner_mfa_backup_codes_web_blocked",
            user_id=current_user.public_id,
            status="blocked",
            details={"source": "web"},
        )
        flash(
            "Owner backup codes are managed from the server console and cannot be regenerated from the web interface.",
            "warning",
        )
        return redirect(url_for('auth.mfa_status'))

    supplied_code = (request.form.get('current_totp_code') or '').strip()
    if not supplied_code:
        flash(
            "For security, enter a current 6-digit authenticator-app code to regenerate backup codes.",
            "warning",
        )
        return redirect(url_for('auth.mfa_status'))

    if len(supplied_code) != 6 or not supplied_code.isdigit():
        flash(
            "The authenticator-app code is invalid or has expired. Enter the current 6-digit code and try again.",
            "danger",
        )
        return redirect(url_for('auth.mfa_status'))

    active_totp = MFASecret.query.filter_by(
        user_id=current_user.id,
        mfa_type='totp',
        is_active=True,
    ).first()
    if active_totp is None:
        flash("No active authenticator app was found for this account.", "danger")
        return redirect(url_for('auth.mfa_status'))

    import pyotp

    valid_code = False
    plaintext_secret = None
    try:
        plaintext_secret = active_totp.get_totp_secret()
        valid_code = pyotp.TOTP(plaintext_secret).verify(
            supplied_code, valid_window=1
        )
    except Exception:
        current_app.logger.exception("Could not verify MFA backup-code TOTP step-up")

    if not valid_code:
        flash(
            "The authenticator-app code is invalid or has expired. Enter the current 6-digit code and try again.",
            "danger",
        )
        return redirect(url_for('auth.mfa_status'))

    verified_at = datetime.now(timezone.utc)
    try:
        if not active_totp.totp_secret_is_encrypted:
            active_totp.set_totp_secret(plaintext_secret)
        active_totp.last_used = verified_at

        codes, success = generate_backup_codes(current_user.public_id)
        if not success:
            db.session.rollback()
            flash("No active authenticator app was found for this account.", "danger")
            return redirect(url_for('auth.mfa_status'))

        session['mfa_verified'] = True
        session['mfa_verified_at'] = verified_at.isoformat()
        session['mfa_verified_method'] = 'totp'

        mfa_secrets = MFASecret.query.filter_by(user_id=current_user.id).all()
        audit_log(
            "mfa_backup_codes_regenerated",
            user_id=current_user.public_id,
            details={"source": "web", "count": len(codes), "method": "totp"},
        )
        response = make_response(
            render_template(
                'auth/mfa_status.html',
                mfa_secrets=mfa_secrets,
                backup_code_count=len(codes),
                new_backup_codes=codes,
                owner_backup_codes_operator_only=False,
            )
        )
        response.headers['Cache-Control'] = 'no-store, private'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Referrer-Policy'] = 'no-referrer'
        return response
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Failed to regenerate MFA backup codes")
        flash("Unable to regenerate backup codes. No change was saved.", "danger")
        return redirect(url_for('auth.mfa_status'))


@auth_bp.route("/mfa/<user_id>", methods=["GET", "POST"], endpoint="mfa")
def mfa(user_id: str):
    flash("Multi-factor authentication is not yet active.", "danger")
    return redirect(url_for("auth.login"))


def get_active_channels(user) -> List[Dict[str, Any]]:
    """
    Return available verification steps. When outbound SMS is disabled, the
    phone step delivers its code to the user's already-verified email address.
    """
    from app.auth.config_model import AuthConfiguration
    from app.auth.email_verification_service import EmailVerificationService

    cfg = AuthConfiguration.get_config()
    otp_channels = cfg.otp_channels or {}
    sms_delivery_enabled = AuthConfiguration._sms_delivery_enabled()
    email_verified = EmailVerificationService.is_verified(user)

    channels = []

    # Email
    email_cfg = otp_channels.get("email", {})
    if email_cfg.get("enabled", True) and getattr(user, "email", None):
        email_val = user.email
        masked = email_val if len(email_val) <= 6 else (
            email_val[:3] + "..." + email_val[email_val.find("@") - 1:]
        )
        channels.append({
            "id": "email",
            "label": "Email Verification",
            "contact": masked,
            "verified": getattr(user, "email_verified", False),
            "verified_at": getattr(user, "email_verified_at", None),
        })

    # Phone verification remains available by email while SMS/WhatsApp is off.
    if not sms_delivery_enabled:
        if (
            getattr(user, "phone", None)
            and getattr(user, "email", None)
            and email_verified
        ):
            email_val = user.email
            masked_email = email_val if len(email_val) <= 6 else (
                email_val[:3] + "..." + email_val[email_val.find("@") - 1:]
            )
            channels.append({
                "id": "sms",
                "label": "Phone Verification (code by email)",
                "contact": masked_email,
                "verified": getattr(user, "phone_verified", False),
                "verified_at": getattr(user, "phone_verified_at", None),
            })
    else:
        sms_cfg = otp_channels.get("sms", {})
        if sms_cfg.get("enabled", False) and getattr(user, "phone", None):
            phone_val = user.phone
            masked_phone = phone_val if len(phone_val) <= 4 else ("***" + phone_val[-4:])
            channels.append({
                "id": "sms",
                "label": "SMS Verification",
                "contact": masked_phone,
                "verified": getattr(user, "phone_verified", False),
                "verified_at": getattr(user, "phone_verified_at", None),
            })

        wa_cfg = otp_channels.get("whatsapp", {})
        if wa_cfg.get("enabled", False) and getattr(user, "phone", None):
            phone_val = user.phone
            masked_phone = phone_val if len(phone_val) <= 4 else ("***" + phone_val[-4:])
            channels.append({
                "id": "whatsapp",
                "label": "WhatsApp Verification",
                "contact": masked_phone,
                "verified": getattr(user, "phone_verified", False),
                "verified_at": getattr(user, "phone_verified_at", None),
            })

    return channels


@auth_bp.route("/verify-options", methods=["GET", "POST"], endpoint="verify_options")
@login_required
def verify_options():
    """GET renders auth/verify_options.html with channels; POST takes channel, validates enabled + contact present + no auto-fallback, calls right OTP sender, redirects to /verify-otp?channel=..."""
    channels = get_active_channels(current_user)

    if request.method == "POST":
        channel = request.form.get("channel")
        if not channel:
            flash("Please select a verification channel.", "danger")
            return render_template("auth/verify_options.html", channels=channels)

        # Validate channel is enabled and contact present
        from app.auth.config_model import AuthConfiguration
        cfg = AuthConfiguration.get_config()
        otp_channels = cfg.otp_channels or {}
        ch_settings = otp_channels.get(channel, {})

        phone_email_delivery = (
            channel == "sms"
            and not AuthConfiguration._sms_delivery_enabled()
            and bool(getattr(current_user, "phone", None))
            and bool(getattr(current_user, "email", None))
            and (
                getattr(current_user, "email_verified", False)
                or getattr(current_user, "is_verified", False)
            )
        )
        if not ch_settings.get("enabled", False) and channel != "email" and not phone_email_delivery:
            flash(f"Verification channel '{channel}' is not enabled.", "danger")
            return render_template("auth/verify_options.html", channels=channels)

        if channel == "email" and not current_user.email:
            flash("No email address configured for this account.", "danger")
            return render_template("auth/verify_options.html", channels=channels)

        if channel in ("sms", "whatsapp") and not current_user.phone:
            flash(f"No phone number configured for {channel} verification. Please update your profile.", "danger")
            return render_template("auth/verify_options.html", channels=channels)

        from app.auth.pending_registration import start_channel_verification
        success, message, debug_otp = start_channel_verification(current_user.id, channel)
        if not success:
            flash(message, "danger")
            return render_template("auth/verify_options.html", channels=channels)

        if debug_otp:
            flash(f"[DEV] Verification code: {debug_otp}", "info")

        flash(message, "success")
        return redirect(url_for("auth.verify_otp", channel=channel))

    return render_template("auth/verify_options.html", channels=channels)


@auth_bp.route("/verify-otp", methods=["GET", "POST"], endpoint="verify_otp")
@login_required
def verify_otp():
    """GET shows OTP entry form; POST verifies via verify_channel_otp, on success flashes and redirects to dashboard; if failed attempts exceeded, allow re-choose."""
    from app.auth.config_model import AuthConfiguration

    channel = request.args.get("channel") or request.form.get("channel") or "email"
    channels = get_active_channels(current_user)

    if request.method == "POST":
        code = request.form.get("code")
        from app.auth.pending_registration import verify_channel_otp
        success, message = verify_channel_otp(current_user.id, channel, code)
        if success:
            if channel in ("sms", "whatsapp") and not AuthConfiguration._sms_delivery_enabled():
                flash(
                    "Phone verification completed using the code sent to your verified email. "
                    "This interim step does not independently confirm access to the phone handset.",
                    "success",
                )
            else:
                flash("Account successfully verified!", "success")
            # Redirect to appropriate dashboard
            if current_user.is_app_owner():
                return redirect(url_for("admin.owner.dashboard"))
            elif current_user.has_global_role("admin", "super_admin"):
                return redirect(url_for("admin.dashboard"))
            else:
                return redirect(url_for("dashboard.index") if "dashboard.index" in current_app.view_functions else "/")
        else:
            flash(message, "danger")

    from app.auth.config_model import AuthConfiguration
    return render_template(
        "auth/verify_otp.html",
        channel=channel,
        channels=channels,
        sms_delivery_enabled=AuthConfiguration._sms_delivery_enabled(),
        delivery_email=getattr(current_user, "email", None),
    )
@auth_bp.route("/test-csrf")
@login_required
def test_csrf():
    """Test CSRF token generation"""
    token = generate_csrf_token()
    print(f"CSRF Token generated: {token}")
    return f"CSRF Token: {token} (check console for value)"


# ---------------------------------------------------------------------------
# Dynamic Transport Permissions
# ---------------------------------------------------------------------------

@auth_bp.route("/grant-transport-permission", methods=["POST"])
@login_required
def grant_transport_permission():
    """
    Owner/super_admin grants dynamic transport permissions to a user/role.

    Request JSON body:
    {
        "grantee_user_id": 42,
        "grantee_role": "admin",
        "can_manage_drivers": true,
        "can_manage_vehicles": false,
        "can_view_dashboard": true,
        "expires_at": "2026-12-31T23:59:59"  // optional ISO format
    }

    Only owner and super_admin can grant permissions.
    """
    from app.core.transport_permissions import TransportPermission

    # Check if granter is owner or super_admin
    from app.auth.helpers import is_owner
    if not (is_owner(current_user) or current_user.is_super_admin()):
        flash("Only platform owner or super_admin can grant transport permissions.", "danger")
        return redirect(url_for("user.dashboard"))

    data = request.get_json()
    if not data:
        flash("Invalid request data.", "danger")
        return redirect(url_for("admin.transport_admin_dashboard"))

    grantee_user_id = data.get("grantee_user_id")
    grantee_role = data.get("grantee_role", "")
    can_manage_drivers = data.get("can_manage_drivers", False)
    can_manage_vehicles = data.get("can_manage_vehicles", False)
    can_view_dashboard = data.get("can_view_dashboard", False)
    expires_at_str = data.get("expires_at")

    # Validate grantee user exists
    from app.identity.models.user import User as UserModel
    grantee_user = db.session.get(UserModel, grantee_user_id)
    if not grantee_user:
        flash("Target user not found.", "danger")
        return redirect(url_for("admin.transport_admin_dashboard"))

    # Parse optional expiry
    expires_at = None
    if expires_at_str:
        try:
            from datetime import datetime, timezone
            if expires_at_str.endswith("Z"):
                expires_at = datetime.fromisoformat(expires_at_str.replace("Z", "+00:00"))
            else:
                expires_at = datetime.fromisoformat(expires_at_str)
        except (ValueError, TypeError):
            flash("Invalid expires_at format. Use ISO 8601 string.", "warning")
            expires_at = None

    # Grant the permission
    perm = TransportPermission.grant_permission(
        grantee_user_id=grantee_user_id,
        grantee_role=grantee_role,
        can_manage_drivers=can_manage_drivers,
        can_manage_vehicles=can_manage_vehicles,
        can_view_dashboard=can_view_dashboard,
        granted_by_user_id=current_user.id,
        expires_at=expires_at,
    )

    # Log the permission grant
    from app.audit.forensic_audit import ForensicAuditService
    ForensicAuditService.log_attempt(
        entity_type="transport_permission",
        entity_id=str(getattr(perm, "id", grantee_user_id)),
        action="transport_permission_grant",
        user_id=current_user.id,
        details={
            "grantee_user_id": grantee_user_id,
            "grantee_role": grantee_role,
            "permissions": {
                "can_manage_drivers": can_manage_drivers,
                "can_manage_vehicles": can_manage_vehicles,
                "can_view_dashboard": can_view_dashboard,
            },
            "granted_by_user_id": current_user.id,
        },
        ip_address=request.remote_addr,
        user_agent=request.user_agent.string if request.user_agent else None,
    )

    flash(
        f"Transport permission granted to user {grantee_user_id} as role '{grantee_role}'.",
        "success",
    )
    return redirect(url_for("admin.transport_admin_dashboard"))


@auth_bp.route("/revoke-transport-permission", methods=["POST"])
@login_required
def revoke_transport_permission():
    """
    Revoke a dynamic transport permission by permission ID.

    Request JSON body:
    {
        "permission_id": 5
    }

    Only owner and super_admin can revoke permissions.
    """
    from app.core.transport_permissions import TransportPermission

    # Check if granter is owner or super_admin
    from app.auth.helpers import is_owner
    if not (is_owner(current_user) or current_user.is_super_admin()):
        flash("Only platform owner or super_admin can revoke transport permissions.", "danger")
        return redirect(url_for("user.dashboard"))

    data = request.get_json()
    if not data or "permission_id" not in data:
        flash("Invalid request data. permission_id required.", "danger")
        return redirect(url_for("admin.transport_admin_dashboard"))

    permission_id = data["permission_id"]

    # Revoke the permission
    success = TransportPermission.revoke_permission(permission_id)

    if not success:
        flash("Permission not found.", "danger")
        return redirect(url_for("admin.transport_admin_dashboard"))

    # Log the permission revocation
    from app.audit.forensic_audit import ForensicAuditService
    ForensicAuditService.log_attempt(
        entity_type="transport_permission",
        entity_id=str(permission_id),
        action="transport_permission_revoke",
        user_id=current_user.id,
        details={
            "permission_id": permission_id,
            "revoked_by_user_id": current_user.id,
        },
        ip_address=request.remote_addr,
        user_agent=request.user_agent.string if request.user_agent else None,
    )

    flash("Transport permission revoked successfully.", "success")
    return redirect(url_for("admin.transport_admin_dashboard"))

