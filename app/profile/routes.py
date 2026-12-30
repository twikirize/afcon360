import uuid
from flask import Blueprint, render_template, redirect, url_for, flash, current_app, request, abort, jsonify, session, g, send_file
from flask_login import current_user, login_required, logout_user
from datetime import datetime, timezone
from app.identity.models.user import User, Session as UserSession
from app.profile.models import get_profile_by_user
from app.extensions import db, limiter
from app.utils.immutable_fields import filter_immutable_changes, enforce_immutability
from app.auth.kyc_compliance import calculate_kyc_tier, get_user_limits
from app.kyc.services import KycService

profile_bp = Blueprint("profile", __name__)


@profile_bp.route("/profile/kyc")
@login_required
def profile_kyc():
    """Compatibility entry point for legacy profile KYC links."""
    return redirect(url_for("kyc.index"))

@profile_bp.route("/profile/<public_id>", endpoint="public_profile")
def public_profile(public_id):
    user_lookup = getattr(User, 'get_by_public_id', None)
    if callable(user_lookup):
        user = User.get_by_public_id(public_id)
    else:
        user = User.query.filter_by(public_id=public_id).first()

    if not user or getattr(user, 'is_deleted', False):
        abort(404)

    profile = get_profile_by_user(user.public_id)
    is_own_profile = current_user.is_authenticated and getattr(current_user, 'public_id', None) == user.public_id

    public_info = {
        'display_name': getattr(profile, 'display_name', None) if profile else None,
        'full_name': getattr(profile, 'full_name', None) if profile else getattr(user, 'username', None),
        'avatar_url': getattr(profile, 'avatar_url', None) if profile else None,
        'bio': getattr(profile, 'bio', None) if profile else None,
        'fan_team': getattr(profile, 'fan_team', None) if profile else None,
        'city': getattr(profile, 'city', None) if profile else None,
        'country': getattr(profile, 'country', None) if profile else None,
    }

    user_roles = getattr(user, 'role_names', []) or []
    stats = {'stays_count': 0, 'trips_count': 0, 'reviews_count': 0}
    tournament_mode = True

    context = {
        'user': user,
        'profile': profile,
        'public_info': public_info,
        'is_own_profile': is_own_profile,
        'user_roles': user_roles,
        'stats': stats,
        'tournament_mode': tournament_mode,
    }

    if request.args.get('_pane') == '1':
        return render_template("profile/public_pane.html", **context)

    return render_template("profile/public.html", **context)

@profile_bp.route("/account")
@login_required
def account_overview():
    user = User.query.filter_by(public_id=str(current_user.public_id)).first()
    if not user:
        # Stale session (user row gone). Log out inline and go to login —
        # do NOT redirect to POST-only /logout (GET would 405).
        logout_user()
        flash("Your session is no longer valid. Please sign in again.", "warning")
        return redirect(url_for('auth.login'))

    profile = get_profile_by_user(current_user.public_id)

    kyc_info = {}
    verification_state = {}
    try:
        kyc_info = calculate_kyc_tier(user.id)
    except Exception:
        pass

    try:
        verification_state = KycService.get_user_verification_status(user.id)
    except Exception:
        pass

    limits = {}
    try:
        limits = get_user_limits(user.id)
    except Exception:
        pass

    verification_status = (
        verification_state.get('status')
        or kyc_info.get('verification_status')
        or (profile.verification_status if profile else 'pending')
    )
    if verification_status == 'approved':
        verification_status = 'verified'
    latest_record = verification_state.get('latest_record')
    rejection_reason = (
        getattr(latest_record, 'rejection_reason', None)
        or (profile.rejected_reason if profile else None)
    )
    tier_name = kyc_info.get('tier_name', 'Basic')
    progress_percentage = kyc_info.get('fulfillment_percentage', kyc_info.get('progress_percentage', 0))

    active_sessions = []
    try:
        now = datetime.now(timezone.utc)
        sessions = UserSession.query.filter_by(user_id=user.id).filter(
            UserSession.expires_at > now,
            UserSession.revoked_at == None
        ).order_by(UserSession.created_at.desc()).limit(5).all()
        active_sessions = sessions
    except Exception:
        try:
            now = datetime.now()
            sessions = UserSession.query.filter_by(user_id=user.id).filter(
                UserSession.expires_at > now,
                UserSession.revoked_at == None
            ).order_by(UserSession.created_at.desc()).limit(5).all()
            active_sessions = sessions
        except Exception:
            pass

    user_roles = getattr(user, 'role_names', []) or []
    org_memberships = []
    try:
        for membership in getattr(user, 'organisations', []) or []:
            org = getattr(membership, 'organisation', None)
            if org and not getattr(org, 'is_deleted', False):
                org_roles = [our.role.name for our in getattr(membership, 'roles', []) or [] if getattr(our, 'role', None)]
                org_memberships.append({
                    'org_name': getattr(org, 'legal_name', None),
                    'org_id': getattr(org, 'id', None),
                    'roles': org_roles,
                })
    except Exception:
        pass

    def _now_matching(dt):
        return datetime.now(timezone.utc) if getattr(dt, 'tzinfo', None) else datetime.now()

    password_expires_at = getattr(user, 'password_expires_at', None)
    password_expired = False
    if password_expires_at:
        password_expired = _now_matching(password_expires_at) > password_expires_at

    mfa_active = bool(getattr(user, 'mfa_enabled', False))
    active_mfa_types = [m.mfa_type for m in getattr(user, 'mfa_secrets', []) or [] if getattr(m, 'is_active', False)]

    has_pin = bool(getattr(user, 'transaction_pin_hash', None))
    pin_locked = bool(
        getattr(user, 'transaction_pin_locked_until', None) and
        _now_matching(getattr(user, 'transaction_pin_locked_until', None)) < getattr(user, 'transaction_pin_locked_until', None)
    )

    role_stats = {}

    context = {
        'user': user,
        'profile': profile,
        'kyc_info': kyc_info,
        'limits': limits,
        'verification_status': verification_status,
        'verification_rejection_reason': rejection_reason,
        'tier_name': tier_name,
        'progress_percentage': progress_percentage,
        'profile_completion': None,
        'active_sessions': active_sessions,
        'user_roles': user_roles,
        'org_memberships': org_memberships,
        'password_expires_at': password_expires_at,
        'password_expired': password_expired,
        'mfa_active': mfa_active,
        'active_mfa_types': active_mfa_types,
        'has_pin': has_pin,
        'pin_locked': pin_locked,
        'role_stats': role_stats,
    }

    if request.args.get('_pane') == '1':
        # Loaded inside the unified user dashboard pane — render fragment only
        return render_template("profile/account_pane.html", **context)

    return render_template("profile/account.html", **context)

@profile_bp.route("/profile/account")
@login_required
def profile_account_redirect():
    return redirect(url_for('profile.account_overview'))

@profile_bp.route("/profile/sessions/<int:session_db_id>/revoke", methods=["POST"])
@login_required
def revoke_session(session_db_id):
    user = User.query.filter_by(public_id=str(current_user.public_id)).first()
    if not user:
        return jsonify({'success': False, 'error': 'Session not found'}), 404

    session_obj = UserSession.query.filter_by(id=session_db_id, user_id=user.id).first()
    if not session_obj:
        return jsonify({'success': False, 'error': 'Session not found'}), 404

    session_obj.revoked_at = datetime.now(timezone.utc)
    session_obj.revoked_reason = 'user_revoked'
    db.session.commit()
    return jsonify({'success': True})

@profile_bp.route("/profile/me")
@login_required
def my_public_profile():
    """Redirect to the current user's public profile page, or render pane fragment."""
    if request.args.get('_pane') == '1':
        return public_profile(current_user.public_id)
    return redirect(url_for('profile.public_profile', public_id=current_user.public_id))

@profile_bp.route("/profile/overview")
@login_required
def profile_overview():
    """Alias for account overview"""
    return redirect(url_for('profile.account_overview'))

@profile_bp.route("/profile/edit", methods=["GET", "POST"])
@login_required
def edit_profile():
    profile = get_profile_by_user(current_user.public_id)

    if request.method == "POST":
        if not profile:
            flash('Profile not found.', 'danger')
            return redirect(url_for('profile.edit_profile'))

        is_verified = profile.verification_status == 'verified'

        editable_data = {
            'display_name': request.form.get('display_name'),
            'bio': request.form.get('bio'),
            'fan_team': request.form.get('fan_team'),
            'avatar_url': request.form.get('avatar_url'),
            'nationality': request.form.get('nationality'),
            'address': request.form.get('address'),
            'city': request.form.get('city'),
            'country': request.form.get('country'),
            'email': (request.form.get('email') or '').strip() or None,
        }

        # Display preference is deliberately separate from business-zone
        # authority and remains editable after identity verification.
        preferred_timezone_value = None
        if "preferred_timezone" in request.form:
            preferred_timezone_raw = (
                request.form.get("preferred_timezone") or ""
            ).strip()
            if preferred_timezone_raw:
                try:
                    from app.utils.time_policy import require_iana_timezone
                    preferred_timezone_value = require_iana_timezone(
                        preferred_timezone_raw,
                        field="preferred timezone",
                    ).key
                except ValueError as exc:
                    flash(str(exc), "danger")
                    return redirect(url_for("profile.edit_profile"))

        # Canonical date_of_birth write path (single identity entry).
        # Parsed to a real date so the immutable firewall compares like values
        # and the model validator receives a date, not a raw form string.
        # An empty/absent field is left untouched (no clearing, no false block).
        dob_raw = (request.form.get('date_of_birth') or '').strip()
        if dob_raw:
            try:
                editable_data['date_of_birth'] = datetime.strptime(dob_raw, '%Y-%m-%d').date()
            except ValueError:
                flash('Date of birth must use the format YYYY-MM-DD.', 'danger')
                return redirect(url_for('profile.edit_profile'))

        # Email-lock guard & change handling on User model
        new_email = editable_data.get('email')
        if new_email and new_email != current_user.email:
            if current_user.email_is_verified:
                flash('Verified email cannot be changed.', 'danger')
                return redirect(url_for('profile.edit_profile'))
            else:
                from app.auth.email_validation import validate_email_address
                val = validate_email_address(new_email)
                if not val.is_valid:
                    flash(val.message, 'danger')
                    return redirect(url_for('profile.edit_profile'))
                current_user.email = val.normalized
                current_user.email_verified = False
                current_user.email_verified_at = None
        # Remove email from editable_data so filter_immutable_changes doesn't touch UserProfile.email unexpectedly if not mapped there
        editable_data.pop('email', None)

        if not is_verified:
            editable_data['full_name'] = request.form.get('full_name')

        allowed_changes, blocked_fields = filter_immutable_changes(
            profile, editable_data, is_verified,
        )

        for field, value in allowed_changes.items():
            if value is not None:
                setattr(profile, field, value)

        if "preferred_timezone" in request.form:
            profile.preferred_timezone = preferred_timezone_value

        if blocked_fields:
            from app.audit.forensic_audit import ForensicAuditService
            field_labels = {
                "full_name": "Full name",
                "date_of_birth": "Date of birth",
                "gender": "Gender",
                "nationality": "Nationality",
                "id_type": "ID type",
                "id_number": "ID number",
                "id_document_url": "ID document",
                "id_document_mime": "ID document type",
                "id_document_size": "ID document size",
            }
            blocked_labels = [field_labels.get(f, f.replace("_", " ").title()) for f in blocked_fields]
            for field in blocked_fields:
                old_value = getattr(profile, field, None)
                attempted_value = editable_data.get(field)
                ForensicAuditService.log_blocked(
                    entity_type="user_profile",
                    entity_id=str(profile.id),
                    action=f"update_{field}",
                    user_id=current_user.id,
                    reason=f"{field} cannot be changed after verification",
                    attempted_value=str(attempted_value) if attempted_value else None,
                    old_value=str(old_value) if old_value else None,
                    ip_address=request.remote_addr,
                )
            flash(
                f"Some fields cannot be changed after verification: {', '.join(blocked_labels)}. "
                "Contact support if you need to update them.",
                "danger"
            )
            return redirect(url_for('profile.edit_profile'))

        try:
            db.session.commit()
            flash('Profile updated successfully.', 'success')
            return redirect(url_for('profile.edit_profile'))
        except ValueError as e:
            db.session.rollback()
            flash(str(e), 'danger')
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Profile update error: {e}")
            flash('An error occurred. Please try again.', 'danger')

    completion_breakdown = profile.get_completion_breakdown() if profile else {}
    is_verified = bool(profile and profile.verification_status == 'verified')

    # User is the canonical authority for contact values and verification.
    # UserProfile keeps legacy mirrors for profile completion and must not
    # override the current account verification state.
    user_row = User.query.filter_by(public_id=str(current_user.public_id)).first()
    user_email = user_row.email if user_row else None
    user_email_verified = bool(user_row and user_row.email_is_verified)
    user_phone_verified = bool(
        user_row
        and (
            getattr(user_row, 'phone_verified', False)
            or getattr(user_row, 'phone_verified_at', None) is not None
        )
    )

    if completion_breakdown:
        if 'email_verified' in completion_breakdown:
            completion_breakdown['email_verified']['completed'] = user_email_verified
        if 'phone_verified' in completion_breakdown:
            completion_breakdown['phone_verified']['completed'] = user_phone_verified
        completion = sum(
            item['weight'] for item in completion_breakdown.values()
            if item.get('completed')
        )
    else:
        completion = 0

    kyc_info = {}
    try:
        kyc_info = calculate_kyc_tier(current_user.id)
    except Exception:
        pass

    context = {
        'profile': profile,
        'completion': completion,
        'completion_breakdown': completion_breakdown,
        'is_verified': is_verified,
        'kyc_info': kyc_info,
        'current_user': current_user,
        'user_email': user_email,
        'user_email_verified': user_email_verified,
        'user_phone_verified': user_phone_verified,
    }

    if request.args.get('_pane') == '1':
        return render_template('profile/edit_pane.html', **context)

    return render_template('profile/edit.html', **context)

@profile_bp.route("/profile")
def old_profile_redirect():
    """Redirect old /profile URL to appropriate location"""
    if current_user.is_authenticated:
        return redirect(url_for('profile.my_public_profile'))
    else:
        flash("Please log in to view your profile.", "warning")
        return redirect(url_for("auth.login"))


@profile_bp.route("/settings-pane")
@login_required
def settings_pane():
    """Return settings pane for dashboard (loads in right panel)"""
    from app.profile.models import get_profile_by_user

    profile = get_profile_by_user(current_user.public_id)

    return render_template(
        'user/settings_pane.html',
        profile=profile,
        current_theme=session.get('theme', 'light'),
        current_language=session.get('language', 'en'),
        allow_notifications=session.get('allow_notifications', True),
        mute_notifications=session.get('mute_notifications', False)
    )


@profile_bp.route("/update-settings", methods=['POST'])
@login_required
def update_settings():
    """Update user settings via AJAX"""
    from app.profile.models import get_profile_by_user
    from app.identity.models.user import User
    from app.utils.immutable_fields import filter_immutable_changes
    from app.audit.forensic_audit import ForensicAuditService

    profile = get_profile_by_user(current_user.public_id)
    user = User.query.filter_by(public_id=str(current_user.public_id)).first()

    if not profile:
        return jsonify({'success': False, 'error': 'Profile not found'}), 404

    is_verified = profile.verification_status == 'verified'

    editable_data = {
        'full_name': request.form.get('full_name'),
        'phone_number': request.form.get('phone_number'),
        'address': request.form.get('address'),
        'city': request.form.get('city'),
        'country': request.form.get('country'),
    }

    allowed_changes, blocked_fields = filter_immutable_changes(
        profile, editable_data, is_verified,
    )

    for field, value in allowed_changes.items():
        if value is not None:
            if field == 'full_name':
                profile.full_name = value
            elif field == 'phone_number':
                profile.phone_number = value
            elif field == 'address':
                profile.address = value
            elif field == 'city':
                profile.city = value
            elif field == 'country':
                profile.country = value

    if blocked_fields:
        for field in blocked_fields:
            old_value = getattr(profile, field, None)
            attempted_value = editable_data.get(field)
            ForensicAuditService.log_blocked(
                entity_type="user_profile",
                entity_id=str(profile.id),
                action=f"update_{field}",
                user_id=current_user.id,
                reason=f"{field} cannot be changed after verification",
                attempted_value=str(attempted_value) if attempted_value else None,
                old_value=str(old_value) if old_value else None,
                ip_address=request.remote_addr,
            )
        return jsonify({
            'success': False,
            'error': 'Some fields cannot be changed after verification.',
            'blocked_fields': list(blocked_fields),
        }), 403

    db.session.commit()
    return jsonify({'success': True, 'message': 'Profile updated successfully'})


@profile_bp.route("/update-theme", methods=['POST'])
@login_required
def update_theme():
    """Update user's theme preference"""
    data = request.get_json()
    session['theme'] = data.get('theme', 'light')
    return jsonify({'success': True})


@profile_bp.route("/update-language", methods=['POST'])
@login_required
def update_language():
    """Update user's language preference"""
    data = request.get_json()
    session['language'] = data.get('language', 'en')
    return jsonify({'success': True})


@profile_bp.route("/update-notification-settings", methods=['POST'])
@login_required
def update_notification_settings():
    """Update notification preferences"""
    data = request.get_json()
    if 'allow_notifications' in data:
        session['allow_notifications'] = data['allow_notifications']
    if 'mute_notifications' in data:
        session['mute_notifications'] = data['mute_notifications']
    return jsonify({'success': True})


@profile_bp.route("/account/security")
@login_required
def account_security():
    """User-facing security dashboard (Google-style My Security page)."""
    from datetime import datetime, timezone, timedelta
    from app.identity.models.user import User, Session as DeviceSession
    from app.profile.models import get_profile_by_user
    from app.extensions import db
    from sqlalchemy import desc
    
    user = User.query.filter_by(public_id=str(current_user.public_id)).first()
    if not user:
        logout_user()
        flash("Your session is no longer valid. Please sign in again.", "warning")
        return redirect(url_for('auth.login'))
    
    profile = get_profile_by_user(current_user.public_id)
    
    # 1. Where you're signed in (device sessions)
    now = datetime.now(timezone.utc)
    device_sessions = DeviceSession.query.filter_by(user_id=user.id).filter(
        DeviceSession.expires_at > now,
        DeviceSession.revoked_at == None
    ).order_by(desc(DeviceSession.updated_at)).all()
    
    # 2. Recent security activity (from security event logs)
    from app.audit.comprehensive_audit import SecurityEventLog
    security_events = SecurityEventLog.query.filter_by(user_id=user.id).filter(
        SecurityEventLog.event_type.in_([
            'login', 'logout', 'password_change', 'email_change',
            'phone_change', 'mfa_enabled', 'mfa_disabled',
            'device_session_created', 'new_signin',
            'device_session_revoked', 'all_device_sessions_revoked',
            'account_locked', 'account_unlocked',
            'security_answer_verified', 'recovery_code_used'
        ])
    ).order_by(desc(SecurityEventLog.created_at)).limit(50).all()
    
    # 3. Account protection status
    mfa_active = bool(getattr(user, 'mfa_enabled', False))
    mfa_types = [m.mfa_type for m in getattr(user, 'mfa_secrets', []) or [] if getattr(m, 'is_active', False)]
    email_verified = bool(getattr(user, 'email_is_verified', False))
    phone_verified = bool(getattr(user, 'phone_verified', False))
    has_pin = bool(getattr(user, 'transaction_pin_hash', None))
    is_locked = bool(user.locked_until and user.locked_until > now)
    lock_countdown = None
    if is_locked:
        remaining = int((user.locked_until - now).total_seconds() / 60)
        lock_countdown = max(0, remaining)
    
    # Recovery options
    has_security_question = bool(getattr(user, 'security_question', None))
    has_recovery_code = bool(getattr(user, 'recovery_code', None))
    failed_logins = getattr(user, 'failed_logins', 0) or 0
    last_login = getattr(user, 'last_login', None)
    
    # 4. Sign out everywhere endpoint data
    can_revoke_all = len(device_sessions) > 1
    
    # Check if _pane for dashboard embedding
    if request.args.get('_pane') == '1':
        return render_template("profile/security_pane.html",
            user=user,
            profile=profile,
            device_sessions=device_sessions,
            security_events=security_events,
            mfa_active=mfa_active,
            mfa_types=mfa_types,
            email_verified=email_verified,
            phone_verified=phone_verified,
            has_pin=has_pin,
            is_locked=is_locked,
            lock_countdown=lock_countdown,
            has_security_question=has_security_question,
            has_recovery_code=has_recovery_code,
            can_revoke_all=can_revoke_all,
            failed_logins=failed_logins,
            last_login=last_login,
        )
    
    return render_template("profile/security.html",
        user=user,
        profile=profile,
        device_sessions=device_sessions,
        security_events=security_events,
        mfa_active=mfa_active,
        mfa_types=mfa_types,
        email_verified=email_verified,
        phone_verified=phone_verified,
        has_pin=has_pin,
        is_locked=is_locked,
        lock_countdown=lock_countdown,
        has_security_question=has_security_question,
        has_recovery_code=has_recovery_code,
        can_revoke_all=can_revoke_all,
        failed_logins=failed_logins,
        last_login=last_login,
    )


@profile_bp.route("/account/security/revoke-all", methods=["POST"])
@login_required
def revoke_all_device_sessions():
    """Sign out of all devices (current session excluded - handled by logout)."""
    from app.auth.sessions import revoke_all_device_sessions_for_user
    from flask import jsonify
    
    try:
        count = revoke_all_device_sessions_for_user(current_user.id, reason="user_revoked_all")
        # Keep current session alive - user will be redirected to logout if they want full sign-out
        return jsonify({'success': True, 'revoked': count, 'message': f'Signed out of {count} other device(s).'})
    except Exception as e:
        current_app.logger.error(f"Revoke all sessions failed: {e}")
        return jsonify({'success': False, 'error': 'Failed to revoke sessions'}), 500


@profile_bp.route("/account/security/revoke/<session_id>", methods=["POST"])
@login_required
def revoke_device_session_endpoint(session_id):
    """Revoke a specific device session."""
    from app.auth.sessions import revoke_device_session
    from flask import jsonify
    
    try:
        success = revoke_device_session(session_id, user_id=current_user.id, reason="user_revoked")
        if success:
            return jsonify({'success': True, 'message': 'Session revoked'})
        else:
            return jsonify({'success': False, 'error': 'Session not found'}), 404
    except Exception as e:
        current_app.logger.error(f"Revoke session failed: {e}")
        return jsonify({'success': False, 'error': 'Failed to revoke session'}), 500


@profile_bp.route("/account/settings", methods=["GET", "POST"])
@login_required
def account_settings():
    """Account settings page - profile info, email, phone, notifications."""
    from app.profile.models import get_profile_by_user
    from app.identity.models.user import User
    from app.utils.immutable_fields import filter_immutable_changes
    from app.audit.forensic_audit import ForensicAuditService
    from app.auth.email_validation import validate_email_address
    from datetime import datetime
    
    user = User.query.filter_by(public_id=str(current_user.public_id)).first()
    if not user:
        logout_user()
        flash("Your session is no longer valid. Please sign in again.", "warning")
        return redirect(url_for('auth.login'))
    
    profile = get_profile_by_user(current_user.public_id)
    
    if request.method == "POST":
        action = request.form.get('action')
        
        if action == 'update_profile':
            if not profile:
                flash('Profile not found.', 'danger')
                return redirect(url_for('profile.account_settings'))
            
            is_verified = profile.verification_status == 'verified'
            
            editable_data = {
                'display_name': request.form.get('display_name'),
                'bio': request.form.get('bio'),
                'fan_team': request.form.get('fan_team'),
                'avatar_url': request.form.get('avatar_url'),
                'nationality': request.form.get('nationality'),
                'address': request.form.get('address'),
                'city': request.form.get('city'),
                'country': request.form.get('country'),
                'phone_number': request.form.get('phone_number'),
            }
            
            # Canonical date_of_birth write path
            dob_raw = (request.form.get('date_of_birth') or '').strip()
            if dob_raw:
                try:
                    editable_data['date_of_birth'] = datetime.strptime(dob_raw, '%Y-%m-%d').date()
                except ValueError:
                    flash('Date of birth must use the format YYYY-MM-DD.', 'danger')
                    return redirect(url_for('profile.account_settings'))
            
            # Email change handling on User model
            new_email = request.form.get('email', '').strip() or None
            if new_email and new_email != current_user.email:
                if getattr(current_user, 'email_verified_at', None) is not None:
                    flash('Verified email cannot be changed.', 'danger')
                    return redirect(url_for('profile.account_settings'))
                else:
                    val = validate_email_address(new_email)
                    if not val.is_valid:
                        flash(val.message, 'danger')
                        return redirect(url_for('profile.account_settings'))
                    current_user.email = val.normalized
                    current_user.email_verified = False
                    current_user.email_verified_at = None
            
            if not is_verified:
                editable_data['full_name'] = request.form.get('full_name')
            
            allowed_changes, blocked_fields = filter_immutable_changes(
                profile, editable_data, is_verified,
            )
            
            for field, value in allowed_changes.items():
                if value is not None:
                    setattr(profile, field, value)
            
            if blocked_fields:
                field_labels = {
                    "full_name": "Full name",
                    "date_of_birth": "Date of birth",
                    "gender": "Gender",
                    "nationality": "Nationality",
                    "id_type": "ID type",
                    "id_number": "ID number",
                    "id_document_url": "ID document",
                    "id_document_mime": "ID document type",
                    "id_document_size": "ID document size",
                }
                blocked_labels = [field_labels.get(f, f.replace("_", " ").title()) for f in blocked_fields]
                for field in blocked_fields:
                    old_value = getattr(profile, field, None)
                    attempted_value = editable_data.get(field)
                    ForensicAuditService.log_blocked(
                        entity_type="user_profile",
                        entity_id=str(profile.id),
                        action=f"update_{field}",
                        user_id=current_user.id,
                        reason=f"{field} cannot be changed after verification",
                        attempted_value=str(attempted_value) if attempted_value else None,
                        old_value=str(old_value) if old_value else None,
                        ip_address=request.remote_addr,
                    )
                flash(
                    f"Some fields cannot be changed after verification: {', '.join(blocked_labels)}. "
                    "Contact support if you need to update them.",
                    "danger"
                )
                return redirect(url_for('profile.account_settings'))
            
            try:
                db.session.commit()
                flash('Profile updated successfully.', 'success')
                return redirect(url_for('profile.account_settings'))
            except ValueError as e:
                db.session.rollback()
                flash(str(e), 'danger')
            except Exception as e:
                db.session.rollback()
                current_app.logger.error(f"Profile update error: {e}")
                flash('An error occurred. Please try again.', 'danger')
        
        elif action == 'update_email':
            new_email = request.form.get('email', '').strip()
            if not new_email:
                flash('Email is required.', 'danger')
                return redirect(url_for('profile.account_settings'))
            
            val = validate_email_address(new_email)
            if not val.is_valid:
                flash(val.message, 'danger')
                return redirect(url_for('profile.account_settings'))
            
            if current_user.email_verified_at:
                flash('Verified email cannot be changed.', 'danger')
                return redirect(url_for('profile.account_settings'))
            
            current_user.email = val.normalized
            current_user.email_verified = False
            current_user.email_verified_at = None
            
            try:
                db.session.commit()
                flash('Email updated. Please verify your new email address.', 'success')
            except Exception as e:
                db.session.rollback()
                current_app.logger.error(f"Email update error: {e}")
                flash('An error occurred. Please try again.', 'danger')
            
            return redirect(url_for('profile.account_settings'))
        
        elif action == 'update_security_question':
            question = (request.form.get('security_question') or '').strip()
            answer = (request.form.get('security_answer') or '').strip()

            if not question or not answer:
                flash('Both a security question and answer are required.', 'danger')
                return redirect(url_for('profile.account_settings'))

            if len(answer) < 3:
                flash('Security answer is too short.', 'danger')
                return redirect(url_for('profile.account_settings'))

            user.security_question = question
            user.set_security_answer(answer)

            try:
                db.session.commit()
                flash('Security question updated.', 'success')
            except Exception as e:
                db.session.rollback()
                current_app.logger.error(f"Security question update error: {e}")
                flash('An error occurred. Please try again.', 'danger')

            return redirect(url_for('profile.account_settings'))

        elif action == 'remove_security_question':
            user.security_question = None
            user.security_answer_hash = None

            try:
                db.session.commit()
                flash('Security question removed.', 'success')
            except Exception as e:
                db.session.rollback()
                current_app.logger.error(f"Security question removal error: {e}")
                flash('An error occurred. Please try again.', 'danger')

            return redirect(url_for('profile.account_settings'))

        elif action == 'generate_recovery_code':
            import secrets

            user.recovery_code = secrets.token_hex(16).upper()

            try:
                db.session.commit()
                flash('Recovery code generated. Store it somewhere safe.', 'success')
            except Exception as e:
                db.session.rollback()
                current_app.logger.error(f"Recovery code generation error: {e}")
                flash('An error occurred. Please try again.', 'danger')

            return redirect(url_for('profile.account_settings'))

        elif action == 'remove_recovery_code':
            user.recovery_code = None

            try:
                db.session.commit()
                flash('Recovery code removed.', 'success')
            except Exception as e:
                db.session.rollback()
                current_app.logger.error(f"Recovery code removal error: {e}")
                flash('An error occurred. Please try again.', 'danger')

            return redirect(url_for('profile.account_settings'))

        elif action == 'change_password':
            current_password = request.form.get('current_password')
            new_password = request.form.get('new_password')
            confirm_password = request.form.get('confirm_password')
            
            if not current_password or not new_password or not confirm_password:
                flash('All password fields are required.', 'danger')
                return redirect(url_for('profile.account_settings'))
            
            if new_password != confirm_password:
                flash('New passwords do not match.', 'danger')
                return redirect(url_for('profile.account_settings'))
            
            if len(new_password) < 8:
                flash('Password must be at least 8 characters.', 'danger')
                return redirect(url_for('profile.account_settings'))
            
            if not current_user.verify_password(current_password):
                flash('Current password is incorrect.', 'danger')
                return redirect(url_for('profile.account_settings'))
            
            current_user.set_password(new_password, changed_by_user_id=current_user.id)
            
            try:
                db.session.commit()
                flash('Password changed successfully.', 'success')
            except Exception as e:
                db.session.rollback()
                current_app.logger.error(f"Password change error: {e}")
                flash('An error occurred. Please try again.', 'danger')
            
            return redirect(url_for('profile.account_settings'))
    
    # GET request - prepare context
    completion = profile.get_completion_percentage() if profile else 0
    completion_breakdown = profile.get_completion_breakdown() if profile else {}
    is_verified = profile and profile.verification_status == 'verified'
    
    kyc_info = {}
    try:
        kyc_info = calculate_kyc_tier(current_user.id)
    except Exception:
        pass
    
    context = {
        'profile': profile,
        'completion': completion,
        'completion_breakdown': completion_breakdown,
        'is_verified': is_verified,
        'kyc_info': kyc_info,
        'current_user': current_user,
        'user': user,
        'has_security_question': bool(user.security_question and user.security_answer_hash),
        'has_recovery_code': bool(user.recovery_code),
        'failed_logins': getattr(user, 'failed_logins', 0) or 0,
        'last_login': getattr(user, 'last_login', None),
    }
    
    if request.args.get('_pane') == '1':
        return render_template('profile/settings_pane.html', **context)
    
    return render_template('profile/settings.html', **context)


@profile_bp.route("/account/danger")
@login_required
def account_danger():
    """Danger zone page - deactivate, download data, delete account."""
    from app.profile.models import get_profile_by_user
    from app.identity.models.user import User
    
    user = User.query.filter_by(public_id=str(current_user.public_id)).first()
    if not user:
        logout_user()
        flash("Your session is no longer valid. Please sign in again.", "warning")
        return redirect(url_for('auth.login'))
    
    profile = get_profile_by_user(current_user.public_id)
    
    # Get data stats for download preview
    from app.extensions import db
    from sqlalchemy import func
    
    context = {
        'user': user,
        'profile': profile,
        'current_user': current_user,
    }
    
    return render_template('profile/danger.html', **context)


@profile_bp.route("/account/danger/deactivate", methods=["POST"])
@login_required
def deactivate_account():
    """Deactivate account (soft disable)."""
    from app.identity.models.user import User
    from app.audit.comprehensive_audit import AuditService, AuditSeverity
    from flask import current_app
    
    confirm = request.form.get('confirm_deactivate')
    if confirm != 'deactivate':
        flash('Please type "deactivate" to confirm.', 'danger')
        return redirect(url_for('profile.account_danger'))
    
    user = User.query.filter_by(public_id=str(current_user.public_id)).first()
    if not user:
        flash('User not found.', 'danger')
        return redirect(url_for('auth.login'))
    
    # Prevent owner from deactivating themselves
    if user.is_app_owner():
        flash('Owner account cannot be deactivated.', 'danger')
        return redirect(url_for('profile.account_danger'))
    
    user.is_active = False
    user.activated_at = None
    db.session.commit()
    
    AuditService.security(
        event_type='account_deactivated',
        severity=AuditSeverity.WARNING,
        description=f'User {user.public_id} deactivated their account',
        user_id=user.id,
        ip_address=request.remote_addr,
    )
    
    logout_user()
    flash('Your account has been deactivated. You can reactivate by logging in again.', 'info')
    return redirect(url_for('auth.login'))


@profile_bp.route("/account/danger/download-data", methods=["POST"])
@login_required
def download_data():
    """Download all user data (GDPR)."""
    from app.identity.models.user import User
    from app.audit.comprehensive_audit import AuditService, AuditSeverity
    import json
    from flask import make_response
    
    user = User.query.filter_by(public_id=str(current_user.public_id)).first()
    if not user:
        flash('User not found.', 'danger')
        return redirect(url_for('profile.account_danger'))
    
    # Collect user data
    data = {
        'user': {
            'public_id': user.public_id,
            'username': user.username,
            'email': user.email,
            'phone': user.phone,
            'created_at': user.created_at.isoformat() if user.created_at else None,
            'last_login': user.last_login.isoformat() if user.last_login else None,
            'is_verified': user.is_verified,
            'email_verified': user.email_is_verified,
            'phone_verified': user.phone_verified,
            'kyc_level': user.kyc_level,
            'failed_logins': user.failed_logins,
            'locked_until': user.locked_until.isoformat() if user.locked_until else None,
            'mfa_enabled': user.mfa_enabled,
        },
    }
    
    # Add profile data if exists
    from app.profile.models import get_profile_by_user
    profile = get_profile_by_user(current_user.public_id)
    if profile:
        data['profile'] = {
            'display_name': profile.display_name,
            'full_name': profile.full_name,
            'bio': profile.bio,
            'fan_team': profile.fan_team,
            'avatar_url': profile.avatar_url,
            'nationality': profile.nationality,
            'address': profile.address,
            'city': profile.city,
            'country': profile.country,
            'date_of_birth': profile.date_of_birth.isoformat() if profile.date_of_birth else None,
            'verification_status': profile.verification_status,
            'profile_completed': profile.profile_completed,
        }
    
    # Audit log
    AuditService.security(
        event_type='data_downloaded',
        severity=AuditSeverity.INFO,
        description=f'User {user.public_id} downloaded their data',
        user_id=user.id,
        ip_address=request.remote_addr,
    )
    
    response = make_response(json.dumps(data, indent=2, default=str))
    response.headers['Content-Type'] = 'application/json'
    response.headers['Content-Disposition'] = f'attachment; filename=afcon360_data_{user.public_id}.json'
    return response


@profile_bp.route("/account/danger/delete", methods=["POST"])
@login_required
def delete_account():
    """Retire the legacy bypass; closure now runs through the canonical flow."""
    flash(
        'Review the account-closure notice and confirm the request on the account-closure page.',
        'info',
    )
    return redirect(url_for('mobile_apps_delete_account'))



# ---------------------------------------------------------------------------
# Audited identity correction / remediation workflow
# ---------------------------------------------------------------------------

from app.auth.decorators import require_fresh_user


def _identity_correction_roles(user):
    roles = set(getattr(user, "role_names", []) or [])
    try:
        from app.auth.helpers import get_active_role_name
        active_role = get_active_role_name()
        if active_role:
            return {active_role} if active_role in roles else set()
    except Exception:
        pass
    return roles


def _identity_correction_can_review(user):
    # Deliberately narrower than admin_required: only these two roles can
    # authorize or invoke the privileged correction path.
    return bool(_identity_correction_roles(user) & {
        "super_admin", "compliance_officer"
    })


def _consume_identity_correction_totp_step(actor_id: int, secret: str, counter: int) -> bool:
    """Atomically consume a TOTP counter once per user and authenticator secret."""
    import hashlib
    from sqlalchemy import BigInteger, cast
    from app.models.system_config import SystemConfig

    fingerprint = hashlib.sha256(secret.encode("utf-8")).hexdigest()[:24]
    key = f"identity_correction_totp:{int(actor_id)}:{fingerprint}"
    now = datetime.now(timezone.utc)

    try:
        bind = db.session.get_bind()
        if bind.dialect.name == "postgresql":
            from sqlalchemy.dialects.postgresql import insert as pg_insert

            statement = pg_insert(SystemConfig).values(
                key=key,
                value=str(int(counter)),
                value_type="int",
                category="security",
                description="Last consumed TOTP counter for identity-correction approval",
                updated_by=int(actor_id),
            )
            statement = statement.on_conflict_do_update(
                index_elements=[SystemConfig.key],
                set_={
                    "value": statement.excluded.value,
                    "value_type": "int",
                    "category": "security",
                    "description": "Last consumed TOTP counter for identity-correction approval",
                    "updated_by": int(actor_id),
                    "updated_at": now,
                },
                where=cast(SystemConfig.value, BigInteger)
                < cast(statement.excluded.value, BigInteger),
            ).returning(SystemConfig.key)
            consumed = db.session.execute(statement).scalar_one_or_none() is not None
        else:
            # SQLite/other test fallback. PostgreSQL CI/production uses the
            # atomic INSERT .. ON CONFLICT .. WHERE compare-and-update above.
            setting = (
                SystemConfig.query.filter_by(key=key).with_for_update().first()
            )
            if setting is not None:
                try:
                    previous_counter = int(setting.value)
                except (TypeError, ValueError):
                    db.session.rollback()
                    return False
                if previous_counter >= int(counter):
                    db.session.rollback()
                    return False
                setting.value = str(int(counter))
                setting.updated_by = int(actor_id)
                setting.updated_at = now
            else:
                db.session.add(SystemConfig(
                    key=key,
                    value=str(int(counter)),
                    value_type="int",
                    category="security",
                    description="Last consumed TOTP counter for identity-correction approval",
                    updated_by=int(actor_id),
                ))
            consumed = True

        if consumed:
            db.session.commit()
        else:
            db.session.rollback()
        return consumed
    except Exception:
        db.session.rollback()
        current_app.logger.warning(
            "Identity-correction TOTP replay protection failed closed",
            exc_info=True,
        )
        return False


def _identity_correction_verify_fresh_totp(actor, code: str) -> bool:
    """Verify a current authenticator code and consume its TOTP time-step once."""
    import hmac
    import pyotp
    from app.identity.models.user import MFASecret

    try:
        factor = (
            MFASecret.query.filter_by(
                user_id=actor.id, mfa_type="totp", is_active=True
            )
            .with_for_update(of=MFASecret)
            .first()
        )
        if factor is None:
            db.session.rollback()
            return False

        secret = factor.get_totp_secret()
        totp = pyotp.TOTP(secret)
        now = datetime.now(timezone.utc)
        current_counter = totp.timecode(now)
        matched_counter = None

        # Keep the established one-step clock-skew tolerance, but persist the
        # exact matched counter so the same code cannot approve twice.
        for candidate in range(current_counter - 1, current_counter + 2):
            expected = totp.at(candidate * totp.interval)
            if hmac.compare_digest(expected, code):
                matched_counter = candidate
                break

        if matched_counter is None:
            db.session.rollback()
            return False

        factor.last_used = now
        return _consume_identity_correction_totp_step(
            int(actor.id), secret, matched_counter
        )
    except Exception:
        db.session.rollback()
        current_app.logger.warning(
            "Identity-correction TOTP verification failed closed",
            exc_info=True,
        )
        return False


def _identity_correction_require_step_up(actor, case_id):
    """Require MFA and a fresh, single-use TOTP proof for privileged decisions."""
    if not getattr(actor, "mfa_enabled", False):
        _log_identity_correction(
            "privileged_step_up_blocked", case_id, actor,
            {"reason": "mfa_not_enrolled"},
        )
        raise PermissionError(
            "Enroll an authenticator app and enable MFA before approving identity corrections."
        )

    code = (request.form.get("mfa_code") or "").strip()
    if (
        len(code) != 6
        or not code.isdigit()
        or not _identity_correction_verify_fresh_totp(actor, code)
    ):
        _log_identity_correction(
            "privileged_step_up_failed", case_id, actor,
            {"reason": "invalid_missing_or_replayed_totp"},
        )
        raise PermissionError(
            "A fresh, unused current authenticator code is required for this decision."
        )

    db.session.info["identity_correction_fresh_totp"] = {
        "actor_id": int(actor.id),
        "case_id": str(case_id),
    }


def _notify_identity_correction(profile, notification_type, title, message, case_id):
    """Notify the established account through the central delivery policy."""
    try:
        if not profile or not profile.user:
            return
        from app.notifications.services import NotificationService
        NotificationService.send(
            user_id=profile.user.id,
            notification_type="compliance_case_updated",
            title=title,
            message=message,
            data={
                "case_id": str(case_id),
                "workflow": "identity_correction",
                "event": str(notification_type),
            },
            channels=["in_app", "email"],
            link=url_for("profile.identity_corrections"),
            priority="high",
            module="identity",
            idempotency_key=f"identity-correction:{case_id}:{notification_type}",
        )
    except Exception:
        current_app.logger.warning(
            "Identity correction customer notification failed for case %s",
            case_id,
            exc_info=True,
        )


def _identity_correction_uploads(target_user, uploader):
    """Store evidence through the existing scanned KYC media pipeline."""
    from app.media.service import MediaService

    evidence = []
    files = [
        item for item in request.files.getlist("evidence_files")
        if getattr(item, "filename", "")
    ]
    if len(files) > 5:
        raise ValueError("You may attach up to five supporting documents.")

    for uploaded in files:
        result = MediaService.upload_photo(
            file=uploaded,
            module="kyc",
            entity_id=str(target_user.public_id),
            uploader_user_id=int(uploader.id),
            caption="Identity correction supporting evidence",
            process_async=False,
        )
        media_id = result.get("media_id")
        if not media_id:
            raise ValueError("A supporting document could not be stored securely.")
        evidence.append({
            "media_id": str(media_id),
            "filename": (getattr(uploaded, "filename", "") or "document")[:255],
            "content_type": getattr(uploaded, "content_type", None),
            "size": getattr(uploaded, "content_length", None),
        })
    return evidence


def _log_identity_correction(action, case_id, actor, details):
    try:
        from app.audit.forensic_audit import ForensicAuditService
        ForensicAuditService.log_attempt(
            entity_type="identity_correction_case",
            entity_id=str(case_id),
            action=action,
            user_id=int(actor.id),
            details=details,
            ip_address=request.remote_addr,
            user_agent=request.user_agent.string if request.user_agent else None,
        )
    except Exception:
        current_app.logger.warning(
            "Identity correction forensic event could not be emitted for case %s",
            case_id,
            exc_info=True,
        )


def _identity_correction_form_values():
    from app.profile.services.identity_correction_service import CORRECTABLE_IDENTITY_FIELDS

    selected = request.form.getlist("fields")
    proposed = {}
    for field_name in selected:
        if field_name not in CORRECTABLE_IDENTITY_FIELDS:
            raise ValueError("The form included an unsupported identity field.")
        proposed[field_name] = request.form.get(f"new_{field_name}", "")
    return proposed


@profile_bp.route("/profile/identity-corrections", methods=["GET", "POST"], endpoint="identity_corrections")
@login_required
@require_fresh_user
@limiter.limit("5 per hour", methods=["POST"])
def identity_corrections():
    """Customer entry point for requesting corrections to locked identity data."""
    from app.profile.services.identity_correction_service import (
        IdentityCorrectionService,
        FIELD_LABELS,
    )

    actor = getattr(g, "fresh_user", current_user)
    profile = get_profile_by_user(actor)
    status = getattr(profile, "verification_status", "pending") if profile else "pending"
    status = getattr(status, "value", status)

    if not profile or status != "verified":
        flash(
            "Identity correction requests are available for verified profiles. "
            "You can edit unverified profile information directly.",
            "info",
        )
        return redirect(url_for("profile.edit_profile"))

    if request.method == "POST":
        try:
            proposed = _identity_correction_form_values()
            evidence = _identity_correction_uploads(actor, actor)
            external_reference = (
                request.form.get("existing_evidence_reference") or ""
            ).strip()
            case_id = IdentityCorrectionService.create_case(
                profile=profile,
                actor=actor,
                proposed_values=proposed,
                reason=request.form.get("reason", ""),
                source="customer",
                evidence=evidence,
                external_evidence_reference=external_reference,
            )
            _log_identity_correction(
                "customer_submitted",
                case_id,
                actor,
                {"fields": sorted(proposed), "evidence_count": len(evidence)},
            )
            _notify_identity_correction(
                profile,
                "identity_correction_submitted",
                "Identity correction request received",
                "Your request to correct personal details has been received and is awaiting review. Your current verified information remains unchanged.",
                case_id,
            )
            flash("Your identity correction request has been submitted for review.", "success")
            return redirect(url_for("profile.identity_corrections"))
        except (ValueError, PermissionError) as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Identity correction submission failed")
            flash("The correction request could not be submitted. Please try again.", "danger")

    rows = IdentityCorrectionService.rows_for_profile(profile)
    grouped = {}
    for row in rows:
        case_id = next(
            (
                str(entry.get("case_id"))
                for entry in (row.audit_trail or [])
                if isinstance(entry, dict) and entry.get("case_id")
            ),
            None,
        )
        if case_id:
            grouped.setdefault(case_id, []).append(row)
    cases = [
        IdentityCorrectionService.case_view(case_rows)
        for case_rows in grouped.values()
    ]
    cases.sort(
        key=lambda item: item["rows"][0].created_at or datetime.min,
        reverse=True,
    )
    return render_template(
        "profile/identity_corrections.html",
        profile=profile,
        cases=cases,
        field_labels=FIELD_LABELS,
        gender_options=__import__("app.utils.enums", fromlist=["Gender"]).Gender.values(),
    )


@profile_bp.route(
    "/profile/identity-corrections/<string:case_id>/respond",
    methods=["POST"],
    endpoint="identity_correction_respond",
)
@login_required
@require_fresh_user
@limiter.limit("5 per hour")
def identity_correction_respond(case_id):
    """Let the affected customer answer a clarification request."""
    from app.profile.services.identity_correction_service import (
        IdentityCorrectionService,
        CORRECTABLE_IDENTITY_FIELDS,
    )

    actor = getattr(g, "fresh_user", current_user)
    profile = get_profile_by_user(actor)
    if not profile:
        abort(404)
    rows = IdentityCorrectionService.get_case(profile, case_id)
    if not rows or any(row.status != "clarification" for row in rows):
        abort(404)

    try:
        updated_values = {}
        for row in rows:
            field_name = row.field_name
            submitted = request.form.get(f"new_{field_name}")
            if submitted is not None and submitted.strip():
                if field_name not in CORRECTABLE_IDENTITY_FIELDS:
                    raise ValueError("This case contains an unsupported field.")
                updated_values[field_name] = submitted

        evidence = _identity_correction_uploads(actor, actor)
        IdentityCorrectionService.respond_to_clarification(
            profile=profile,
            case_id=case_id,
            actor=actor,
            message=request.form.get("response_message", ""),
            updated_values=updated_values,
            evidence=evidence,
            external_evidence_reference=(
                request.form.get("existing_evidence_reference") or ""
            ).strip(),
        )
        _log_identity_correction(
            "customer_clarification_response",
            case_id,
            actor,
            {"updated_fields": sorted(updated_values), "evidence_count": len(evidence)},
        )
        flash("Your clarification has been sent to the review team.", "success")
    except (ValueError, PermissionError) as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Identity correction response failed")
        flash("Your response could not be submitted. Please try again.", "danger")
    return redirect(url_for("profile.identity_corrections"))


@profile_bp.route("/admin/identity-corrections", methods=["GET", "POST"], endpoint="staff_identity_corrections")
@login_required
@require_fresh_user
@limiter.limit("10 per hour", methods=["POST"])
def staff_identity_corrections():
    """Staff case queue; admins may initiate, only Compliance/Super Admin may review."""
    from app.identity.models.user import User
    from app.profile.services.identity_correction_service import (
        IdentityCorrectionService,
        FIELD_LABELS,
    )

    actor = getattr(g, "fresh_user", current_user)
    roles = _identity_correction_roles(actor)
    if not roles & {"admin", "super_admin", "compliance_officer"}:
        abort(403)

    if request.method == "POST":
        try:
            target_public_id = (request.form.get("target_public_id") or "").strip()
            target = User.query.filter_by(public_id=target_public_id).first()
            if not target or getattr(target, "is_deleted", False):
                raise ValueError("The selected user account could not be found.")
            target_profile = get_profile_by_user(target)
            if not target_profile:
                raise ValueError(
                    "This account has no canonical profile yet. Complete its normal identity onboarding first."
                )
            target_status = getattr(target_profile, "verification_status", "pending")
            target_status = getattr(target_status, "value", target_status)
            if target_status != "verified":
                raise ValueError(
                    "This workflow is for verified identity corrections. "
                    "Use the normal profile/KYC completion process for unverified accounts."
                )

            proposed = _identity_correction_form_values()
            evidence = _identity_correction_uploads(target, actor)
            external_reference = (
                request.form.get("existing_evidence_reference") or ""
            ).strip()
            source = (
                "super_admin" if "super_admin" in roles
                else "compliance" if "compliance_officer" in roles
                else "system_admin"
            )
            case_id = IdentityCorrectionService.create_case(
                profile=target_profile,
                actor=actor,
                proposed_values=proposed,
                reason=request.form.get("reason", ""),
                source=source,
                evidence=evidence,
                external_evidence_reference=external_reference,
            )
            _log_identity_correction(
                "staff_initiated",
                case_id,
                actor,
                {
                    "target_public_id": target.public_id,
                    "fields": sorted(proposed),
                    "evidence_count": len(evidence),
                },
            )
            _notify_identity_correction(
                target_profile,
                "identity_correction_submitted",
                "Identity correction case opened",
                "An authorized team member has opened an identity correction case for your account. Please review your account for any requested information.",
                case_id,
            )
            flash(f"Identity correction case {case_id} opened for independent review.", "success")
            return redirect(url_for("profile.staff_identity_corrections"))
        except (ValueError, PermissionError) as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Staff identity correction initiation failed")
            flash("The correction case could not be opened.", "danger")

    cases = IdentityCorrectionService.open_cases()
    prefill_target_public_id = (request.args.get("user_public_id") or "").strip()
    if not _identity_correction_can_review(actor):
        # Ordinary System Admins can see only cases they personally initiated;
        # they cannot browse other customers' identity records or evidence.
        cases = [
            case for case in cases
            if int(case["rows"][0].requested_by_user_id) == int(actor.id)
        ]
    return render_template(
        "admin/identity_corrections.html",
        cases=cases,
        field_labels=FIELD_LABELS,
        can_review=_identity_correction_can_review(actor),
        prefill_target_public_id=prefill_target_public_id,
        gender_options=__import__("app.utils.enums", fromlist=["Gender"]).Gender.values(),
        id_type_options=__import__("app.utils.enums", fromlist=["IDType"]).IDType.values(),
    )


@profile_bp.route(
    "/admin/identity-corrections/<string:case_id>/action",
    methods=["POST"],
    endpoint="staff_identity_correction_action",
)
@login_required
@require_fresh_user
@limiter.limit("5 per minute")
def staff_identity_correction_action(case_id):
    """Review, clarify, reject, approve, or invoke a privileged audited override."""
    from app.profile.services.identity_correction_service import IdentityCorrectionService

    actor = getattr(g, "fresh_user", current_user)
    if not _identity_correction_can_review(actor):
        abort(403)

    cases = IdentityCorrectionService.open_cases()
    case = next((item for item in cases if item["case_id"] == case_id), None)
    if not case:
        abort(404)

    rows = case["rows"]
    action = (request.form.get("action") or "").strip().lower()
    reason = (request.form.get("reason") or "").strip()
    try:
        if action == "clarify":
            IdentityCorrectionService.request_clarification(
                rows,
                actor=actor,
                message=reason,
            )
            _log_identity_correction("clarification_requested", case_id, actor, {})
            _notify_identity_correction(
                case["profile"],
                "identity_correction_clarification",
                "More information is required",
                "The review team needs clarification or additional evidence for your identity correction request.",
                case_id,
            )
            flash("Clarification requested from the account holder.", "success")
        elif action == "reject":
            IdentityCorrectionService.reject_case(
                rows,
                actor=actor,
                reason=reason,
            )
            _log_identity_correction(
                "rejected",
                case_id,
                actor,
                {"reason": reason},
            )
            _notify_identity_correction(
                case["profile"],
                "identity_correction_rejected",
                "Identity correction request declined",
                "Your identity correction request was not approved. Sign in to review the case outcome and any explanation provided by the review team.",
                case_id,
            )
            flash("The identity correction request was rejected.", "success")
        elif action in {"approve", "override"}:
            if action == "override" and request.form.get("confirm_override") != "yes":
                raise ValueError("Confirm the privileged override before applying it.")
            _identity_correction_require_step_up(actor, case_id)
            profile = IdentityCorrectionService.apply_case(
                rows,
                actor=actor,
                approval_reason=reason,
                privileged_override=(action == "override"),
            )
            old_values = {row.field_name: row.old_value for row in rows}
            new_values = {row.field_name: row.requested_value for row in rows}
            try:
                from app.audit.comprehensive_audit import AuditService
                AuditService.data_change(
                    entity_type="user_profile",
                    entity_id=profile.user_id,
                    operation="identity_correction",
                    old_value=old_values,
                    new_value=new_values,
                    changed_by=actor.id,
                    ip_address=request.remote_addr,
                    user_agent=request.user_agent.string if request.user_agent else None,
                    extra_data={
                        "case_id": case_id,
                        "approval_reason": reason,
                        "privileged_override": action == "override",
                        "verification_status_preserved": profile.verification_status,
                    },
                )
            except Exception:
                current_app.logger.warning(
                    "Secondary identity correction audit entry failed for %s",
                    case_id,
                    exc_info=True,
                )
            _log_identity_correction(
                "privileged_override_applied" if action == "override" else "approved_and_applied",
                case_id,
                actor,
                {
                    "fields": sorted(new_values),
                    "privileged_override": action == "override",
                },
            )
            _notify_identity_correction(
                profile,
                "identity_correction_applied",
                "Identity details corrected",
                "Your identity correction has been applied following review. Your profile remains protected.",
                case_id,
            )
            flash("The approved identity correction has been applied and the profile remains protected.", "success")
        else:
            raise ValueError("Select a valid case action.")
    except (ValueError, PermissionError) as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Identity correction review failed for case %s", case_id)
        flash("The case action could not be completed.", "danger")

    return redirect(url_for("profile.staff_identity_corrections"))



@profile_bp.route(
    "/admin/identity-corrections/<string:case_id>/evidence/<string:media_id>",
    methods=["GET"],
    endpoint="staff_identity_correction_evidence",
)
@login_required
@require_fresh_user
def staff_identity_correction_evidence(case_id, media_id):
    """Serve correction evidence only to an authorized reviewer for that case."""
    from app.profile.services.identity_correction_service import (
        IdentityCorrectionService,
        _canonical_kyc_storage_key,
    )
    from app.media.models import Media
    from app.media.storage import get_storage_backend_for_media

    actor = getattr(g, "fresh_user", current_user)
    if not _identity_correction_can_review(actor):
        abort(403)

    case = IdentityCorrectionService.case_for_review(case_id)
    if not case or not case.get("target_user"):
        abort(404)

    permitted_ids = {
        str(item.get("media_id"))
        for item in case.get("evidence") or []
        if item.get("media_id")
    }
    if str(media_id) not in permitted_ids:
        abort(404)

    media = Media.query.filter_by(
        public_id=media_id,
        module="kyc",
        entity_id=str(case["target_user"].public_id),
        is_deleted=False,
    ).first_or_404()
    storage_key = _canonical_kyc_storage_key(
        media, case["target_user"].public_id
    )
    media_status = str(getattr(media, "status", "") or "").lower()
    if (
        not storage_key
        or getattr(media, "is_public", True) is not False
        or media_status not in {"pending", "processing", "ready"}
    ):
        abort(404)

    _log_identity_correction(
        "evidence_access_authorized",
        case_id,
        actor,
        {
            "media_id": media.public_id,
            "target_public_id": case["target_user"].public_id,
        },
    )

    backend = get_storage_backend_for_media(media)
    if getattr(media, "storage_backend", None) == "local":
        try:
            response = send_file(
                backend.get_raw(storage_key),
                mimetype=media.mime_type or "application/octet-stream",
                as_attachment=True,
                download_name=media.original_filename or "identity-evidence",
                max_age=0,
            )
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Cache-Control"] = "private, no-store"
            return response
        except FileNotFoundError:
            abort(404)

    # Production object storage is private. Issue a short-lived signed URL
    # only after checking staff role, case membership and target ownership.
    return redirect(backend.get_url(storage_key, expires_in=300))
