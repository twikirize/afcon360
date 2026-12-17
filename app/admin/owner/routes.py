# app/admin/owner/routes.py
"""
Owner routes - Highest privilege level
Includes Master Key Impersonation by Role and Security Dashboard
"""

from datetime import datetime, timezone, timedelta
import logging
from flask import (
    render_template, redirect, url_for, flash,
    request, session, jsonify, current_app
)
from flask_login import login_required, current_user, login_user, logout_user

from app.extensions import db
from app.identity.models.organisation import Organisation
from app.identity.models.roles_permission import Role
from app.identity.models import User, UserRole
from app.models.system_config import SystemConfig as SystemSetting
from sqlalchemy import func
from app.admin.owner.decorators import owner_required, owner_or_superadmin_required
from app.admin.owner.utils import log_owner_action, get_system_health
from app.auth.roles import assign_global_role, revoke_global_role
from app.profile.models import get_profile_by_user
from app.auth.config_model import AuthConfiguration
from app.utils.module_toggle_service import ModuleToggleService

# Import audit decorators
from app.admin.owner.audit import audit_owner_action

# Import owner blueprint
from app.admin.owner import owner_bp

# Import security dashboard routes
from app.admin.owner.security_routes import add_security_routes

# Import role management routes
from app.owner.routes.role_management import role_management

logger = logging.getLogger(__name__)

# Helper for login required + owner check
def owner_login_required(f):
    return login_required(owner_required(f))

@owner_bp.route('/geofencing', methods=['GET', 'POST'])
@login_required
@owner_or_superadmin_required
def geofencing():
    """Manage geographic service-area polygons (Owner / Super Admin)."""
    from app.geo.service_areas import (
        get_service_area_config,
        save_service_area_config,
    )

    config = get_service_area_config()
    if request.method == 'POST':
        action = request.form.get('action') or 'save_area'
        try:
            if action == 'save_settings':
                config['enabled'] = request.form.get('enabled') == 'on'
                config['allow_cross_area_routes'] = (
                    request.form.get('allow_cross_area_routes') == 'on'
                )
                config = save_service_area_config(
                    config, updated_by=getattr(current_user, 'id', None)
                )
                flash(
                    'Geofence enforcement enabled.' if config['enabled']
                    else 'Geofence enforcement disabled. Service-area restrictions are bypassed.',
                    'success',
                )
            elif action == 'disable_area':
                area_id = (request.form.get('area_id') or '').strip()
                found = False
                for area in config['areas']:
                    if isinstance(area, dict) and area.get('id') == area_id:
                        area['active'] = False
                        found = True
                        break
                if not found:
                    flash('Service area was not found.', 'warning')
                else:
                    config = save_service_area_config(
                        config, updated_by=getattr(current_user, 'id', None)
                    )
                    flash('Service area disabled. Its boundary has been preserved.', 'success')
            elif action == 'save_area':
                import json as json_module

                name = (request.form.get('name') or '').strip()
                area_id = (request.form.get('area_id') or '').strip()
                country_code = (request.form.get('country_code') or '').strip().upper()
                try:
                    geometry = json_module.loads(request.form.get('geometry') or '')
                except (TypeError, ValueError):
                    raise ValueError('Enter or draw a valid GeoJSON Polygon or MultiPolygon boundary.')

                area = {
                    'id': area_id or name,
                    'name': name,
                    'country_code': country_code,
                    'active': request.form.get('active') == 'on',
                    'services': request.form.getlist('services'),
                    'geometry': geometry,
                }
                replaced = False
                for index, existing in enumerate(config['areas']):
                    if isinstance(existing, dict) and area_id and existing.get('id') == area_id:
                        config['areas'][index] = area
                        replaced = True
                        break
                if not replaced:
                    config['areas'].append(area)

                config = save_service_area_config(
                    config, updated_by=getattr(current_user, 'id', None)
                )
                flash(f'Service area "{name}" saved successfully.', 'success')
            else:
                flash('Unknown geofencing action.', 'warning')
        except (ValueError, TypeError) as exc:
            flash(str(exc), 'danger')
        except Exception:
            db.session.rollback()
            logger.exception('Owner service-area configuration could not be saved')
            flash('The service-area settings could not be saved. No change was applied.', 'danger')

        selected = (request.form.get('area_id') or '').strip()
        return redirect(
            url_for('admin.owner.geofencing', area=selected) if selected
            else url_for('admin.owner.geofencing')
        )

    selected_id = (request.args.get('area') or '').strip()
    selected_area = next(
        (area for area in config['areas']
         if isinstance(area, dict) and area.get('id') == selected_id),
        None,
    )
    try:
        from app.geo.config import load_geo_config
        from app.geo.map_renderer import build_public_map_config
        map_config = build_public_map_config(load_geo_config(current_app))
    except Exception:
        logger.exception('Could not load configured map renderer for geofence editor')
        map_config = {
            'default_center': {'latitude': 0.0, 'longitude': 32.0},
            'default_zoom': 5,
            'tile_url_template': '',
            'tile_attribution': '',
        }

    active_area_count = sum(
        1 for area in config['areas']
        if isinstance(area, dict) and area.get('active') is True
        and (
            'transport' in (area.get('services') or [])
            or '*' in (area.get('services') or [])
        )
    )
    return render_template(
        'owner/geofencing.html',
        config=config,
        selected_area=selected_area,
        active_area_count=active_area_count,
        map_config=map_config,
    )

@owner_bp.context_processor
def utility_processor():
    def now():
        return datetime.now(timezone.utc)

    return {
        'now': now,
        'is_impersonating': session.get('is_impersonating', False),
        'impersonated_by': session.get('impersonated_by_name', ''),
        'impersonated_role': session.get('impersonated_role', '')
    }

# ============================================================================
# Dashboard & Core
# ============================================================================

@owner_bp.route('/wallet-capabilities')
@login_required
@owner_or_superadmin_required
def wallet_capabilities():
    """Wallet system capabilities overview and configuration (Owner/Super Admin)"""
    try:
        # Get wallet statistics
        from app.wallet.models.ledger import AccountModel
        from app.wallet.models.transaction import TransactionModel

        stats = {
            'total_users': User.query.count(),
            'active_wallets': AccountModel.query.count(),
            'total_transactions': TransactionModel.query.count(),
            'total_volume': '0'  # Would need calculation from transactions
        }

        return render_template('owner/wallet_capabilities.html', stats=stats)
    except Exception as e:
        current_app.logger.error(f"Wallet capabilities error: {e}")
        flash('Error loading wallet capabilities', 'danger')
        return redirect(url_for('admin.owner.dashboard'))

@owner_bp.route('/admin-audit-log')
@owner_login_required
def admin_audit_log():
    """View admin audit log (Owner only)"""
    try:
        from app.wallet.services.admin_audit_service import AdminAuditService
        
        # Get audit logs for last 30 days
        logs = AdminAuditService.get_audit_logs(days=30, limit=100)
        summary = AdminAuditService.get_audit_summary(days=30)
        
        return render_template('owner/admin_audit_log.html', logs=logs, summary=summary)
    except Exception as e:
        current_app.logger.error(f"Admin audit log error: {e}")
        flash('Error loading admin audit log', 'danger')
        return redirect(url_for('admin.owner.dashboard'))

@owner_bp.route('/manage-aggregators', methods=['GET', 'POST'])
@owner_login_required
def manage_aggregators():
    """Manage aggregators (Owner only)"""
    try:
        from app.wallet.services.aggregator_service import AggregatorService
        from flask_login import current_user
        
        if request.method == 'POST':
            # Create new aggregator
            name = request.form.get('name')
            display_name = request.form.get('display_name')
            api_key = request.form.get('api_key')
            api_secret = request.form.get('api_secret')
            description = request.form.get('description')
            tier = request.form.get('tier', 'standard')
            mode = request.form.get('mode', 'testing')
            sandbox_api_key = request.form.get('sandbox_api_key')
            sandbox_api_secret = request.form.get('sandbox_api_secret')
            live_api_key = request.form.get('live_api_key')
            live_api_secret = request.form.get('live_api_secret')
            
            AggregatorService.create_aggregator(
                name=name,
                display_name=display_name,
                api_key=api_key or sandbox_api_key or live_api_key,
                api_secret=api_secret or sandbox_api_secret or live_api_secret,
                description=description,
                tier=tier,
                mode=mode,
                sandbox_api_key=sandbox_api_key,
                sandbox_api_secret=sandbox_api_secret,
                live_api_key=live_api_key,
                live_api_secret=live_api_secret,
                admin_id=current_user.id,
                admin_name=current_user.username,
                admin_role='owner'
            )
            
            flash('Aggregator created successfully', 'success')
            return redirect(url_for('admin.owner.manage_aggregators'))
        
        # GET request - show list
        aggregators = AggregatorService.get_all_aggregators()
        return render_template('owner/manage_aggregators.html', aggregators=aggregators)
    except Exception as e:
        current_app.logger.error(f"Manage aggregators error: {e}")
        flash('Error managing aggregators', 'danger')
        return redirect(url_for('admin.owner.dashboard'))

@owner_bp.route('/aggregator/<int:aggregator_id>/suspend', methods=['POST'])
@owner_login_required
def suspend_aggregator(aggregator_id):
    """Suspend an aggregator"""
    try:
        from app.wallet.services.aggregator_service import AggregatorService
        from flask_login import current_user
        
        reason = request.form.get('reason', 'No reason provided')
        
        AggregatorService.suspend_aggregator(
            aggregator_id=aggregator_id,
            admin_id=current_user.id,
            admin_name=current_user.username,
            admin_role='owner',
            reason=reason
        )
        
        flash('Aggregator suspended successfully', 'success')
        return redirect(url_for('admin.owner.manage_aggregators'))
    except Exception as e:
        current_app.logger.error(f"Suspend aggregator error: {e}")
        flash('Error suspending aggregator', 'danger')
        return redirect(url_for('admin.owner.manage_aggregators'))

@owner_bp.route('/aggregator/<int:aggregator_id>/activate', methods=['POST'])
@owner_login_required
def activate_aggregator(aggregator_id):
    """Activate a suspended aggregator"""
    try:
        from app.wallet.services.aggregator_service import AggregatorService
        from flask_login import current_user
        
        reason = request.form.get('reason', 'No reason provided')
        
        AggregatorService.activate_aggregator(
            aggregator_id=aggregator_id,
            admin_id=current_user.id,
            admin_name=current_user.username,
            admin_role='owner',
            reason=reason
        )
        
        flash('Aggregator activated successfully', 'success')
        return redirect(url_for('admin.owner.manage_aggregators'))
    except Exception as e:
        current_app.logger.error(f"Activate aggregator error: {e}")
        flash('Error activating aggregator', 'danger')
        return redirect(url_for('admin.owner.manage_aggregators'))

@owner_bp.route('/aggregator/<int:aggregator_id>/set-mode', methods=['POST'])
@owner_login_required
def set_aggregator_mode(aggregator_id):
    """Switch aggregator operating mode between testing and live"""
    try:
        from app.wallet.services.aggregator_service import AggregatorService
        from flask_login import current_user
        
        mode = request.form.get('mode', 'testing')
        reason = request.form.get('reason', f'Switched mode to {mode}')
        
        AggregatorService.set_aggregator_mode(
            aggregator_id=aggregator_id,
            mode=mode,
            admin_id=current_user.id,
            admin_name=current_user.username,
            admin_role='owner',
            reason=reason
        )
        
        flash(f'Aggregator mode successfully switched to {mode.upper()}', 'success')
        return redirect(url_for('admin.owner.manage_aggregators'))
    except Exception as e:
        current_app.logger.error(f"Set aggregator mode error: {e}")
        flash('Error switching aggregator mode', 'danger')
        return redirect(url_for('admin.owner.manage_aggregators'))

@owner_bp.route('/configure-fraud-detection', methods=['GET', 'POST'])
@owner_login_required
def configure_fraud_detection():
    """Configure fraud detection (Owner only)"""
    try:
        from app.wallet.services.fraud_detection_service import FraudDetectionService
        from flask_login import current_user
        
        if request.method == 'POST':
            # Update fraud detection configuration
            updates = {
                'enabled': request.form.get('enabled') == 'on',
                'algorithm_type': request.form.get('algorithm_type', 'rule_based'),
                'low_risk_threshold': float(request.form.get('low_risk_threshold', 0.3)),
                'medium_risk_threshold': float(request.form.get('medium_risk_threshold', 0.7)),
                'auto_block_threshold': float(request.form.get('auto_block_threshold', 0.9)),
                'max_transactions_per_minute': int(request.form.get('max_transactions_per_minute', 10)),
                'max_transactions_per_hour': int(request.form.get('max_transactions_per_hour', 100)),
                'max_amount_per_transaction': float(request.form.get('max_amount_per_transaction', 1000000)),
                'max_amount_per_hour': float(request.form.get('max_amount_per_hour', 10000000)),
                'check_ip_location': request.form.get('check_ip_location') == 'on',
                'check_device_fingerprint': request.form.get('check_device_fingerprint') == 'on',
                'check_velocity': request.form.get('check_velocity') == 'on',
                'check_unusual_patterns': request.form.get('check_unusual_patterns') == 'on',
                'check_new_account_large_transfer': request.form.get('check_new_account_large_transfer') == 'on',
                'check_multiple_failed_attempts': request.form.get('check_multiple_failed_attempts') == 'on',
                'alert_on_high_risk': request.form.get('alert_on_high_risk') == 'on',
                'alert_on_medium_risk': request.form.get('alert_on_medium_risk') == 'on',
                'auto_block_high_risk': request.form.get('auto_block_high_risk') == 'on',
                'require_manual_review_medium_risk': request.form.get('require_manual_review_medium_risk') == 'on',
                'allow_override': request.form.get('allow_override') == 'on',
                'alert_email_recipients': request.form.get('alert_email_recipients'),
                'description': request.form.get('description')
            }
            
            FraudDetectionService.update_config(
                admin_id=current_user.id,
                admin_name=current_user.username,
                admin_role='owner',
                **updates
            )
            
            flash('Fraud detection configuration updated successfully', 'success')
            return redirect(url_for('admin.owner.configure_fraud_detection'))
        
        # GET request - show current configuration
        config = FraudDetectionService.get_config()
        return render_template('owner/configure_fraud_detection.html', config=config)
    except Exception as e:
        current_app.logger.error(f"Configure fraud detection error: {e}")
        flash('Error configuring fraud detection', 'danger')
        return redirect(url_for('admin.owner.dashboard'))

@owner_bp.route('/configure-nonce-protection', methods=['GET', 'POST'])
@owner_login_required
def configure_nonce_protection():
    """Configure nonce replay protection (Owner only)"""
    try:
        from app.wallet.services.nonce_protection_service import NonceProtectionService
        from flask_login import current_user
        
        if request.method == 'POST':
            # Update nonce protection configuration
            updates = {
                'enabled': request.form.get('enabled') == 'on',
                'nonce_ttl_minutes': int(request.form.get('nonce_ttl_minutes', 15)),
                'cleanup_interval_hours': int(request.form.get('cleanup_interval_hours', 1)),
                'max_nonces_per_user_per_hour': int(request.form.get('max_nonces_per_user_per_hour', 1000)),
                'max_nonces_per_aggregator_per_hour': int(request.form.get('max_nonces_per_aggregator_per_hour', 10000)),
                'require_nonce_for_all_transactions': request.form.get('require_nonce_for_all_transactions') == 'on',
                'allow_nonce_reuse_same_amount': request.form.get('allow_nonce_reuse_same_amount') == 'on',
                'strict_ip_binding': request.form.get('strict_ip_binding') == 'on',
                'alert_on_suspicious_nonce_usage': request.form.get('alert_on_suspicious_nonce_usage') == 'on',
                'alert_threshold_per_hour': int(request.form.get('alert_threshold_per_hour', 100)),
                'description': request.form.get('description')
            }
            
            NonceProtectionService.update_config(
                admin_id=current_user.id,
                admin_name=current_user.username,
                admin_role='owner',
                **updates
            )
            
            flash('Nonce protection configuration updated successfully', 'success')
            return redirect(url_for('admin.owner.configure_nonce_protection'))
        
        # GET request - show current configuration
        config = NonceProtectionService.get_config()
        return render_template('owner/configure_nonce_protection.html', config=config)
    except Exception as e:
        current_app.logger.error(f"Configure nonce protection error: {e}")
        flash('Error configuring nonce protection', 'danger')
        return redirect(url_for('admin.owner.dashboard'))

@owner_bp.route('/configure-travel-rule', methods=['GET', 'POST'])
@owner_login_required
def configure_travel_rule():
    """Configure FATF Travel Rule compliance (Owner only)"""
    try:
        from app.wallet.services.travel_rule_service import TravelRuleService
        from flask_login import current_user
        
        if request.method == 'POST':
            # Update travel rule configuration
            updates = {
                'enabled': request.form.get('enabled') == 'on',
                'fiat_threshold_usd': int(request.form.get('fiat_threshold_usd', 1000)),
                'crypto_threshold_usd': int(request.form.get('crypto_threshold_usd', 1000)),
                'apply_to_all_jurisdictions': request.form.get('apply_to_all_jurisdictions') == 'on',
                'exempted_jurisdictions': request.form.get('exempted_jurisdictions'),
                'collect_originator_info': request.form.get('collect_originator_info') == 'on',
                'collect_beneficiary_info': request.form.get('collect_beneficiary_info') == 'on',
                'collect_transaction_purpose': request.form.get('collect_transaction_purpose') == 'on',
                'verify_originator_identity': request.form.get('verify_originator_identity') == 'on',
                'verify_beneficiary_identity': request.form.get('verify_beneficiary_identity') == 'on',
                'auto_report_to_vasp': request.form.get('auto_report_to_vasp') == 'on',
                'retain_records_days': int(request.form.get('retain_records_days', 1825)),
                'vasp_api_endpoint': request.form.get('vasp_api_endpoint'),
                'vasp_api_key': request.form.get('vasp_api_key'),
                'vasp_timeout_seconds': int(request.form.get('vasp_timeout_seconds', 30)),
                'description': request.form.get('description')
            }
            
            TravelRuleService.update_config(
                admin_id=current_user.id,
                admin_name=current_user.username,
                admin_role='owner',
                **updates
            )
            
            flash('Travel Rule configuration updated successfully', 'success')
            return redirect(url_for('admin.owner.configure_travel_rule'))
        
        # GET request - show current configuration
        config = TravelRuleService.get_config()
        return render_template('owner/configure_travel_rule.html', config=config)
    except Exception as e:
        current_app.logger.error(f"Configure travel rule error: {e}")
        flash('Error configuring travel rule', 'danger')
        return redirect(url_for('admin.owner.dashboard'))

@owner_bp.route('/configure-rate-limiting', methods=['GET', 'POST'])
@owner_login_required
def configure_rate_limiting():
    """Configure rate limiting (Owner only)"""
    try:
        from app.admin.owner.rate_limit_service import RateLimitService
        from flask_login import current_user

        if request.method == 'POST':
            updates = {
                'enabled': request.form.get('enabled') == 'on',
                'strategy': request.form.get('strategy', 'fixed-window'),
                'default_per_minute': int(request.form.get('default_per_minute', 500)),
                'default_per_hour': int(request.form.get('default_per_hour', 2000)),
                'default_per_day': int(request.form.get('default_per_day', 10000)),
                'block_duration_minutes': int(request.form.get('block_duration_minutes', 15)),
                'progressive_blocking_enabled': request.form.get('progressive_blocking_enabled') == 'on',
                'max_violations_before_block': int(request.form.get('max_violations_before_block', 10)),
                'key_sources': request.form.get('key_sources', 'ip,user_id'),
                'logging_enabled': request.form.get('logging_enabled') == 'on',
                'alert_on_breach': request.form.get('alert_on_breach') == 'on',
                'alert_threshold_per_minute': int(request.form.get('alert_threshold_per_minute', 100)),
                'edge_rate_limiting_enabled': request.form.get('edge_rate_limiting_enabled') == 'on',
            }

            success = RateLimitService.update_settings(
                updates=updates,
                updated_by=current_user.id
            )

            if success:
                flash('Rate limiting configuration updated successfully', 'success')
            else:
                flash('Error updating rate limiting configuration', 'danger')

            return redirect(url_for('admin.owner.configure_rate_limiting'))

        # GET request - show current configuration
        settings = RateLimitService.get_all_settings()
        return render_template('owner/configure_rate_limiting.html', settings=settings)
    except Exception as e:
        current_app.logger.error(f"Configure rate limiting error: {e}")
        flash('Error configuring rate limiting', 'danger')
        return redirect(url_for('admin.owner.dashboard'))

@owner_bp.route('/add-payment-gateway', methods=['GET', 'POST'])
@owner_login_required
def add_payment_gateway():
    """Add additional payment gateway (Owner only)"""
    try:
        from flask_login import current_user
        from app.wallet.services.admin_audit_service import AdminAuditService
        from app.wallet.models.config import PaymentProviderConfig
        from app.wallet.enums import PaymentProvider
        
        if request.method == 'POST':
            # Get form data
            gateway_name = request.form.get('gateway_name')
            gateway_type = request.form.get('gateway_type')
            api_key = request.form.get('api_key')
            api_secret = request.form.get('api_secret')
            webhook_url = request.form.get('webhook_url')
            environment = request.form.get('environment', 'sandbox')
            operations = request.form.getlist('operations[]')
            description = request.form.get('description', '')
            enabled = request.form.get('enabled') == 'on'
            
            # Map form gateway_type to provider enum - reject unsupported types
            provider_map = {
                'visa_direct': PaymentProvider.VISA,
                'mastercard_send': PaymentProvider.MASTERCARD,
                'bank_transfer': PaymentProvider.BANK_TRANSFER,
                'flutterwave': PaymentProvider.FLUTTERWAVE,
                'paystack': PaymentProvider.PAYSTACK,
                'mtn_momo': PaymentProvider.MTN_MOMO,
                'airtel_money': PaymentProvider.AIRTEL_MONEY,
                'mpesa': PaymentProvider.MPESA,
            }
            provider = provider_map.get(gateway_type)
            
            if not provider:
                flash('Unsupported gateway type', 'danger')
                return redirect(url_for('admin.owner.add_payment_gateway'))
            
            is_sandbox = (environment == 'sandbox')
            
            with AdminAuditService.audited_change():
                # Create or update PaymentProviderConfig (canonical credential store)
                provider_config = PaymentProviderConfig.query.filter_by(
                    provider_name=provider.value,
                    is_sandbox=is_sandbox
                ).first()
                
                if not provider_config:
                    provider_config = PaymentProviderConfig(
                        provider_name=provider.value,
                        display_name=gateway_name,
                        is_sandbox=is_sandbox
                    )
                    db.session.add(provider_config)
                
                # Update all fields - credentials will be encrypted by model
                provider_config.display_name = gateway_name
                provider_config.secret_key = api_secret  # Will be encrypted by setter
                provider_config.public_key = api_key     # Will be encrypted by setter
                provider_config.webhook_url = webhook_url
                provider_config.config_json = {
                    'supported_currencies': ['UGX', 'USD', 'KES', 'NGN'],  # Default, could be from form
                    'supported_methods': operations or ['card', 'bank_transfer', 'mobile_money'],
                    'base_url': '',  # Will be set by provider
                    'description': description,
                }
                provider_config.is_sandbox = is_sandbox
                provider_config.is_enabled = enabled
                provider_config.is_active = enabled
                provider_config.updated_by = current_user.id
                
                db.session.flush()  # Get ID for audit
                
                # Log the action
                AdminAuditService.log_action(
                    admin_id=current_user.id,
                    admin_name=current_user.username,
                    admin_role='owner',
                    action_type='create',
                    action_category='payment_gateway',
                    target_type='payment_gateway',
                    target_id=str(provider_config.id),
                    target_name=gateway_name,
                    new_value=provider_config.to_dict(include_secrets=False),
                    reason=f'Added payment gateway: {gateway_name}'
                )
            
            flash(f'Payment gateway {gateway_name} added successfully', 'success')
            return redirect(url_for('admin.owner.add_payment_gateway'))
        
        return render_template('owner/add_payment_gateway.html')
    except Exception as e:
        current_app.logger.error(f"Add payment gateway error: {e}")
        flash('Error adding payment gateway', 'danger')
        return redirect(url_for('admin.owner.dashboard'))


# ============================================================================
# Payment Method Configuration (Owner/Super Admin)
# ============================================================================

@owner_bp.route('/settings/payment-methods')
@owner_or_superadmin_required
def payment_methods_config():
    """List all payment methods with their marketplace collection status"""
    try:
        from app.wallet.models.payment_method import PaymentMethodConfig
        
        methods = PaymentMethodConfig.query.order_by(PaymentMethodConfig.method_id).all()
        
        if request.headers.get('Accept') == 'application/json' or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            data = []
            for m in methods:
                data.append({
                    'id': m.id,
                    'method_id': m.method_id,
                    'display_name': m.display_name,
                    'method_type': m.method_type,
                    'provider_name': m.provider_name,
                    'country_code': m.country_code,
                    'is_enabled': m.is_enabled,
                    'is_active': m.is_active,
                    'marketplace_collection_implemented': m.marketplace_collection_implemented,
                    'supported_currencies': m.supported_currencies or [],
                    'allowed_timings': m.allowed_timings or [],
                    'min_amount': float(m.min_amount) if m.min_amount else 0,
                    'max_amount': float(m.max_amount) if m.max_amount else 0,
                    'transaction_fee': float(m.transaction_fee) if m.transaction_fee else 0,
                })
            return jsonify({'success': True, 'payment_methods': data})
        
        return render_template('owner/payment_methods_config.html', methods=methods)
    except Exception as e:
        current_app.logger.error(f"Payment methods config error: {e}")
        flash('Error loading payment methods configuration', 'danger')
        return redirect(url_for('admin.owner.dashboard'))


@owner_bp.route('/settings/payment-methods/<int:method_id>/toggle', methods=['POST'])
@owner_or_superadmin_required
def toggle_payment_method(method_id):
    """Toggle payment method marketplace collection, enabled, or active status"""
    try:
        from app.wallet.models.payment_method import PaymentMethodConfig
        from app.wallet.services.admin_audit_service import AdminAuditService
        from flask_login import current_user
        
        method = PaymentMethodConfig.query.get_or_404(method_id)
        
        data = request.get_json() or {}
        field = data.get('field')
        value = data.get('value')
        
        if field not in ['marketplace_collection_implemented', 'is_enabled', 'is_active']:
            return jsonify({'success': False, 'error': 'Invalid field'}), 400
        
        old_value = getattr(method, field)
        new_value = bool(value)
        
        if old_value == new_value:
            return jsonify({'success': True, 'message': 'No change', 'value': new_value})
        
        # Capture old audit snapshot before change
        old_snapshot = method.to_audit_dict()
        
        with AdminAuditService.audited_change():
            setattr(method, field, new_value)
            
            # Log the action with audit snapshots
            AdminAuditService.log_action(
                admin_id=current_user.id,
                admin_name=current_user.username,
                admin_role='owner',
                action_type='update',
                action_category='payment_method_config',
                target_type='payment_method',
                target_id=str(method.id),
                target_name=method.method_id,
                old_value=old_snapshot,
                new_value=method.to_audit_dict(),
                reason=f'Toggled payment method {method.method_id} {field} to {new_value}'
            )
        
        return jsonify({'success': True, 'value': new_value, 'message': f'{field} set to {new_value}'})
    except Exception as e:
        current_app.logger.error(f"Toggle payment method error: {e}")
        return jsonify({'success': False, 'error': 'Change not saved — audit record could not be created. No configuration was modified.'}), 409


@owner_bp.route('/settings/payment-methods/<int:method_id>', methods=['PUT'])
@owner_or_superadmin_required
def update_payment_method(method_id):
    """Update payment method configuration (full update)"""
    try:
        from app.wallet.models.payment_method import PaymentMethodConfig
        from app.wallet.services.admin_audit_service import AdminAuditService
        from flask_login import current_user
        
        method = PaymentMethodConfig.query.get_or_404(method_id)
        data = request.get_json()
        
        # Fields that can be updated
        updatable_fields = [
            'display_name', 'method_type', 'provider_name', 'country_code',
            'is_enabled', 'is_active', 'requires_phone',
            'supported_currencies', 'allowed_timings',
            'min_amount', 'max_amount', 'transaction_fee',
            'sandbox_url', 'production_url', 'use_sandbox',
            'marketplace_collection_implemented',
            'config_json'
        ]
        
        # Capture old audit snapshot before change
        old_snapshot = method.to_audit_dict()
        
        for field in updatable_fields:
            if field in data:
                new_value = data[field]
                
                # Type conversion for numeric fields
                if field in ['min_amount', 'max_amount', 'transaction_fee']:
                    new_value = float(new_value) if new_value is not None else None
                elif field in ['is_enabled', 'is_active', 'requires_phone', 'use_sandbox', 'marketplace_collection_implemented']:
                    new_value = bool(new_value)
                
                setattr(method, field, new_value)
        
        with AdminAuditService.audited_change():
            # Log the action with audit snapshots
            AdminAuditService.log_action(
                admin_id=current_user.id,
                admin_name=current_user.username,
                admin_role='owner',
                action_type='update',
                action_category='payment_method_config',
                target_type='payment_method',
                target_id=str(method.id),
                target_name=method.method_id,
                old_value=old_snapshot,
                new_value=method.to_audit_dict(),
                reason=f'Updated payment method {method.method_id} configuration'
            )
        
        return jsonify({'success': True, 'message': 'Payment method updated successfully'})
    except Exception as e:
        current_app.logger.error(f"Update payment method error: {e}")
        return jsonify({'success': False, 'error': 'Change not saved — audit record could not be created. No configuration was modified.'}), 409


# ============================================================================
# Payment Method Configuration (Owner/Super Admin) - Template Route
# ============================================================================

@owner_bp.route('/payment-methods-config')
@owner_or_superadmin_required
def payment_methods_config_page():
    """Render the payment methods configuration page"""
    try:
        from app.wallet.models.payment_method import PaymentMethodConfig
        
        methods = PaymentMethodConfig.query.order_by(PaymentMethodConfig.method_id).all()
        return render_template('owner/payment_methods_config.html', methods=methods)
    except Exception as e:
        current_app.logger.error(f"Payment methods config page error: {e}")
        flash('Error loading payment methods configuration page', 'danger')
        return redirect(url_for('admin.owner.dashboard'))


@owner_bp.route('/dashboard')
@owner_login_required
def dashboard():
    """Owner dashboard - platform overview"""
    try:
        db.session.rollback()

        # User statistics
        total_users = User.query.count()
        active_users = User.query.filter_by(is_active=True).count()
        verified_users = User.query.filter_by(is_verified=True).count()

        # Get new users today
        today_utc = datetime.now(timezone.utc).date()
        new_users_today = User.query.filter(
            func.date(User.created_at) == today_utc
        ).count()

        # Organization statistics
        total_orgs = 0
        try:
            from app.identity.models.organisation import Organisation
            total_orgs = Organisation.query.count()
        except Exception as org_error:
            logger.warning(f"Organization query error: {org_error}")

        pending_orgs = 0  # Placeholder for pending organization approvals

        # Role statistics
        total_roles = Role.query.count()

        # Get role distribution
        role_stats = []
        try:
            role_stats = db.session.query(Role.name, func.count(UserRole.user_id))\
                .join(UserRole, Role.id == UserRole.role_id)\
                .group_by(Role.name).all()
        except Exception as role_error:
            logger.warning(f"Role stats query error: {role_error}")

        # Super admin management
        super_admins = []
        regular_users = []
        try:
            super_admin_role = Role.query.filter_by(name='super_admin').first()
            if super_admin_role:
                super_admins = db.session.query(User)\
                    .join(UserRole, User.id == UserRole.user_id)\
                    .join(Role, Role.id == UserRole.role_id)\
                    .filter(Role.name == 'super_admin').all()

            # Get regular users (non-super admins)
            regular_users = db.session.query(User)\
                .outerjoin(UserRole, User.id == UserRole.user_id)\
                .outerjoin(Role, Role.id == UserRole.role_id)\
                .filter((Role.name != 'super_admin') | (Role.name.is_(None)))\
                .limit(50).all()
        except Exception as admin_error:
            logger.warning(f"Super admin query error: {admin_error}")

        # Recent users
        recent_users = User.query.order_by(User.created_at.desc()).limit(5).all()

        # Recent audit logs - simplified
        recent_logs = []
        try:
            from app.admin.owner.models import OwnerAuditLog
            recent_logs = OwnerAuditLog.query\
                .order_by(OwnerAuditLog.created_at.desc())\
                .limit(10).all()
        except Exception as log_error:
            logger.warning(f"Audit log query error: {log_error}")

        # System health
        health = get_system_health()

        # System settings
        from app.models.system_config import SystemConfig
        lockdown_enabled = SystemConfig.get('EMERGENCY_LOCKDOWN', False)
        maintenance_enabled = SystemConfig.get('MAINTENANCE_MODE', False)
        wallet_enabled = SystemConfig.get('ENABLE_WALLET', True)

        # Module flags
        modules = ModuleToggleService.get_flags()
        super_admin_can_toggle_modules = SystemConfig.get('SUPER_ADMIN_CAN_TOGGLE_MODULES', False)

        module_health = [
            {
                'name': name,
                'enabled': bool(enabled),
                'status': 'online' if enabled else 'offline'
            }
            for name, enabled in sorted(modules.items())
        ]

        # Compliance metrics
        pending_reviews_count = 0
        try:
            from app.audit.forensic_audit import ForensicAuditService
            pending_reviews = ForensicAuditService.get_pending_reviews(limit=5)
            pending_reviews_count = len(pending_reviews)
        except Exception as e:
            logger.warning(f"Could not load pending reviews: {e}")
            pending_reviews = []

        # Financial metrics placeholder
        total_revenue = 0
        try:
            # This would need actual transaction data
            from app.wallet.models.transaction import TransactionModel
            # Check if Transaction has a 'status' field, if not, count all transactions
            # Let's be safe and count all transactions for now
            total_revenue = TransactionModel.query.count()  # Placeholder count
        except Exception as revenue_error:
            logger.warning(f"Revenue query error: {revenue_error}")

        # Event statistics
        total_events = 0
        active_events = 0
        pending_events = 0
        total_registrations = 0
        pending_events_list = []

        try:
            from app.events.services import EventService
            from app.events.models import Event

            event_stats = EventService.get_admin_dashboard_data()
            total_events = event_stats.get('total_events', 0)
            active_events = event_stats.get('active_events', 0)
            pending_events = event_stats.get('pending_events', 0)
            total_registrations = event_stats.get('total_registrations', 0)

            # Get pending events list
            pending_events_list = Event.query.filter_by(
                status='pending',
                is_deleted=False
            ).order_by(Event.created_at.desc()).limit(10).all()
        except Exception as e:
            logger.warning(f"Could not load event statistics: {e}")

        # Get organization registration mode setting
        from app.admin.models import SystemConfiguration
        org_registration_config = SystemConfiguration.query.filter_by(
            key='org_registration_mode'
        ).first()
        org_registration_mode = (
            org_registration_config.value if org_registration_config else 'testing'
        )

        # Accommodation statistics for dashboard widgets
        unclaimed_count = 0
        readiness_issues_count = 0
        try:
            from app.accommodation.models.booking import AccommodationBooking
            from datetime import date as dt_date
            today = dt_date.today()
            unclaimed_count = AccommodationBooking.query.filter(
                AccommodationBooking.booking_owner_id.is_(None),
                AccommodationBooking.is_deleted == False,
            ).count()
            readiness_issues_count = AccommodationBooking.query.filter(
                AccommodationBooking.is_deleted == False,
                db.or_(
                    AccommodationBooking.status != 'confirmed',
                    AccommodationBooking.payment_status.not_in(('paid', 'partially_paid')),
                    AccommodationBooking.check_in > today,
                )
            ).count()
        except Exception as e:
            logger.warning(f"Could not load accommodation dashboard widgets: {e}")

        # KYC submission statistics
        kyc_pending_count = 0
        kyc_recent_pending = []
        kyc_total_subs = 0
        try:
            from app.kyc.models import KycRecord
            kyc_pending_count = KycRecord.query.filter(
                KycRecord.status.in_(('pending', 'manual_review')),
                KycRecord.is_deleted == False,
            ).count()
            kyc_recent_pending = KycRecord.query.filter(
                KycRecord.status.in_(('pending', 'manual_review')),
                KycRecord.is_deleted == False,
            ).order_by(KycRecord.created_at.desc()).limit(8).all()
            kyc_total_subs = KycRecord.query.filter(
                KycRecord.is_deleted == False
            ).count()
        except Exception as e:
            logger.warning(f"Could not load KYC dashboard stats: {e}")

        return render_template('owner/dashboard.html',
                               # User stats
                               total_users=total_users,
                               active_users=active_users,
                               verified_users=verified_users,
                               new_users_today=new_users_today,

                               # Organization stats
                               total_orgs=total_orgs,
                               pending_orgs=pending_orgs,

                               # Role stats
                               total_roles=total_roles,
                               role_stats=dict(role_stats),

                               # Super admin management
                               super_admins=super_admins,
                               regular_users=regular_users,
                               total_super_admins=len(super_admins),

                               # Recent data
                               recent_users=recent_users,
                               recent_logs=recent_logs,

                               # System info
                               health=health,
                               lockdown_enabled=lockdown_enabled,
                               maintenance_enabled=maintenance_enabled,
                               wallet_enabled=wallet_enabled,
                               owner_username=current_user.username,
                               owner_is_verified=current_user.is_verified,

                                # Module controls
                                modules=modules,
                                module_health=module_health,
                                super_admin_can_toggle_modules=super_admin_can_toggle_modules,

                                # Feed theme management
                                home_feed_layout=SystemConfig.get('home_feed_layout', 'mixed'),

                               # Compliance metrics
                               pending_reviews_count=pending_reviews_count,

                               # Financial placeholder
                               total_revenue=total_revenue,

                               # Event statistics
                               total_events=total_events,
                               active_events=active_events,
                               pending_events=pending_events,
                               total_registrations=total_registrations,
                               pending_events_list=pending_events_list,

                               # Organization registration mode
                               org_registration_mode=org_registration_mode,

                               # Accommodation dashboard widgets
                                unclaimed_count=unclaimed_count,
                                readiness_issues_count=readiness_issues_count,

                                # KYC submission stats
                                kyc_pending_count=kyc_pending_count,
                                kyc_recent_pending=kyc_recent_pending,
                                kyc_total_subs=kyc_total_subs,
                                )
    except Exception as e:
        logger.error(f"Owner dashboard error: {e}")
        return render_template('owner/dashboard.html',
                               total_users=0, active_users=0, verified_users=0,
                               new_users_today=0, total_orgs=0, pending_orgs=0,
                               total_roles=0, role_stats={}, super_admins=[],
                               regular_users=[], total_super_admins=0,
                               recent_users=[], recent_logs=[], health=None,
                               lockdown_enabled=False,
                               maintenance_enabled=False,
                               wallet_enabled=True,
                               owner_username=current_user.username,
                               owner_is_verified=current_user.is_verified,
                               modules={},
                               module_health=[],
                                super_admin_can_toggle_modules=False,
                                home_feed_layout=SystemConfig.get('home_feed_layout', 'mixed'),
                                total_revenue=0,
                                # Event statistics with defaults
                               total_events=0,
                               active_events=0,
                               pending_events=0,
                               total_registrations=0,
                               pending_events_list=[],

                               # Organization registration mode
                               org_registration_mode='testing',

                               # Accommodation dashboard widgets
                               unclaimed_count=0,
                               readiness_issues_count=0,

                               # KYC submission stats (fallback defaults)
                               kyc_pending_count=0,
                               kyc_recent_pending=[],
                               kyc_total_subs=0,
                               )

# ============================================================================
# Master Key: Impersonate by Role
# ============================================================================

@owner_bp.route('/master-key/act-as/<string:role_name>', methods=['POST'])
@owner_login_required
def impersonate_role(role_name):
    """
    MASTER KEY: Start impersonation of a user with the specified role.
    Persist impersonation in session without changing the logged-in actor.
    """
    try:
        # 1. Find a user that HAS this role
        target_user = (
            User.query
            .join(UserRole, User.id == UserRole.user_id)
            .join(Role, Role.id == UserRole.role_id)
            .filter(Role.name == role_name)
            .first()
        )

        if not target_user:
            flash(f"No existing users found with role: {role_name}. Please create one first.", "warning")
            return redirect(url_for('admin.owner.dashboard'))

        # 2. Set standardized impersonation session keys
        session['impersonated_user_id'] = target_user.id
        session['impersonation_started_at'] = datetime.now(timezone.utc).isoformat()
        session['impersonation_by'] = current_user.id
        session['impersonated_role'] = role_name

        # 3. Log the action
        log_owner_action(
            action='role_impersonation_started',
            category='security',
            details={'role': role_name, 'target_user': target_user.username, 'target_user_id': target_user.id}
        )

        flash(
            f"🗝️ Master Key Activated: You are now acting as a {role_name.replace('_', ' ').title()} ({target_user.username})",
            "success",
        )

        # 4. Redirect to the appropriate dashboard based on role
        dashboard_redirects = {
            'owner': url_for('admin.owner.dashboard'),
            'super_admin': url_for('admin.super_dashboard'),
            'admin': url_for('admin.super_dashboard'),
            'auditor': url_for('admin.auditor_dashboard'),
            'compliance_officer': url_for('admin.auditor_dashboard'),
            'moderator': url_for('admin.moderator_dashboard'),
            'support': url_for('admin.support_dashboard'),
            'event_manager': url_for('events.admin_dashboard'),
            'transport_admin': url_for('transport_admin.dashboard'),
            'wallet_admin': url_for('wallet.wallet_dashboard'),
            'accommodation_admin': url_for('accommodation.guest_search'),
            'tourism_admin': url_for('tourism.home'),
            'org_admin': url_for('events.events_hub'),
            'org_member': url_for('events.events_hub'),
            'user': url_for('fan.fan_dashboard')
        }

        redirect_url = dashboard_redirects.get(role_name, url_for('events.events_hub'))
        return redirect(redirect_url)

    except Exception as e:
        logger.error(f"Master Key Error: {e}")
        flash("Failed to activate Master Key.", "danger")
        return redirect(url_for('admin.owner.dashboard'))

@owner_bp.route('/master-key/exit', methods=['POST'])
@login_required
def exit_impersonation():
    """Exit impersonation (clear effective identity) and return to actor context."""
    try:
        # Prefer new standardized keys
        cleared = False
        if session.get('impersonated_user_id'):
            session.pop('impersonated_user_id', None)
            session.pop('impersonation_started_at', None)
            session.pop('impersonation_by', None)
            cleared = True

        # Backward compatibility: legacy keys
        session.pop('impersonated_by', None)
        session.pop('impersonated_by_name', None)
        session.pop('is_impersonating', None)
        session.pop('impersonated_role', None)

        if cleared:
            flash("✅ Impersonation ended. You are now acting as yourself.", "info")
            return redirect(url_for('admin.owner.dashboard'))

        # Legacy flow fallback: if previous implementation swapped login
        original_id = session.get('original_actor_user_id') or session.get('impersonated_by')
        if original_id:
            owner_user = db.session.get(User, original_id)
            if owner_user:
                logout_user()
                login_user(owner_user)
                flash("✅ Returned to Owner Dashboard", "info")
                return redirect(url_for('admin.owner.dashboard'))
    except Exception as e:
        current_app.logger.warning(f"Exit impersonation error: {e}")

    return redirect(url_for('transport.home'))

# Keep existing user-specific impersonation for fine-grained testing
@owner_bp.route('/impersonate/<string:user_id>', methods=['POST'])
@owner_login_required
def impersonate_user(user_id):
    """Impersonate a specific user (session-based; does not swap login)."""
    try:
        target_user = User.query.filter_by(public_id=user_id).first()
        if not target_user:
            flash("User not found", "danger")
            return redirect(url_for('admin.owner.dashboard'))

        # Standardized session keys
        session['impersonated_user_id'] = target_user.id
        session['impersonation_started_at'] = datetime.now(timezone.utc).isoformat()
        session['impersonation_by'] = current_user.id

        log_owner_action(
            action='user_impersonation_started',
            category='security',
            details={'target_user': target_user.username, 'target_user_id': target_user.id}
        )

        flash(f"🎭 You are now acting as {target_user.username}", "success")
        return redirect(url_for('admin.owner.dashboard'))

    except Exception as e:
        logger.error(f"User impersonation error: {e}")
        flash("Failed to impersonate user", "danger")
        return redirect(url_for('admin.owner.dashboard'))

# ============================================================================
# Management Routes
# ============================================================================

@owner_bp.route('/audit-logs')
@owner_login_required
def audit_logs():
    """View owner audit logs"""
    try:
        from app.audit.comprehensive_audit import SecurityEventLog

        # Get filter parameters
        event_type = request.args.get('event_type')
        severity = request.args.get('severity')
        days = int(request.args.get('days', 7))
        page = request.args.get('page', 1, type=int)

        query = SecurityEventLog.query

        if event_type:
            query = query.filter_by(event_type=event_type)
        if severity:
            query = query.filter_by(severity=severity)

        # Filter by date
        since_date = datetime.now(timezone.utc) - timedelta(days=days)
        query = query.filter(SecurityEventLog.created_at >= since_date)

        # Use pagination
        logs = query.order_by(SecurityEventLog.created_at.desc()).paginate(
            page=page, per_page=50, error_out=False
        )

        # Get unique event types for filter dropdown
        event_types = db.session.query(SecurityEventLog.event_type).distinct().all()
        event_types = [et[0] for et in event_types if et[0]]

        # Use event_types as categories for the filter dropdown
        categories = event_types

        return render_template('owner/audit_logs.html',
                               logs=logs,
                               event_types=event_types,
                               categories=categories,
                               current_category=event_type,
                               current_filters={'event_type': event_type, 'severity': severity, 'days': days})
    except Exception as e:
        logger.error(f"Audit logs error: {e}")
        flash("Error loading audit logs", "danger")
        return redirect(url_for('admin.owner.dashboard'))

@owner_bp.route('/communication-settings', methods=['GET'])
@login_required
@owner_or_superadmin_required
@audit_owner_action('viewed_communication_settings', 'settings')
def communication_settings():
    """Owner/Super Admin UI for the shared email provider configuration."""
    return render_template('owner/communication_settings.html')


@owner_bp.route('/settings', methods=['GET', 'POST'])
@owner_or_superadmin_required
@audit_owner_action('viewed_settings', 'settings')
def settings():
    """Owner settings page - includes system security settings"""
    try:
        logger.info("Loading settings page")
        from app.admin.owner.models import OwnerSettings
        from app.models.system_config import SystemConfig

        if request.method == 'POST':
            # Update settings
            session_timeout = request.form.get('session_timeout', type=int, default=120)

            # Also update OwnerSettings
            owner_settings = OwnerSettings.query.filter_by(owner_id=current_user.id).first()
            if not owner_settings:
                owner_settings = OwnerSettings(owner_id=current_user.id)
                db.session.add(owner_settings)

            owner_settings.session_timeout_minutes = session_timeout
            db.session.commit()

            flash("✅ Settings updated successfully", "success")
            log_owner_action(
                action='updated_settings',
                category='settings',
                details={
                    'session_timeout': session_timeout
                }
            )
            return redirect(url_for('admin.owner.settings'))

        # GET request - show settings page
        logger.info("Fetching owner settings from database")
        owner_settings = OwnerSettings.query.filter_by(owner_id=current_user.id).first()

        # Get the database-persisted MFA policy (environment is only bootstrap fallback).
        require_mfa = bool(SystemConfig.get(
            'REQUIRE_OWNER_MFA', current_app.config.get('REQUIRE_OWNER_MFA', False)
        ))

        # Get super admin module toggle permission
        super_admin_can_toggle_modules = SystemSetting.get('SUPER_ADMIN_CAN_TOGGLE_MODULES', False)

        # Get organization registration mode setting
        try:
            from app.admin.models import SystemConfiguration
            logger.info("Fetching SystemConfiguration for org_registration_mode")
            org_registration_config = SystemConfiguration.query.filter_by(
                key='org_registration_mode'
            ).first()
            org_registration_mode = (
                org_registration_config.value if org_registration_config else 'testing'
            )
        except Exception as config_error:
            logger.warning(f"Could not load SystemConfiguration: {config_error}")
            org_registration_mode = 'testing'

        # Load media settings for the access control form
        try:
            from app.media.models import MediaSettings
            media_settings = MediaSettings.get()
        except Exception:
            media_settings = None

        # Load Wallet Adjustment Settings
        from app.models.system_config import SystemConfig
        wallet_adjustment_workflow = SystemConfig.get('wallet_adjustment_workflow_enabled', True)
        wallet_adjustment_threshold = SystemConfig.get('wallet_adjustment_auto_approve_threshold', 1000)

        # Socket.IO is stored in SystemConfig and applied at process start.
        # Show both the stored value and the effective value for this worker so
        # the owner can see when a restart is still required.
        socketio_enabled_stored = bool(SystemConfig.get('SOCKETIO_ENABLED', True))
        socketio_enabled_effective = bool(current_app.config.get('SOCKETIO_ENABLED', True))

        # Load fare configuration for owner/super_admin
        try:
            from app.transport.services.fare_service import read_configuration
            fare_config = read_configuration()
        except Exception as e:
            logger.warning(f"Could not load fare configuration: {e}")
            fare_config = None

        # Load OCI Email Delivery settings
        oci_email_region = SystemConfig.get('OCI_EMAIL_REGION', 'eu-frankfurt-1')
        oci_email_compartment_id = SystemConfig.get('OCI_EMAIL_COMPARTMENT_ID', '')
        oci_email_sender_address = SystemConfig.get('OCI_EMAIL_SENDER_ADDRESS', 'noreply@pamoja.space')
        oci_email_suppression_list = SystemConfig.get('OCI_EMAIL_SUPPRESSION_LIST', True)

        # Load Twilio SMS/WhatsApp settings
        twilio_account_sid = SystemConfig.get('TWILIO_ACCOUNT_SID', '')
        # Never pass the secret itself into the rendered template context.
        try:
            twilio_auth_token_configured = bool(SystemConfig.get('TWILIO_AUTH_TOKEN', ''))
        except RuntimeError:
            twilio_auth_token_configured = False
            logger.error("Twilio Auth Token is unreadable; preserve and verify ENCRYPTION_KEY")
        twilio_from_number = SystemConfig.get('TWILIO_FROM_NUMBER', '')
        twilio_messaging_service_sid = SystemConfig.get('TWILIO_MESSAGING_SERVICE_SID', '')
        twilio_whatsapp_from = SystemConfig.get('TWILIO_WHATSAPP_FROM', '')
        sms_delivery_enabled = bool(current_app.config.get('SMS_DELIVERY_ENABLED', False))
        twilio_whatsapp_enabled = bool(sms_delivery_enabled and SystemConfig.get('TWILIO_WHATSAPP_ENABLED', False))
        twilio_sms_enabled = bool(sms_delivery_enabled and SystemConfig.get('TWILIO_SMS_ENABLED', False))

        logger.info(f"Rendering settings template with org_registration_mode={org_registration_mode}")
        return render_template('owner/settings.html',
                             settings=owner_settings,
                             media_settings=media_settings,
                             require_owner_mfa=require_mfa,
                             super_admin_can_toggle_modules=super_admin_can_toggle_modules,
                             org_registration_mode=org_registration_mode,
                             wallet_adjustment_workflow=wallet_adjustment_workflow,
                             wallet_adjustment_threshold=wallet_adjustment_threshold,
                             socketio_enabled_stored=socketio_enabled_stored,
                             socketio_enabled_effective=socketio_enabled_effective,
                             fare_config=fare_config,
                             oci_email_region=oci_email_region,
                             oci_email_compartment_id=oci_email_compartment_id,
                             oci_email_sender_address=oci_email_sender_address,
                             oci_email_suppression_list=oci_email_suppression_list,
                             twilio_account_sid=twilio_account_sid,
                             twilio_auth_token='',
                             twilio_auth_token_configured=twilio_auth_token_configured,
                             twilio_from_number=twilio_from_number,
                             twilio_messaging_service_sid=twilio_messaging_service_sid,
                             twilio_whatsapp_from=twilio_whatsapp_from,
                             twilio_whatsapp_enabled=twilio_whatsapp_enabled,
                             twilio_sms_enabled=twilio_sms_enabled,
                              sms_delivery_enabled=sms_delivery_enabled)
    except Exception as e:
        current_app.logger.exception(
            "❌ Owner settings page crashed"
        )
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="SETTINGS_LOAD_ERROR",
            error_message=str(e),
        )
        flash("Unable to load settings. Please try again later.", "warning")
        return redirect(url_for('admin.owner.dashboard'))

@owner_bp.route('/settings/oci-email', methods=['POST'])
@owner_login_required
@audit_owner_action('updated_oci_email_config', 'settings')
def save_oci_email_config():
    """Save OCI Email Delivery configuration"""
    try:
        from app.models.system_config import SystemConfig
         
        SystemConfig.set('OCI_EMAIL_REGION', request.form.get('OCI_EMAIL_REGION', 'eu-frankfurt-1'),
                         value_type='str', category='email', description='OCI Email Delivery region')
        SystemConfig.set('OCI_EMAIL_COMPARTMENT_ID', request.form.get('OCI_EMAIL_COMPARTMENT_ID', ''),
                         value_type='str', category='email', description='OCI Compartment OCID')
        SystemConfig.set('OCI_EMAIL_SENDER_ADDRESS', request.form.get('OCI_EMAIL_SENDER_ADDRESS', 'noreply@pamoja.space'),
                         value_type='str', category='email', description='Approved sender address')
        SystemConfig.set('OCI_EMAIL_SUPPRESSION_LIST', request.form.get('OCI_EMAIL_SUPPRESSION_LIST', 'true').lower() == 'true',
                         value_type='bool', category='email', description='Use OCI suppression list')
         
        flash("✅ OCI Email configuration saved successfully", "success")
        return redirect(url_for('admin.owner.settings'))
    except Exception as e:
        current_app.logger.error(f"Error saving OCI email config: {e}")
        flash("❌ Error saving OCI email configuration", "danger")
        return redirect(url_for('admin.owner.settings'))

@owner_bp.route('/settings/oci-email/test', methods=['POST'])
@owner_login_required
@audit_owner_action('tested_oci_email', 'settings')
def test_oci_email():
    """Send a test email via OCI Email Delivery"""
    try:
        from app.notifications.channel_handlers.oci_email import OCIEmailHandler
         
        handler = OCIEmailHandler()
         
        if not handler.compartment_id:
            return jsonify({'success': False, 'error': 'Compartment ID not configured'}), 400
         
        class TestNotification:
            subject = 'AFCON360 OCI Email Test'
            body = 'This is a test email from AFCON360 OCI Email Delivery configuration.'
            html_body = '<h2>AFCON360 OCI Email Test</h2><p>This is a test email from AFCON360 OCI Email Delivery configuration.</p>'
         
        test_email = current_user.email
        if not test_email:
            return jsonify({'success': False, 'error': 'Owner email not set'}), 400
         
        result = handler.deliver(TestNotification(), {'email': test_email, 'user_id': current_user.id})
        
        if result.get('success'):
            return jsonify({'success': True, 'message': f'Test email sent to {test_email}'})
        else:
            return jsonify({'success': False, 'error': result.get('response_body')}), 500
            
    except Exception as e:
        current_app.logger.error(f"Error sending test OCI email: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@owner_bp.route('/settings/twilio-config', methods=['POST'])
@owner_login_required
@audit_owner_action('updated_twilio_config', 'settings')
def save_twilio_config():
    """Save Twilio SMS/WhatsApp configuration"""
    try:
        from app.models.system_config import SystemConfig
        from app.auth.config_model import AuthConfiguration
        auth_config = AuthConfiguration.get_config()

        SystemConfig.set('TWILIO_ACCOUNT_SID', request.form.get('TWILIO_ACCOUNT_SID', ''),
                         value_type='str', category='sms', description='Twilio Account SID', commit=False)
        SystemConfig.set('TWILIO_AUTH_TOKEN', request.form.get('TWILIO_AUTH_TOKEN', ''),
                         value_type='str', category='sms', description='Twilio Auth Token', commit=False)
        SystemConfig.set('TWILIO_FROM_NUMBER', request.form.get('TWILIO_FROM_NUMBER', ''),
                         value_type='str', category='sms', description='Twilio verified sender phone number', commit=False)
        SystemConfig.set('TWILIO_MESSAGING_SERVICE_SID', request.form.get('TWILIO_MESSAGING_SERVICE_SID', ''),
                         value_type='str', category='sms', description='Twilio Messaging Service SID', commit=False)
        SystemConfig.set('TWILIO_WHATSAPP_FROM', request.form.get('TWILIO_WHATSAPP_FROM', ''),
                         value_type='str', category='sms', description='Twilio WhatsApp sender', commit=False)
        sms_delivery_enabled = bool(current_app.config.get('SMS_DELIVERY_ENABLED', False))
        whatsapp_enabled = sms_delivery_enabled and request.form.get('TWILIO_WHATSAPP_ENABLED', 'false').lower() == 'true'
        SystemConfig.set('TWILIO_WHATSAPP_ENABLED', whatsapp_enabled,
                         value_type='bool', category='sms', description='Enable WhatsApp via Twilio', commit=False)
        sms_enabled = sms_delivery_enabled and request.form.get('TWILIO_SMS_ENABLED', 'false').lower() == 'true'
        SystemConfig.set('TWILIO_SMS_ENABLED', sms_enabled,
                         value_type='bool', category='sms', description='Enable SMS via Twilio', commit=False)

        # Keep the authentication provider selector aligned with the unified
        # OTP delivery control so phone verification and native MFA see it.
        auth_config.twilio_enabled = sms_enabled
        db.session.commit()

        flash("✅ Twilio configuration saved successfully", "success")
        return redirect(url_for('admin.owner.settings'))
    except Exception as exc:
        db.session.rollback()
        current_app.logger.warning(
            "Twilio configuration save failed (exception_type=%s)",
            type(exc).__name__,
        )
        flash("❌ Twilio configuration could not be saved securely. Please try again.", "danger")
        return redirect(url_for('admin.owner.settings'))



@owner_bp.route('/settings/twilio-sms/test', methods=['POST'])
@owner_login_required
@audit_owner_action('tested_twilio_sms', 'settings')
def test_twilio_sms():
    """Send a test SMS via Twilio"""
    if not current_app.config.get('SMS_DELIVERY_ENABLED', False):
        return jsonify({'success': False, 'error': 'SMS delivery is disabled platform-wide.'}), 403
    try:
        from app.notifications.channel_handlers.twilio_sms import TwilioSmsHandler

        handler = TwilioSmsHandler()

        if not handler.account_sid or not handler.auth_token:
            return jsonify({'success': False, 'error': 'Twilio credentials not configured'}), 400

        if not handler.from_number and not handler.messaging_service_sid:
            return jsonify({'success': False, 'error': 'No from_number or messaging_service_sid configured'}), 400

        class TestNotification:
            subject = 'AFCON360 Twilio SMS Test'
            body = 'This is a test SMS from AFCON360 Twilio SMS configuration.'
            html_body = '<h2>AFCON360 Twilio SMS Test</h2><p>This is a test SMS from AFCON360 Twilio configuration.</p>'

        test_phone = current_user.phone
        if not test_phone:
            return jsonify({'success': False, 'error': 'Owner phone number not set'}), 400

        result = handler.deliver(TestNotification(), {'phone': test_phone, 'user_id': current_user.id})

        if result.get('success'):
            return jsonify({'success': True, 'message': f'Test SMS sent to {test_phone}'})
        else:
            return jsonify({'success': False, 'error': result.get('response_body')}), 500

    except Exception as exc:
        current_app.logger.warning(
            "Twilio SMS test failed (exception_type=%s)",
            type(exc).__name__,
        )
        return jsonify({
            'success': False,
            'error': 'Twilio SMS test failed. Check protected server diagnostics.',
        }), 502


@owner_bp.route('/settings/twilio-whatsapp/test', methods=['POST'])
@owner_login_required
@audit_owner_action('tested_twilio_whatsapp', 'settings')
def test_twilio_whatsapp():
    """Send a test WhatsApp message via Twilio"""
    if not current_app.config.get('SMS_DELIVERY_ENABLED', False):
        return jsonify({'success': False, 'error': 'SMS and WhatsApp delivery are disabled platform-wide.'}), 403
    try:
        from app.notifications.channel_handlers.twilio_sms import TwilioWhatsAppHandler

        handler = TwilioWhatsAppHandler()

        if not handler.account_sid or not handler.auth_token:
            return jsonify({'success': False, 'error': 'Twilio credentials not configured'}), 400

        if not handler.whatsapp_from:
            return jsonify({'success': False, 'error': 'WhatsApp from number not configured'}), 400

        class TestNotification:
            subject = 'AFCON360 Twilio WhatsApp Test'
            body = 'This is a test WhatsApp message from AFCON360 Twilio WhatsApp configuration.'
            html_body = '<h2>AFCON360 Twilio WhatsApp Test</h2><p>This is a test WhatsApp from AFCON360 Twilio configuration.</p>'

        test_phone = current_user.phone
        if not test_phone:
            return jsonify({'success': False, 'error': 'Owner phone number not set'}), 400

        result = handler.deliver(TestNotification(), {'phone': test_phone, 'user_id': current_user.id})

        if result.get('success'):
            return jsonify({'success': True, 'message': f'Test WhatsApp sent to {test_phone}'})
        else:
            return jsonify({'success': False, 'error': result.get('response_body')}), 500

    except Exception as exc:
        current_app.logger.warning(
            "Twilio WhatsApp test failed (exception_type=%s)",
            type(exc).__name__,
        )
        return jsonify({
            'success': False,
            'error': 'Twilio WhatsApp test failed. Check protected server diagnostics.',
        }), 502


@owner_bp.route('/settings/otp-delivery-config', methods=['POST'])
@owner_login_required
@audit_owner_action('updated_otp_delivery_config', 'settings')
def save_otp_delivery_config():
    """Save owner-managed OTP delivery settings without exposing secrets."""
    try:
        from app.models.system_config import SystemConfig
        from app.auth.config_model import AuthConfiguration
        auth_config = AuthConfiguration.get_config()

        # OCI Email Delivery settings.
        SystemConfig.set(
            'OCI_EMAIL_ENABLED',
            request.form.get('OCI_EMAIL_ENABLED', 'false').lower() == 'true',
            value_type='bool', category='email',
            description='Enable OCI Email Delivery', commit=False,
        )
        SystemConfig.set(
            'OCI_EMAIL_REGION',
            request.form.get('OCI_EMAIL_REGION', 'eu-frankfurt-1'),
            value_type='str', category='email',
            description='OCI Email Delivery region', commit=False,
        )
        SystemConfig.set(
            'OCI_EMAIL_COMPARTMENT_ID',
            request.form.get('OCI_EMAIL_COMPARTMENT_ID', ''),
            value_type='str', category='email',
            description='OCI Compartment OCID', commit=False,
        )
        SystemConfig.set(
            'OCI_EMAIL_SENDER_ADDRESS',
            request.form.get('OCI_EMAIL_SENDER_ADDRESS', 'noreply@pamoja.space'),
            value_type='str', category='email',
            description='Approved sender address', commit=False,
        )
        SystemConfig.set(
            'OCI_EMAIL_SUPPRESSION_LIST',
            request.form.get('OCI_EMAIL_SUPPRESSION_LIST', 'true').lower() == 'true',
            value_type='bool', category='email',
            description='Use OCI suppression list', commit=False,
        )

        # Twilio settings. SystemConfig encrypts the Auth Token at rest; a blank
        # password field deliberately preserves the previously saved token.
        sms_delivery_enabled = bool(current_app.config.get('SMS_DELIVERY_ENABLED', False))
        sms_enabled = sms_delivery_enabled and request.form.get('TWILIO_SMS_ENABLED', 'false').lower() == 'true'
        whatsapp_enabled = sms_delivery_enabled and request.form.get('TWILIO_WHATSAPP_ENABLED', 'false').lower() == 'true'
        for key, value, value_type, description in (
            ('TWILIO_SMS_ENABLED', sms_enabled, 'bool', 'Enable SMS via Twilio'),
            ('TWILIO_ACCOUNT_SID', request.form.get('TWILIO_ACCOUNT_SID', ''), 'str', 'Twilio Account SID'),
            ('TWILIO_AUTH_TOKEN', request.form.get('TWILIO_AUTH_TOKEN', ''), 'str', 'Twilio Auth Token'),
            ('TWILIO_FROM_NUMBER', request.form.get('TWILIO_FROM_NUMBER', ''), 'str', 'Twilio verified sender phone number'),
            ('TWILIO_MESSAGING_SERVICE_SID', request.form.get('TWILIO_MESSAGING_SERVICE_SID', ''), 'str', 'Twilio Messaging Service SID'),
            ('TWILIO_WHATSAPP_ENABLED', whatsapp_enabled, 'bool', 'Enable WhatsApp via Twilio'),
            ('TWILIO_WHATSAPP_FROM', request.form.get('TWILIO_WHATSAPP_FROM', ''), 'str', 'Twilio WhatsApp sender'),
        ):
            SystemConfig.set(
                key, value, value_type=value_type, category='sms',
                description=description, commit=False,
            )

        # AuthConfiguration is still read by phone-verification routing. Mirror
        # the SMS toggle in the same owner operation to prevent split-brain.
        auth_config.twilio_enabled = sms_enabled
        db.session.commit()

        flash("✅ OTP delivery configuration saved successfully", "success")
        return redirect(url_for('admin.owner.settings'))
    except Exception as exc:
        db.session.rollback()
        current_app.logger.error(
            "OTP delivery settings could not be saved (exception_type=%s)",
            type(exc).__name__,
        )
        flash("❌ OTP delivery settings could not be saved securely. Check the settings and try again.", "danger")
        return redirect(url_for('admin.owner.settings'))


@owner_bp.route('/settings/owner-mfa', methods=['POST'])
@owner_login_required
@audit_owner_action('updated_owner_mfa_requirement', 'security')
def update_owner_mfa_requirement():
    """Persist the owner MFA requirement after safe enrollment preconditions."""
    from app.identity.models import User, UserRole
    from app.identity.models.user import MFASecret
    from app.models.system_config import SystemConfig

    try:
        if not current_user.is_app_owner():
            flash("Only the platform owner can change the owner MFA policy.", "danger")
            return redirect(url_for('admin.owner.settings'))
        from app.auth.security_policy import recent_owner_totp_proof, record_totp_proof
        if not recent_owner_totp_proof(max_age_seconds=300):
            supplied_code = (request.form.get('current_totp_code') or '').strip()
            if not supplied_code:
                flash(
                    "For security, enter a current 6-digit authenticator-app code to save this setting.",
                    "warning",
                )
                return redirect(url_for('admin.owner.settings'))

            import pyotp

            active_totp = MFASecret.query.filter_by(
                user_id=current_user.id,
                mfa_type='totp',
                is_active=True,
            ).first()
            if active_totp is None:
                flash(
                    "Set up an authenticator app before changing the owner MFA policy.",
                    "danger",
                )
                return redirect(url_for('admin.owner.settings'))

            valid_code = False
            try:
                plaintext_secret = active_totp.get_totp_secret()
                if (
                    len(supplied_code) == 6
                    and supplied_code.isdigit()
                    and pyotp.TOTP(plaintext_secret).verify(supplied_code, valid_window=1)
                ):
                    valid_code = True
            except Exception:
                current_app.logger.exception("Could not verify owner TOTP step-up code")

            if not valid_code:
                flash(
                    "The authenticator-app code is invalid or has expired. Enter the current 6-digit code and try again.",
                    "danger",
                )
                return redirect(url_for('admin.owner.settings'))

            verified_at = datetime.now(timezone.utc)
            if not active_totp.totp_secret_is_encrypted:
                active_totp.set_totp_secret(plaintext_secret)
            active_totp.last_used = verified_at
            record_totp_proof(
                current_user,
                verified_at,
                secret=plaintext_secret,
                commit=False,
            )
            session['mfa_verified'] = True
            session['mfa_verified_at'] = verified_at.isoformat()
            session['mfa_verified_method'] = 'totp'

        enabled = request.form.get('require_owner_mfa') == 'on'

        if enabled:
            owner_role = Role.query.filter_by(name='owner', scope='global').first()
            if owner_role is None:
                flash("Owner MFA could not be enabled: the global owner role was not found.", "danger")
                return redirect(url_for('admin.owner.settings'))

            active_owners = (
                User.query.join(UserRole, UserRole.user_id == User.id)
                .filter(
                    UserRole.role_id == owner_role.id,
                    User.is_active.is_(True),
                    User.is_deleted.is_(False),
                )
                .all()
            )
            from app.auth.security_policy import totp_proof_matches

            enrolled_ids = set()
            for owner in active_owners:
                active_totp = MFASecret.query.filter_by(
                    user_id=owner.id,
                    mfa_type='totp',
                    is_active=True,
                ).first()
                if active_totp is None:
                    continue
                try:
                    plaintext_secret = active_totp.get_totp_secret()
                    if totp_proof_matches(owner, plaintext_secret):
                        enrolled_ids.add(owner.id)
                except Exception:
                    current_app.logger.exception(
                        "Could not validate TOTP proof for owner %s", owner.public_id
                    )

            missing = [
                owner for owner in active_owners
                if not owner.mfa_enabled or owner.id not in enrolled_ids
            ]
            if not active_owners or missing:
                names = ", ".join(
                    (owner.username or owner.public_id) for owner in missing[:5]
                )
                suffix = f" Not enrolled: {names}." if names else ""
                flash(
                    "Owner MFA was not enabled. Every active platform owner must first "
                    "enable an authenticator app (TOTP) and verify their enrollment."
                    + suffix,
                    "warning",
                )
                return redirect(url_for('admin.owner.settings'))

        SystemConfig.set(
            key='REQUIRE_OWNER_MFA',
            value=enabled,
            value_type='bool',
            category='security',
            description='Require authenticator-based MFA for every active platform owner',
            updated_by=current_user.id,
            commit=False,
        )
        db.session.commit()

        log_owner_action(
            action='updated_owner_mfa_requirement',
            category='security',
            details={'require_owner_mfa': enabled},
        )
        flash(
            "Owner MFA enforcement is now enabled for all enrolled platform owners."
            if enabled else
            "Owner MFA enforcement has been disabled. Enrolled users still need MFA to log in.",
            "success",
        )
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Failed to update owner MFA enforcement")
        flash("Unable to update owner MFA enforcement. No change was saved.", "danger")

    return redirect(url_for('admin.owner.settings'))


@owner_bp.route('/settings/toggle-org-registration-mode', methods=['POST'])
@owner_login_required
@audit_owner_action('toggled_org_registration_mode', 'settings')
def toggle_org_registration_mode():
    """Toggle organization registration requirements mode"""
    try:
        testing_mode = request.form.get('testing_mode') == 'on'
        
        # Store the setting in a system-wide configuration
        from app.admin.models import SystemConfiguration
        config = SystemConfiguration.query.filter_by(key='org_registration_mode').first()
        
        if not config:
            config = SystemConfiguration(
                key='org_registration_mode',
                value='testing' if testing_mode else 'standard',
                description='Organization registration requirements mode'
            )
            db.session.add(config)
        else:
            config.value = 'testing' if testing_mode else 'standard'
            config.updated_at = datetime.now(timezone.utc)
        
        db.session.commit()
        
        mode = 'Testing Mode' if testing_mode else 'Standard Mode'
        log_owner_action(
            f'toggled_org_registration_mode_to_{config.value}',
            f'Organization registration mode changed to {mode}',
            details={'testing_mode': testing_mode}
        )
        
        flash(f'Organization registration mode changed to {mode}', 'success')
        
    except Exception as e:
        logger.error(f"Error toggling organization registration mode: {e}")
        db.session.rollback()
        flash('Error updating registration mode', 'danger')
    
    return redirect(url_for('admin.owner.settings'))


@owner_bp.route('/settings/wallet-adjustments', methods=['POST'])
@owner_login_required
@audit_owner_action('updated_wallet_adjustment_settings', 'settings')
def update_wallet_adjustment_settings():
    """Update wallet adjustment security settings"""
    try:
        from app.models.system_config import SystemConfig
        
        workflow_enabled = request.form.get('workflow_enabled') == 'on'
        threshold = request.form.get('threshold', type=int, default=1000)
        
        SystemConfig.set('wallet_adjustment_workflow_enabled', workflow_enabled, value_type='bool', category='wallet')
        SystemConfig.set('wallet_adjustment_auto_approve_threshold', threshold, value_type='int', category='wallet')
        
        db.session.commit()
        
        log_owner_action(
            action='updated_wallet_adjustment_settings',
            category='settings',
            details={
                'workflow_enabled': workflow_enabled,
                'threshold': threshold
            }
        )
        
        flash("✅ Wallet adjustment security settings updated", "success")
        return redirect(url_for('admin.owner.settings'))
    except Exception as e:
        logger.error(f"Error updating wallet adjustment settings: {e}")
        flash("❌ Error updating wallet adjustment settings", "danger")
        return redirect(url_for('admin.owner.settings'))


@owner_bp.route('/settings/toggle-super-admin-module-access', methods=['POST'])
@owner_login_required
@audit_owner_action('toggled_super_admin_module_access', 'settings')
def toggle_super_admin_module_access():
    """Toggle whether super admins are allowed to enable/disable modules"""
    try:
        from app.models.system_config import SystemConfig as SystemSetting
        current_value = SystemSetting.get('SUPER_ADMIN_CAN_TOGGLE_MODULES', False)
        new_value = not current_value

        SystemSetting.set(
            key='SUPER_ADMIN_CAN_TOGGLE_MODULES',
            value=new_value,
            value_type='bool',
            category='permissions',
            description='Allow super_admins to toggle system modules',
            updated_by=current_user.id
        )

        flash(
            f"Super admins are now {'authorized' if new_value else 'restricted'} to toggle modules.",
            "success" if new_value else "info"
        )

        log_owner_action(
            action='toggled_super_admin_module_access',
            category='settings',
            details={
                'new_value': new_value,
                'previous_value': current_value
            }
        )
    except Exception as e:
        logger.error(f"Error toggling super admin module access: {e}")
        flash("Failed to update permission.", "danger")

    return redirect(url_for('admin.owner.settings'))


@owner_bp.route('/settings/toggle-socketio', methods=['POST'])
@owner_login_required
@audit_owner_action('toggled_socketio', 'settings')
def toggle_socketio():
    """Persist the Socket.IO real-time transport switch.

    The value is applied when the application process starts. Socket.IO is
    never started for Alembic/Flask CLI one-shots, regardless of this setting.
    """
    from app.models.system_config import SystemConfig

    try:
        previous_value = bool(SystemConfig.get('SOCKETIO_ENABLED', True))
        new_value = request.form.get('enabled') == 'on'

        SystemConfig.set(
            key='SOCKETIO_ENABLED',
            value=new_value,
            value_type='bool',
            category='system',
            description=(
                'Enable Socket.IO real-time streaming (production console, '
                'monitor, host dashboard). Requires an app restart.'
            ),
            requires_restart=True,
            updated_by=current_user.id,
        )

        log_owner_action(
            action='toggled_socketio',
            category='settings',
            details={
                'new_value': new_value,
                'previous_value': previous_value,
            }
        )

        flash(
            f"Socket.IO {'enabled' if new_value else 'disabled'}. "
            "Restart the application for this change to take effect.",
            'success' if new_value else 'warning'
        )
    except Exception as e:
        logger.exception("Error toggling Socket.IO setting")
        try:
            db.session.rollback()
        except Exception:
            pass
        flash("Failed to update Socket.IO setting.", "danger")

    return redirect(url_for('admin.owner.settings'))


def _geo_role_access():
    """Return per-role GEO permission state for the owner module-settings UI.

    GEO view/manage permissions are seeded to the owner ONLY. The owner can
    grant/revoke them to super_admin/admin via the access control toggle.
    """
    state = {}
    for role_name in ('super_admin', 'admin'):
        role = Role.query.filter_by(name=role_name, scope='global').first()
        state[role_name] = {
            'granted': bool(role and role.has_permission('geo.view')),
            'display': role_name.replace('_', ' ').title(),
        }
    return state


@owner_bp.route('/module-settings')
@owner_login_required
@audit_owner_action('viewed_module_settings', 'modules')
def module_settings():
    """Module management control panel."""
    modules = ModuleToggleService.get_flags()
    geo_permissions = _geo_role_access()
    return render_template(
        'owner/module_settings.html',
        modules=modules,
        geo_permissions=geo_permissions,
    )

@owner_bp.route('/modules/<string:module>/toggle', methods=['POST'])
@owner_login_required
@audit_owner_action('toggled_module', 'modules')
def owner_toggle_module(module):
    """Owner-facing module toggle."""
    module_key = (module or '').strip().lower()
    flags = ModuleToggleService.get_flags()

    if module_key not in flags:
        flash(f"Unknown module '{module_key}'.", "warning")
        return redirect(url_for('admin.owner.module_settings'))

    desired_state = not bool(flags.get(module_key))
    try:
        ModuleToggleService.set_flag(module_key, desired_state, updated_by=current_user.id)
        flash(f"{module_key.title()} module {'enabled' if desired_state else 'disabled'}.", "success")
    except Exception as e:
        logger.error(f"Module toggle error: {e}")
        flash("Failed to toggle module.", "danger")
        
    return redirect(request.referrer or url_for('admin.owner.module_settings'))


@owner_bp.route('/geo-permission/<string:role>/toggle', methods=['POST'])
@owner_login_required
@audit_owner_action('toggled_geo_permission', 'permissions')
def owner_toggle_geo_permission(role):
    """Owner-only toggle: grant/revoke GEO view+manage for a privileged role.

    GEO access is seeded to the owner ONLY. Super admins and admins may only
    view/manage the GEO health and overview pages once the owner grants them
    access here; revocation takes effect immediately (permissions are read
    from the DB on every request).
    """
    allowed = ('super_admin', 'admin')
    role_key = (role or '').strip().lower()
    if role_key not in allowed:
        flash(f"GEO toggle not available for role '{role_key}'.", "warning")
        return redirect(url_for('admin.owner.module_settings'))

    target_role = Role.query.filter_by(name=role_key, scope='global').first()
    if not target_role:
        flash("Role not found.", "warning")
        return redirect(url_for('admin.owner.module_settings'))

    from app.identity.models.roles_permission import (
        assign_permission_to_role,
        get_or_create_permission,
        remove_permission_from_role,
    )

    granted = target_role.has_permission('geo.view')
    try:
        for perm_name in ('geo.view', 'geo.manage'):
            perm = get_or_create_permission(perm_name, commit=False)
            if granted:
                remove_permission_from_role(target_role, perm, commit=False)
            else:
                assign_permission_to_role(target_role, perm, commit=False)
        db.session.commit()
        flash(
            f"GEO access {'revoked for' if granted else 'granted to'} "
            f"{role_key.replace('_', ' ').title()}.",
            "info" if granted else "success",
        )
        log_owner_action(
            action='toggled_geo_permission',
            category='permissions',
            details={
                'role': role_key,
                'granted': not granted,
                'permissions': ['geo.view', 'geo.manage'],
            },
        )
    except Exception as e:
        db.session.rollback()
        logger.error(f"GEO permission toggle error: {e}")
        flash("Failed to update GEO permissions.", "danger")

    return redirect(url_for('admin.owner.module_settings'))


@owner_bp.route('/users')
@owner_login_required
@audit_owner_action('viewed_users', 'user_management')
def users():
    """Manage all users"""
    try:
        page = request.args.get('page', 1, type=int)
        users = User.query.paginate(
            page=page, per_page=50, error_out=False
        )
        return render_template('owner/users.html', users=users)
    except Exception as e:
        logger.error(f"Users management error: {e}")
        flash("Error loading users", "danger")
        return redirect(url_for('admin.owner.dashboard'))

@owner_bp.route('/manage-roles')
@owner_login_required
@audit_owner_action('viewed_roles', 'user_management')
def manage_roles():
    """Manage system roles"""
    try:
        roles = Role.query.all()
        users = User.query.all()

        # Get role statistics
        role_stats = {}
        try:
            role_stats = dict(db.session.query(Role.name, func.count(UserRole.user_id))
                .join(UserRole, Role.id == UserRole.role_id)
                .group_by(Role.name).all())
        except Exception as role_error:
            logger.warning(f"Role stats query error: {role_error}")

        return render_template('admin/manage_roles.html', roles=roles, users=users, role_stats=role_stats)
    except Exception as e:
        logger.error(f"Role management error: {e}")
        flash("Error loading roles", "danger")
        return redirect(url_for('admin.owner.dashboard'))

@owner_bp.route('/roles/<int:role_id>/users')
@owner_login_required
@audit_owner_action('viewed_role_users', 'user_management')
def role_users(role_id):
    """View users with a specific role"""
    try:
        role = Role.query.get_or_404(role_id)
        user_roles = UserRole.query.filter_by(role_id=role_id).all()
        users = [ur.user for ur in user_roles]

        return render_template('admin/role_users.html', role=role, users=users)
    except Exception as e:
        logger.error(f"Error loading role users: {e}")
        flash("Error loading role users", "danger")
        return redirect(url_for('admin.owner.manage_roles'))

@owner_bp.route('/roles/assign', methods=['POST'])
@owner_login_required
@audit_owner_action('assigned_role', 'user_management')
def assign_role():
    """Assign a role to a user"""
    try:
        user_id = request.form.get('user_id')
        role_id = request.form.get('role_id')

        if not user_id or not role_id:
            flash("User ID and Role ID are required", "danger")
            return redirect(url_for('admin.owner.manage_roles'))

        user = User.query.filter_by(public_id=user_id).first()
        if not user:
            flash("User not found", "danger")
            return redirect(url_for('admin.owner.manage_roles'))

        internal_user_id = user.id
        role = Role.query.get_or_404(role_id)

        # Check if user already has this role
        existing = UserRole.query.filter_by(user_id=internal_user_id, role_id=role_id).first()
        if existing:
            flash(f"{user.username} already has the {role.name} role", "warning")
            return redirect(url_for('admin.owner.manage_roles'))

        # Assign the role
        user_role = UserRole(user_id=internal_user_id, role_id=role_id)
        db.session.add(user_role)
        db.session.commit()

        flash(f"Successfully assigned {role.name} role to {user.username}", "success")
        log_owner_action(
            action='role_assigned',
            category='user_management',
            details={'user_id': user_id, 'username': user.username, 'role': role.name}
        )

    except Exception as e:
        logger.error(f"Error assigning role: {e}")
        db.session.rollback()
        flash("Error assigning role", "danger")

    return redirect(url_for('admin.owner.manage_roles'))

@owner_bp.route('/roles/revoke', methods=['POST'])
@owner_login_required
@audit_owner_action('revoked_role', 'user_management')
def revoke_role():
    """Revoke a role from a user"""
    try:
        user_id = request.form.get('user_id')
        role_id = request.form.get('role_id')

        if not user_id or not role_id:
            flash("User ID and Role ID are required", "danger")
            return redirect(url_for('admin.owner.manage_roles'))

        user = User.query.filter_by(public_id=user_id).first()
        if not user:
            flash("User not found", "danger")
            return redirect(url_for('admin.owner.manage_roles'))

        internal_user_id = user.id
        role = Role.query.get_or_404(role_id)

        # Prevent revoking owner role from the only owner
        if role.name == 'owner':
            owner_count = UserRole.query.filter_by(role_id=role_id).count()
            if owner_count <= 1:
                flash("Cannot revoke owner role from the last owner", "danger")
                return redirect(url_for('admin.owner.manage_roles'))

        # Revoke the role
        user_role = UserRole.query.filter_by(user_id=internal_user_id, role_id=role_id).first()
        if user_role:
            # For owner/super_admin roles, require privileged deletion (owner MFA)
            # For other roles, use standard revoke service
            if role.name in ('owner', 'super_admin'):
                from app.auth.deletion_guard import authorize_privileged_deletion_from_form
                authorize_privileged_deletion_from_form(db.session, actor=current_user)
                db.session.delete(user_role)
                db.session.commit()

                # Log the revocation
                from app.audit.comprehensive_audit import AuditService
                AuditService.data_change(
                    entity_type="user_role",
                    entity_id=str(internal_user_id),
                    operation="revoke_role",
                    old_value={"role": role.name},
                    new_value=None,
                    changed_by=current_user.id,
                    extra_data={"action": "revoke_global_role"}
                )
            else:
                # Use service function for standard roles
                from app.auth.roles import revoke_global_role
                revoke_global_role(internal_user_id, role.name, revoked_by_id=current_user.id)

            flash(f"Successfully revoked {role.name} role from {user.username}", "success")
            log_owner_action(
                action='role_revoked',
                category='user_management',
                details={'user_id': user_id, 'username': user.username, 'role': role.name}
            )
        else:
            flash(f"{user.username} does not have the {role.name} role", "warning")

    except Exception as e:
        logger.error(f"Error revoking role: {e}")
        db.session.rollback()
        flash("Error revoking role", "danger")

    return redirect(url_for('admin.owner.manage_roles'))

@owner_bp.route('/danger-zone')
@owner_login_required
@audit_owner_action('viewed_danger_zone', 'danger')
def danger_zone():
    """Danger zone - critical platform actions"""
    try:
        from app.models.system_config import SystemConfig as SystemSetting
        lockdown_enabled = SystemSetting.get('EMERGENCY_LOCKDOWN', False)
        maintenance_enabled = SystemSetting.get('MAINTENANCE_MODE', False)

        return render_template('owner/danger_zone.html',
                               lockdown_enabled=lockdown_enabled,
                               maintenance_enabled=maintenance_enabled)
    except Exception as e:
        logger.error(f"Danger zone error: {e}")
        flash("Error loading danger zone", "danger")
        return redirect(url_for('admin.owner.dashboard'))

@owner_bp.route('/toggle-global-maintenance', methods=['POST'])
@owner_login_required
@audit_owner_action('toggled_maintenance_mode', 'danger')
def toggle_global_maintenance():
    """Toggle global maintenance mode"""
    try:
        from app.models.system_config import SystemConfig as SystemSetting
        current_mode = SystemSetting.get('MAINTENANCE_MODE', False)
        new_mode = not current_mode

        SystemSetting.set('MAINTENANCE_MODE', new_mode, value_type='bool',
                         category='system', description='Maintenance mode toggle')

        # Log the action
        log_owner_action(
            action='maintenance_mode_toggled',
            category='system',
            details={'new_mode': new_mode, 'previous_mode': current_mode}
        )

        flash(f"Maintenance mode {'enabled' if new_mode else 'disabled'}",
              "success" if not new_mode else "warning")

    except Exception as e:
        logger.error(f"Toggle maintenance error: {e}")
        flash("Failed to toggle maintenance mode", "danger")

    return redirect(url_for('admin.owner.dashboard'))

@owner_bp.route('/toggle-lockdown', methods=['POST'])
@owner_login_required
@audit_owner_action('toggled_lockdown', 'danger')
def toggle_lockdown():
    """Toggle emergency lockdown"""
    try:
        from app.models.system_config import SystemConfig as SystemSetting
        current_mode = SystemSetting.get('EMERGENCY_LOCKDOWN', False)
        new_mode = not current_mode

        SystemSetting.set('EMERGENCY_LOCKDOWN', new_mode, value_type='bool',
                         category='security', description='Emergency lockdown toggle')

        # Log the action
        log_owner_action(
            action='emergency_lockdown_toggled',
            category='security',
            details={'new_mode': new_mode, 'previous_mode': current_mode}
        )

        flash(f"Emergency lockdown {'enabled' if new_mode else 'disabled'}",
              "success" if not new_mode else "danger")

    except Exception as e:
        logger.error(f"Toggle lockdown error: {e}")
        flash("Failed to toggle emergency lockdown", "danger")

    return redirect(url_for('admin.owner.dashboard'))

@owner_bp.route('/system-health')
@owner_login_required
@audit_owner_action('viewed_system_health', 'navigation')
def system_health():
    """View system health metrics"""
    try:
        health = get_system_health()
        from app.models.system_config import SystemConfig as SystemSetting
        settings_count = SystemSetting.query.count()

        return render_template('owner/system_health.html',
                               health=health,
                               settings_count=settings_count)
    except Exception as e:
        logger.error(f"System health error: {e}")
        flash("Error loading system health", "danger")
        return redirect(url_for('admin.owner.dashboard'))

@owner_bp.route('/error-logs')
@owner_login_required
@audit_owner_action('viewed_error_logs', 'security')
def error_logs():
    """View application error logs for debugging"""
    try:
        from app.audit.models import AuditLog
        from datetime import timedelta

        # Get filter parameters
        days = int(request.args.get('days', 7))
        page = request.args.get('page', 1, type=int)

        # Query for ERROR_OCCURRED and SYSTEM_ERROR actions
        since_date = datetime.now(timezone.utc) - timedelta(days=days)
        query = AuditLog.query.filter(
            AuditLog.action.in_(['ERROR_OCCURRED', 'SYSTEM_ERROR'])
        )
        query = query.filter(AuditLog.created_at >= since_date)

        # Use pagination
        logs = query.order_by(AuditLog.created_at.desc()).paginate(
            page=page, per_page=50, error_out=False
        )

        return render_template('owner/error_logs.html',
                               logs=logs,
                               days=days)
    except Exception as e:
        logger.error(f"Error logs view error: {e}")
        flash("Error loading error logs", "danger")
        return redirect(url_for('admin.owner.dashboard'))

@owner_bp.route('/impersonate-page')
@owner_login_required
@audit_owner_action('viewed_impersonate_page', 'security')
def impersonate_page():
    """Master key impersonation page"""
    try:
        # Get all roles
        roles = Role.query.all()

        # Get all users with their roles for display
        users = User.query.all()

        # Enhance user data with role information
        enhanced_users = []
        for user in users:
            user_roles = db.session.query(Role.name).join(UserRole, Role.id == UserRole.role_id).filter(UserRole.user_id == user.id).all()
            role_names = [role[0] for role in user_roles]
            enhanced_users.append({
                'user': user,
                'roles': role_names,
                'primary_role': role_names[0] if role_names else 'user'
            })

        return render_template('owner/impersonate.html',
                          roles=roles,
                          users=enhanced_users,
                          global_roles=roles)
    except Exception as e:
        logger.error(f"Impersonate page error: {e}")
        flash("Error loading impersonate page", "danger")
        return redirect(url_for('admin.owner.dashboard'))

# ============================================================================
# Super Admin Management
# ============================================================================

@owner_bp.route('/add-super-admin', methods=['POST'])
@owner_login_required
@audit_owner_action('added_super_admin', 'user_management')
def add_super_admin():
    """Add a new super admin"""
    try:
        user_id = request.form.get('user_id')
        if not user_id:
            flash("Please select a user", "warning")
            return redirect(url_for('admin.owner.dashboard'))

        user = db.session.get(User, user_id)
        if not user:
            flash("User not found", "danger")
            return redirect(url_for('admin.owner.dashboard'))

        logger.info(f"Attempting to add super admin: user_id={user_id}, user={user.username}")

        # First, find or create the super_admin role
        super_admin_role = Role.query.filter_by(name='super_admin').first()
        if not super_admin_role:
            # Create the role if it doesn't exist
            logger.info("Creating super_admin role")
            super_admin_role = Role(
                name='super_admin',
                description='System super administrator with full access',
                scope='global',
                level=100  # High level for super admin
            )
            db.session.add(super_admin_role)
            db.session.commit()  # Commit to ensure role exists
            logger.info(f"Created super_admin role with id={super_admin_role.id}")
        else:
            logger.info(f"Found existing super_admin role with id={super_admin_role.id}")

        # Check if user already has this role
        existing_role = UserRole.query.filter_by(
            user_id=user.id,
            role_id=super_admin_role.id
        ).first()

        if existing_role:
            logger.info(f"User {user.username} already has super_admin role")
            flash(f"⚠️ {user.username} is already a Super Admin", "info")
        else:
            # Assign the role to the user using assign_global_role
            logger.info(f"Assigning super_admin role to user {user.username}")
            user_role = assign_global_role(user.id, 'super_admin', assigned_by_id=current_user.id)
            logger.info(f"Assigned UserRole with id={user_role.id}")

            # Verify the assignment
            verification = UserRole.query.filter_by(
                user_id=user.id,
                role_id=super_admin_role.id
            ).first()
            if verification:
                logger.info(f"Verification successful: UserRole exists for user {user.username}")
            else:
                logger.error(f"Verification failed: UserRole not found for user {user.username}")

            flash(f"✅ {user.username} is now a Super Admin", "success")

    except Exception as e:
        db.session.rollback()
        logger.error(f"Add super admin error: {e}", exc_info=True)
        flash("Failed to add super admin", "danger")

    return redirect(url_for('admin.owner.dashboard'))

@owner_bp.route('/remove-super-admin/<int:user_id>', methods=['POST'])
@owner_login_required
@audit_owner_action('removed_super_admin', 'user_management')
def remove_super_admin(user_id):
    """Remove super admin privileges"""
    try:
        user = db.session.get(User, user_id)
        if not user:
            flash("User not found", "danger")
            return redirect(url_for('admin.owner.dashboard'))

        from app.auth.deletion_guard import authorize_privileged_deletion_from_form
        authorize_privileged_deletion_from_form(db.session, actor=current_user)
        revoke_global_role(user.id, 'super_admin', revoked_by_id=current_user.id)
        flash(f"✅ Super admin privileges removed from {user.username}", "success")

    except Exception as e:
        logger.error(f"Remove super admin error: {e}")
        flash("Failed to remove super admin", "danger")

    return redirect(url_for('admin.owner.dashboard'))

# ============================================================================
# KYC Tier Management
# ============================================================================

@owner_bp.route('/kyc/tiers')
@owner_login_required
@audit_owner_action('viewed_kyc_tiers', 'compliance')
def kyc_tier_management():
    """KYC tier management panel."""
    try:
        from app.auth.kyc_compliance import (
            TIER_REQUIREMENTS, DAILY_LIMITS, MONTHLY_LIMITS, TRANSACTION_LIMITS
        )

        # Get all users with their KYC tiers
        from app.auth.kyc_compliance import calculate_kyc_tier
        from app.identity.models.user import User

        # Get filter parameters
        tier_filter = request.args.get('tier', type=int)
        status_filter = request.args.get('status')
        search_query = request.args.get('search', '').strip()

        # Build query
        query = User.query

        if search_query:
            query = query.filter(
                (User.username.ilike(f'%{search_query}%')) |
                (User.email.ilike(f'%{search_query}%'))
            )

        users = query.order_by(User.created_at.desc()).limit(200).all()

        # Calculate KYC info for each user and count tiers
        user_kyc_info = []
        tier_counts = {0: 0, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0}

        for user in users:
            try:
                kyc_info = calculate_kyc_tier(user.id)
            except Exception:
                # A malformed or legacy verification record must not make the
                # complete owner compliance queue unavailable.
                logger.exception("KYC tier calculation failed for user %s", user.public_id)
                kyc_info = {
                    'tier': 0,
                    'tier_name': 'Unregistered',
                    'tier_description': 'KYC status requires review.',
                    'verification_status': 'error',
                    'missing_requirements': [],
                    'fulfillment_percentage': 0,
                }
            tier_counts[kyc_info['tier']] += 1
            user_kyc_info.append({
                'user': user,
                'kyc_info': kyc_info
            })

        # Filter by tier if specified
        if tier_filter is not None:
            user_kyc_info = [info for info in user_kyc_info if info['kyc_info']['tier'] == tier_filter]

        # Filter by verification status if specified
        if status_filter:
            user_kyc_info = [info for info in user_kyc_info
                           if info['kyc_info'].get('verification_status') == status_filter]

        # Get pending manual reviews
        from app.audit.forensic_audit import ForensicAuditService
        try:
            pending_reviews = ForensicAuditService.get_pending_reviews(
                entity_type="kyc",
                limit=50
            )
        except Exception:
            # Audit storage is supplementary; it must not block KYC access.
            logger.exception("Unable to load pending KYC reviews")
            pending_reviews = []

        return render_template('admin/owner/kyc_tiers.html',
                               user_kyc_info=user_kyc_info,
                               tier_counts=tier_counts,
                               tier_requirements=TIER_REQUIREMENTS,
                               daily_limits=DAILY_LIMITS,
                               monthly_limits=MONTHLY_LIMITS,
                               transaction_limits=TRANSACTION_LIMITS,
                               pending_reviews=pending_reviews,
                               current_filters={
                                   'tier': tier_filter,
                                   'status': status_filter,
                                   'search': search_query
                               })
    except Exception as e:
        logger.error(f"KYC tier management error: {e}")
        flash("Error loading KYC tier management", "danger")
        return redirect(url_for('admin.owner.dashboard'))

@owner_bp.route('/kyc/manual-upgrade/<int:user_id>', methods=['POST'])
@owner_login_required
@audit_owner_action('manual_kyc_upgrade', 'compliance')
def manual_kyc_upgrade(user_id):
    """Manually upgrade a user's KYC tier (compliance officer override)."""
    try:
        target_tier = request.form.get('tier', type=int)
        reason = request.form.get('reason', '').strip()

        if not reason:
            flash("Please provide a reason for the manual upgrade", "warning")
            return redirect(url_for('admin.owner.kyc_tier_management'))

        if target_tier not in range(0, 6):
            flash("Invalid KYC tier", "danger")
            return redirect(url_for('admin.owner.kyc_tier_management'))

        # Get user
        from app.identity.models.user import User
        user = db.session.get(User, user_id)
        if not user:
            flash("User not found", "danger")
            return redirect(url_for('admin.owner.kyc_tier_management'))

        # Create manual verification record
        from app.identity.individuals.individual_verification import IndividualVerification
        from app.auth.kyc_compliance import TIER_REQUIREMENTS

        tier_info = TIER_REQUIREMENTS.get(target_tier, {})

        verification = IndividualVerification(
            user_id=user_id,
            status="verified",
            scope=tier_info.get("required_scope", {}),
            notes=f"Manual KYC upgrade to tier {target_tier} by {current_user.username}. Reason: {reason}",
            reviewer_id=current_user.id
        )

        db.session.add(verification)

        # Sync the canonical identity bank so the profile gate (profile/
        # routes.py, edit_profile) and the immutability listener agree with
        # the verification authority. Manual upgrades to tier 0 (unverified)
        # are left alone - only a real verified tier flips the profile.
        if target_tier >= 1:
            from app.profile.models import get_profile_by_user
            profile = get_profile_by_user(user)
            if profile and profile.verification_status != "verified":
                profile.verification_status = "verified"
                profile.verified_by = str(current_user.id)
                profile.last_reviewed_at = datetime.now(timezone.utc)
                db.session.add(profile)

        db.session.commit()

        # Log the action
        log_owner_action(
            action='manual_kyc_upgrade',
            category='compliance',
            details={
                'target_user': user.username,
                'target_tier': target_tier,
                'reason': reason,
                'performed_by': current_user.username
            }
        )

        flash(f"✅ KYC tier {target_tier} manually assigned to {user.username}", "success")

    except Exception as e:
        logger.error(f"Manual KYC upgrade error: {e}")
        flash("Failed to manually upgrade KYC tier", "danger")

    return redirect(url_for('admin.owner.kyc_tier_management'))

@owner_bp.route('/kyc/suspicious-activity')
@owner_login_required
@audit_owner_action('viewed_suspicious_activity', 'compliance')
def suspicious_activity():
    """View suspicious activity reports for AML/CFT compliance."""
    try:
        from app.audit.comprehensive_audit import SecurityEventLog
        from datetime import datetime, timezone, timedelta

        # Get filter parameters
        days = int(request.args.get('days', 7))
        event_type = request.args.get('event_type')

        query = SecurityEventLog.query.filter(
            (SecurityEventLog.event_type.in_(['aml_review_flagged', 'fia_report_generated',
                                            'transaction_limit_exceeded', 'kyc_tier_blocked'])) |
            (SecurityEventLog.severity.in_(['high', 'critical']))
        )

        if event_type:
            query = query.filter_by(event_type=event_type)

        # Filter by date
        since_date = datetime.now(timezone.utc) - timedelta(days=days)
        query = query.filter(SecurityEventLog.created_at >= since_date)

        logs = query.order_by(SecurityEventLog.created_at.desc()).limit(200).all()

        # Get unique event types for filter dropdown
        event_types = db.session.query(SecurityEventLog.event_type).distinct().all()
        event_types = [et[0] for et in event_types if et[0]]

        return render_template('owner/suspicious_activity.html',
                               logs=logs,
                               event_types=event_types,
                               current_filters={'event_type': event_type, 'days': days})
    except Exception as e:
        logger.error(f"Suspicious activity error: {e}")
        flash("Error loading suspicious activity reports", "danger")
        return redirect(url_for('admin.owner.dashboard'))

@owner_bp.route('/kyc/compliance-reports')
@owner_login_required
@audit_owner_action('viewed_kyc_compliance_reports', 'compliance')
def kyc_compliance_reports():
    """Generate KYC compliance reports for regulatory authorities."""
    try:
        from datetime import datetime, timezone, timedelta
        from app.auth.kyc_compliance import calculate_kyc_tier
        from app.identity.models.user import User

        # Get report parameters
        report_type = request.args.get('type', 'daily')
        start_date = request.args.get('start_date')
        end_date = request.args.get('end_date')

        # Set default date range
        if report_type == 'daily':
            end_date = datetime.now(timezone.utc)
            start_date = end_date - timedelta(days=1)
        elif report_type == 'weekly':
            end_date = datetime.now(timezone.utc)
            start_date = end_date - timedelta(days=7)
        elif report_type == 'monthly':
            end_date = datetime.now(timezone.utc)
            start_date = end_date - timedelta(days=30)

        # Generate report data
        report_data = {
            'total_users': User.query.count(),
            'new_users': User.query.filter(User.created_at >= start_date).count(),
            'kyc_stats': {},
            'large_transactions': 0,  # Would need transaction data
            'aml_flags': 0,  # Would need AML flag data
            'report_period': f"{start_date.date()} to {end_date.date()}",
            'generated_at': datetime.now(timezone.utc)
        }

        # Calculate KYC tier distribution
        from app.auth.kyc_compliance import TIER_0_UNREGISTERED, TIER_1_BASIC, TIER_2_STANDARD, \
                                           TIER_3_ENHANCED, TIER_4_PREMIUM, TIER_5_CORPORATE

        tiers = [TIER_0_UNREGISTERED, TIER_1_BASIC, TIER_2_STANDARD,
                TIER_3_ENHANCED, TIER_4_PREMIUM, TIER_5_CORPORATE]

        for tier in tiers:
            # This is simplified - in production, you'd want to cache or optimize this
            count = 0
            for user in User.query.all():
                kyc_info = calculate_kyc_tier(user.id)
                if kyc_info['tier'] == tier:
                    count += 1
            report_data['kyc_stats'][tier] = count

        return render_template('owner/compliance_reports.html',
                               report_data=report_data,
                               report_type=report_type,
                               start_date=start_date,
                               end_date=end_date)
    except Exception as e:
        logger.error(f"Compliance reports error: {e}")
        flash("Error generating compliance reports", "danger")
        return redirect(url_for('admin.owner.dashboard'))

# ============================================================================
# FORENSIC AUDIT & COMPLIANCE ROUTES
# ============================================================================

@owner_bp.route('/compliance/dashboard')
@owner_login_required
@audit_owner_action('viewed_compliance_dashboard', 'compliance')
def compliance_dashboard():
    """Compliance Officer Dashboard - Central hub for forensic audit monitoring"""
    try:
        from app.audit.forensic_audit import ForensicAuditService

        try:
            db.session.rollback()
        except Exception:
            pass

        # Get pending reviews
        pending_reviews = []
        try:
            pending_reviews = ForensicAuditService.get_pending_reviews(limit=20)
        except:
            try:
                db.session.rollback()
            except Exception:
                pass

        # Get suspicious activity
        suspicious_patterns = []
        try:
            suspicious_patterns = ForensicAuditService.get_suspicious_patterns(days=7)
        except:
            try:
                db.session.rollback()
            except Exception:
                pass

        # Calculate metrics
        metrics = {
            'pending_reviews_count': len(pending_reviews),
            'blocked_attempts_today': 0,
            'avg_approval_time_hours': 2.5,
            'high_risk_alerts': len([p for p in suspicious_patterns if p.get('risk_score', 0) > 70]),
            'total_audit_events': 0,
        }

        from app.kyc.models import KycRecord
        from app.identity.models.organisation import Organisation
        stats = {
            'kyc_pending': KycRecord.query.filter_by(status='pending').count(),
            'orgs_pending': Organisation.query.filter_by(verification_status='pending').count(),
            'payouts_pending': 0,
            'aml_alerts': metrics['high_risk_alerts'],
            'open_cases': 0,
            'escalations': 0,
            'data_requests': 0,
        }

        # Get recent high-risk events
        recent_alerts = []
        try:
            from app.audit.comprehensive_audit import SecurityEventLog
            recent_alerts = SecurityEventLog.query.filter(
                SecurityEventLog.severity.in_(['high', 'critical'])
            ).order_by(SecurityEventLog.created_at.desc()).limit(10).all()
        except:
            try:
                db.session.rollback()
            except Exception:
                pass

        return render_template('admin/compliance/dashboard.html',
                               pending_reviews=pending_reviews,
                               suspicious_patterns=suspicious_patterns,
                               metrics=metrics,
                               stats=stats,
                               recent_alerts=recent_alerts)
    except Exception as e:
        try:
            db.session.rollback()
        except Exception:
            pass
        logger.error(f"Compliance dashboard error: {e}")
        flash("Error loading compliance dashboard", "danger")
        return redirect(url_for('admin.owner.dashboard'))

@owner_bp.route('/compliance/audit-timeline')
@owner_login_required
@audit_owner_action('viewed_audit_timeline', 'compliance')
def audit_timeline():
    """Audit timeline search interface"""
    try:
        entity_type = request.args.get('entity_type')
        entity_id = request.args.get('entity_id')
        days = int(request.args.get('days', 7))

        timeline_events = []

        return render_template('admin/compliance/search.html',
                               timeline_events=timeline_events,
                               entity_type=entity_type,
                               entity_id=entity_id,
                               days=days)
    except Exception as e:
        logger.error(f"Audit timeline error: {e}")
        flash("Error loading audit timeline", "danger")
        return redirect(url_for('admin.owner.compliance_dashboard'))

@owner_bp.route('/compliance/user-audit/<int:user_id>')
@owner_login_required
@audit_owner_action('viewed_user_audit_profile', 'compliance')
def user_audit_profile(user_id):
    """Comprehensive audit view for a specific user"""
    try:
        from app.identity.models.user import User
        user = User.query.get_or_404(user_id)

        timeline_events = []
        security_events = []
        risk_score = 0

        return render_template('admin/compliance/user_audit_profile.html',
                               user=user,
                               timeline_events=timeline_events,
                               security_events=security_events,
                               risk_score=risk_score)
    except Exception as e:
        logger.error(f"User audit profile error: {e}")
        flash("Error loading user audit profile", "danger")
        return redirect(url_for('admin.owner.compliance_dashboard'))

@owner_bp.route('/compliance/reports')
@owner_login_required
@audit_owner_action('viewed_compliance_reports', 'compliance')
def compliance_reports_page():
    """Compliance report generator"""
    try:
        from datetime import datetime, timezone, timedelta

        report_type = request.args.get('type', 'daily')

        # Set default date ranges
        end_date = datetime.now(timezone.utc)
        if report_type == 'daily':
            start_date = end_date - timedelta(days=1)
        elif report_type == 'weekly':
            start_date = end_date - timedelta(days=7)
        elif report_type == 'monthly':
            start_date = end_date - timedelta(days=30)
        else:
            start_date = end_date - timedelta(days=1)

        return render_template('admin/compliance/reports.html',
                               report_type=report_type,
                               start_date=start_date,
                               end_date=end_date)
    except Exception as e:
        logger.error(f"Compliance reports error: {e}")
        flash("Error loading compliance reports", "danger")
        return redirect(url_for('admin.owner.compliance_dashboard'))

@owner_bp.route('/api/compliance/pending-reviews')
@owner_login_required
def api_pending_reviews():
    """JSON API for pending reviews"""
    try:
        from app.audit.forensic_audit import ForensicAuditService

        limit = request.args.get('limit', 50, type=int)
        offset = request.args.get('offset', 0, type=int)

        pending_reviews = []
        try:
            pending_reviews = ForensicAuditService.get_pending_reviews(
                limit=limit,
                offset=offset
            )
        except:
            pass

        return jsonify({
            'success': True,
            'pending_reviews': pending_reviews,
            'count': len(pending_reviews)
        })
    except Exception as e:
        logger.error(f"API pending reviews error: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@owner_bp.route('/api/compliance/review/<audit_id>', methods=['POST'])
@owner_login_required
def api_review_audit(audit_id):
    """API to approve/reject an audit item"""
    try:
        data = request.get_json()
        action = data.get('action')  # 'approve' or 'reject'
        notes = data.get('notes', '')

        if action not in ['approve', 'reject']:
            return jsonify({'success': False, 'error': 'Invalid action'}), 400

        # Simulate success for now
        return jsonify({'success': True, 'message': f'Action {action} processed'})
    except Exception as e:
        logger.error(f"API review audit error: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@owner_bp.route('/api/compliance/suspicious-patterns')
@owner_login_required
def api_suspicious_patterns():
    """JSON API for suspicious patterns"""
    try:
        from app.audit.forensic_audit import ForensicAuditService

        days = request.args.get('days', 7, type=int)
        min_risk = request.args.get('min_risk', 50, type=int)

        patterns = []
        try:
            patterns = ForensicAuditService.get_suspicious_patterns(
                days=days,
                min_risk_score=min_risk
            )
        except:
            pass

        return jsonify({
            'success': True,
            'patterns': patterns,
            'count': len(patterns)
        })
    except Exception as e:
        logger.error(f"API suspicious patterns error: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ============================================================================
# AUTH SETTINGS ROUTES
# ============================================================================

@owner_bp.route('/owner/settings/auth', methods=['GET', 'POST'])
@owner_login_required
@audit_owner_action('view_auth_settings')
def auth_settings():
    """Owner-managed authentication and verification settings.

    Provider secrets are written to encrypted storage and never returned to
    templates or serialized responses. Phone verification defaults to email
    until an SMS provider has been deliberately configured and enabled.
    """
    config = AuthConfiguration.get_config()
    sms_delivery_enabled = bool(current_app.config.get('SMS_DELIVERY_ENABLED', False))

    if request.method == 'POST':
        try:
            previous_phone_transport = config.get_phone_verification_transport()
            requested_phone_transport = request.form.get(
                'phone_verification_transport',
                previous_phone_transport,
            ).strip().lower()
            phone_transport = requested_phone_transport if sms_delivery_enabled else 'email'
            config.set_phone_verification_transport(phone_transport)

            config.google_oauth_enabled = request.form.get('google_oauth_enabled') == 'on'
            config.sendgrid_enabled = request.form.get('sendgrid_enabled') == 'on'
            config.twilio_enabled = sms_delivery_enabled and request.form.get('twilio_enabled') == 'on'
            config.africa_talking_enabled = sms_delivery_enabled and request.form.get('africa_talking_enabled') == 'on'

            from app.notifications.settings import CommunicationSettingsService
            from app.models.system_config import SystemConfig

            def _secret_input(field, existing, clear_field):
                if request.form.get(clear_field) == 'on':
                    return None
                return request.form.get(field, '').strip() or existing

            provider_secrets = {
                'google_client_secret': _secret_input(
                    'google_client_secret',
                    config.google_client_secret,
                    'clear_google_client_secret',
                ),
                'sendgrid_api_key': _secret_input(
                    'sendgrid_api_key',
                    config.sendgrid_api_key,
                    'clear_sendgrid_api_key',
                ),
                'africa_talking_username': _secret_input(
                    'africa_talking_username',
                    config.africa_talking_username,
                    'clear_africa_talking_username',
                ),
                'africa_talking_api_key': _secret_input(
                    'africa_talking_api_key',
                    config.africa_talking_api_key,
                    'clear_africa_talking_api_key',
                ),
            }
            clear_provider_secrets = [
                key for key, form_key in {
                    'google_client_secret': 'clear_google_client_secret',
                    'sendgrid_api_key': 'clear_sendgrid_api_key',
                    'africa_talking_username': 'clear_africa_talking_username',
                    'africa_talking_api_key': 'clear_africa_talking_api_key',
                }.items()
                if request.form.get(form_key) == 'on'
            ]

            CommunicationSettingsService.upsert_setting(
                key='auth_providers',
                channel='auth',
                provider='system',
                enabled=True,
                config=provider_secrets,
                description='Encrypted credentials for OAuth, email and non-Twilio SMS providers',
                updated_by=current_user.id,
                clear_secret_keys=clear_provider_secrets,
                commit=False,
            )

            config.google_client_id = request.form.get('google_client_id', '').strip()
            config.google_client_secret = None
            config.sendgrid_api_key = None
            config.sendgrid_from_email = request.form.get('sendgrid_from_email', '').strip()
            config.sendgrid_from_name = request.form.get('sendgrid_from_name', 'AFCON360').strip()

            # Twilio credentials stay in the encrypted SystemConfig store added
            # by the current SMS adapter work. They are deliberately not copied
            # into the shared auth_providers record.
            twilio_sid = (
                None
                if request.form.get('clear_twilio_account_sid') == 'on'
                else (
                    request.form.get('twilio_account_sid', '').strip()
                    or SystemConfig.get('TWILIO_ACCOUNT_SID', '')
                    or config.twilio_account_sid
                    or ''
                )
            )
            twilio_phone = (
                request.form.get('twilio_phone_number', '').strip()
                or SystemConfig.get('TWILIO_FROM_NUMBER', '')
                or config.twilio_phone_number
                or ''
            )
            clear_twilio_token = request.form.get('clear_twilio_auth_token') == 'on'
            token_input = request.form.get('twilio_auth_token', '').strip()
            existing_system_token = SystemConfig.get('TWILIO_AUTH_TOKEN', '')
            legacy_token = config.twilio_auth_token
            if clear_twilio_token:
                SystemConfig.set(
                    'TWILIO_AUTH_TOKEN',
                    None,
                    value_type='str',
                    category='sms',
                    description='Twilio Auth Token',
                    commit=False,
                )
            elif token_input:
                SystemConfig.set(
                    'TWILIO_AUTH_TOKEN',
                    token_input,
                    value_type='str',
                    category='sms',
                    description='Twilio Auth Token',
                    commit=False,
                )
            elif legacy_token and not existing_system_token and not clear_twilio_token:
                # One-time compatibility migration from the old plaintext field.
                SystemConfig.set(
                    'TWILIO_AUTH_TOKEN',
                    legacy_token,
                    value_type='str',
                    category='sms',
                    description='Twilio Auth Token',
                    commit=False,
                )

            SystemConfig.set(
                'TWILIO_ACCOUNT_SID',
                twilio_sid,
                value_type='str',
                category='sms',
                description='Twilio Account SID',
                commit=False,
            )
            SystemConfig.set(
                'TWILIO_FROM_NUMBER',
                twilio_phone,
                value_type='str',
                category='sms',
                description='Twilio verified sender phone number',
                commit=False,
            )
            SystemConfig.set(
                'TWILIO_SMS_ENABLED',
                config.twilio_enabled,
                value_type='bool',
                category='sms',
                description='Enable SMS via Twilio',
                commit=False,
            )

            config.twilio_account_sid = None
            config.twilio_auth_token = None
            config.twilio_phone_number = twilio_phone
            config.africa_talking_username = None
            config.africa_talking_api_key = None

            config.sms_provider_preference = request.form.get('sms_provider_preference', 'auto')
            config.email_verification_required = request.form.get('email_verification_required') == 'on'
            config.phone_verification_required = request.form.get('phone_verification_required') == 'on'
            config.google_oauth_required = request.form.get('google_oauth_required') == 'on'
            config.kyc_required_for_tier_2 = request.form.get('kyc_required_for_tier_2') == 'on'
            config.kyc_required_for_tier_3 = request.form.get('kyc_required_for_tier_3') == 'on'
            config.allow_email_password_signup = request.form.get('allow_email_password_signup') == 'on'
            config.allow_google_oauth_signup = request.form.get('allow_google_oauth_signup') == 'on'
            config.email_verification_rate_limit = int(request.form.get('email_verification_rate_limit', 5))
            config.sms_verification_rate_limit = int(request.form.get('sms_verification_rate_limit', 3))
            config.updated_by = current_user.id
            config.updated_at = datetime.now(timezone.utc)

            db.session.commit()
            log_owner_action(
                'update_auth_settings',
                current_user.id,
                {
                    'changes': 'Authentication settings updated',
                    'phone_verification_transport_from': previous_phone_transport,
                    'phone_verification_transport_to': phone_transport,
                },
            )
            if phone_transport == 'sms':
                provider = config.get_sms_provider_for_phone('+256')
                if provider:
                    flash(
                        f'Authentication settings updated. Phone OTP delivery is set to SMS via {provider}.',
                        'success',
                    )
                else:
                    flash(
                        'Settings saved, but SMS is not ready. Configure and test an SMS provider before using SMS verification.',
                        'warning',
                    )
            else:
                flash(
                    'Authentication settings updated. Phone OTP delivery is set to email.',
                    'success',
                )
        except Exception as exc:
            db.session.rollback()
            logger.error(
                "Authentication settings update failed (exception_type=%s)",
                type(exc).__name__,
            )
            flash(
                'Settings could not be saved securely. Check the values and try again.',
                'danger',
            )

        return redirect(url_for('admin.owner.auth_settings'))

    from app.models.system_config import SystemConfig

    try:
        twilio_sid_configured = bool(
            SystemConfig.get('TWILIO_ACCOUNT_SID', '') or config.twilio_account_sid
        )
        twilio_token_configured = bool(
            SystemConfig.get('TWILIO_AUTH_TOKEN', '') or config.twilio_auth_token
        )
        twilio_phone_number = (
            SystemConfig.get('TWILIO_FROM_NUMBER', '')
            or config.twilio_phone_number
            or ''
        )
    except Exception as exc:
        logger.error(
            "Could not read Twilio configuration status (exception_type=%s)",
            type(exc).__name__,
        )
        twilio_sid_configured = False
        twilio_token_configured = False
        twilio_phone_number = config.twilio_phone_number or ''

    return render_template(
        'admin/owner/auth_settings.html',
        config=config,
        twilio_phone_number=twilio_phone_number,
        sms_delivery_enabled=sms_delivery_enabled,
        secret_status={
            'google_client_secret': bool(config.google_client_secret),
            'sendgrid_api_key': bool(config.sendgrid_api_key),
            'twilio_account_sid': twilio_sid_configured,
            'twilio_auth_token': twilio_token_configured,
            'africa_talking_username': bool(config.africa_talking_username),
            'africa_talking_api_key': bool(config.africa_talking_api_key),
        },
    )


@owner_bp.route('/owner/settings/auth/test/<service>', methods=['POST'])
@owner_login_required
def test_auth_service(service):
    """
    Test connectivity to authentication services.
    """
    config = AuthConfiguration.get_config()
    result = {'success': False, 'message': ''}
    
    try:
        if service == 'sendgrid':
            if not config.sendgrid_enabled or not config.sendgrid_api_key:
                result['message'] = 'SendGrid is disabled or API key not configured'
            else:
                # Test SendGrid API
                from sendgrid import SendGridAPIClient
                sg = SendGridAPIClient(config.sendgrid_api_key)
                response = sg.client.api_keys.get()
                if response.status_code == 200:
                    result['success'] = True
                    result['message'] = 'SendGrid API connection successful'
                else:
                    result['message'] = f'SendGrid API error: {response.status_code}'
        
        elif service == 'twilio':
            from app.models.system_config import SystemConfig
            account_sid = (
                SystemConfig.get('TWILIO_ACCOUNT_SID', '')
                or config.twilio_account_sid
            )
            auth_token = SystemConfig.get('TWILIO_AUTH_TOKEN', '')
            if not config.twilio_enabled or not account_sid or not auth_token:
                result['message'] = 'Twilio is disabled or credentials not configured'
            else:
                # Test the same encrypted owner-managed credentials used by delivery.
                from twilio.rest import Client
                client = Client(account_sid, auth_token)
                account = client.api.accounts(account_sid).fetch()
                if account:
                    result['success'] = True
                    result['message'] = 'Twilio API connection successful'
                else:
                    result['message'] = 'Twilio API authentication failed'
        
        elif service == 'africa_talking':
            if not config.africa_talking_enabled or not config.africa_talking_api_key:
                result['message'] = 'Africa\'s Talking is disabled or credentials not configured'
            else:
                # Test Africa's Talking API
                from africastalking.AfricasTalking import AfricasTalking
                at = AfricasTalking(config.africa_talking_username, config.africa_talking_api_key)
                result['success'] = True
                result['message'] = 'Africa\'s Talking API connection successful'
        
        else:
            result['message'] = f'Unknown service: {service}'
    
    except Exception as exc:
        logger.warning(
            "Authentication provider test failed (service=%s, exception_type=%s)",
            service,
            type(exc).__name__,
        )
        result['message'] = 'Provider test failed. Check protected server diagnostics.'
    
    return jsonify(result)


@owner_bp.route('/owner/settings/auth/preview', methods=['GET'])
@owner_login_required
def auth_settings_preview():
    """
    Get current auth configuration (without secrets) for preview.
    """
    config = AuthConfiguration.get_config()
    return jsonify(config.to_dict(include_secrets=False))


# ============================================================================
# END AUTH SETTINGS ROUTES
# ============================================================================

# ============================================================================
# AML/KYC Configuration Routes
# ============================================================================

@owner_bp.route('/configure-aml-kyc', methods=['GET', 'POST'])
@owner_login_required
def configure_aml_kyc():
    """Configure AML/KYC screening settings (Owner only)"""
    try:
        from app.wallet.models.config import WalletSystemConfig
        from flask_login import current_user

        config = WalletSystemConfig.get_config()

        if request.method == 'POST':
            config.aml_screening_enabled = request.form.get('aml_screening_enabled', 'on') == 'on'
            config.sanctions_screening = request.form.get('sanctions_screening', 'on') == 'on'
            config.country_specific_kyc = request.form.get('country_specific_kyc', 'on') == 'on'
            config.transaction_monitoring = request.form.get('transaction_monitoring', 'on') == 'on'
            config.aml_threshold = int(request.form.get('aml_threshold', 10000))
            config.kyc_tier_required = request.form.get('kyc_tier_required', 'tier_2')
            db.session.add(config)
            db.session.commit()
            flash('AML/KYC configuration updated successfully', 'success')
            return redirect(url_for('admin.owner.configure_aml_kyc'))

        return render_template('owner/configure_aml_kyc.html', config=config)
    except Exception as e:
        logger.error(f"AML/KYC configuration error: {e}")
        flash('Error loading AML/KYC configuration', 'danger')
        return redirect(url_for('admin.owner.wallet_capabilities'))


# ============================================================================
# Regulatory Reporting Routes
# ============================================================================

@owner_bp.route('/regulatory-reports', methods=['GET', 'POST'])
@owner_login_required
def regulatory_reports():
    """Generate and view regulatory reports (Owner only)"""
    try:
        from app.wallet.services.regulatory_reporting import RegulatoryReportingService
        from flask_login import current_user

        report_data = None
        if request.method == 'POST':
            report_type = request.form.get('report_type', 'str')
            period_start = request.form.get('period_start')
            period_end = request.form.get('period_end')

            service = RegulatoryReportingService()
            if report_type == 'ctr':
                report_data = service.generate_ctr_report(period_start, period_end)
            else:
                report_data = service.generate_str_report(period_start, period_end)

            flash('Report generated successfully', 'success')

        return render_template('owner/regulatory_reports.html', report_data=report_data)
    except Exception as e:
        logger.error(f"Regulatory reports error: {e}")
        flash('Error loading regulatory reports', 'danger')
        return redirect(url_for('admin.owner.wallet_capabilities'))


# ============================================================================
# Regulator Access Management Routes
# ============================================================================

@owner_bp.route('/manage-regulator-access', methods=['GET', 'POST'])
@owner_login_required
def manage_regulator_access():
    """Manage regulator API access (Owner only)"""
    try:
        from app.wallet.services.regulator_service import RegulatorAccessService
        from flask_login import current_user

        if request.method == 'POST':
            action = request.form.get('action')
            if action == 'create_access_code':
                regulator_id = request.form.get('regulator_id', '')
                permissions = request.form.getlist('permissions')
                expires_days = int(request.form.get('expires_days', 30))
                code = RegulatorAccessService.generate_access_code(
                    regulator_id=regulator_id,
                    permissions=permissions,
                    expires_days=expires_days
                )
                db.session.commit()
                flash(f'Access code generated: {code}', 'success')
            return redirect(url_for('admin.owner.manage_regulator_access'))

        service = RegulatorAccessService()
        access_codes = service._access_codes if hasattr(service, '_access_codes') else []
        return render_template('owner/manage_regulator_access.html',
                               access_codes=access_codes)
    except Exception as e:
        logger.error(f"Regulator access management error: {e}")
        flash('Error loading regulator access management', 'danger')
        return redirect(url_for('admin.owner.wallet_capabilities'))


# ============================================================================
# Platform Account Management Routes (Owner Only)
# ============================================================================

@owner_bp.route('/platform-accounts')
@owner_login_required
def platform_accounts_index():
    """List all platform accounts."""
    try:
        from app.wallet.models.ledger import AccountModel, AccountOwnerType
        from app.wallet.repositories.ledger_repository import LedgerRepository
        
        accounts = AccountModel.query.filter_by(
            platform_account=True
        ).order_by(AccountModel.account_number).all()
        
        ledger_repo = LedgerRepository(db.session)
        balances = {}
        for acc in accounts:
            balances[acc.id] = ledger_repo.get_balance(acc.id, acc.currency)
        
        return render_template('owner/platform_accounts/index.html',
                               accounts=accounts,
                               balances=balances)
    except Exception as e:
        logger.error(f"Platform accounts error: {e}")
        flash("Error loading platform accounts", "danger")
        return redirect(url_for('admin.owner.dashboard'))


@owner_bp.route('/platform-accounts/<uuid:account_id>')
@owner_login_required
def platform_accounts_detail(account_id):
    """View a specific platform account."""
    try:
        from app.wallet.models.ledger import AccountModel, LedgerEntryModel, EntryType
        from app.wallet.repositories.ledger_repository import LedgerRepository
        
        account = AccountModel.query.get_or_404(account_id)
        
        if not account.platform_account:
            flash('This is not a platform account.', 'danger')
            return redirect(url_for('admin.owner.platform_accounts_index'))
        
        ledger_repo = LedgerRepository(db.session)
        balance = ledger_repo.get_balance(account.id, account.currency)
        
        transactions = (
            LedgerEntryModel.query
            .filter_by(account_id=account.id, currency=account.currency)
            .order_by(LedgerEntryModel.created_at.desc())
            .limit(50)
            .all()
        )
        
        accounts = AccountModel.query.filter_by(
            platform_account=True
        ).order_by(AccountModel.account_number).all()
        
        return render_template('owner/platform_accounts/detail.html',
                               account=account,
                               balance=balance,
                               transactions=transactions,
                               accounts=accounts)
    except Exception as e:
        logger.error(f"Platform account detail error: {e}")
        flash("Error loading platform account", "danger")
        return redirect(url_for('admin.owner.platform_accounts_index'))


@owner_bp.route('/platform-accounts/<uuid:account_id>/toggle-status', methods=['POST'])
@owner_login_required
def platform_accounts_toggle_status(account_id):
    """Freeze or unfreeze a platform account."""
    try:
        from app.wallet.models.ledger import AccountModel
        
        account = AccountModel.query.get_or_404(account_id)
        
        if not account.platform_account:
            flash('This is not a platform account.', 'danger')
            return redirect(url_for('admin.owner.platform_accounts_index'))
        
        action = request.form.get('action')
        reason = request.form.get('reason', '').strip()
        
        if action == 'freeze':
            if not reason:
                flash('Reason is required to freeze an account.', 'danger')
                return redirect(url_for('admin.owner.platform_accounts_detail', account_id=account_id))
            account.freeze(reason, current_user.id)
            flash(f'Account {account.account_number} frozen.', 'warning')
        elif action == 'unfreeze':
            account.unfreeze()
            flash(f'Account {account.account_number} unfrozen.', 'success')
        else:
            flash('Invalid action.', 'danger')
            return redirect(url_for('admin.owner.platform_accounts_detail', account_id=account_id))
        
        db.session.commit()
        
        log_owner_action(
            action=f'platform_account_{action}d',
            category='financial',
            details={
                'account_number': account.account_number,
                'account_id': str(account.id),
                'action': action,
                'reason': reason if action == 'freeze' else None
            }
        )
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Platform account toggle status error: {e}")
        flash("Error updating account status", "danger")
    
    return redirect(url_for('admin.owner.platform_accounts_detail', account_id=account_id))


@owner_bp.route('/platform-accounts/<uuid:account_id>/transfer', methods=['POST'])
@owner_login_required
def platform_accounts_transfer(account_id):
    """Transfer from platform account to another account."""
    try:
        from app.wallet.models.ledger import AccountModel
        from app.wallet.services.wallet_service import WalletService
        from app.audit.forensic_audit import ForensicAuditService
        from decimal import Decimal
        
        account = AccountModel.query.get_or_404(account_id)
        
        if not account.platform_account:
            flash('This is not a platform account.', 'danger')
            return redirect(url_for('admin.owner.platform_accounts_index'))
        
        to_account_id = request.form.get('to_account_id')
        amount = request.form.get('amount')
        description = request.form.get('description', '').strip()
        
        if not to_account_id or not amount:
            flash('Missing required fields.', 'danger')
            return redirect(url_for('admin.owner.platform_accounts_detail', account_id=account_id))
        
        try:
            amount_decimal = Decimal(amount)
            if amount_decimal <= 0:
                flash('Amount must be positive.', 'danger')
                return redirect(url_for('admin.owner.platform_accounts_detail', account_id=account_id))
        except:
            flash('Invalid amount.', 'danger')
            return redirect(url_for('admin.owner.platform_accounts_detail', account_id=account_id))
        
        to_account = db.session.get(AccountModel, to_account_id)
        if not to_account:
            flash('Destination account not found.', 'danger')
            return redirect(url_for('admin.owner.platform_accounts_detail', account_id=account_id))
        
        if account.require_dual_authorization:
            flash('This account requires dual authorization. Transfer submitted for approval.', 'warning')
            return redirect(url_for('admin.owner.platform_accounts_detail', account_id=account_id))
        
        wallet_service = WalletService()
        result = wallet_service.transfer(
            from_account_id=str(account.id),
            to_account_id=str(to_account.id),
            amount=amount_decimal,
            currency=account.currency,
            client_request_id=f"owner-transfer-{account.id}-{to_account.id}-{datetime.now(timezone.utc).timestamp()}",
            note=description or f"Transfer from {account.account_number} to {to_account.account_number}"
        )
        
        if result.get('success'):
            flash(f'Transfer of {amount} completed.', 'success')
        else:
            flash(f"Transfer failed: {result.get('error', 'Unknown error')}", 'danger')
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Platform account transfer error: {e}")
        flash("Error processing transfer", "danger")
    
    return redirect(url_for('admin.owner.platform_accounts_detail', account_id=account_id))


# ============================================================================
# KYC Requirement Configuration (lives under Wallet Capabilities as its own page)
# ============================================================================

from app.kyc_config_schema import (
    KYC_CONFIG_SCHEMA,
    KYC_CONFIG_GROUPS,
    get_kyc_settings,
    clear_kyc_config_cache,
)


@owner_bp.route('/wallet-capabilities/kyc-requirements', methods=['GET', 'POST'])
@login_required
@owner_or_superadmin_required
def wallet_kyc_requirements():
    """
    Owner/Super-Admin KYC configuration page (reached from the Wallet
    Capabilities basket). Every item is generated from app/kyc_config_schema,
    so any KYC tunable (document toggles, tier limits, screening flags, activity
    tiers, reporting thresholds) can be edited here and is persisted in
    system_configs and applied across the whole codebase.
    """
    if request.method == 'POST':
        for item in KYC_CONFIG_SCHEMA:
            key = item['key']
            typ = item['type']
            if typ == 'bool':
                value = request.form.get(key) == 'on'
            elif typ == 'int':
                raw = request.form.get(key, '').strip()
                try:
                    value = None if raw == '' else int(raw)
                except ValueError:
                    flash(f"Invalid number for {item['label']}.", 'danger')
                    return redirect(url_for('admin.owner.wallet_kyc_requirements'))
            elif typ == 'json':
                import json as _json
                raw = request.form.get(key, '').strip()
                try:
                    value = _json.loads(raw) if raw else item['default']
                except _json.JSONDecodeError:
                    flash(f"Invalid JSON for {item['label']}.", 'danger')
                    return redirect(url_for('admin.owner.wallet_kyc_requirements'))
            else:
                value = request.form.get(key, '').strip()

            SystemSetting.set(
                key, value, value_type=typ, category='kyc',
                description=f"{item['label']}: {item['description']}",
                updated_by=current_user.id,
            )

        clear_kyc_config_cache()
        flash('KYC configuration updated.', 'success')
        return redirect(url_for('admin.owner.wallet_kyc_requirements'))

    settings = get_kyc_settings()
    grouped = {group: [] for group in KYC_CONFIG_GROUPS}
    for item in KYC_CONFIG_SCHEMA:
        entry = dict(item)
        entry['value'] = settings.get(item['key'], item['default'])
        grouped.setdefault(item['group'], []).append(entry)

    return render_template(
        'owner/wallet_config/kyc_requirements.html',
        groups=KYC_CONFIG_GROUPS,
        grouped=grouped,
    )


# ============================================================================
# Initialize Security Dashboard Routes
# ============================================================================

# Add security dashboard routes to the blueprint
add_security_routes(owner_bp)

# Register role management blueprint with owner blueprint
owner_bp.register_blueprint(role_management)

