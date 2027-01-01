# app/identity/routes.py
"""
Organization routes - comprehensive organization management
"""
from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify, current_app, abort
from flask_login import login_required, current_user
from app.extensions import db
from app.identity.models.organisation import Organisation
from app.identity.models.organisation_member import OrganisationMember
from app.identity.models.organization_types import OrganizationType, OrganizationCapabilities
from app.identity.services.organization_registration import OrganizationRegistrationService
from app.identity.services.organization_permissions import OrganizationPermissionService
from app.forms.organization_forms import (
    OrganizationRegistrationForm, OrganizationSettingsForm, 
    OrganizationMemberForm, OrganizationDocumentForm, OrganizationWalletForm
)

# Create the organization blueprint
org_bp = Blueprint('org', __name__, url_prefix='/org')


def _get_organisation_by_public_id(org_id):
    """Resolve an organisation from its public URL identifier.

    Accepts the human-readable ``slug`` (browser canonical) and the stable
    ``org_id`` UUID (legacy compatibility boundary — still supported as an
    input so existing bookmarks/links keep working). Returns the
    organisation or aborts with 404.
    """
    key = str(org_id)
    org = Organisation.query.filter_by(
        org_id=key,
        is_deleted=False,
    ).first()
    if not org:
        org = Organisation.query.filter_by(
            slug=key,
            is_deleted=False,
        ).first()
    if not org:
        abort(404)
    return org


def _canonical_slug_redirect(org, **extra):
    """Return a 301 redirect to the slug-based URL for the current request.

    Only used on safe (GET) page routes when a legacy ``org_id`` UUID was used:
    the browser must settle on the canonical slug URL so the internal public
    UUID is never a navigational destination. Query args are preserved.
    """
    args = dict(request.view_args or {})
    args['org_id'] = org.slug
    args.update(extra)
    return redirect(url_for(request.endpoint, **args), code=301)


def _canonical_if_legacy(org, org_id):
    """Return a 301 slug redirect when a legacy ``org_id`` UUID was used on a
    safe GET page route; otherwise return None (POST flows process normally)."""
    if (
        request.method == 'GET'
        and getattr(org, 'slug', None)
        and str(org_id) != org.slug
    ):
        return _canonical_slug_redirect(org)
    return None


# Canonical organisation-role vocabulary. Only these nine names are
# assignable through the org administration flows. Legacy enum names
# (staff_member, agent, viewer, ...) are rejected at the route boundary.
CANONICAL_ORG_ROLES = (
    'org_owner',
    'org_admin',
    'finance_manager',
    'transport_manager',
    'hr_manager',
    'dispatcher',
    'project_manager',
    'org_member',
    'org_guest',
)


def _get_active_member(org, user):
    """Return the user's active, non-deleted membership in ``org`` (or None)."""
    if user is None or not getattr(user, 'is_authenticated', False):
        return None
    return OrganisationMember.query.filter_by(
        user_id=user.id,
        organisation_id=org.id,
        is_active=True,
        is_deleted=False,
    ).first()


def _has_canonical_role(member, role_name: str) -> bool:
    """True if ``member`` holds the named canonical org role."""
    if not member:
        return False
    return any(
        our.role and our.role.name == role_name
        for our in member.roles
    )


def _ensure_roles_provisioned(org) -> None:
    """Provision the organisation's canonical OrgRole instances if missing.

    Uses ``commit=False`` so nothing is written until the caller's outer
    transaction commits.
    """
    from app.identity.services.organisation_role_provisioning import (
        provision_organisation_roles,
    )

    provision_organisation_roles(org, commit=False)


def _assignable_role_choices(org, actor) -> list[tuple[str, str]]:
    """Canonical role choices the actor may assign.

    Only the nine canonical org roles are assignable. ``org_owner`` is an
    elevated assignment: only a member holding ``org_owner`` may grant it
    (no self-escalation, no grant above the actor's authority).
    """
    _ensure_roles_provisioned(org)
    if actor and _has_canonical_role(actor, 'org_owner'):
        names = list(CANONICAL_ORG_ROLES)
    else:
        names = [name for name in CANONICAL_ORG_ROLES if name != 'org_owner']
    return [(name, name.replace('_', ' ').title()) for name in names]


def _require_org_permission(org, user, permission: str):
    """Return the active membership if the user holds ``permission`` in org."""
    member = _get_active_member(org, user)
    if not member or not member.has_permission(permission):
        return None
    return member


def _get_sidebar_context(org, user):
    """Get common context variables for org sidebar navigation."""
    member = _get_active_member(org, user)
    if not member:
        return {
            'stats': {
                'total_members': 0,
                'active_modules': [],
                'can_create_events': False,
                'can_manage_accommodation': False,
                'can_manage_transport': False,
                'can_manage_tourism': False,
                'can_process_payments': False,
                'requires_license': False,
                'requires_insurance': False,
            },
            'accessible_modules': [],
            'provider_capabilities': {},
            'organisation_role_label': 'Member',
            'org_type': OrganizationType.CORPORATE,
            'org_type_value': 'corporate',
            'dual_caps': OrganizationCapabilities(),
        }
    
    user_permissions = OrganizationPermissionService.get_user_permissions(user, org)
    accessible_modules = OrganizationPermissionService.get_accessible_modules(user, org)
    organisation_role = OrganizationPermissionService.get_user_role(user, org)
    role_value = getattr(organisation_role, 'value', organisation_role) or 'member'
    
    from app.identity.services.provider_participation_service import (
        list_organisation_intentions,
        participation_to_dict,
    )
    provider_capabilities = {
        item["capability_code"]: item
        for item in (
            participation_to_dict(row)
            for row in list_organisation_intentions(org.id)
        )
    }
    
    business_category = org.get_effective_org_type().value
    if role_value == 'org_manager' and str(business_category).lower() in {
        'hotel', 'accommodation_provider', 'hostel', 'vacation_rental'
    }:
        organisation_role_label = 'Hotel Manager'
    else:
        organisation_role_label = str(role_value).replace('_', ' ').title()
    
    stats = {
        'total_members': OrganisationMember.query.filter_by(
            organisation_id=org.id,
            is_deleted=False,
            is_active=True
        ).count(),
        'active_modules': org.get_active_modules(),
        'can_create_events': org.can_create_events(),
        'can_manage_accommodation': org.can_manage_accommodation(),
        'can_manage_transport': org.can_manage_transport(),
        'can_manage_tourism': org.can_manage_tourism(),
        'can_process_payments': org.can_process_payments(),
        'requires_license': org.requires_license(),
        'requires_insurance': org.requires_insurance(),
    }
    
    from app.identity.models.organization_types import get_dual_organization_capabilities
    org_type_enum = org.get_effective_org_type()
    org_type_value = org_type_enum.value if hasattr(org_type_enum, 'value') else str(org_type_enum)
    dual_caps = get_dual_organization_capabilities(org.get_effective_org_type())
    
    return {
        'stats': stats,
        'accessible_modules': accessible_modules,
        'provider_capabilities': provider_capabilities,
        'organisation_role_label': organisation_role_label,
        'org_type': org.get_effective_org_type(),
        'org_type_value': org_type_value,
        'dual_caps': dual_caps,
    }


@org_bp.route('/')
@login_required
def dashboard():
    """Organization dashboard - redirects to identity organization views"""
    # Get user's organizations
    memberships = OrganisationMember.query.filter_by(
        user_id=current_user.id,
        is_deleted=False,
        is_active=True
    ).all()
    
    if not memberships:
        flash('You are not a member of any organization.', 'info')
        return redirect(url_for('org.register'))
    
    # If only one organization, go directly to its dashboard
    if len(memberships) == 1:
        return redirect(url_for('org.org_dashboard', org_id=memberships[0].organisation.slug))
    
    # Otherwise show organization selector
    owned_count = 0
    verified_count = 0
    for mship in memberships:
        role_names = {our.role.name for our in mship.roles if our.role and our.role.name}
        if 'org_owner' in role_names:
            owned_count += 1
        if getattr(mship.organisation, 'verification_status', None) == 'verified':
            verified_count += 1
    return render_template(
        'org/selector.html',
        memberships=memberships,
        owned_count=owned_count,
        verified_count=verified_count,
    )


@org_bp.route('/register', methods=['GET', 'POST'])
@login_required
def register():
    """Register a new organization"""
    form = OrganizationRegistrationForm()
    
    if form.validate_on_submit():
        # Prepare registration data
        data = {
            'legal_name': form.legal_name.data,
            'org_type': form.org_type.data,
            'country': form.country.data,
            'region': form.region.data,
            'contact_email': form.contact_email.data,
            'contact_phone': form.contact_phone.data,
            'headquarters_address': form.headquarters_address.data,
            'website': form.website.data,
            'registration_no': form.registration_no.data,
            'tax_id': form.tax_id.data,
            'vat_number': form.vat_number.data
        }
        
        # Get system-wide organization registration mode setting
        from app.admin.models import SystemConfiguration
        org_registration_config = SystemConfiguration.query.filter_by(
            key='org_registration_mode'
        ).first()
        registration_mode = (
            org_registration_config.value if org_registration_config else 'testing'
        )
        
        # Set default settings based on owner configuration
        default_settings = {
            'registration_mode': registration_mode,
            'kyc_enabled': registration_mode == 'standard'  # Enable KYC in standard mode
        }
        
        # Create organization
        org, errors = OrganizationRegistrationService.create_organization(data, current_user, default_settings)
        
        if org:
            flash(f'Organization "{org.legal_name}" registered successfully!', 'success')
            return redirect(url_for('org.org_dashboard', org_id=org.slug))
        else:
            for error in errors:
                flash(error, 'danger')
    
    return render_template('org/register.html', form=form)


@org_bp.route('/<org_id>/dashboard')
@login_required
def org_dashboard(org_id):
    """Organization-specific dashboard"""
    org = _get_organisation_by_public_id(org_id)
    legacy_redirect = _canonical_if_legacy(org, org_id)
    if legacy_redirect:
        return legacy_redirect

    # Verify membership
    if not OrganizationPermissionService.is_member(current_user, org):
        flash('You are not a member of this organization.', 'danger')
        return redirect(url_for('org.dashboard'))

    member = OrganisationMember.query.filter_by(
        user_id=current_user.id,
        organisation_id=org.id,
        is_deleted=False
    ).first()

    # Get organization statistics
    stats = {
        'total_members': OrganisationMember.query.filter_by(
            organisation_id=org.id,
            is_deleted=False,
            is_active=True
        ).count(),
        'active_modules': org.get_active_modules(),
        'can_create_events': org.can_create_events(),
        'can_manage_accommodation': org.can_manage_accommodation(),
        'can_manage_transport': org.can_manage_transport(),
        'can_manage_tourism': org.can_manage_tourism(),
        'can_process_payments': org.can_process_payments(),
        'requires_license': org.requires_license(),
        'requires_insurance': org.requires_insurance()
    }
    
    # Get user permissions
    user_permissions = OrganizationPermissionService.get_user_permissions(current_user, org)
    accessible_modules = OrganizationPermissionService.get_accessible_modules(current_user, org)
    organisation_role = OrganizationPermissionService.get_user_role(current_user, org)
    role_value = getattr(organisation_role, 'value', organisation_role) or 'member'
    # Bind the verified organization route to its exact live workspace for
    # this request. Supplying the resolved role avoids guessing when the user
    # has more than one role assignment in the same organization.
    from app.auth.context import (
        ContextType,
        get_active_context,
        resolve_request_context,
    )
    if getattr(org, "org_id", None):
        active_context = get_active_context(current_user)
        already_in_target_organisation = (
            active_context.type is ContextType.ORGANISATION
            and active_context.public_id == str(org.org_id)
        )
        if not already_in_target_organisation:
            resolve_request_context(
                current_user,
                ContextType.ORGANISATION,
                public_id=str(org.org_id),
                role=str(role_value),
            )
    organisation_role_label = str(role_value).replace('_', ' ').title()
    # Canonical classification via the single chokepoint (organisation_type_code
    # → business_category fallback → CORPORATE default).
    business_category = org.get_effective_org_type().value
    if role_value == 'org_manager' and str(business_category).lower() in {
        'hotel', 'accommodation_provider', 'hostel', 'vacation_rental'
    }:
        organisation_role_label = 'Hotel Manager'
    
    # Provider capability state — canonical source (ProviderParticipation).
    # Presentation-only: base platform (consumer) access is NEVER PP-gated, so
    # the dashboard derives ONLY the provider-service presentation from this.
    from app.identity.services.provider_participation_service import (
        list_organisation_intentions,
        participation_to_dict,
    )
    provider_capabilities = {
        item["capability_code"]: item
        for item in (
            participation_to_dict(row)
            for row in list_organisation_intentions(org.id)
        )
    }

    # Compute activated capabilities for dashboard context
    activated_capabilities = {
        code: caps for code, caps in provider_capabilities.items()
        if caps.get('status') == 'activated'
    }

    # Get org type enum value for context
    org_type_enum = org.get_effective_org_type()
    org_type_value = org_type_enum.value if hasattr(org_type_enum, 'value') else str(org_type_enum)

    # Get dual capabilities for type-aware UI
    from app.identity.models.organization_types import get_dual_organization_capabilities
    dual_caps = get_dual_organization_capabilities(org.get_effective_org_type())

    return render_template('org/dashboard.html',
                         org=org, member=member, stats=stats,
                         user_permissions=user_permissions,
                         accessible_modules=accessible_modules,
                         organisation_role_label=organisation_role_label,
                         provider_capabilities=provider_capabilities,
                         activated_capabilities=activated_capabilities,
                         org_type=org_type_enum,
                         org_type_value=org_type_value,
                         dual_caps=dual_caps)


def _can_view_all_org_kyb() -> bool:
    u = current_user
    if getattr(u, "is_app_owner", lambda: False)():
        return True
    roles = getattr(u, "role_names", []) or []
    return any(r in roles for r in ("super_admin", "admin", "compliance", "compliance_officer"))


def _can_admin_org() -> bool:
    """Admin gate for the org-side approve/reject ceremonies."""
    return _can_view_all_org_kyb()


def _admin_resolve_org(org_id):
    """Resolve an organisation for admin ceremonies.

    Accepts the public ``org_id``/``slug`` (public navigation) and, for the
    moderation queue which still passes the internal integer id, the internal
    ``id`` (admin-only path — internal ids are never exposed to the user).
    """
    key = str(org_id)
    org = Organisation.query.filter_by(org_id=key, is_deleted=False).first()
    if org is None:
        org = Organisation.query.filter_by(slug=key, is_deleted=False).first()
    if org is None and key.isdigit():
        org = db.session.get(Organisation, int(key))
        if org is not None and org.is_deleted:
            org = None
    if org is None:
        abort(404)
    return org


@org_bp.route('/<org_id>/approve', methods=['POST'])
@login_required
def approve_organisation(org_id):
    """Approve an organisation (org-side canonical moderation ceremony)."""
    if not _can_admin_org():
        flash('You do not have permission to approve organisations.', 'danger')
        return redirect(url_for('org.dashboard'))
    org = _admin_resolve_org(org_id)
    from app.identity.services.organisation_kyb_service import OrganisationKYBService
    notes = (request.form.get('notes') or '').strip()
    OrganisationKYBService.approve_organisation(org, current_user.id, notes=notes or None)
    flash(f'Organisation {org.slug} approved.', 'success')
    return redirect(url_for('org.org_dashboard', org_id=org.slug))


@org_bp.route('/<org_id>/reject', methods=['POST'])
@login_required
def reject_organisation(org_id):
    """Reject an organisation (org-side canonical moderation ceremony)."""
    if not _can_admin_org():
        flash('You do not have permission to reject organisations.', 'danger')
        return redirect(url_for('org.dashboard'))
    org = _admin_resolve_org(org_id)
    from app.identity.services.organisation_kyb_service import OrganisationKYBService
    reason = (request.form.get('reason') or request.form.get('rejection_reason') or '').strip()
    OrganisationKYBService.reject_organisation(
        org, current_user.id, reason=reason or 'Rejected by administrator.'
    )
    flash(f'Organisation {org.slug} rejected.', 'warning')
    return redirect(url_for('org.org_dashboard', org_id=org.slug))


@org_bp.route('/<org_id>/kyb')
@login_required
def org_kyb(org_id):
    """Organisation KYB dashboard: per-org step status + (for owners/compliance)
    an overview of KYB status across all registered organisations."""
    org = _get_organisation_by_public_id(org_id)
    legacy_redirect = _canonical_if_legacy(org, org_id)
    if legacy_redirect:
        return legacy_redirect

    can_all = _can_view_all_org_kyb()
    if not can_all and not OrganizationPermissionService.is_member(current_user, org):
        flash('You are not a member of this organization.', 'danger')
        return redirect(url_for('org.dashboard'))

    from app.identity.services.organisation_kyb_service import OrganisationKYBService
    status = OrganisationKYBService.compute_status(org)
    all_summaries = OrganisationKYBService.get_all_summaries() if can_all else None

    sidebar_ctx = _get_sidebar_context(org, current_user)

    return render_template(
        'org/kyb.html',
        org=org,
        status=status,
        all_summaries=all_summaries,
        can_view_all=can_all,
        stats=sidebar_ctx['stats'],
        accessible_modules=sidebar_ctx['accessible_modules'],
        provider_capabilities=sidebar_ctx['provider_capabilities'],
        organisation_role_label=sidebar_ctx['organisation_role_label'],
        org_type=sidebar_ctx['org_type'],
        org_type_value=sidebar_ctx['org_type_value'],
        dual_caps=sidebar_ctx['dual_caps'],
    )


@org_bp.route('/<org_id>/members', methods=['GET', 'POST'])
@login_required
def members(org_id):
    """View and manage organization members (canonical org RBAC).

    Read gate:   ``org.members.view``       (view the member list)
    Write gate:  ``org.members.manage``     (POST — add a member)
    Role admin:  ``org.members.manage_roles`` (change/remove routes)
    """
    org = _get_organisation_by_public_id(org_id)
    legacy_redirect = _canonical_if_legacy(org, org_id)
    if legacy_redirect:
        return legacy_redirect

    member = _require_org_permission(org, current_user, 'org.members.view')
    if not member:
        flash('You do not have permission to view members.', 'danger')
        return redirect(url_for('org.org_dashboard', org_id=org.slug))

    can_manage = bool(member.has_permission('org.members.manage'))
    can_manage_roles = bool(member.has_permission('org.members.manage_roles'))

    assignable = _assignable_role_choices(org, member)
    form = OrganizationMemberForm(role_choices=assignable)

    if form.validate_on_submit():
        if not can_manage:
            flash('You do not have permission to add members.', 'danger')
            return redirect(url_for('org.members', org_id=org.slug))

        try:
            from app.identity.models.user import User

            email = (form.user_email.data or '').strip().lower()
            user = User.query.filter_by(email=email).first()
            if not user:
                flash('User with this email not found.', 'danger')
                return redirect(url_for('org.members', org_id=org.slug))

            if not bool(getattr(user, 'is_active', False)):
                flash('This user account is not active and cannot join an organisation.', 'danger')
                return redirect(url_for('org.members', org_id=org.slug))

            verified = bool(getattr(user, 'email_verified', False)) or bool(
                getattr(user, 'is_verified', False)
            )
            if not verified:
                flash('User must first verify their email or identity before joining an organisation.', 'danger')
                return redirect(url_for('org.members', org_id=org.slug))

            existing = OrganisationMember.query.filter_by(
                user_id=user.id,
                organisation_id=org.id,
                is_deleted=False,
            ).first()
            if existing:
                flash('User is already a member of this organization.', 'warning')
                return redirect(url_for('org.members', org_id=org.slug))

            # Only canonical, actor-assignable role names are accepted.
            assignable_names = {name for name, _label in assignable}
            role_name = form.role.data
            if role_name not in assignable_names:
                flash('That role cannot be assigned by you.', 'danger')
                return redirect(url_for('org.members', org_id=org.slug))

            _ensure_roles_provisioned(org)
            OrganizationRegistrationService.add_org_member(
                org,
                user,
                role_name,
                assigned_by=current_user.id,
            )
            db.session.commit()
            flash(
                f'User {user.email} added to organization with role '
                f'{role_name.replace("_", " ").title()}',
                'success',
            )
            return redirect(url_for('org.members', org_id=org.slug))

        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Error adding member: {e}", exc_info=True)
            flash('An error occurred while adding the member.', 'danger')

    hierarchy = OrganizationPermissionService.get_organization_hierarchy(org)
    sidebar_ctx = _get_sidebar_context(org, current_user)

    return render_template(
        'org/members.html',
        org=org,
        member=member,
        form=form,
        hierarchy=hierarchy,
        can_manage_members=can_manage,
        can_manage_roles=can_manage_roles,
        assignable_roles=assignable,
        stats=sidebar_ctx['stats'],
        accessible_modules=sidebar_ctx['accessible_modules'],
        provider_capabilities=sidebar_ctx['provider_capabilities'],
        organisation_role_label=sidebar_ctx['organisation_role_label'],
        org_type=sidebar_ctx['org_type'],
        org_type_value=sidebar_ctx['org_type_value'],
        dual_caps=sidebar_ctx['dual_caps'],
    )


@org_bp.route('/<org_id>/members/<user_public_id>/role', methods=['POST'])
@login_required
def change_member_role(org_id, user_public_id):
    """Change a member's role to a single canonical org role.

    Gate:       ``org.members.manage_roles`` (org_owner and org_admin).
    Protections:
        - the organisation owner can never be changed/removed
        - granting ``org_owner`` requires the actor to hold it
        - no self role-change (prevents self-escalation)
        - cross-organisation targets are unreachable (org-bound lookup)
    """
    org = _get_organisation_by_public_id(org_id)
    actor = _require_org_permission(org, current_user, 'org.members.manage_roles')
    if not actor:
        flash('You do not have permission to manage roles.', 'danger')
        return redirect(url_for('org.org_dashboard', org_id=org.slug))

    from app.identity.models.user import User

    target_user = User.query.filter_by(public_id=str(user_public_id)).first()
    if not target_user:
        abort(404)

    target = OrganisationMember.query.filter_by(
        user_id=target_user.id,
        organisation_id=org.id,
        is_active=True,
        is_deleted=False,
    ).first()
    if not target:
        abort(404)

    target_names = {
        our.role.name for our in target.roles if our.role and our.role.name
    }
    if 'org_owner' in target_names:
        flash('The organisation owner role cannot be changed.', 'danger')
        return redirect(url_for('org.members', org_id=org.slug))

    if target.user_id == current_user.id:
        flash('You cannot change your own role.', 'danger')
        return redirect(url_for('org.members', org_id=org.slug))

    new_role = (request.form.get('role') or '').strip()
    assignable_names = {
        name for name, _label in _assignable_role_choices(org, actor)
    }
    if new_role not in assignable_names:
        flash('That role cannot be assigned by you.', 'danger')
        return redirect(url_for('org.members', org_id=org.slug))

    from app.auth.roles import assign_org_role, revoke_org_role

    try:
        for name in target_names:
            revoke_org_role(
                target.user_id,
                org.id,
                name,
                revoked_by_id=current_user.id,
            )
        assign_org_role(
            target.user_id,
            org.id,
            new_role,
            assigned_by_id=current_user.id,
        )
        target.invalidate_permission_cache()
        db.session.commit()
        flash(
            f"Role of {target_user.email} changed to "
            f"{new_role.replace('_', ' ').title()}",
            'success',
        )
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error changing role: {e}", exc_info=True)
        flash('An error occurred while changing the role.', 'danger')

    return redirect(url_for('org.members', org_id=org.slug))


@org_bp.route('/<org_id>/members/<user_public_id>/remove', methods=['POST'])
@login_required
def remove_member(org_id, user_public_id):
    """Remove a member from the organisation (soft-delete lifecycle).

    Gate:       ``org.members.manage``; a non-owner may also leave the
                organisation themselves (self-leave).
    Protections:
        - the organisation owner can never be removed
        - role assignments and direct permission overrides are purged so
          the member cannot retain residual authority
        - cross-organisation targets are unreachable (org-bound lookup)
    """
    org = _get_organisation_by_public_id(org_id)
    actor = _get_active_member(org, current_user)

    from app.identity.models.user import User

    target_user = User.query.filter_by(public_id=str(user_public_id)).first()
    if not target_user:
        abort(404)

    target = OrganisationMember.query.filter_by(
        user_id=target_user.id,
        organisation_id=org.id,
        is_active=True,
        is_deleted=False,
    ).first()
    if not target:
        abort(404)

    can_manage = bool(actor and actor.has_permission('org.members.manage'))
    is_self = bool(actor and actor.user_id == target.user_id)
    if not (can_manage or is_self):
        flash('You do not have permission to remove members.', 'danger')
        return redirect(url_for('org.members', org_id=org.slug))

    target_names = {
        our.role.name for our in target.roles if our.role and our.role.name
    }
    if 'org_owner' in target_names:
        flash('The organisation owner cannot be removed.', 'danger')
        return redirect(url_for('org.members', org_id=org.slug))

    try:
        from app.identity.models.organisation_member import (
            OrgMemberPermission,
            OrgUserRole,
        )

        OrgUserRole.query.filter_by(
            organisation_member_id=target.id
        ).delete(synchronize_session=False)
        OrgMemberPermission.query.filter_by(
            member_id=target.id
        ).delete(synchronize_session=False)
        target.is_active = False
        target.soft_delete()
        target.invalidate_permission_cache()
        db.session.commit()
        flash(f'Member {target_user.email} removed from the organization.', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error removing member: {e}", exc_info=True)
        flash('An error occurred while removing the member.', 'danger')

    return redirect(url_for('org.members', org_id=org.slug))


@org_bp.route('/<org_id>/settings', methods=['GET', 'POST'])
@login_required
def settings(org_id):
    """Organization settings"""
    org = _get_organisation_by_public_id(org_id)
    legacy_redirect = _canonical_if_legacy(org, org_id)
    if legacy_redirect:
        return legacy_redirect

    # Verify permissions (canonical org.settings.manage — org_owner only)
    member = _require_org_permission(org, current_user, 'org.settings.manage')
    if not member:
        flash('You do not have permission to manage settings.', 'danger')
        return redirect(url_for('org.org_dashboard', org_id=org.slug))
    
    form = OrganizationSettingsForm(obj=org)
    
    if form.validate_on_submit():
        try:
            # Update organization details
            org.legal_name = form.legal_name.data
            org.contact_email = form.contact_email.data
            org.contact_phone = form.contact_phone.data
            org.headquarters_address = form.headquarters_address.data
            org.website = form.website.data

            # Classification repair — persists organisation_type_code ONLY.
            # The form validator has already validated the submitted code
            # against the canonical catalogue and derived the category
            # server-side; empty submission preserves the current state.
            type_code = (form.organisation_type_code.data or '').strip()
            if type_code:
                org.organisation_type_code = type_code

            # Update organization settings
            org.set_setting('business_description', form.business_description.data)
            org.set_setting('email_notifications', form.email_notifications.data)
            org.set_setting('sms_notifications', form.sms_notifications.data)
            org.set_setting('public_profile', form.public_profile.data)
            org.set_setting('allow_member_invites', form.allow_member_invites.data)
            
            db.session.commit()
            flash('Organization settings updated successfully.', 'success')
            return redirect(url_for('org.settings', org_id=org.slug))
            
        except Exception as e:
            current_app.logger.error(f"Error updating settings: {e}")
            flash('An error occurred while updating settings.', 'danger')
    
    # Populate form with current settings
    form.business_description.data = org.get_setting('business_description', '')
    form.email_notifications.data = org.get_setting('email_notifications', True)
    form.sms_notifications.data = org.get_setting('sms_notifications', False)
    form.public_profile.data = org.get_setting('public_profile', False)
    form.allow_member_invites.data = org.get_setting('allow_member_invites', True)

    from app.identity.services.organisation_classification_service import (
        category_groups,
        label_for,
    )
    
    sidebar_ctx = _get_sidebar_context(org, current_user)

    return render_template('org/settings.html', org=org, member=member, form=form,
                           classification_categories=category_groups(),
                           classification_label=label_for(org.organisation_type_code),
                           stats=sidebar_ctx['stats'],
                           accessible_modules=sidebar_ctx['accessible_modules'],
                           provider_capabilities=sidebar_ctx['provider_capabilities'],
                           organisation_role_label=sidebar_ctx['organisation_role_label'],
                           org_type=sidebar_ctx['org_type'],
                           org_type_value=sidebar_ctx['org_type_value'],
                           dual_caps=sidebar_ctx['dual_caps'],
                           )


@org_bp.route('/<org_id>/settings/kyc', methods=['POST'])
@login_required
def kyc_settings(org_id):
    """Save KYC settings for organization"""
    org = _get_organisation_by_public_id(org_id)
    # Verify permissions (canonical org.settings.manage)
    if not _require_org_permission(org, current_user, 'org.settings.manage'):
        return jsonify({'success': False, 'message': 'Access denied'}), 403

    try:
        import json
        data = json.loads(request.data)
        
        # Save KYC settings
        org.set_setting('kyc_enabled', data.get('kyc_enabled', False))
        org.set_setting('kyc_strict', data.get('kyc_strict', False))
        org.set_setting('kyc_auto_approve', data.get('kyc_auto_approve', True))
        org.set_setting('default_kyc_level', data.get('default_kyc_level', 0))
        org.set_setting('max_kyc_level', data.get('max_kyc_level', 3))
        org.set_setting('registration_mode', data.get('registration_mode', 'standard'))
        org.set_setting('kyc_require_identity', data.get('kyc_require_identity', True))
        org.set_setting('kyc_require_address', data.get('kyc_require_address', False))
        org.set_setting('kyc_require_business', data.get('kyc_require_business', False))
        org.set_setting('kyc_require_financial', data.get('kyc_require_financial', False))
        
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'KYC settings saved successfully'})
        
    except Exception as e:
        current_app.logger.error(f"Error saving KYC settings: {str(e)}")
        return jsonify({'success': False, 'message': 'Error saving settings'}), 500


@org_bp.route('/<org_id>/wallet', methods=['GET', 'POST'])
@login_required
def wallet(org_id):
    """Organization wallet management"""
    org = _get_organisation_by_public_id(org_id)
    legacy_redirect = _canonical_if_legacy(org, org_id)
    if legacy_redirect:
        return legacy_redirect

    # Verify permissions
    if not OrganizationPermissionService.can_manage_wallet(current_user, org):
        flash('You do not have permission to manage wallet.', 'danger')
        return redirect(url_for('org.org_dashboard', org_id=org.slug))
    
    # Get organization wallet
    from app.wallet.models.ledger import AccountModel, AccountOwnerType
    wallet = AccountModel.query.filter_by(
        organisation_id=org.id,
        owner_type=AccountOwnerType.ORGANISATION
    ).first()
    
    if not wallet:
        flash('Organization wallet not found.', 'warning')
        return redirect(url_for('org.org_dashboard', org_id=org.slug))
    
    # Get wallet balance
    try:
        from app.wallet.repositories.ledger_repository import LedgerRepository
        balance = LedgerRepository().get_balance(wallet.id, wallet.currency)
    except Exception:
        balance = 0
    
    form = OrganizationWalletForm()
    
    if form.validate_on_submit():
        try:
            # Update wallet settings
            wallet.currency = form.default_currency.data
            org.set_setting('auto_settlement', form.auto_settlement.data)
            org.set_setting('settlement_frequency', form.settlement_frequency.data)
            org.set_setting('require_approval_for_large_transactions', form.require_approval_for_large_transactions.data)
            org.set_setting('large_transaction_threshold', form.large_transaction_threshold.data)
            
            db.session.commit()
            flash('Wallet settings updated successfully.', 'success')
            return redirect(url_for('org.wallet', org_id=org.slug))
            
        except Exception as e:
            current_app.logger.error(f"Error updating wallet settings: {e}")
            flash('An error occurred while updating wallet settings.', 'danger')
    
    # Populate form with current settings
    form.default_currency.data = wallet.currency
    form.auto_settlement.data = org.get_setting('auto_settlement', False)
    form.settlement_frequency.data = org.get_setting('settlement_frequency', 'monthly')
    form.require_approval_for_large_transactions.data = org.get_setting('require_approval_for_large_transactions', False)
    form.large_transaction_threshold.data = org.get_setting('large_transaction_threshold', '')
    
    sidebar_ctx = _get_sidebar_context(org, current_user)

    return render_template('org/wallet.html', org=org, wallet=wallet, balance=balance, form=form,
                           stats=sidebar_ctx['stats'],
                           accessible_modules=sidebar_ctx['accessible_modules'],
                           provider_capabilities=sidebar_ctx['provider_capabilities'],
                           organisation_role_label=sidebar_ctx['organisation_role_label'],
                           org_type=sidebar_ctx['org_type'],
                           org_type_value=sidebar_ctx['org_type_value'],
                           dual_caps=sidebar_ctx['dual_caps'])


@org_bp.route('/<org_id>/settings/payment-gateways', methods=['GET'])
@login_required
def payment_gateways(org_id):
    """List and manage organization payment gateways"""
    org = _get_organisation_by_public_id(org_id)
    legacy_redirect = _canonical_if_legacy(org, org_id)
    if legacy_redirect:
        return legacy_redirect

    # Verify permissions (org.settings.manage)
    member = _require_org_permission(org, current_user, 'org.settings.manage')
    if not member:
        flash('You do not have permission to manage payment gateways.', 'danger')
        return redirect(url_for('org.settings', org_id=org.slug))

    # Get all configured gateways for this organisation
    gateways = OrganisationPaymentGateway.get_for_organisation(org.id)
    
    # Available providers for configuration
    available_providers = [p for p in PaymentGatewayProvider]

    return render_template('org/payment_gateways.html', 
                           org=org, 
                           member=member,
                           gateways=gateways,
                           available_providers=available_providers)


@org_bp.route('/<org_id>/settings/payment-gateways/<provider>', methods=['POST'])
@login_required
def payment_gateway_create(org_id, provider):
    """Create or update a payment gateway configuration"""
    org = _get_organisation_by_public_id(org_id)
    legacy_redirect = _canonical_if_legacy(org, org_id)
    if legacy_redirect:
        return legacy_redirect

    # Verify permissions
    member = _require_org_permission(org, current_user, 'org.settings.manage')
    if not member:
        return jsonify({'success': False, 'message': 'Access denied'}), 403

    try:
        from app.identity.models.org_payment_gateway import PaymentGatewayProvider, PaymentGatewayEnvironment
        
        provider_enum = PaymentGatewayProvider(provider)
        environment = PaymentGatewayEnvironment(request.form.get('environment', 'sandbox'))
        
        # Get form data based on provider
        config_data = {}
        for key in request.form:
            if key not in ['environment', 'csrf_token']:
                config_data[key] = request.form[key]
        
        # Handle JSON config fields
        if 'config_json' in request.form:
            import json
            try:
                config_data['config_json'] = json.loads(request.form['config_json'])
            except:
                config_data['config_json'] = {}
        
        gateway = OrganisationPaymentGateway.create_or_update(
            organisation_id=org.id,
            provider=provider_enum,
            environment=environment,
            display_name=request.form.get('display_name'),
            api_key=request.form.get('api_key'),
            api_secret=request.form.get('api_secret'),
            merchant_id=request.form.get('merchant_id'),
            webhook_url=request.form.get('webhook_url'),
            config_json=config_data.get('config_json', {}),
            supported_currencies=request.form.getlist('supported_currencies'),
            min_amount=request.form.get('min_amount', 0),
            max_amount=request.form.get('max_amount', 1000000),
            transaction_fee=request.form.get('transaction_fee', 0),
            fee_currency=request.form.get('fee_currency'),
            is_active=request.form.get('is_active') == 'on',
            updated_by=current_user.id
        )
        
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': True, 'message': f'{provider} configured successfully'})
        
        flash(f'{provider} configured successfully', 'success')
        return redirect(url_for('org.payment_gateways', org_id=org.slug))
        
    except Exception as e:
        current_app.logger.error(f"Error configuring payment gateway: {str(e)}")
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'message': str(e)}), 500
        flash(f'Error configuring payment gateway: {str(e)}', 'danger')
        return redirect(url_for('org.payment_gateways', org_id=org.slug))


@org_bp.route('/<org_id>/settings/payment-gateways/<provider>/toggle', methods=['POST'])
@login_required
def payment_gateway_toggle(org_id, provider):
    """Toggle payment gateway active status"""
    org = _get_organisation_by_public_id(org_id)
    legacy_redirect = _canonical_if_legacy(org, org_id)
    if legacy_redirect:
        return legacy_redirect

    member = _require_org_permission(org, current_user, 'org.settings.manage')
    if not member:
        return jsonify({'success': False, 'message': 'Access denied'}), 403

    try:
        from app.identity.models.org_payment_gateway import PaymentGatewayProvider
        provider_enum = PaymentGatewayProvider(provider)
        gateway = OrganisationPaymentGateway.get_by_provider(org.id, provider_enum)
        
        if not gateway:
            return jsonify({'success': False, 'message': 'Gateway not found'}), 404
        
        gateway.is_active = not gateway.is_active
        gateway.updated_by = current_user.id
        db.session.commit()
        
        return jsonify({'success': True, 'is_active': gateway.is_active})
        
    except Exception as e:
        current_app.logger.error(f"Error toggling payment gateway: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500


@org_bp.route('/<org_id>/settings/payment-gateways/<provider>/test', methods=['POST'])
@login_required
def payment_gateway_test(org_id, provider):
    """Test payment gateway configuration"""
    org = _get_organisation_by_public_id(org_id)
    legacy_redirect = _canonical_if_legacy(org, org_id)
    if legacy_redirect:
        return legacy_redirect

    member = _require_org_permission(org, current_user, 'org.settings.manage')
    if not member:
        return jsonify({'success': False, 'message': 'Access denied'}), 403

    try:
        from app.identity.models.org_payment_gateway import PaymentGatewayProvider
        from app.wallet.services.payment_gateway import get_provider_status
        
        provider_enum = PaymentGatewayProvider(provider)
        gateway = OrganisationPaymentGateway.get_by_provider(org.id, provider_enum)
        
        if not gateway:
            return jsonify({'success': False, 'message': 'Gateway not found'}), 404
        
        # Test the gateway configuration
        # For now, just check if credentials are present
        if gateway.is_configured:
            gateway.last_tested_at = datetime.now(timezone.utc)
            gateway.last_test_result = 'success'
            gateway.last_error_message = None
            gateway.is_verified = True
        else:
            gateway.last_tested_at = datetime.now(timezone.utc)
            gateway.last_test_result = 'failed'
            gateway.last_error_message = 'Missing required credentials'
            gateway.is_verified = False
        
        gateway.updated_by = current_user.id
        db.session.commit()
        
        return jsonify({
            'success': gateway.is_configured,
            'verified': gateway.is_verified,
            'message': 'Configuration test completed' if gateway.is_configured else 'Missing required credentials'
        })
        
    except Exception as e:
        current_app.logger.error(f"Error testing payment gateway: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500


@org_bp.route('/<org_id>/settings/payment-gateways/<provider>/delete', methods=['POST'])
@login_required
def payment_gateway_delete(org_id, provider):
    """Delete payment gateway configuration"""
    org = _get_organisation_by_public_id(org_id)
    legacy_redirect = _canonical_if_legacy(org, org_id)
    if legacy_redirect:
        return legacy_redirect

    member = _require_org_permission(org, current_user, 'org.settings.manage')
    if not member:
        return jsonify({'success': False, 'message': 'Access denied'}), 403

    try:
        from app.identity.models.org_payment_gateway import PaymentGatewayProvider
        provider_enum = PaymentGatewayProvider(provider)
        gateway = OrganisationPaymentGateway.get_by_provider(org.id, provider_enum)
        
        if not gateway:
            return jsonify({'success': False, 'message': 'Gateway not found'}), 404
        
        db.session.delete(gateway)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'Gateway deleted successfully'})
        
    except Exception as e:
        current_app.logger.error(f"Error deleting payment gateway: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500


@org_bp.route('/<org_id>/events')
@login_required
def events(org_id):
    """Organization events management"""
    org = _get_organisation_by_public_id(org_id)
    legacy_redirect = _canonical_if_legacy(org, org_id)
    if legacy_redirect:
        return legacy_redirect

    # Verify permissions
    if not OrganizationPermissionService.can_create_events(current_user, org):
        flash('You do not have permission to manage events.', 'danger')
        return redirect(url_for('org.org_dashboard', org_id=org.slug))
    
    # Get organization events (Owned or Operated by the selected organization)
    from app.events.models import Event
    from sqlalchemy import or_, and_
    events = Event.query.filter(
        Event.is_deleted.is_(False),
        or_(
            Event.organization_id == org.id, # Operated by the organisation
            and_(
                Event.current_owner_type == 'organization',
                Event.current_owner_id == org.id, # Owned by the organisation
            ),
        ),
    ).order_by(Event.start_date.desc()).all()
    
    sidebar_ctx = _get_sidebar_context(org, current_user)

    return render_template('org/events.html', org=org, events=events,
                           stats=sidebar_ctx['stats'],
                           accessible_modules=sidebar_ctx['accessible_modules'],
                           provider_capabilities=sidebar_ctx['provider_capabilities'],
                           organisation_role_label=sidebar_ctx['organisation_role_label'],
                           org_type=sidebar_ctx['org_type'],
                           org_type_value=sidebar_ctx['org_type_value'],
                           dual_caps=sidebar_ctx['dual_caps'])


@org_bp.route('/<org_id>/accommodation')
@login_required
def accommodation(org_id):
    """Organization accommodation management"""
    org = _get_organisation_by_public_id(org_id)
    legacy_redirect = _canonical_if_legacy(org, org_id)
    if legacy_redirect:
        return legacy_redirect

    # Verify permissions (canonical org.accommodation.manage)
    if not _require_org_permission(org, current_user, 'org.accommodation.manage'):
        flash('You do not have permission to manage accommodation.', 'danger')
        return redirect(url_for('org.org_dashboard', org_id=org.slug))
    
    # Get organization accommodations
    from app.accommodation.models import Property
    accommodations = Property.query.filter_by(owner_org_id=org.id, is_deleted=False).all()
    
    sidebar_ctx = _get_sidebar_context(org, current_user)

    return render_template('org/accommodation.html', org=org, accommodations=accommodations,
                           stats=sidebar_ctx['stats'],
                           accessible_modules=sidebar_ctx['accessible_modules'],
                           provider_capabilities=sidebar_ctx['provider_capabilities'],
                           organisation_role_label=sidebar_ctx['organisation_role_label'],
                           org_type=sidebar_ctx['org_type'],
                           org_type_value=sidebar_ctx['org_type_value'],
                           dual_caps=sidebar_ctx['dual_caps'])


@org_bp.route('/<org_id>/bookings')
@login_required
def bookings(org_id):
    """View bookings for properties owned by the selected organisation."""
    org = _get_organisation_by_public_id(org_id)
    legacy_redirect = _canonical_if_legacy(org, org_id)
    if legacy_redirect:
        return legacy_redirect

    if not _require_org_permission(org, current_user, 'org.accommodation.manage'):
        flash('You do not have permission to manage accommodation.', 'danger')
        return redirect(url_for('org.org_dashboard', org_id=org.slug))

    from app.accommodation.models import AccommodationBooking, Property
    bookings = (
        AccommodationBooking.query
        .join(Property, AccommodationBooking.property_id == Property.id)
        .filter(
            Property.owner_org_id == org.id,
            Property.is_deleted.is_(False),
            AccommodationBooking.is_deleted.is_(False),
        )
        .order_by(AccommodationBooking.created_at.desc())
        .all()
    )
    sidebar_ctx = _get_sidebar_context(org, current_user)

    return render_template('org/bookings.html', org=org, bookings=bookings,
                           stats=sidebar_ctx['stats'],
                           accessible_modules=sidebar_ctx['accessible_modules'],
                           provider_capabilities=sidebar_ctx['provider_capabilities'],
                           organisation_role_label=sidebar_ctx['organisation_role_label'],
                           org_type=sidebar_ctx['org_type'],
                           org_type_value=sidebar_ctx['org_type_value'],
                           dual_caps=sidebar_ctx['dual_caps'])


@org_bp.route('/<org_id>/transport')
@login_required
def transport(org_id):
    """Organization transport management"""
    org = _get_organisation_by_public_id(org_id)
    legacy_redirect = _canonical_if_legacy(org, org_id)
    if legacy_redirect:
        return legacy_redirect

    # Verify permissions (canonical org.transport.manage)
    if not _require_org_permission(org, current_user, 'org.transport.manage'):
        flash('You do not have permission to manage transport.', 'danger')
        return redirect(url_for('org.org_dashboard', org_id=org.slug))
    
    # Get organization transport fleet
    from app.transport.models import Vehicle
    vehicles = Vehicle.query.filter(
        Vehicle.owner_type == 'organisation',
        Vehicle.owner_id == org.id,
        Vehicle.is_deleted == False,  # noqa: E712
    ).all()
    
    sidebar_ctx = _get_sidebar_context(org, current_user)

    return render_template('org/transport.html', org=org, vehicles=vehicles,
                           stats=sidebar_ctx['stats'],
                           accessible_modules=sidebar_ctx['accessible_modules'],
                           provider_capabilities=sidebar_ctx['provider_capabilities'],
                           organisation_role_label=sidebar_ctx['organisation_role_label'],
                           org_type=sidebar_ctx['org_type'],
                           org_type_value=sidebar_ctx['org_type_value'],
                           dual_caps=sidebar_ctx['dual_caps'])


@org_bp.route('/<org_id>/tourism')
@login_required
def tourism(org_id):
    """Organization tourism management"""
    org = _get_organisation_by_public_id(org_id)
    legacy_redirect = _canonical_if_legacy(org, org_id)
    if legacy_redirect:
        return legacy_redirect

    # Verify permissions
    if not OrganizationPermissionService.can_manage_tourism(current_user, org):
        flash('You do not have permission to manage tourism.', 'danger')
        return redirect(url_for('org.org_dashboard', org_id=org.slug))
    
    # Get organization tourism offerings
    from app.tourism.models import TourismListing
    tourism_listings = TourismListing.query.filter_by(operator_id=org.id).all()
    
    sidebar_ctx = _get_sidebar_context(org, current_user)

    return render_template('org/tourism.html', org=org, tourism_listings=tourism_listings,
                           stats=sidebar_ctx['stats'],
                           accessible_modules=sidebar_ctx['accessible_modules'],
                           provider_capabilities=sidebar_ctx['provider_capabilities'],
                           organisation_role_label=sidebar_ctx['organisation_role_label'],
                           org_type=sidebar_ctx['org_type'],
                           org_type_value=sidebar_ctx['org_type_value'],
                           dual_caps=sidebar_ctx['dual_caps'])


@org_bp.route('/<org_id>/reports')
@login_required
def reports(org_id):
    """Organization reports"""
    org = _get_organisation_by_public_id(org_id)
    legacy_redirect = _canonical_if_legacy(org, org_id)
    if legacy_redirect:
        return legacy_redirect

    # Verify permissions
    if not OrganizationPermissionService.can_view_reports(current_user, org):
        flash('You do not have permission to view reports.', 'danger')
        return redirect(url_for('org.org_dashboard', org_id=org.slug))
    
    # Generate organization reports
    reports_data = {
        'member_stats': OrganisationMember.query.filter_by(
            organisation_id=org.id,
            is_deleted=False,
            is_active=True
        ).count(),
        'wallet_balance': 0,  # TODO: Get actual wallet balance
        'active_events': 0,   # TODO: Get actual events count
        'total_transactions': 0  # TODO: Get actual transaction count
    }
    
    sidebar_ctx = _get_sidebar_context(org, current_user)

    return render_template('org/reports.html', org=org, reports=reports_data,
                           stats=sidebar_ctx['stats'],
                           accessible_modules=sidebar_ctx['accessible_modules'],
                           provider_capabilities=sidebar_ctx['provider_capabilities'],
                           organisation_role_label=sidebar_ctx['organisation_role_label'],
                           org_type=sidebar_ctx['org_type'],
                           org_type_value=sidebar_ctx['org_type_value'],
                           dual_caps=sidebar_ctx['dual_caps'])


# API endpoints
@org_bp.route('/api/registration-config')
def registration_config():
    """Get registration form configuration"""
    org_type = request.args.get('org_type')
    config = OrganizationRegistrationService.get_registration_form_config(org_type)
    return jsonify(config)


@org_bp.route('/api/<int:org_id>/permissions')
@login_required
def api_permissions(org_id):
    """Get user permissions for organization"""
    if not OrganizationPermissionService.is_member(current_user, org_id):
        return jsonify({'error': 'Not a member'}), 403
    
    org = Organisation.query.get_or_404(org_id)
    permissions = OrganizationPermissionService.get_user_permissions(current_user, org)
    accessible_modules = OrganizationPermissionService.get_accessible_modules(current_user, org)
    
    return jsonify({
        'permissions': list(permissions),
        'accessible_modules': accessible_modules,
        'role': OrganizationPermissionService.get_user_role(current_user, org).value if OrganizationPermissionService.get_user_role(current_user, org) else None
    })


# ---------------------------------------------------------------------------
# Provider Capability endpoints
# ---------------------------------------------------------------------------

@org_bp.route('/<org_id>/capabilities')
@login_required
def list_capabilities(org_id):
    """List provider capabilities for an organisation.

    Any active org member may view capabilities.
    """
    org = _get_organisation_by_public_id(org_id)
    legacy_redirect = _canonical_if_legacy(org, org_id)
    if legacy_redirect:
        return legacy_redirect

    if not OrganizationPermissionService.is_member(current_user, org):
        return jsonify({'error': 'Not a member'}), 403

    from app.identity.services.provider_participation_service import (
        list_organisation_intentions,
        participation_to_dict,
    )
    caps = list_organisation_intentions(org.id)
    return jsonify({
        'organisation_id': org.org_id,
        'capabilities': [participation_to_dict(c) for c in caps],
    })


@org_bp.route('/<org_id>/capabilities/<code>/activate', methods=['POST'])
@login_required
def activate_capability(org_id, code):
    """Activate a provider capability (intent → activated).

    Requires org_owner authority.
    """
    org = _get_organisation_by_public_id(org_id)

    from app.identity.services.provider_participation_service import (
        activate_organisation_intention,
        ParticipationNotFoundError,
        ParticipationPermissionError,
        ParticipationTransitionError,
        ParticipationValidationError,
        participation_to_dict,
    )
    from app.identity.models.organisation_provider_capability import ProviderCapabilityCode

    try:
        ProviderCapabilityCode(code)
    except ValueError:
        return jsonify({'error': f'Invalid capability code: {code}'}), 400

    try:
        cap = activate_organisation_intention(current_user, org.id, code)
    except ParticipationPermissionError as exc:
        return jsonify({'error': str(exc)}), 403
    except ParticipationNotFoundError as exc:
        return jsonify({'error': str(exc)}), 404
    except ParticipationTransitionError as exc:
        return jsonify({'error': str(exc)}), 409
    except ParticipationValidationError as exc:
        return jsonify({'error': str(exc)}), 400

    return jsonify({
        'message': f"Capability '{code}' activated.",
        'organisation_id': org.org_id,
        'capability': participation_to_dict(cap),
    })


@org_bp.route('/<org_id>/capabilities/<code>/deactivate', methods=['POST'])
@login_required
def deactivate_capability(org_id, code):
    """Deactivate a provider capability (activated → deactivated).

    Requires org_owner authority.  Reversible.
    """
    org = _get_organisation_by_public_id(org_id)

    from app.identity.services.provider_participation_service import (
        deactivate_organisation_intention,
        ParticipationNotFoundError,
        ParticipationPermissionError,
        ParticipationTransitionError,
        ParticipationValidationError,
        participation_to_dict,
    )
    from app.identity.models.organisation_provider_capability import ProviderCapabilityCode

    try:
        ProviderCapabilityCode(code)
    except ValueError:
        return jsonify({'error': f'Invalid capability code: {code}'}), 400

    try:
        cap = deactivate_organisation_intention(current_user, org.id, code)
    except ParticipationPermissionError as exc:
        return jsonify({'error': str(exc)}), 403
    except ParticipationNotFoundError as exc:
        return jsonify({'error': str(exc)}), 404
    except ParticipationTransitionError as exc:
        return jsonify({'error': str(exc)}), 409
    except ParticipationValidationError as exc:
        return jsonify({'error': str(exc)}), 400

    return jsonify({
        'message': f"Capability '{code}' deactivated.",
        'organisation_id': org.org_id,
        'capability': participation_to_dict(cap),
    })


@org_bp.route('/<org_id>/capabilities/<code>/suspend', methods=['POST'])
@login_required
def suspend_capability(org_id, code):
    """Suspend a provider capability (activated → suspended).

    Requires org_owner or platform admin authority.
    """
    org = _get_organisation_by_public_id(org_id)

    from app.identity.services.provider_participation_service import (
        suspend_organisation_intention,
        ParticipationNotFoundError,
        ParticipationPermissionError,
        ParticipationTransitionError,
        ParticipationValidationError,
        participation_to_dict,
    )
    from app.identity.models.organisation_provider_capability import ProviderCapabilityCode

    try:
        ProviderCapabilityCode(code)
    except ValueError:
        return jsonify({'error': f'Invalid capability code: {code}'}), 400

    try:
        cap = suspend_organisation_intention(current_user, org.id, code)
    except ParticipationPermissionError as exc:
        return jsonify({'error': str(exc)}), 403
    except ParticipationNotFoundError as exc:
        return jsonify({'error': str(exc)}), 404
    except ParticipationTransitionError as exc:
        return jsonify({'error': str(exc)}), 409
    except ParticipationValidationError as exc:
        return jsonify({'error': str(exc)}), 400

    return jsonify({
        'message': f"Capability '{code}' suspended.",
        'organisation_id': org.org_id,
        'capability': participation_to_dict(cap),
    })


@org_bp.route('/<org_id>/capabilities/<code>/revoke', methods=['POST'])
@login_required
def revoke_capability(org_id, code):
    """Revoke a provider capability (any → revoked).

    Requires org_owner or platform admin authority.
    Revoked capabilities are not re-grantable without review.
    """
    org = _get_organisation_by_public_id(org_id)

    from app.identity.services.provider_participation_service import (
        revoke_organisation_intention,
        ParticipationNotFoundError,
        ParticipationPermissionError,
        ParticipationTransitionError,
        ParticipationValidationError,
        participation_to_dict,
    )
    from app.identity.models.organisation_provider_capability import ProviderCapabilityCode

    try:
        ProviderCapabilityCode(code)
    except ValueError:
        return jsonify({'error': f'Invalid capability code: {code}'}), 400

    try:
        cap = revoke_organisation_intention(current_user, org.id, code)
    except ParticipationPermissionError as exc:
        return jsonify({'error': str(exc)}), 403
    except ParticipationNotFoundError as exc:
        return jsonify({'error': str(exc)}), 404
    except ParticipationTransitionError as exc:
        return jsonify({'error': str(exc)}), 409
    except ParticipationValidationError as exc:
        return jsonify({'error': str(exc)}), 400

    return jsonify({
        'message': f"Capability '{code}' revoked.",
        'organisation_id': org.org_id,
        'capability': participation_to_dict(cap),
    })


# ---------------------------------------------------------------------------
# Individual provider capability endpoints (G-3 — self-only, minimal)
#
# These routes operate ONLY on ``current_user``'s own individual provider
# participations (user_id subject). They are the public API surface for the
# universal provider-participation lifecycle (list / activate / deactivate).
#
# Eligibility (KYC/KYB) is NOT evaluated here by default — the participation
# service is domain-neutral. The single approved exception: individual
# ACCOMMODATION activation is gated on the accommodation eligibility
# authority (AccommodationIdentityService.can_host) at the route boundary,
# per Stage 4B-2 user decision. All other individual codes (transport,
# events, tourism, venue) remain lifecycle-only until their domain
# eligibility rules are specified/deferred.
# ---------------------------------------------------------------------------

capability_bp = Blueprint('capability', __name__, url_prefix='/me/capabilities')


def _resolve_individual_user_public_id():
    """Self-only: subject is always the authenticated user (public id)."""
    return current_user.public_id


def _wants_html_form():
    """True for genuine browser form submissions (e.g. the capabilities
    dashboard), False for JSON API / fetch / test clients.

    A browser form POST advertises ``Accept: text/html,...``; API and test
    clients do not. ``request.is_json`` (Content-Type) and the common
    ``X-Requested-With: XMLHttpRequest`` header are treated as JSON signals.
    """
    return (
        not request.is_json
        and request.headers.get('X-Requested-With') != 'XMLHttpRequest'
        and request.accept_mimetypes.accept_html
    )


@capability_bp.route('', methods=['GET'])
@login_required
def list_my_capabilities():
    """List the authenticated user's own provider capabilities."""
    from app.identity.services.provider_participation_service import (
        list_individual_intentions,
        participation_to_dict,
    )
    caps = list_individual_intentions(current_user.id)
    return jsonify({
        'user_id': _resolve_individual_user_public_id(),
        'capabilities': [participation_to_dict(c) for c in caps],
    })


@capability_bp.route('/<code>/activate', methods=['POST'])
@login_required
def activate_my_capability(code):
    """Activate one of the authenticated user's own capabilities.

    Individual ACCOMMODATION activation requires the accommodation
    eligibility authority (can_host) to pass; all other individual codes are
    lifecycle-only at this stage (4B-2).

    JSON API responses (mirror org capability endpoints) for fetch/API/test
    clients; flash+redirect to the capabilities dashboard for browser form
    submissions.
    """
    from app.identity.models.organisation_provider_capability import (
        ProviderCapabilityCode,
    )
    from app.identity.services.provider_participation_service import (
        activate_individual_intention,
        ParticipationNotFoundError,
        ParticipationPermissionError,
        ParticipationTransitionError,
        ParticipationValidationError,
        participation_to_dict,
    )

    is_html = _wants_html_form()

    try:
        ProviderCapabilityCode(code)
    except ValueError:
        if is_html:
            flash(f'Invalid capability code: {code}', 'danger')
            return redirect(url_for('capability.capabilities_dashboard'))
        return jsonify({'error': f'Invalid capability code: {code}'}), 400

    if code == ProviderCapabilityCode.ACCOMMODATION.value:
        from app.accommodation.services.identity_service import (
            AccommodationIdentityService,
        )
        eligible, reason = AccommodationIdentityService.can_host(current_user)
        if not eligible:
            if is_html:
                flash(reason, 'danger')
                return redirect(url_for('capability.capabilities_dashboard'))
            return jsonify({'error': reason}), 403

    try:
        activate_individual_intention(current_user, code)
        db.session.commit()
    except ParticipationPermissionError as exc:
        db.session.rollback()
        if is_html:
            flash(str(exc), 'danger')
            return redirect(url_for('capability.capabilities_dashboard'))
        return jsonify({'error': str(exc)}), 403
    except ParticipationNotFoundError as exc:
        db.session.rollback()
        if is_html:
            flash(str(exc), 'danger')
            return redirect(url_for('capability.capabilities_dashboard'))
        return jsonify({'error': str(exc)}), 404
    except ParticipationTransitionError as exc:
        db.session.rollback()
        if is_html:
            flash(str(exc), 'warning')
            return redirect(url_for('capability.capabilities_dashboard'))
        return jsonify({'error': str(exc)}), 409
    except ParticipationValidationError as exc:
        db.session.rollback()
        if is_html:
            flash(str(exc), 'danger')
            return redirect(url_for('capability.capabilities_dashboard'))
        return jsonify({'error': str(exc)}), 400

    cap = _current_individual_participation(code)

    if is_html:
        flash(f"Capability '{code}' activated.", 'success')
        return redirect(url_for('capability.capabilities_dashboard'))

    return jsonify({
        'message': f"Capability '{code}' activated.",
        'user_id': _resolve_individual_user_public_id(),
        'capability': participation_to_dict(cap),
    })


def _current_individual_participation(code):
    """Fetch the authenticated user's current participation row (post-write)."""
    from app.identity.services.provider_participation_service import (
        get_individual_intention,
    )
    return get_individual_intention(current_user.id, code)


@capability_bp.route('/<code>/deactivate', methods=['POST'])
@login_required
def deactivate_my_capability(code):
    """Deactivate one of the authenticated user's own capabilities (reversible).

    JSON API responses (mirror org capability endpoints) for fetch/API/test
    clients; flash+redirect to the capabilities dashboard for browser form
    submissions.
    """
    from app.identity.models.organisation_provider_capability import (
        ProviderCapabilityCode,
    )
    from app.identity.services.provider_participation_service import (
        deactivate_individual_intention,
        ParticipationNotFoundError,
        ParticipationPermissionError,
        ParticipationTransitionError,
        ParticipationValidationError,
        participation_to_dict,
    )

    is_html = _wants_html_form()

    try:
        ProviderCapabilityCode(code)
    except ValueError:
        if is_html:
            flash(f'Invalid capability code: {code}', 'danger')
            return redirect(url_for('capability.capabilities_dashboard'))
        return jsonify({'error': f'Invalid capability code: {code}'}), 400

    try:
        deactivate_individual_intention(current_user, code)
        db.session.commit()
    except ParticipationPermissionError as exc:
        db.session.rollback()
        if is_html:
            flash(str(exc), 'danger')
            return redirect(url_for('capability.capabilities_dashboard'))
        return jsonify({'error': str(exc)}), 403
    except ParticipationNotFoundError as exc:
        db.session.rollback()
        if is_html:
            flash(str(exc), 'danger')
            return redirect(url_for('capability.capabilities_dashboard'))
        return jsonify({'error': str(exc)}), 404
    except ParticipationTransitionError as exc:
        db.session.rollback()
        if is_html:
            flash(str(exc), 'warning')
            return redirect(url_for('capability.capabilities_dashboard'))
        return jsonify({'error': str(exc)}), 409
    except ParticipationValidationError as exc:
        db.session.rollback()
        if is_html:
            flash(str(exc), 'danger')
            return redirect(url_for('capability.capabilities_dashboard'))
        return jsonify({'error': str(exc)}), 400

    cap = _current_individual_participation(code)

    if is_html:
        flash(f"Capability '{code}' deactivated.", 'success')
        return redirect(url_for('capability.capabilities_dashboard'))

    return jsonify({
        'message': f"Capability '{code}' deactivated.",
        'user_id': _resolve_individual_user_public_id(),
        'capability': participation_to_dict(cap),
    })


# Export the blueprints for the main app to register
__all__ = ['org_bp', 'capability_bp']


@capability_bp.route('/dashboard', methods=['GET'])
@login_required
def capabilities_dashboard():
    """Render the capabilities dashboard HTML page."""
    from app.identity.services.provider_participation_service import (
        list_individual_intentions,
        participation_to_dict,
    )
    caps = list_individual_intentions(current_user.id)
    return render_template('identity/capabilities_dashboard.html', capabilities=caps)
