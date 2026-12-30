"""
Wallet routes for the wallet system.
Complete implementation with all endpoints for user wallet operations.
"""

from datetime import datetime, timezone
from decimal import Decimal
from flask import Blueprint, render_template, redirect, url_for, flash, request, current_app, jsonify, g, abort
from flask_login import login_required, current_user
from sqlalchemy import or_
from app.extensions import db
from app.utils.transactions import db_transaction
from app.wallet.models.ledger import AccountModel, LedgerEntryModel
from app.wallet.models.transaction import TransactionModel, TransactionType, TransactionStatus
from app.wallet.services.wallet_service import WalletService
from app.wallet.services.currency_service import CurrencyService
from app.wallet.exceptions import InsufficientBalanceError, WalletNotFoundError, LimitExceededError
from app.wallet.middleware.wallet_check import (
    require_wallet_for_feature,
    require_deposit_access,
    require_send_access,
    require_withdraw_access,
    require_payout_access
)
from app.wallet.decorators import (
    require_no_freeze,
    require_sufficient_kyc,
    require_transaction_verification
)
from app.wallet.services.wallet_status_service import WalletFeature, WalletStatusService
from app.auth.decorators import require_fresh_user
from app.utils.analytics import AnalyticsService
from uuid import UUID

from uuid import uuid4

wallet_bp = Blueprint('wallet', __name__, url_prefix='/wallet')


# Sources of funds for deposits. Mirrors the configured payment platforms in the
# wallet system (PaymentProviderConfig / PaymentMethodConfig). Deposits MUST
# declare a real source so the ledger can trace where money originated.
DEPOSIT_SOURCES = {
    'mobile_money': 'Mobile Money',
    'flutterwave': 'Flutterwave',
    'agent': 'Authorized Agent',
}

# Map supported deposit currencies to the mobile-money operator/country used to
# route the push request. Agent deposits bypass providers entirely.
_CURRENCY_COUNTRY = {'UGX': 'UG', 'KES': 'KE', 'NGN': 'NG', 'TZS': 'TZ', 'USD': 'UG'}
_DEFAULT_OPERATOR = {'UG': 'mtn', 'KE': 'safaricom', 'NG': 'mtn', 'TZ': 'mtn'}


def _country_from_currency(currency):
    return _CURRENCY_COUNTRY.get((currency or '').upper())


def _default_operator(currency):
    country = _country_from_currency(currency)
    return _DEFAULT_OPERATOR.get(country, 'mtn')


def _safe_wallet_return_url(value):
    """Accept only same-origin relative return paths stored on a Wallet invoice."""
    from urllib.parse import unquote, urlsplit

    candidate = str(value or "").strip()
    if not candidate or "\\" in candidate or "\r" in candidate or "\n" in candidate:
        return None
    parsed = urlsplit(candidate)
    decoded_path = unquote(parsed.path or "")
    if (
        parsed.scheme
        or parsed.netloc
        or not parsed.path.startswith("/")
        or parsed.path.startswith("//")
        or decoded_path.startswith("//")
        or decoded_path.startswith("/\\")
    ):
        return None
    return candidate


def calculate_transaction_usage(user_id):
    """Calculate transaction usage for a user using correct model fields."""
    from app.wallet.models.transaction import TransactionModel
    return TransactionModel.query.filter(
        db.or_(
            TransactionModel.user_id == user_id,
            TransactionModel.recipient_user_id == user_id
        )
    ).count()


def get_account(user_id, currency='UGX', owner_type=None):
    """Return the existing owner account for the requested currency; never create it.

    Args:
        user_id: Can be either internal BIGINT id or public_id (UUID string)
        currency: ISO currency code. Defaults to UGX for legacy callers.
        owner_type: AccountOwnerType (USER or ORGANISATION). If None, defaults to USER.
    """
    from app.identity.models.user import User
    from app.wallet.models.ledger import AccountOwnerType
    
    if owner_type is None:
        owner_type = AccountOwnerType.USER
    
    if isinstance(user_id, str):
        if owner_type == AccountOwnerType.USER:
            user = User.query.filter_by(public_id=user_id).first()
            if user:
                internal_id = user.id
            else:
                return None
        else:
            # For organisations, user_id is expected to be internal BIGINT
            internal_id = int(user_id) if user_id.isdigit() else None
            if not internal_id:
                return None
    else:
        internal_id = user_id
    
    normalized_currency = str(currency or "UGX").strip().upper()
    account = AccountModel.query.filter_by(
        user_id=internal_id,
        owner_type=owner_type,
        currency=normalized_currency,
    ).order_by(AccountModel.created_at.asc(), AccountModel.id.asc()).first()
    return account


def get_or_create_account(user_id, currency=None):
    """
    Get existing account OR create one if it doesn't exist.
    This is the main function for wallet access - creates wallet on first use.
    
    Args:
        user_id: Can be either internal BIGINT id or public_id (UUID string)
        currency: Optional supported primary/home currency; otherwise derived from profile country
    
    Returns:
        Account object (existing or newly created)
    """
    from app.identity.models.user import User
    from app.wallet.models.ledger import AccountModel, AccountOwnerType, AccountStatus, AccountType
    from app.extensions import db
    from uuid import uuid4
    from decimal import Decimal
    
    # Handle both internal BIGINT and external UUID (public_id)
    if isinstance(user_id, str):
        # It's a public_id (UUID string) - convert to internal
        user = User.query.filter_by(public_id=user_id).first()
        if not user:
            return None
        internal_id = user.id
    else:
        internal_id = user_id
        user = User.query.get(internal_id)
        if not user:
            return None
    
    # Try to find existing account (one account per user - unique constraint)
    account = AccountModel.query.filter_by(
        user_id=internal_id,
        owner_type=AccountOwnerType.USER
    ).first()
    
    if not account:
        # Resolve the user's primary/home currency once, at first-wallet creation.
        # An explicit onboarding choice overrides the profile-country default.
        from app.wallet.services.home_currency_service import resolve_home_currency
        currency = resolve_home_currency(user, requested_currency=currency)

        # Create new account (verified defaults to False in model)
        account = AccountModel(
            id=str(uuid4()),
            user_id=internal_id,
            currency=currency,
            is_frozen=False,
            frozen_reason=None,
            frozen_at=None,
            daily_volume=Decimal('0'),
            daily_volume_reset_at=None,
            monthly_volume=Decimal('0'),
            monthly_volume_reset_at=None,
            owner_type=AccountOwnerType.USER,
            status=AccountStatus.ACTIVE,
            account_type=AccountType.USER_WALLET,
            account_name=f"Wallet_{currency}_{internal_id}",
            verified=False
        )
        db.session.add(account)
        db.session.commit()
        
        # Re-query to ensure we have a fresh object from the DB
        account = AccountModel.query.filter_by(
            user_id=internal_id,
            owner_type=AccountOwnerType.USER
        ).first()
        
    return account


@wallet_bp.route("/activate", methods=["GET", "POST"], endpoint='wallet_activate')
@login_required
@require_fresh_user
def activate_wallet():
    """User explicitly opts in to wallet activation with terms acceptance."""
    from app.identity.models.user import User
    from app.wallet.models.ledger import AccountOwnerType
    from app.wallet.services.wallet_creation_tracker import (
        WalletCreationTracker, WalletCreationEvent
    )
    from datetime import datetime, timezone

    db_user = User.query.filter_by(public_id=str(current_user.public_id)).first()
    if not db_user:
        flash("User not found.", "danger")
        return redirect(url_for("user.dashboard"))

    # Ownership validation: get account ONLY if it belongs to this user
    account = AccountModel.query.filter_by(
        user_id=db_user.id,
        owner_type=AccountOwnerType.USER
    ).first()

    if not account:
        flash('You need to create a wallet first.', 'warning')
        return redirect(url_for('wallet.wallet_dashboard'))

    # Check if wallet is already activated
    if account.verified:
        flash('Your wallet is already activated.', 'info')
        return redirect(url_for('wallet.wallet_dashboard'))

    # GET request: Show activation form
    if request.method == 'GET':
        return render_template('wallet/wallet_activate.html', account=account)

    # POST request: Process activation
    if request.method == 'POST':
        from flask_wtf.csrf import validate_csrf
        csrf_token = request.form.get('csrf_token')
        if not csrf_token:
            flash('Security token missing. Please try again.', 'danger')
            return redirect(url_for('wallet.wallet_activate'))
        try:
            validate_csrf(csrf_token)
        except Exception:
            flash('Invalid security token. Please try again.', 'danger')
            return redirect(url_for('wallet.wallet_activate'))

        # Check if already activated
        if account.verified:
            flash('Your wallet is already activated.', 'info')
            return redirect(url_for('wallet.wallet_dashboard'))

        # Check terms acceptance
        if not request.form.get('accept_terms'):
            flash('You must accept the terms to activate your wallet.', 'warning')
            return render_template('wallet/wallet_activate.html', account=account)

        # Activate wallet
        account.verified = True
        account.terms_accepted_at = datetime.now(timezone.utc)
        db.session.commit()

        # Record activation in tracker
        try:
            WalletCreationTracker.record_activation(
                user_id=current_user.id,
                account_id=str(account.id)
            )
            WalletCreationTracker.record_completion(
                user_id=current_user.id,
                account_id=str(account.id)
            )
        except Exception as e:
            current_app.logger.warning(f"Could not record activation in tracker: {e}")

        # Record in audit log (compliance/system event)
        try:
            from app.audit.comprehensive_audit import AuditService
            AuditService.data_change(
                entity_type="wallet",
                entity_id=str(account.id),
                operation="activate",
                old_value={"verified": False},
                new_value={"verified": True, "terms_accepted_at": str(account.terms_accepted_at)},
                changed_by=current_user.id,
                extra_data={
                    "ip_address": request.remote_addr,
                    "user_agent": request.user_agent.string if request.user_agent else None
                }
            )
            current_app.logger.info(f"Audit: Wallet activation logged for user {current_user.id}")
        except Exception as e:
            current_app.logger.error(f"Audit error: {e}")

        flash('Your wallet has been activated!', 'success')

        # Check PIN setup
        if not current_user.transaction_pin_hash:
            flash('Please set a transaction PIN to secure your funds before you start.', 'info')
            return redirect(url_for('wallet.pin_page'))

        return redirect(url_for('wallet.wallet_dashboard'))

    return render_template('wallet/wallet_activate.html', account=account)


# =============================================================================
# HOME / DASHBOARD ROUTES
# =============================================================================

from app.utils.module_guard import require_module_enabled

@wallet_bp.route('/')
@require_module_enabled("wallet")
def home():
    """Wallet module entry point — intelligent traffic director."""
    if not current_user.is_authenticated:
        return render_template('wallet/wallet_home.html')

    try:
        wallet_status = WalletStatusService.get_wallet_status(current_user)
        if wallet_status is None or not wallet_status.exists:
            return redirect(url_for('wallet.wallet_dashboard'))

        if not wallet_status.is_activated:
            return redirect(url_for('wallet.wallet_activate'))

        return redirect(url_for('wallet.wallet_dashboard'))
    except Exception as e:
        current_app.logger.error(f"Wallet home routing error: {e}")
        return redirect(url_for('wallet.wallet_dashboard'))


@wallet_bp.route('/home')
def wallet_home():
    """Public wallet marketing page — accessible without login."""
    if current_user.is_authenticated:
        try:
            wallet_status = WalletStatusService.get_wallet_status(current_user)
            if wallet_status and wallet_status.is_activated:
                return redirect(url_for('wallet.wallet_dashboard'))
        except Exception:
            pass
    return render_template('wallet/wallet_home.html')


@wallet_bp.route('/dashboard')
@require_module_enabled("wallet")
@login_required
def wallet_dashboard():
    """Main wallet dashboard — the real landing page."""
    import traceback
    import logging
    logger = logging.getLogger(__name__)

    is_pane = request.args.get('_pane') == '1'
    if is_pane:
        # Loaded inside the unified user dashboard pane — render fragment only
        return _wallet_dashboard_pane()

    AnalyticsService.track_page_view('wallet')

    # Clear admin/module flash messages from previous page loads
    from flask import session
    if '_flashes' in session:
        session['_flashes'] = [(category, message) for category, message in session['_flashes'] if 'module' not in message.lower()]

    try:
        logger.info("=" * 60)
        logger.info("WALLET DASHBOARD START")
        logger.info(f"User ID: {current_user.id}")
        logger.info(f"User Public ID: {current_user.public_id}")
        logger.info("=" * 60)

        # 1. Get wallet status
        logger.info("Step 1: Getting wallet status...")
        wallet_status = WalletStatusService.get_wallet_status(current_user)
        logger.info(f"Wallet Status: exists={wallet_status.exists if wallet_status else 'None'}, activated={wallet_status.is_activated if wallet_status else 'None'}")

        # 2. Get account
        logger.info("Step 2: Getting account...")
        account = get_account(current_user.id)
        logger.info(f"Account found: {account is not None}")

        # Get wallet creation trace for dashboard context
        from app.wallet.services.wallet_creation_tracker import WalletCreationTracker
        creation_trace = WalletCreationTracker.get_creation_status(current_user.id)

        if account:
            logger.info(f"  Account ID: {account.id}")
            logger.info(f"  Account Verified: {account.verified}")
            logger.info(f"  Account Currency: {account.currency}")
            logger.info(f"  Account Is Frozen: {account.is_frozen}")

        # 3. If no account, show no-wallet state
        if not account:
            logger.info("No account found - showing create prompt")
            return render_template(
                'wallet/wallet_dashboard.html',
                account=None,
                balance=Decimal('0'),
                recent_transactions=[],
                commission=Decimal('0'),
                transaction_count=0,
                no_wallet=True,
                wallet_activated=False,
                show_create_prompt=True,
                wallet_creation_status=creation_trace
            )

        # 4. Get balance from ledger
        logger.info("Step 3: Getting balance...")
        service = WalletService()
        balance_data = service.get_balance(account.user_id)
        balance = balance_data.get('balance', Decimal('0'))
        logger.info(f"Balance: {balance}")

        # 5. Get recent transactions
        logger.info("Step 4: Getting transactions...")
        recent_transactions = TransactionModel.query.filter(
            or_(
                TransactionModel.user_id == current_user.id,
                TransactionModel.recipient_user_id == current_user.id
            )
        ).order_by(TransactionModel.created_at.desc()).limit(10).all()
        logger.info(f"Transactions: {len(recent_transactions)}")

        # 6. Calculate transaction count
        transaction_count = calculate_transaction_usage(current_user.id)
        commission = Decimal('0')

        # 7. Get effective transaction limits for display
        from app.wallet.services.kyc_limit_service import KYCLimitService
        limits = KYCLimitService.get_transaction_limits(current_user.id, account.currency)

        logger.info("Step 5: Rendering dashboard...")
        return render_template(
            'wallet/wallet_dashboard.html',
            account=account,
            balance=balance,
            recent_transactions=recent_transactions,
            commission=commission,
            transaction_count=transaction_count,
            no_wallet=False,
            wallet_activated=wallet_status.is_activated if wallet_status else False,
            show_create_prompt=False,
            wallet_creation_status={},
            limits=limits
        )

    except Exception as e:
        # Log the FULL error
        logger.error("=" * 60)
        logger.error("❌ DASHBOARD ERROR")
        logger.error(f"Error Type: {type(e).__name__}")
        logger.error(f"Error Message: {str(e)}")
        logger.error("Full Traceback:")
        logger.error(traceback.format_exc())
        logger.error("=" * 60)

        # Also log to the app's error handler
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="WALLET_DASHBOARD_ERROR",
            error_message=str(e),
            context={"component": "wallet_dashboard"}
        )

        flash('Unable to load wallet dashboard. Please try again later.', 'warning')
        return render_template(
            'wallet/wallet_dashboard.html',
            balance=Decimal('0'),
            recent_transactions=[],
            commission=Decimal('0'),
            no_wallet=True,
            wallet_activated=False,
            show_create_prompt=True,
            wallet_creation_status={}
        )


def _wallet_dashboard_pane():
    """Render the wallet dashboard as a fragment for the unified user dashboard pane."""
    try:
        wallet_status = WalletStatusService.get_wallet_status(current_user)
        account = get_account(current_user.id)
        balance = Decimal('0')
        recent_transactions = []
        transaction_count = 0
        no_wallet = not account
        wallet_activated = wallet_status.is_activated if wallet_status else False

        if account:
            service = WalletService()
            balance_data = service.get_balance(account.user_id)
            balance = balance_data.get('balance', Decimal('0'))
            recent_transactions = TransactionModel.query.filter(
                or_(
                    TransactionModel.user_id == current_user.id,
                    TransactionModel.recipient_user_id == current_user.id
                )
            ).order_by(TransactionModel.created_at.desc()).limit(5).all()
            for tx in recent_transactions:
                tx.transaction_direction = 'out' if tx.user_id == current_user.id else 'in'
            transaction_count = calculate_transaction_usage(current_user.id)

        return render_template(
            'wallet/wallet_dashboard_pane.html',
            account=account,
            balance=balance,
            recent_transactions=recent_transactions,
            commission=Decimal('0'),
            transaction_count=transaction_count,
            no_wallet=no_wallet,
            wallet_activated=wallet_activated,
            show_create_prompt=no_wallet,
            wallet_creation_status={}
        )
    except Exception:
        return render_template(
            'wallet/wallet_dashboard_pane.html',
            balance=Decimal('0'),
            recent_transactions=[],
            commission=Decimal('0'),
            no_wallet=True,
            wallet_activated=False,
            show_create_prompt=True,
            wallet_creation_status={}
        )


@wallet_bp.route('/overview')
@login_required
def overview():
    """Wallet overview page"""
    try:
        account = get_or_create_account(current_user.id)
        service = WalletService()
        balance = service.get_balance(account.user_id)
        
        # Mock data for template compatibility
        from app.profile.services.canonical_identity import get_canonical_identity
        identity = get_canonical_identity(current_user)
        wallet = {
            'user_id': current_user.id,
            'nationality': identity.nationality or 'UG',
            'location': getattr(current_user, 'location', 'Kampala'),
            'home_currency': account.currency,
            'local_currency': account.currency,
            'balance_home': balance,
            'balance_local': balance
        }
        
        # Mock commission
        commission = Decimal('0')
        
        return render_template('wallet/overview.html', wallet=wallet, commission=commission)
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="WALLET_OVERVIEW_ERROR",
            error_message=str(e),
            context={"component": "wallet_overview"}
        )
        flash('Unable to load wallet overview. Please try again later.', 'warning')
        return render_template('wallet/overview.html')


# =============================================================================
# DEPOSIT ROUTES
# =============================================================================

@wallet_bp.route('/create', methods=['GET'])
@login_required
def wallet_create_page():
    """Show wallet creation page with user context"""
    account = get_account(current_user.id)
    if account:
        flash('You already have a wallet.', 'info')
        return redirect(url_for('wallet.wallet_dashboard'))
    
    # Get user profile for pre-filling
    from app.profile.models import get_profile_by_user
    profile = get_profile_by_user(current_user.public_id)
    home_country = (getattr(profile, "country", None) or "").strip() if profile else ""
    from app.wallet.services.home_currency_service import resolve_home_currency
    default_currency = resolve_home_currency(current_user)

    return render_template(
        'wallet/wallet_create.html',
        home_country=home_country,
        default_currency=default_currency,
    )


@wallet_bp.route('/create', methods=['POST'])
@login_required
def wallet_create():
    """Create a new wallet"""
    from flask_wtf.csrf import validate_csrf
    from app.extensions import db
    
    # Validate CSRF
    csrf_token = request.form.get('csrf_token')
    if not csrf_token:
        flash('Security token missing. Please try again.', 'danger')
        return redirect(url_for('wallet.wallet_create_page'))
    try:
        validate_csrf(csrf_token)
    except Exception:
        flash('Security validation failed. Please refresh and try again.', 'danger')
        return redirect(url_for('wallet.wallet_create_page'))
    
    # Check KYC level before wallet creation
    # (Must have verified email/phone for a fintech-grade wallet)
    if not current_user.email_verified:
        flash('Email verification required to open a financial account.', 'warning')
        return redirect(url_for('wallet.wallet_create_page'))
    
    # Check terms acceptance
    accept_terms = request.form.get('accept_terms') == '1'
    if not accept_terms:
        flash('Please accept the Wallet Terms of Service to proceed.', 'danger')
        return redirect(url_for('wallet.wallet_create_page'))
    
    try:
        # Check if wallet already exists
        account = get_account(current_user.id)
        if account:
            flash('You already have a wallet.', 'info')
            return redirect(url_for('wallet.wallet_dashboard'))

        # The selected currency becomes the user's primary Wallet/home currency.
        # The resolver validates explicit choices and supplies the country default
        # when the form does not provide one.
        from app.wallet.services.home_currency_service import resolve_home_currency
        try:
            currency = resolve_home_currency(
                current_user,
                requested_currency=request.form.get('currency') or None,
            )
        except ValueError as exc:
            flash(str(exc), 'danger')
            return redirect(url_for('wallet.wallet_create_page'))

        # Start wallet creation tracker
        from app.wallet.services.wallet_creation_tracker import (
            WalletCreationTracker, WalletCreationEvent
        )
        WalletCreationTracker.log_step(current_user.id, WalletCreationEvent.INITIATED)

        # Create account using get_or_create_account with selected currency
        account = get_or_create_account(current_user.id, currency=currency)

        # Verify account was created and is retrievable
        if not account:
            raise ValueError("Account creation returned None")

        # Record account creation in tracker
        WalletCreationTracker.record_account_created(
            current_user.id, str(account.id)
        )

        # Force flush and re-query to ensure account is visible
        db.session.flush()
        db.session.commit()

        # Verify the account exists by re-querying and checking ownership
        verify_account = get_account(current_user.id)
        if not verify_account:
            current_app.logger.error(
                f"Account verification failed after creation for user {current_user.id}"
            )
            WalletCreationTracker.log_step(
                current_user.id,
                WalletCreationEvent.FAILED,
                metadata={"error": "Account created but not found in database"}
            )
            raise ValueError("Account created but not found in database")

        # Verify account ownership to prevent hijacking
        if not WalletCreationTracker.verify_account_ownership(
            str(verify_account.id), current_user.id
        ):
            WalletCreationTracker.log_step(
                current_user.id,
                WalletCreationEvent.FAILED,
                metadata={"error": "Account ownership verification failed"}
            )
            raise ValueError("Account ownership verification failed")

        WalletCreationTracker.log_step(
            current_user.id,
            WalletCreationEvent.ACCOUNT_VERIFIED
        )
        WalletCreationTracker.record_completion(
            current_user.id, str(verify_account.id)
        )

        # Record in audit log (compliance/system event)
        try:
            from app.audit.comprehensive_audit import AuditService
            AuditService.data_change(
                entity_type="wallet",
                entity_id=str(verify_account.id),
                operation="create",
                old_value=None,
                new_value={
                    "currency": currency,
                    "owner_type": "USER",
                    "status": "ACTIVE",
                    "verified": False
                },
                changed_by=current_user.id,
                extra_data={
                    "ip_address": request.remote_addr,
                    "user_agent": request.user_agent.string if request.user_agent else None
                }
            )
            current_app.logger.info(f"Audit: Wallet creation logged for user {current_user.id}")
        except Exception as e:
            current_app.logger.error(f"Audit error: {e}")

        current_app.logger.info(
            f"Wallet created and verified for user {current_user.id} with currency {currency}"
        )

        flash('Financial account opened successfully! Your vault is ready for activation.', 'success')
        return redirect(url_for('wallet.wallet_activate'))

    except Exception as e:
        db.session.rollback()
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id,
            error_type="WALLET_CREATION_FAILURE",
            error_message=str(e),
            context={"component": "wallet_onboarding", "currency": request.form.get('currency')}
        )
        current_app.logger.error(f"Wallet creation failed: {e}")

        from app.wallet.services.wallet_creation_tracker import WalletCreationTracker, WalletCreationEvent
        WalletCreationTracker.log_step(
            current_user.id,
            WalletCreationEvent.FAILED,
            metadata={"error": str(e)}
        )

        flash('System encountered a temporary glitch while securing your vault. Please try again.', 'warning')
        return redirect(url_for('wallet.wallet_create_page'))


@wallet_bp.route('/deposit', endpoint='deposit')
@login_required
@require_deposit_access
def deposit_page():
    """GET: Show deposit form"""
    from app.wallet.models.payment_method import PaymentMethodConfig
    from app.wallet.services.kyc_limit_service import KYCLimitService
    
    account = get_account(current_user.id)
    if not account:
        if request.args.get('_pane') == '1':
            return render_template('wallet/deposit_pane.html', account=None)
        flash('You need to create a wallet first.', 'warning')
        return redirect(url_for('wallet.wallet_dashboard'))
        
    limits = KYCLimitService.get_transaction_limits(current_user.id)
    available_methods = PaymentMethodConfig.get_available_methods(account.currency)
    
    if request.args.get('_pane') == '1':
        return render_template('wallet/deposit_pane.html', account=account, limits=limits, methods=available_methods)
    return render_template('wallet/deposit.html', account=account, limits=limits, methods=available_methods)

@wallet_bp.route('/deposit', methods=['POST'])
@login_required
@require_deposit_access
@require_fresh_user
def deposit_form():
    """POST: Process deposit request

    Deposits must declare a real source of funds (mobile money, Flutterwave,
    or an authorized agent). This is enforced here and recorded on the ledger.
    """
    try:
        from app.wallet.services.kyc_limit_service import KYCLimitService
        amount = request.form.get('amount')
        currency = request.form.get('currency', 'UGX')

        # Payment method selected (mobile_money, flutterwave, agent, bank_transfer)
        source = (request.form.get('source') or '').strip()
        if source not in DEPOSIT_SOURCES:
            flash('Please select a valid payment method.', 'danger')
            return redirect(url_for('wallet.deposit'))

        if not amount:
            flash('Amount is required', 'danger')
            return redirect(url_for('wallet.deposit'))

        try:
            amount = Decimal(amount)
        except:
            flash('Invalid amount', 'danger')
            return redirect(url_for('wallet.deposit'))

        if amount <= 0:
            flash('Amount must be greater than zero', 'danger')
            return redirect(url_for('wallet.deposit'))
            
        # 1. Enforce KYC limits
        limit_check = KYCLimitService.check_transaction_allowed(
            user_id=current_user.id,
            amount=amount,
            action='deposit',
            currency=currency
        )
        if not limit_check['allowed']:
            flash(limit_check['reason'], 'danger')
            return redirect(url_for('wallet.deposit'))
            
        # Get existing account
        account = get_account(current_user.id, currency)
        if not account:
            flash('You need to create a wallet first.', 'warning')
            return redirect(url_for('wallet.wallet_dashboard'))
            
        # NOTE: cumulative daily/monthly regulatory limits are now enforced
        # authoritatively inside WalletService.deposit (ledger-derived volume,
        # no commit). A duplicate route-level check here was removed to keep a
        # single cumulative-limit decision in the transaction service path.

        # 2. Source of Wealth / Compliance metadata
        source_of_funds = request.form.get('source_of_funds')
        if amount > 10000000 and not source_of_funds:  # Example threshold for SOF
            flash('Source of Funds declaration is required for large deposits.', 'danger')
            return redirect(url_for('wallet.deposit'))

        metadata = {
            'source': source,
            'source_label': DEPOSIT_SOURCES[source],
            'channel': 'web_form',
            'regulatory': {
                'declared_source_of_funds': source_of_funds,
                'kyc_tier_at_deposit': limit_check.get('kyc_level', KYCLimitService.get_user_kyc_level(current_user.id))
            }
        }
        
        if source == 'agent':
            agent_id = (request.form.get('agent_id') or '').strip()
            if not agent_id:
                flash('Agent ID is required when depositing via an authorized agent.', 'danger')
                return redirect(url_for('wallet.deposit'))
            metadata['agent_id'] = agent_id

        # ---- Route by source of funds --------------------------------------
        if source == 'agent':
            # Agent cash-in: Generate pending reference for the user to take to the agent
            from app.wallet.services.deposit_intent import save_deposit_intent, generate_deposit_reference
            
            reference = generate_deposit_reference("AGT")
            audit_transaction_id = f"DEP-{uuid4().hex[:12].upper()}"
            
            # Save pending intent (Agent will resolve this later)
            save_deposit_intent(reference, {
                'account_id': str(account.id),
                'user_id': int(current_user.id),
                'amount': str(amount),
                'currency': currency,
                'source': 'agent',
                'agent_id': metadata.get('agent_id'),
                'reference': reference,
                'audit_transaction_id': audit_transaction_id,
                'status': 'pending',
                'metadata': metadata
            })
            
            flash(f'Cash deposit initiated. Please give Reference Code {reference} to your agent to complete the top-up.', 'info')
            return redirect(url_for('wallet.wallet_dashboard'))

        if source == 'mobile_money':
            from app.wallet.payments.mobile_money import MobileMoneyService
            phone = (request.form.get('phone_number') or '').strip()
            if not phone:
                flash('Mobile money phone number is required.', 'danger')
                return redirect(url_for('wallet.deposit'))
            operator = (request.form.get('operator') or '').strip() or _default_operator(currency)
            country = _country_from_currency(currency)
            if not country:
                flash('Mobile money is not supported for this currency.', 'danger')
                return redirect(url_for('wallet.deposit'))
            svc = MobileMoneyService(operator, country)
            result = svc.initiate_deposit(
                user_id=current_user.id,
                account_id=str(account.id),
                amount=amount,
                currency=currency,
                phone_number=phone,
                idempotency_key=str(uuid4()),
            )
            if result.get('success') and result.get('status') == 'pending':
                flash('Mobile money request sent. Check your phone and enter your PIN to approve.', 'success')
                return redirect(url_for('wallet.wallet_dashboard'))
            flash(f"Could not start mobile money deposit: {result.get('error', 'provider error')}", 'danger')
            return redirect(url_for('wallet.deposit'))

        if source == 'flutterwave':
            from app.wallet.payments.flutterwave import FlutterwaveService
            payment_method = (request.form.get('payment_method') or 'mobilemoney').strip()
            redirect_url = url_for('wallet.flutterwave_deposit_callback', _external=True)
            result = FlutterwaveService().initiate_deposit(
                user_id=current_user.id,
                account_id=str(account.id),
                amount=amount,
                currency=currency,
                payment_method=payment_method,
                redirect_url=redirect_url,
                idempotency_key=str(uuid4()),
            )
            if result.get('success') and result.get('status') == 'pending':
                auth_url = result.get('authorization_url')
                if auth_url:
                    return redirect(auth_url)
                flash('Flutterwave checkout started. We will confirm shortly.', 'success')
                return redirect(url_for('wallet.wallet_dashboard'))
            flash(f"Could not start Flutterwave deposit: {result.get('error', 'provider error')}", 'danger')
            return redirect(url_for('wallet.deposit'))

        # Fallback (unreachable given DEPOSIT_SOURCES validation above)
        flash('Unsupported source of funds.', 'danger')
        return redirect(url_for('wallet.deposit'))

    except LimitExceededError as e:
        flash(f'Deposit limit exceeded: {str(e)}', 'danger')
        return redirect(url_for('wallet.deposit'))
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="DEPOSIT_PROCESSING_ERROR",
            error_message=str(e),
            context={"component": "deposit_processing"}
        )
        flash('Unable to process deposit. Please try again later.', 'warning')
        return redirect(url_for('wallet.deposit'))


# =============================================================================
# PROVIDER WEBHOOKS / CALLBACKS (public, no auth)
# =============================================================================
# These endpoints are called by payment providers (or the user's browser on
# redirect back from a checkout). They do NOT credit the wallet directly; they
# delegate to the gateway which resolves the pending deposit intent and credits
# the ledger via WalletService.deposit(system_initiated=True). This keeps the
# wallet as the single source of truth and prevents balance inflation from
# unanswered pushes / abandoned checkouts.

@wallet_bp.route('/webhook/mobile_money', methods=['POST'])
def mobile_money_deposit_webhook():
    """Provider webhook for mobile money deposits."""
    from app.wallet.payments.mobile_money import handle_mobile_money_webhook
    payload = request.get_json(silent=True) or request.form.to_dict()
    headers = dict(request.headers)
    raw_payload = request.get_data()
    result = handle_mobile_money_webhook(payload, headers, raw_payload=raw_payload)
    return jsonify(result), 200


@wallet_bp.route('/webhook/flutterwave', methods=['POST'])
def flutterwave_deposit_webhook():
    """Provider webhook for Flutterwave deposits."""
    from app.wallet.payments.flutterwave import FlutterwaveService
    
    # Validate webhook signature
    signature = request.headers.get('verif-hash')
    expected_signature = current_app.config.get('FLUTTERWAVE_WEBHOOK_HASH')
    if expected_signature and signature != expected_signature:
        return jsonify({'status': 'failed', 'message': 'Invalid signature'}), 401
        
    data = request.get_json(silent=True) or request.form.to_dict()
    reference = (
        request.args.get('tx_ref')
        or (data.get('data') or {}).get('tx_ref')
        or data.get('tx_ref')
    )
    result = FlutterwaveService().verify_and_credit(reference)
    return jsonify(result), 200


@wallet_bp.route('/deposit/flutterwave/callback')
def flutterwave_deposit_callback():
    """Browser redirect back from Flutterwave checkout."""
    from app.wallet.payments.flutterwave import FlutterwaveService
    reference = request.args.get('tx_ref')
    result = FlutterwaveService().verify_and_credit(reference)
    if result.get('success'):
        flash('Deposit completed successfully.', 'success')
    else:
        flash('Deposit could not be confirmed yet. We will reconcile it shortly.', 'warning')
    return redirect(url_for('wallet.wallet_dashboard'))


# =============================================================================
# SEND / TRANSFER ROUTES
# =============================================================================

@wallet_bp.route('/send', endpoint='send')
@login_required
@require_send_access
def send_page():
    """GET: Show send funds form"""
    from app.wallet.services.wallet_service import WalletService
    
    account = get_account(current_user.id)
    if not account:
        if request.args.get('_pane') == '1':
            return render_template('wallet/send_pane.html', account=None, balance=Decimal('0'))
        flash('You need to create a wallet first.', 'warning')
        return redirect(url_for('wallet.wallet_dashboard'))
    
    # Get balance from canonical ledger-derived provider
    balance_data = WalletService().get_balance(account.user_id)
    balance = balance_data.get('balance', Decimal('0'))
    
    if request.args.get('_pane') == '1':
        return render_template('wallet/send_pane.html', account=account, balance=balance)
    return render_template('wallet/send.html', account=account, balance=balance)


@wallet_bp.route('/send', methods=['POST'])
@login_required
@require_send_access
@require_fresh_user
@require_no_freeze
def send_funds():
    """POST: Process send/transfer request"""
    try:
        receiver_id = request.form.get('receiver_id')
        amount = request.form.get('amount')
        currency = request.form.get('currency', 'UGX')
        agent_fee = request.form.get('agent_fee', '0')
        
        if not receiver_id or not amount:
            flash('Receiver ID and amount are required', 'danger')
            return redirect(url_for('wallet.send'))
        
        try:
            amount = Decimal(amount)
            agent_fee = Decimal(agent_fee) if agent_fee else Decimal('0')
        except:
            flash('Invalid amount', 'danger')
            return redirect(url_for('wallet.send'))
        
        if amount <= 0:
            flash('Amount must be greater than zero', 'danger')
            return redirect(url_for('wallet.send'))
        
        # KYC limit check before processing
        from app.wallet.services.kyc_limit_service import KYCLimitService
        kyc_check = KYCLimitService.check_transaction_allowed(current_user.id, amount, 'send', currency)
        if not kyc_check['allowed']:
            flash(kyc_check.get('reason', 'Transaction not permitted for your KYC level.'), 'warning')
            return redirect(url_for('wallet.send'))
        
        # Get sender account (do NOT auto-create)
        sender_account = get_account(current_user.id, currency)
        if not sender_account:
            flash('You need to create a wallet first.', 'warning')
            return redirect(url_for('wallet.wallet_dashboard'))
        
        # Get receiver account (by user_id or public_id)
        from app.identity.models.user import User
        receiver = User.query.filter(
            (User.id == receiver_id) | (User.public_id == receiver_id)
        ).first()
        
        if not receiver:
            flash('Receiver not found', 'danger')
            return redirect(url_for('wallet.send'))
        
        # Check if receiver has an account (do NOT auto-create)
        receiver_account = get_account(receiver.id, currency)
        if not receiver_account:
            flash('Receiver does not have a wallet account. Please ask them to create one first.', 'danger')
            current_app.logger.warning(
                f"Transfer attempt to user {receiver_id} without wallet account "
                f"by sender {current_user.id}"
            )
            return redirect(url_for('wallet.send'))
        
        # Get pin from form (optional) and call service.transfer using internal user ids
        pin = request.form.get('pin')

        service = WalletService()
        client_request_id = str(uuid4())
        transaction = service.transfer(
            from_account_id=sender_account.id,
            to_account_id=receiver_account.id,
            amount=amount,
            currency=currency,
            client_request_id=client_request_id,
            note=f"Transfer to user {receiver_id}",
            metadata={'agent_fee': str(agent_fee)} if agent_fee > 0 else {},
            pin=pin
        )
        
        flash(f'Successfully sent {amount} {currency} to {receiver_id}', 'success')
        return redirect(url_for('wallet.wallet_dashboard'))
        
    except InsufficientBalanceError:
        flash('Insufficient balance', 'danger')
        return redirect(url_for('wallet.send'))
    except LimitExceededError as e:
        flash(f'Limit exceeded: {str(e)}', 'danger')
        return redirect(url_for('wallet.send'))
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="SEND_FUNDS_ERROR",
            error_message=str(e),
            context={"component": "send_funds"}
        )
        flash('Unable to send funds. Please try again later.', 'warning')
        return redirect(url_for('wallet.send'))


# =============================================================================
# WITHDRAW ROUTES
# =============================================================================

@wallet_bp.route('/withdraw', endpoint='withdraw')
@login_required
@require_withdraw_access
def withdraw_page():
    """GET: Show withdraw form"""
    from app.wallet.services.wallet_service import WalletService
    
    selected_currency = str(request.args.get("currency") or "UGX").strip().upper()
    account = get_account(current_user.id, selected_currency)
    if not account:
        flash(
            f'You do not have an active {selected_currency} Wallet to withdraw from.',
            'warning',
        )
        return redirect(url_for('wallet.wallet_dashboard'))

    # Read the exact account balance. A user may hold multiple wallet currencies.
    balance = WalletService().ledger_repo.get_balance(
        account.id, str(account.currency).upper()
    )
    available_accounts = AccountModel.query.filter_by(
        user_id=int(current_user.id),
        owner_type="user",
        account_type="user_wallet",
        status="active",
        is_frozen=False,
    ).order_by(AccountModel.currency.asc()).all()
    wallet_currencies = sorted({
        str(item.currency).upper() for item in available_accounts
    })
    return render_template(
        'wallet/withdraw.html',
        account=account,
        balance=balance,
        wallet_currencies=wallet_currencies,
    )


@wallet_bp.route('/withdraw', methods=['POST'])
@login_required
@require_withdraw_access
@require_fresh_user
@require_no_freeze
def withdraw_funds():
    """POST: Process withdrawal request"""
    try:
        amount = request.form.get('amount')
        currency = request.form.get('currency', 'UGX')
        method = request.form.get('method', 'ATM')
        agent_id = request.form.get('agent_id', '')
        
        if not amount:
            flash('Amount is required', 'danger')
            return redirect(url_for('wallet.withdraw'))
        
        try:
            amount = Decimal(amount)
        except:
            flash('Invalid amount', 'danger')
            return redirect(url_for('wallet.withdraw'))
        
        if amount <= 0:
            flash('Amount must be greater than zero', 'danger')
            return redirect(url_for('wallet.withdraw'))
        
        # KYC limit check before processing
        from app.wallet.services.kyc_limit_service import KYCLimitService
        kyc_check = KYCLimitService.check_transaction_allowed(current_user.id, amount, 'withdraw', currency)
        if not kyc_check['allowed']:
            flash(kyc_check.get('reason', 'Withdrawal not permitted for your KYC level.'), 'warning')
            return redirect(url_for('wallet.withdraw'))
        
        # Get existing account (do NOT auto-create)
        account = get_account(current_user.id, currency)
        if not account:
            flash('You need to create a wallet first.', 'warning')
            return redirect(url_for('wallet.wallet_dashboard'))
        
        # Process withdrawal using WalletService
        service = WalletService()
        transaction = service.withdraw(
            account_id=account.id,
            amount=amount,
            currency=currency,
            client_request_id=str(uuid4()),
            metadata={'method': method, 'agent_id': agent_id}
        )
        
        flash(f'Withdrawal of {amount} {currency} initiated successfully!', 'success')
        return redirect(url_for('wallet.wallet_dashboard'))
        
    except InsufficientBalanceError:
        flash('Insufficient balance', 'danger')
        return redirect(url_for('wallet.withdraw'))
    except LimitExceededError as e:
        flash(f'Withdrawal limit exceeded: {str(e)}', 'danger')
        return redirect(url_for('wallet.withdraw'))
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="WITHDRAW_PROCESSING_ERROR",
            error_message=str(e),
            context={"component": "withdraw_processing"}
        )
        flash('Unable to process withdrawal. Please try again later.', 'warning')
        return redirect(url_for('wallet.withdraw'))


# =============================================================================
# TRANSACTIONS ROUTES
# =============================================================================

@wallet_bp.route('/transactions', endpoint='transactions')
@login_required
def wallet_transactions():
    """View all transactions"""
    try:
        account = get_account(current_user.id)
        if not account:
            flash('You need to create a wallet first.', 'warning')
            return redirect(url_for('wallet.wallet_dashboard'))
        
        # Get all transactions where current user is sender or recipient
        transactions = TransactionModel.query.filter(
            or_(
                TransactionModel.user_id == current_user.id,
                TransactionModel.recipient_user_id == current_user.id
            )
        ).order_by(TransactionModel.created_at.desc()).all()
        
        # Format for template compatibility
        formatted_transactions = []
        for tx in transactions:
            formatted_transactions.append({
                'id': tx.id,
                'type': tx.tx_type.value if hasattr(tx.tx_type, 'value') else str(tx.tx_type),
                'amount': float(tx.amount),
                'currency': tx.currency,
                'status': tx.status.value if hasattr(tx.status, 'value') else str(tx.status),
                'timestamp': tx.created_at.isoformat() if tx.created_at else None,
                'to': tx.recipient_user_id,
                'from': tx.user_id,
                'description': tx.tx_metadata.get('description') if tx.tx_metadata else ''
            })
        
        return render_template(
            'wallet/transactions.html',
            transactions=formatted_transactions,
            account=account,
            balance=Decimal('0')
        )
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="TRANSACTIONS_LOAD_ERROR",
            error_message=str(e),
            context={"component": "transactions_load"}
        )
        flash('Unable to load transactions. Please try again later.', 'warning')
        return render_template('wallet/transactions.html', transactions=[], account=None, balance=Decimal('0'))


# =============================================================================
# AGENT PAYOUT ROUTES (Placeholder for agent functionality)
# =============================================================================

@wallet_bp.route('/agent/payout/history')
@login_required
@require_payout_access
def agent_payout_history():
    """View agent payout history"""
    try:
        account = get_account(current_user.id)
        if not account:
            flash('You need to create a wallet first.', 'warning')
            return redirect(url_for('wallet.wallet_dashboard'))
        # Fetch commission summary & payouts
        from app.wallet.services.commission_service import CommissionService
        from app.wallet.services.payout_service import PayoutService

        commission_service = CommissionService()
        payout_service = PayoutService()

        summary = commission_service.get_commission_summary(current_user.id)
        payouts = payout_service.list_requests(current_user.id)

        return render_template('wallet/agent_payout_history.html', account=account, summary=summary, payouts=payouts)
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="PAYOUT_HISTORY_ERROR",
            error_message=str(e),
            context={"component": "payout_history"}
        )
        flash('Unable to load payout history. Please try again later.', 'warning')
        return redirect(url_for('wallet.wallet_dashboard'))


@wallet_bp.route('/agent/payout/request', methods=['GET'])
@login_required
def agent_payout_request_page():
    """Show agent payout request form"""
    try:
        account = get_account(current_user.id)
        if not account:
            flash('You need to create a wallet first.', 'warning')
            return redirect(url_for('wallet.wallet_dashboard'))
        # Commission summary and history
        from app.wallet.services.commission_service import CommissionService
        from app.wallet.services.payout_service import PayoutService

        commission_service = CommissionService()
        payout_service = PayoutService()

        summary = commission_service.get_commission_summary(current_user.id)
        history = commission_service.get_agent_commissions(current_user.id)
        total = summary.get('total_pending') if isinstance(summary, dict) else 0

        return render_template('agent_payout_request.html', agent_id=current_user.id, total=total, history=history)
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="PAYOUT_REQUEST_PAGE_ERROR",
            error_message=str(e),
            context={"component": "payout_request_page"}
        )
        flash('Unable to load payout request page. Please try again later.', 'warning')
        return redirect(url_for('wallet.wallet_dashboard'))


@wallet_bp.route('/agent/payout/request', methods=['POST'])
@login_required
@require_fresh_user
def payout_request_form():
    """Handle payout request submission from agent"""
    try:
        amount = request.form.get('amount')
        method = request.form.get('method', 'bank')
        account_info = request.form.get('account') or {}

        if not amount:
            flash('Amount is required', 'danger')
            return redirect(url_for('wallet.agent_payout_request_page'))

        from decimal import Decimal
        try:
            amount = Decimal(amount)
        except:
            flash('Invalid amount', 'danger')
            return redirect(url_for('wallet.agent_payout_request_page'))

        from app.wallet.services.payout_service import PayoutService
        payout_service = PayoutService()
        # Create payout request (persisted)
        pr = payout_service.create_request(
            agent_id=current_user.id,
            amount=amount,
            currency='UGX',
            payment_method=method,
            payment_details={'account': account_info}
        )

        flash('Payout request submitted', 'success')
        return redirect(url_for('wallet.agent_payout_history'))
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="PAYOUT_REQUEST_SUBMISSION_ERROR",
            error_message=str(e),
            context={"component": "payout_request_submission"}
        )
        flash('Unable to submit payout request. Please try again later.', 'warning')
        return redirect(url_for('wallet.agent_payout_request_page'))


# =============================================================================
# AGENT PORTAL / STATEMENT / REQUIREMENTS
# =============================================================================

@wallet_bp.route('/agent/portal')
@login_required
def agent_portal():
    """Agent portal dashboard: float balance, recent ledger, quick links."""
    try:
        if not getattr(current_user, 'is_agent', False):
            flash('You are not registered as an agent.', 'warning')
            return redirect(url_for('wallet.wallet_dashboard'))

        from app.wallet.services.agent_float_service import AgentFloatService
        from app.wallet.services.agent_statement_service import AgentStatementService
        from app.wallet.services.commission_service import CommissionService

        float_svc = AgentFloatService()
        stmt_svc = AgentStatementService()
        commission_svc = CommissionService()

        float_balance = float_svc.get_balance(current_user.id, 'UGX')
        statement = stmt_svc.generate(current_user.id, 'UGX')
        summary = commission_svc.get_commission_summary(current_user.id)
        recent_ledger = float_svc.ledgers_for(current_user.id, 'UGX', limit=10)

        return render_template(
            'wallet/agent_portal.html',
            float_balance=float_balance,
            statement=statement,
            summary=summary,
            recent_ledger=recent_ledger,
        )
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="AGENT_PORTAL_ERROR",
            error_message=str(e),
            context={"component": "agent_portal"},
        )
        flash('Unable to load agent portal.', 'warning')
        return redirect(url_for('wallet.wallet_dashboard'))


@wallet_bp.route('/agent/statement')
@login_required
def agent_statement():
    """Agent financial statement page."""
    try:
        if not getattr(current_user, 'is_agent', False):
            flash('You are not registered as an agent.', 'warning')
            return redirect(url_for('wallet.wallet_dashboard'))

        from app.wallet.services.agent_statement_service import AgentStatementService
        from app.wallet.services.agent_float_service import AgentFloatService

        stmt_svc = AgentStatementService()
        float_svc = AgentFloatService()

        statement = stmt_svc.generate(current_user.id, 'UGX')
        float_balance = float_svc.get_balance(current_user.id, 'UGX')

        return render_template(
            'wallet/agent_statement.html',
            statement=statement,
            float_balance=float_balance,
        )
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="AGENT_STATEMENT_ERROR",
            error_message=str(e),
            context={"component": "agent_statement"},
        )
        flash('Unable to load agent statement.', 'warning')
        return redirect(url_for('wallet.wallet_dashboard'))


@wallet_bp.route('/agent/requirements')
@login_required
def agent_requirements():
    """Informational page about becoming an AFCON360 agent."""
    try:
        is_agent = getattr(current_user, 'is_agent', False)
        return render_template(
            'wallet/agent_requirements.html',
            is_agent=is_agent,
        )
    except Exception as e:
        flash('Unable to load requirements page.', 'warning')
        return redirect(url_for('wallet.wallet_dashboard'))


# =============================================================================
# AGENT CASH-OUT / REFUND / ONBOARDING (reconstructed flows)
# These handlers call the recovered agent services with their exact signatures.
# Financial services are CRITICAL (§18.1); money movement is done entirely by
# the services (AgentCashOutService / AgentRefundService), never in templates.
# =============================================================================


@wallet_bp.route('/agent/cashout', methods=['GET'])
@login_required
def agent_cashout_request():
    """Agent cash-out page: enter a user's WDR reference code to confirm cash-out."""
    try:
        if not getattr(current_user, 'is_agent', False):
            flash('You are not registered as an agent.', 'warning')
            return redirect(url_for('wallet.agent_requirements'))
        from app.wallet.services.agent_float_service import AgentFloatService
        float_balance = AgentFloatService().get_balance(current_user.id, 'UGX')
        return render_template(
            'wallet/agent_cashout_request.html',
            float_balance=float_balance,
        )
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="AGENT_CASHOUT_PAGE_ERROR",
            error_message=str(e),
            context={"component": "agent_cashout_request"},
        )
        flash('Unable to load cash-out page.', 'warning')
        return redirect(url_for('wallet.agent_portal'))


@wallet_bp.route('/agent/cashout', methods=['POST'])
@login_required
@require_fresh_user
def agent_cashout_confirm():
    """Confirm an agent cash-out using the recovered AgentCashOutService."""
    try:
        if not getattr(current_user, 'is_agent', False):
            flash('You are not registered as an agent.', 'warning')
            return redirect(url_for('wallet.agent_requirements'))

        reference = (request.form.get('reference') or '').strip()
        if not reference:
            flash('A withdrawal reference code is required.', 'danger')
            return redirect(url_for('wallet.agent_cashout_request'))

        from app.wallet.services.agent_cashout_service import AgentCashOutService
        result = AgentCashOutService().confirm(reference, current_user)
        if result.get('success'):
            flash(
                f"Cash-out {reference} confirmed: {result.get('amount')} {result.get('currency')} credited to float.",
                'success',
            )
        else:
            flash(result.get('error', 'Could not confirm cash-out.'), 'danger')
        return redirect(url_for('wallet.agent_cashout_request'))
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="AGENT_CASHOUT_CONFIRM_ERROR",
            error_message=str(e),
            context={"component": "agent_cashout_confirm"},
        )
        flash('Unable to confirm cash-out. Please try again later.', 'warning')
        return redirect(url_for('wallet.agent_cashout_request'))


@wallet_bp.route('/agent/refund', methods=['GET'])
@login_required
def agent_refund():
    """Agent refund page: reverse a previously confirmed agent cash-in."""
    try:
        if not getattr(current_user, 'is_agent', False):
            flash('You are not registered as an agent.', 'warning')
            return redirect(url_for('wallet.agent_requirements'))
        from app.wallet.services.agent_float_service import AgentFloatService
        float_balance = AgentFloatService().get_balance(current_user.id, 'UGX')
        return render_template(
            'wallet/agent_refund.html',
            float_balance=float_balance,
        )
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="AGENT_REFUND_PAGE_ERROR",
            error_message=str(e),
            context={"component": "agent_refund"},
        )
        flash('Unable to load refund page.', 'warning')
        return redirect(url_for('wallet.agent_portal'))


@wallet_bp.route('/agent/refund', methods=['POST'])
@login_required
@require_fresh_user
def agent_refund_submit():
    """Submit an agent cash-in refund using the recovered AgentRefundService."""
    try:
        if not getattr(current_user, 'is_agent', False):
            flash('You are not registered as an agent.', 'warning')
            return redirect(url_for('wallet.agent_requirements'))

        reference = (request.form.get('reference') or '').strip()
        if not reference:
            flash('A cash-in reference code is required.', 'danger')
            return redirect(url_for('wallet.agent_refund'))

        from app.wallet.services.agent_refund_service import AgentRefundService
        result = AgentRefundService().refund(reference, current_user)
        if result.get('success'):
            if result.get('already_refunded'):
                flash(f"Cash-in {reference} was already refunded.", 'info')
            else:
                flash(
                    f"Refund for {reference}: {result.get('amount')} {result.get('currency')} returned to float.",
                    'success',
                )
        else:
            flash(result.get('error', 'Could not process refund.'), 'danger')
        return redirect(url_for('wallet.agent_refund'))
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="AGENT_REFUND_SUBMIT_ERROR",
            error_message=str(e),
            context={"component": "agent_refund_submit"},
        )
        flash('Unable to process refund. Please try again later.', 'warning')
        return redirect(url_for('wallet.agent_refund'))


@wallet_bp.route('/agent/apply', methods=['GET'])
@login_required
def agent_apply():
    """Agent onboarding application form."""
    try:
        if getattr(current_user, 'is_agent', False):
            flash('You are already registered as an agent.', 'info')
            return redirect(url_for('wallet.agent_portal'))

        from app.wallet.services.agent_onboarding_service import is_agency_available_for_country
        available = is_agency_available_for_country(None)
        return render_template(
            'wallet/agent_apply.html',
            agency_available=available,
        )
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="AGENT_APPLY_PAGE_ERROR",
            error_message=str(e),
            context={"component": "agent_apply"},
        )
        flash('Unable to load application page.', 'warning')
        return redirect(url_for('wallet.wallet_dashboard'))


@wallet_bp.route('/agent/apply', methods=['POST'])
@login_required
@require_fresh_user
def agent_apply_submit():
    """Submit an agent onboarding application via AgentOnboardingService."""
    try:
        if getattr(current_user, 'is_agent', False):
            flash('You are already registered as an agent.', 'info')
            return redirect(url_for('wallet.agent_portal'))

        agent_type = request.form.get('agent_type') or 'individual'
        applicant_data = {
            'full_name': (request.form.get('full_name') or '').strip(),
            'phone': (request.form.get('phone') or '').strip(),
            'email': (request.form.get('email') or '').strip(),
            'id_number': (request.form.get('id_number') or '').strip(),
            'agent_code': (request.form.get('agent_code') or '').strip(),
            'organisation_name': (request.form.get('organisation_name') or '').strip(),
            'notes': (request.form.get('notes') or '').strip(),
        }

        from app.wallet.services.agent_onboarding_service import AgentOnboardingService
        result = AgentOnboardingService().submit(current_user, agent_type, applicant_data)
        if result.get('success'):
            flash(
                f"Application submitted. Reference: {result.get('reference')}.",
                'success',
            )
            return redirect(url_for('wallet.agent_applications'))
        else:
            flash(result.get('error', 'Could not submit application.'), 'danger')
            return redirect(url_for('wallet.agent_apply'))
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="AGENT_APPLY_SUBMIT_ERROR",
            error_message=str(e),
            context={"component": "agent_apply_submit"},
        )
        flash('Unable to submit application. Please try again later.', 'warning')
        return redirect(url_for('wallet.agent_apply'))


@wallet_bp.route('/agent/applications')
@login_required
def agent_applications():
    """List the current user's agent onboarding applications."""
    try:
        from app.wallet.models.agent_onboarding import AgentOnboarding
        applications = (
            AgentOnboarding.query
            .filter(
                AgentOnboarding.user_id == current_user.id,
                AgentOnboarding.is_deleted == False,
            )
            .order_by(AgentOnboarding.created_at.desc())
            .all()
        )
        return render_template(
            'wallet/agent_applications.html',
            applications=applications,
            is_admin=False,
        )
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="AGENT_APPLICATIONS_ERROR",
            error_message=str(e),
            context={"component": "agent_applications"},
        )
        flash('Unable to load your applications.', 'warning')
        return redirect(url_for('wallet.wallet_dashboard'))


@wallet_bp.route('/agent/applications/<int:onboarding_id>')
@login_required
def agent_application_detail(onboarding_id):
    """Show one of the current user's agent onboarding applications."""
    try:
        from app.wallet.services.agent_onboarding_service import AgentOnboardingService
        onboarding = AgentOnboardingService().get(onboarding_id)
        if not onboarding or onboarding.is_deleted or onboarding.user_id != current_user.id:
            flash('Application not found.', 'danger')
            return redirect(url_for('wallet.agent_applications'))
        return render_template(
            'wallet/agent_application_detail.html',
            application=onboarding,
            is_agent_view=True,
        )
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="AGENT_APPLICATION_DETAIL_ERROR",
            error_message=str(e),
            context={"component": "agent_application_detail"},
        )
        flash('Unable to load application.', 'warning')
        return redirect(url_for('wallet.agent_applications'))


# =============================================================================
# ADDITIONAL WALLET ROUTES
# =============================================================================

@wallet_bp.route('/terms')
@login_required
def wallet_terms():
    """Wallet terms and conditions page"""
    return render_template('wallet/wallet_terms.html')


@wallet_bp.route('/settings')
@login_required
def wallet_settings():
    """Wallet settings page"""
    try:
        account = get_account(current_user.id)
        if not account:
            flash('You need to create a wallet first.', 'warning')
            return redirect(url_for('wallet.wallet_dashboard'))
        service = WalletService()
        balance_data = service.get_balance(account.user_id)
        balance = balance_data.get('balance', Decimal('0'))
        
        # Get supported currencies
        from app.wallet.services.currency_service import CurrencyService
        currency_service = CurrencyService()
        supported_currencies = currency_service.get_supported_currencies()
        
        return render_template(
            'wallet/wallet_settings.html',
            account=account,
            balance=balance,
            supported_currencies=supported_currencies
        )
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="WALLET_SETTINGS_ERROR",
            error_message=str(e),
            context={"component": "wallet_settings"}
        )
        flash('Unable to load wallet settings. Please try again later.', 'warning')
        return redirect(url_for('wallet.wallet_dashboard'))


@wallet_bp.route('/settings', methods=['POST'])
@login_required
@require_fresh_user
def wallet_settings_update():
  """Update wallet settings"""
  from flask_wtf.csrf import validate_csrf
  csrf_token = request.form.get('csrf_token')
  if not csrf_token:
      flash('Security token missing. Please try again.', 'danger')
      return redirect(url_for('wallet.wallet_settings'))
  try:
      validate_csrf(csrf_token)
  except Exception:
      flash('Invalid security token. Please try again.', 'danger')
      return redirect(url_for('wallet.wallet_settings'))
    
  try:
      account = get_account(current_user.id)
      if not account:
          flash('You need to create a wallet first.', 'warning')
          return redirect(url_for('wallet.wallet_dashboard'))
        
      # Update currency preference if provided
      new_currency = request.form.get('currency')
      if new_currency and new_currency != account.currency:
          from app.wallet.services.currency_service import CurrencyService
          currency_service = CurrencyService()
          if currency_service.validate_currency(new_currency):
              flash('Currency change requires creating a new wallet account', 'info')
          else:
              flash('Invalid currency', 'danger')
        
      flash('Settings updated successfully!', 'success')
      return redirect(url_for('wallet.wallet_settings'))
  except Exception as e:
      from app.utils.error_handler import log_error_to_audit
      log_error_to_audit(
          user_id=current_user.id if current_user.is_authenticated else None,
          error_type="WALLET_SETTINGS_UPDATE_ERROR",
          error_message=str(e),
          context={"component": "wallet_settings_update"}
      )
      flash('Unable to update settings. Please try again later.', 'warning')
      return redirect(url_for('wallet.wallet_settings'))


# -----------------------------------------------------------------------------
# Transaction PIN endpoints
# -----------------------------------------------------------------------------
@wallet_bp.route('/pin', methods=['GET'])
@login_required
def pin_page():
    """Show PIN management page - forward to template if available."""
    try:
        account = get_account(current_user.id)
        if not account:
            flash('You need to create a wallet first.', 'warning')
            return redirect(url_for('wallet.wallet_dashboard'))
        has_pin = bool(getattr(current_user, 'transaction_pin_hash', None))
        next_url = _safe_wallet_return_url(request.args.get("next"))
        return render_template(
            'wallet/pin.html',
            account=account,
            has_pin=has_pin,
            next_url=next_url,
        )
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="PIN_PAGE_ERROR",
            error_message=str(e),
            context={"component": "pin_page"}
        )
        flash('Unable to load PIN page. Please try again later.', 'warning')
        return redirect(url_for('wallet.wallet_settings'))


@wallet_bp.route('/pin/set', methods=['POST'])
@login_required
@require_fresh_user
def set_pin():
    """Set or change a transaction PIN with current-PIN/password reauthentication."""
    user = getattr(g, "fresh_user", current_user)
    pin = str(request.form.get('pin') or '')
    confirm = str(request.form.get('confirm_pin') or '')
    return_to = _safe_wallet_return_url(
        request.form.get("next") or request.args.get("next")
    )

    if not pin or not confirm:
        flash('PIN and confirmation are required', 'danger')
        return redirect(url_for('wallet.pin_page', next=return_to) if return_to else url_for('wallet.pin_page'))
    if pin != confirm:
        flash('PINs do not match', 'danger')
        return redirect(url_for('wallet.pin_page', next=return_to) if return_to else url_for('wallet.pin_page'))
    if not pin.isdigit() or len(pin) not in (4, 5, 6):
        flash('Your transaction PIN must contain 4–6 digits.', 'danger')
        return redirect(url_for('wallet.pin_page', next=return_to) if return_to else url_for('wallet.pin_page'))

    try:
        if user.transaction_pin_hash:
            current_pin = str(request.form.get("current_pin") or "")
            if not current_pin or not user.verify_transaction_pin(current_pin, session=db.session):
                db.session.commit()  # persist failed-attempt/lockout counters
                flash('Your current transaction PIN is incorrect or locked.', 'danger')
                return redirect(url_for('wallet.pin_page', next=return_to) if return_to else url_for('wallet.pin_page'))
        else:
            password = str(request.form.get("password") or "")
            if not password or not user.verify_password(password):
                db.session.rollback()
                flash('Enter your account password to set your first transaction PIN.', 'danger')
                return redirect(url_for('wallet.pin_page', next=return_to) if return_to else url_for('wallet.pin_page'))

        user.set_transaction_pin(pin, session=db.session)
        db.session.commit()
        flash('Transaction PIN set successfully.', 'success')
        return redirect(return_to or url_for('wallet.wallet_settings'))
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), 'danger')
        return redirect(url_for('wallet.pin_page', next=return_to) if return_to else url_for('wallet.pin_page'))
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Wallet transaction PIN update failed for user %s", user.id)
        flash('Unable to update your transaction PIN. Please try again later.', 'warning')
        return redirect(url_for('wallet.pin_page', next=return_to) if return_to else url_for('wallet.pin_page'))


# ---------------------------------------------------------------------------
# Wallet-owned marketplace invoice checkout
# ---------------------------------------------------------------------------

@wallet_bp.route('/marketplace/invoices/<uuid:invoice_id>/checkout', methods=['GET', 'POST'])
@login_required
@require_fresh_user
def marketplace_invoice_checkout(invoice_id):
    """Browser checkout for an authenticated payer's Wallet-owned invoice.

    Marketplace modules hand the payer to this Wallet page. Only Wallet
    presents payment authorization and accepts the transaction PIN.
    """
    from app.wallet.services.marketplace_invoice_service import (
        MarketplaceInvoiceError,
        MarketplaceInvoiceService,
    )

    user = getattr(g, "fresh_user", current_user)
    try:
        invoice = MarketplaceInvoiceService.get_invoice(invoice_id, for_update=False)
        if int(invoice.payer_user_id) != int(user.id):
            # Hide invoice existence from other signed-in accounts.
            abort(404)

        metadata = invoice.invoice_metadata if isinstance(invoice.invoice_metadata, dict) else {}
        success_url = _safe_wallet_return_url(metadata.get("success_return_url"))
        cancel_url = _safe_wallet_return_url(metadata.get("cancel_return_url"))
        if invoice.status == "paid" and invoice.outstanding_amount <= Decimal("0"):
            return redirect(success_url or url_for("wallet.wallet_dashboard"))
        if invoice.status == "refund_pending":
            flash(
                "Wallet is reconciling a refund already initiated for this invoice. "
                "Do not pay again; the service will verify the refund outcome.",
                "warning",
            )
            return redirect(success_url or url_for("wallet.wallet_dashboard"))
        if invoice.status in {"cancelled", "failed", "refunded", "partially_refunded"}:
            flash("This invoice is no longer payable. Return to the service to review its status.", "warning")
            return redirect(cancel_url or url_for("wallet.wallet_dashboard"))

        available_methods = MarketplaceInvoiceService.list_available_methods(
            payer_user_id=int(user.id),
            currency=invoice.currency,
            amount=invoice.outstanding_amount,
            settlement_timing=invoice.settlement_timing,
            service_country_code=invoice.service_country_code,
            payer_country_code=invoice.payer_country_code,
            service_code=invoice.service_code,
        )
        wallet_method = next(
            (item for item in available_methods if item.get("code") == "wallet"),
            None,
        )

        attempt_key = str(request.form.get("idempotency_key") or "").strip()
        if request.method == "POST":
            payment_method = str(request.form.get("payment_method") or "").strip().lower()
            pin = str(request.form.get("pin") or "")
            if payment_method != "wallet":
                flash("This payment method is not available for this invoice.", "danger")
            elif wallet_method is None:
                flash("Wallet cannot currently collect this invoice. No payment was attempted.", "warning")
            elif not attempt_key or len(attempt_key) < 8 or len(attempt_key) > 255:
                flash("Refresh checkout to create a new secure payment request.", "danger")
            elif not pin:
                flash("Enter your Wallet transaction PIN to continue.", "danger")
            else:
                try:
                    result = MarketplaceInvoiceService.collect_now_with_wallet_balance(
                        invoice_id=invoice.id,
                        payer_user_id=int(user.id),
                        pin=pin,
                        idempotency_key=attempt_key,
                    )
                    outcome = MarketplaceInvoiceService.get_service_financial_outcome(
                        service_code=invoice.service_code,
                        service_reference=invoice.service_reference,
                        invoice_id=invoice.id,
                    )
                    invoice_amount = Decimal(str(outcome.get("invoice_amount") or "0"))
                    collected = Decimal(str(outcome.get("net_collected_amount") or "0"))
                    outstanding = Decimal(str(outcome.get("outstanding_amount") or "0"))
                    if (
                        outcome.get("status") == "paid"
                        and collected >= invoice_amount
                        and outstanding <= Decimal("0")
                    ):
                        flash("Wallet confirmed payment for this invoice.", "success")
                        return redirect(success_url or url_for("wallet.wallet_dashboard"))
                    flash(
                        "Wallet recorded the payment, but the invoice is not fully paid. "
                        f"Outstanding balance: {outstanding} {invoice.currency}.",
                        "warning",
                    )
                    attempt_key = ""
                except MarketplaceInvoiceError as exc:
                    flash(exc.message, "danger")
                    if exc.code not in {
                        "settlement_awaiting_reconciliation",
                        "settlement_unverified",
                        "attempt_reconciliation_required",
                    }:
                        attempt_key = ""
                except Exception:
                    db.session.rollback()
                    current_app.logger.exception(
                        "Wallet marketplace checkout failed for invoice %s", invoice.id
                    )
                    flash(
                        "Wallet could not confirm this payment. Refresh the invoice status before trying again.",
                        "danger",
                    )
                    attempt_key = ""

                invoice = MarketplaceInvoiceService.get_invoice(invoice.id, for_update=False)
                metadata = invoice.invoice_metadata if isinstance(invoice.invoice_metadata, dict) else {}
                wallet_method = next(
                    (
                        item for item in MarketplaceInvoiceService.list_available_methods(
                            payer_user_id=int(user.id),
                            currency=invoice.currency,
                            amount=invoice.outstanding_amount,
                            settlement_timing=invoice.settlement_timing,
                            service_country_code=invoice.service_country_code,
                            payer_country_code=invoice.payer_country_code,
                            service_code=invoice.service_code,
                        ) if item.get("code") == "wallet"
                    ),
                    None,
                )

        from uuid import uuid4
        if not attempt_key:
            attempt_key = uuid4().hex
        return render_template(
            "wallet/marketplace_invoice_checkout.html",
            invoice=invoice,
            wallet_method=wallet_method,
            attempt_key=attempt_key,
            pin_configured=bool(getattr(user, "transaction_pin_hash", None)),
            pin_setup_url=url_for(
                "wallet.pin_page",
                next=url_for("wallet.marketplace_invoice_checkout", invoice_id=invoice.id),
            ),
            cancel_url=cancel_url or url_for("wallet.wallet_dashboard"),
        )
    except MarketplaceInvoiceError as exc:
        db.session.rollback()
        if exc.code in {"invoice_not_found", "invoice_access_denied"}:
            abort(404)
        flash(exc.message, "danger")
        return redirect(url_for("wallet.wallet_dashboard"))
    except Exception as exc:
        from werkzeug.exceptions import HTTPException
        if isinstance(exc, HTTPException):
            raise
        db.session.rollback()
        current_app.logger.exception("Wallet marketplace checkout page unavailable")
        flash("Wallet could not load this invoice. Please try again.", "warning")
        return redirect(url_for("wallet.wallet_dashboard"))


@wallet_bp.route('/fx-rates')
@login_required
def fx_rates():
    """View FX rates page with safety indicators."""
    try:
        from app.wallet.services.fx_service import FXService
        fx_service = FXService()
        
        account = get_account(current_user.id)
        base_currency = request.args.get('base') or (account.currency if account else 'USD')
        
        # Use the dict format method
        rates = fx_service.get_all_rates_as_dict(base_currency)
        
        # Show warning if no rates available
        if not rates.get('rates'):
            flash(
                "Exchange rates are currently being updated. Some features may be temporarily unavailable.",
                "warning"
            )
        
        return render_template(
            'wallet/fx_rates.html', 
            rates=rates,
            base_currency=base_currency
        )
    except Exception as e:
        current_app.logger.error(f"FX rates error: {e}")
        flash('Unable to load FX rates. Please try again later.', 'warning')
        return redirect(url_for('wallet.wallet_dashboard'))


@wallet_bp.route('/compliance')
@login_required
def compliance_status():
    """View compliance status page"""
    try:
        account = get_account(current_user.id)
        if not account:
            flash('You need to create a wallet first.', 'warning')
            return redirect(url_for('wallet.wallet_dashboard'))
        
        return render_template('wallet/compliance.html', account=account, balance=Decimal('0'))
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="COMPLIANCE_STATUS_ERROR",
            error_message=str(e),
            context={"component": "compliance_status"}
        )
        flash('Unable to load compliance status. Please try again later.', 'warning')
        return redirect(url_for('wallet.wallet_dashboard'))


@wallet_bp.route('/history')
@login_required
def transaction_history():
    """Detailed transaction history page"""
    try:
        account = get_account(current_user.id)
        if not account:
            flash('You need to create a wallet first.', 'warning')
            return redirect(url_for('wallet.wallet_dashboard'))
        service = WalletService()
        
        # Get transaction history with filters
        transaction_type = request.args.get('type')
        limit = request.args.get('limit', 50, type=int)
        
        history = service.get_transaction_history(
            user_id=account.user_id,
            limit=limit,
            transaction_type=transaction_type
        )
        
        return render_template(
            'wallet/transaction_history.html',
            transactions=history.get('transactions', []),
            pagination=history.get('pagination', {}),
            account=account
        )
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="TRANSACTION_HISTORY_ERROR",
            error_message=str(e),
            context={"component": "transaction_history"}
        )
        flash('Unable to load transaction history. Please try again later.', 'warning')
        return redirect(url_for('wallet.wallet_dashboard'))


# =============================================================================
# API ENDPOINTS (JSON)
# =============================================================================

@wallet_bp.route('/api/balance')
@login_required
def api_balance():
    """API: Get current balance"""
    try:
        account = get_account(current_user.id)
        if not account:
            return jsonify({'success': False, 'error': 'No wallet account'}), 404
        service = WalletService()
        balance = service.get_balance(account.user_id)
        
        return jsonify({
            'success': True,
            'balance': str(balance),
            'currency': account.currency,
            'account_id': str(account.id)
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@wallet_bp.route('/api/transactions')
@login_required
def api_transactions():
    """API: Get transaction history"""
    try:
        account = get_account(current_user.id)
        if not account:
            return jsonify({'success': False, 'error': 'No wallet account'}), 404
        limit = request.args.get('limit', 50, type=int)
        
        transactions = TransactionModel.query.filter(
            or_(
                TransactionModel.user_id == current_user.id,
                TransactionModel.recipient_user_id == current_user.id
            )
        ).order_by(TransactionModel.created_at.desc()).limit(limit).all()
        
        return jsonify({
            'success': True,
            'transactions': [
                {
                    'id': str(tx.id),
                    'type': tx.tx_type.value if hasattr(tx.tx_type, 'value') else str(tx.tx_type),
                    'amount': str(tx.amount),
                    'currency': tx.currency,
                    'status': tx.status.value if hasattr(tx.status, 'value') else str(tx.status),
                    'created_at': tx.created_at.isoformat() if tx.created_at else None,
                    'description': tx.tx_metadata.get('description') if tx.tx_metadata else ''
                }
                for tx in transactions
            ]
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@wallet_bp.route('/fx-convert', endpoint='fx_convert')
@login_required
def fx_convert_page():
    """GET: Show FX conversion form"""
    account = get_account(current_user.id)
    if not account:
        flash('You need to create a wallet first.', 'warning')
        return redirect(url_for('wallet.wallet_dashboard'))
    return render_template('wallet/fx_convert.html', account=account, balance=Decimal('0'))


# =============================================================================
# FINANCIAL ACCOUNT LOOKUP SYSTEM (Financial Roles Only)
# =============================================================================

def _has_financial_access(user) -> bool:
    """Check if user has financial access (Owner, Super Admin, Admin, Wallet Admin, Compliance, Auditor)."""
    if not user or not user.is_authenticated:
        return False

    # Owner has ultimate access
    if user.is_app_owner():
        return True

    role_names = user.role_names if hasattr(user, 'role_names') else []
    financial_roles = {'owner', 'super_admin', 'admin', 'wallet_admin', 'compliance_officer', 'auditor'}
    return any(role in financial_roles for role in role_names)


@wallet_bp.route('/financial/lookup', methods=['GET', 'POST'])
@login_required
def financial_account_lookup():
    """
    Search for user accounts by name, email, phone, or username.
    Only users with financial roles can access this.
    """
    from app.identity.models.user import User
    from app.profile.models import get_profile_by_user, UserProfile
    from app.wallet.models.ledger import AccountModel
    from sqlalchemy import or_
    from decimal import Decimal

    # Authorisation check
    if not _has_financial_access(current_user):
        flash('You do not have permission to access financial account lookup.', 'danger')
        return redirect(url_for('wallet.wallet_dashboard'))

    results = []
    search_query = None
    search_type = 'all'

    if request.method == 'POST':
        search_query = request.form.get('search_query', '').strip()
        search_type = request.form.get('search_type', 'all')

        if search_query and len(search_query) >= 2:
            query = User.query.filter(User.is_deleted == False)

            if search_type == 'all' or search_type == 'name':
                query = query.join(UserProfile, User.public_id == UserProfile.user_id)
                query = query.filter(UserProfile.full_name.ilike(f'%{search_query}%'))

            if search_type == 'all' or search_type == 'email':
                query = query.filter(User.email.ilike(f'%{search_query}%'))

            if search_type == 'all' or search_type == 'phone':
                query = query.filter(User.phone.ilike(f'%{search_query}%'))

            if search_type == 'all' or search_type == 'username':
                query = query.filter(User.username.ilike(f'%{search_query}%'))

            users = query.limit(50).all()

            for user in users:
                profile = get_profile_by_user(user.public_id)
                account = AccountModel.query.filter_by(user_id=user.id).first()

                results.append({
                    'user': user,
                    'profile': profile,
                    'account': account,
                    'account_status': 'active' if account and account.verified else 'pending_activation' if account else 'no_wallet',
                    'account_balance': Decimal('0'),
                    'account_currency': account.currency if account else 'N/A',
                    'roles': user.role_names if hasattr(user, 'role_names') else [],
                    'is_frozen': account.is_frozen if account else False
                })

    return render_template(
        'wallet/financial/account_lookup.html',
        results=results,
        search_query=search_query,
        search_type=search_type,
        total_results=len(results),
        has_access=_has_financial_access(current_user)
    )


@wallet_bp.route('/financial/account/<public_id>')
@login_required
def financial_account_detail(public_id):
    """
    View detailed account information for a specific user.
    Only users with financial roles can access this.
    """
    from app.identity.models.user import User
    from app.profile.models import get_profile_by_user, UserProfile
    from app.wallet.models.ledger import AccountModel
    from app.wallet.models.transaction import TransactionModel
    from app.audit.comprehensive_audit import SecurityEventLog
    from sqlalchemy import or_
    from decimal import Decimal
    from datetime import datetime, timezone

    # Authorisation check
    if not _has_financial_access(current_user):
        flash('You do not have permission to view financial account details.', 'danger')
        return redirect(url_for('wallet.wallet_dashboard'))

    user = User.query.filter_by(public_id=public_id, is_deleted=False).first()
    if not user:
        flash('User not found.', 'danger')
        return redirect(url_for('wallet.financial_account_lookup'))

    profile = get_profile_by_user(user.public_id)
    account = AccountModel.query.filter_by(user_id=user.id).first()

    # Recent transactions
    recent_transactions = []
    if account:
        recent_transactions = TransactionModel.query.filter(
            or_(
                TransactionModel.user_id == user.id,
                TransactionModel.recipient_user_id == user.id
            )
        ).order_by(TransactionModel.created_at.desc()).limit(20).all()

    # Summary stats
    total_deposits = Decimal('0')
    total_withdrawals = Decimal('0')
    total_transfers_sent = Decimal('0')
    total_transfers_received = Decimal('0')

    for tx in recent_transactions:
        if tx.status.value == 'COMPLETED':
            if tx.tx_type.value == 'DEPOSIT':
                total_deposits += tx.amount
            elif tx.tx_type.value == 'WITHDRAW':
                total_withdrawals += tx.amount
            elif tx.tx_type.value == 'TRANSFER':
                if tx.user_id == user.id:
                    total_transfers_sent += tx.amount
                elif tx.recipient_user_id == user.id:
                    total_transfers_received += tx.amount

    # Active sessions
    active_sessions = []
    if user:
        from app.identity.models.user import Session
        now = datetime.now(timezone.utc)
        active_sessions = Session.query.filter_by(
            user_id=user.id,
            revoked_at=None
        ).filter(Session.expires_at > now).order_by(Session.created_at.desc()).all()

    # KYC info
    kyc_info = {}
    try:
        from app.auth.kyc_compliance import calculate_kyc_tier
        kyc_info = calculate_kyc_tier(user.id)
    except Exception:
        kyc_info = {'tier': 0, 'tier_name': 'Unregistered'}

    # Security events for this user
    security_events = []
    if user:
        security_events = SecurityEventLog.query.filter_by(
            user_id=user.id
        ).order_by(SecurityEventLog.created_at.desc()).limit(50).all()

    # FX conversions for this user
    fx_conversions = []
    if account:
        try:
            from app.wallet.models.fx import FXRateModel
            # FX conversions are tracked in transactions with type FX or in a separate FX log
            # For now, we'll note that FX activity exists
            fx_conversions = TransactionModel.query.filter(
                TransactionModel.user_id == user.id,
                TransactionModel.tx_type == 'FX'
            ).order_by(TransactionModel.created_at.desc()).limit(20).all()
        except Exception:
            pass

    # Payout requests for this user
    payout_requests = []
    if account:
        try:
            from app.wallet.models.payout import PayoutRequest
            payout_requests = PayoutRequest.query.filter_by(
                agent_id=user.id
            ).order_by(PayoutRequest.created_at.desc()).limit(20).all()
        except Exception:
            pass

    # Adjustments for this user
    adjustments = []
    if account:
        try:
            adjustments = TransactionModel.query.filter(
                TransactionModel.user_id == user.id,
                TransactionModel.tx_type == 'ADJUSTMENT'
            ).order_by(TransactionModel.created_at.desc()).limit(20).all()
        except Exception:
            pass

    # Wallet creation tracker events (admin view)
    creation_events = []
    if account:
        try:
            from app.wallet.services.wallet_creation_tracker import WalletCreationTracker
            creation_events = WalletCreationTracker.get_events_for_account(str(account.id))
        except Exception:
            pass

    # Build comprehensive activity timeline
    timeline = []

    # 1. User account creation
    timeline.append({
        'timestamp': user.created_at.isoformat() if user.created_at else None,
        'type': 'account_created',
        'label': 'User Account Created',
        'description': f'User account created for {user.email or user.username}',
        'icon': 'fa-user-plus',
        'color': 'blue'
    })

    # 2. Profile creation
    if profile and profile.created_at:
        timeline.append({
            'timestamp': profile.created_at.isoformat() if profile.created_at else None,
            'type': 'profile_created',
            'label': 'Profile Created',
            'description': f'Profile created for {profile.full_name or user.username}',
            'icon': 'fa-id-card',
            'color': 'green'
        })

    # 3. Wallet/account creation
    if account and account.created_at:
        timeline.append({
            'timestamp': account.created_at.isoformat() if account.created_at else None,
            'type': 'wallet_created',
            'label': 'Wallet Created',
            'description': f'Wallet created with currency {account.currency}',
            'icon': 'fa-wallet',
            'color': 'purple'
        })

    # 4. Wallet activation
    if account and account.verified and account.terms_accepted_at:
        timeline.append({
            'timestamp': account.terms_accepted_at.isoformat() if account.terms_accepted_at else None,
            'type': 'wallet_activated',
            'label': 'Wallet Activated',
            'description': 'Wallet activated with terms accepted',
            'icon': 'fa-check-circle',
            'color': 'green'
        })

    # 5. Wallet suspension/freeze events
    if account and account.is_frozen and account.frozen_at:
        timeline.append({
            'timestamp': account.frozen_at.isoformat() if account.frozen_at else None,
            'type': 'wallet_frozen',
            'label': 'Wallet Frozen',
            'description': f'Wallet frozen: {account.frozen_reason or "No reason provided"}',
            'icon': 'fa-snowflake',
            'color': 'red'
        })

    # 6. Security events
    for event in security_events:
        timeline.append({
            'timestamp': event.created_at.isoformat() if event.created_at else None,
            'type': 'security_event',
            'label': f'Security Event: {event.event_type}',
            'description': event.description or '',
            'icon': 'fa-shield-alt',
            'color': 'red' if event.severity.value == 'WARNING' else 'orange'
        })

    # 7. All transactions (chronological)
    all_transactions = TransactionModel.query.filter(
        or_(
            TransactionModel.user_id == user.id,
            TransactionModel.recipient_user_id == user.id
        )
    ).order_by(TransactionModel.created_at.asc()).all()

    for tx in all_transactions:
        timeline.append({
            'timestamp': tx.created_at.isoformat() if tx.created_at else None,
            'type': 'transaction',
            'label': f'Transaction: {tx.tx_type.value}',
            'description': f'{tx.amount} {tx.currency} - {tx.status.value}',
            'icon': 'fa-exchange-alt',
            'color': 'blue'
        })

    # 8. FX conversions
    for fx in fx_conversions:
        timeline.append({
            'timestamp': fx.created_at.isoformat() if fx.created_at else None,
            'type': 'fx_conversion',
            'label': f'FX Conversion: {fx.tx_type.value}',
            'description': f'{fx.amount} {fx.currency} - {fx.status.value}',
            'icon': 'fa-exchange-alt',
            'color': 'cyan'
        })

    # 9. Payout requests
    for payout in payout_requests:
        timeline.append({
            'timestamp': payout.created_at.isoformat() if payout.created_at else None,
            'type': 'payout',
            'label': f'Payout Request: {payout.status}',
            'description': f'{payout.amount} {payout.currency} via {payout.payment_method}',
            'icon': 'fa-money-bill-wave',
            'color': 'green'
        })

    # 10. Adjustments
    for adj in adjustments:
        timeline.append({
            'timestamp': adj.created_at.isoformat() if adj.created_at else None,
            'type': 'adjustment',
            'label': f'Adjustment: {adj.tx_type.value}',
            'description': f'{adj.amount} {adj.currency} - {adj.status.value}',
            'icon': 'fa-wrench',
            'color': 'orange'
        })

    # Sort timeline by timestamp (oldest first)
    timeline.sort(key=lambda x: x['timestamp'] or '')

    context = {
        'user': user,
        'profile': profile,
        'account': account,
        'recent_transactions': recent_transactions,
        'all_transactions': all_transactions,
        'total_deposits': total_deposits,
        'total_withdrawals': total_withdrawals,
        'total_transfers_sent': total_transfers_sent,
        'total_transfers_received': total_transfers_received,
        'active_sessions': active_sessions,
        'kyc_info': kyc_info,
        'user_roles': user.role_names if hasattr(user, 'role_names') else [],
        'is_frozen': account.is_frozen if account else False,
        'frozen_reason': account.frozen_reason if account else None,
        'account_status': 'active' if account and account.verified else 'pending_activation' if account else 'no_wallet',
        'has_access': _has_financial_access(current_user),
        'security_events': security_events,
        'timeline': timeline,
        'account_created_at': account.created_at if account else None,
        'account_activated_at': account.terms_accepted_at if account and account.verified else None,
        'profile_created_at': profile.created_at if profile else None,
        'user_created_at': user.created_at,
        'fx_conversions': fx_conversions,
        'payout_requests': payout_requests,
        'adjustments': adjustments,
        'total_transactions': len(all_transactions),
        'total_fx_conversions': len(fx_conversions),
        'total_payouts': len(payout_requests),
        'total_adjustments': len(adjustments),
        'creation_events': creation_events
    }

    return render_template('wallet/financial/account_detail.html', **context)


@wallet_bp.route('/financial/account/<public_id>/freeze', methods=['POST'])
@login_required
def financial_freeze_account(public_id):
    """
    Freeze a user's wallet account (Owner, Super Admin, Admin, Wallet Admin only).
    """
    from app.identity.models.user import User
    from app.wallet.models.ledger import AccountModel
    from app.extensions import db
    from datetime import datetime, timezone

    # Authorisation check (only high-level financial roles)
    if not current_user.is_app_owner() and not any(role in current_user.role_names for role in ['super_admin', 'admin', 'wallet_admin']):
        flash('You do not have permission to freeze accounts.', 'danger')
        return redirect(url_for('wallet.financial_account_lookup'))

    user = User.query.filter_by(public_id=public_id, is_deleted=False).first()
    if not user:
        flash('User not found.', 'danger')
        return redirect(url_for('wallet.financial_account_lookup'))

    account = AccountModel.query.filter_by(user_id=user.id).first()
    if not account:
        flash('User does not have a wallet account.', 'warning')
        return redirect(url_for('wallet.financial_account_detail', public_id=public_id))

    reason = request.form.get('reason', '').strip()
    if not reason:
        flash('Please provide a reason for freezing the account.', 'danger')
        return redirect(url_for('wallet.financial_account_detail', public_id=public_id))

    if account.is_frozen:
        flash('Account is already frozen.', 'warning')
        return redirect(url_for('wallet.financial_account_detail', public_id=public_id))

    account.is_frozen = True
    account.frozen_reason = reason
    account.frozen_at = datetime.now(timezone.utc)
    account.frozen_by = current_user.id
    db.session.commit()

    # Audit log
    from app.audit.comprehensive_audit import AuditService
    AuditService.security(
        event_type="account_frozen",
        severity="WARNING",
        description=f"Account {account.id} frozen by {current_user.username}",
        user_id=current_user.id,
        extra_data={"target_user_id": user.id, "reason": reason}
    )

    flash(f'Account for {user.email} has been frozen.', 'success')
    return redirect(url_for('wallet.financial_account_detail', public_id=public_id))


@wallet_bp.route('/financial/account/<public_id>/unfreeze', methods=['POST'])
@login_required
def financial_unfreeze_account(public_id):
    """
    Unfreeze a user's wallet account (Owner, Super Admin, Admin, Wallet Admin only).
    """
    from app.identity.models.user import User
    from app.wallet.models.ledger import AccountModel
    from app.extensions import db

    # Authorisation check
    if not current_user.is_app_owner() and not any(role in current_user.role_names for role in ['super_admin', 'admin', 'wallet_admin']):
        flash('You do not have permission to unfreeze accounts.', 'danger')
        return redirect(url_for('wallet.financial_account_lookup'))

    user = User.query.filter_by(public_id=public_id, is_deleted=False).first()
    if not user:
        flash('User not found.', 'danger')
        return redirect(url_for('wallet.financial_account_lookup'))

    account = AccountModel.query.filter_by(user_id=user.id).first()
    if not account:
        flash('User does not have a wallet account.', 'warning')
        return redirect(url_for('wallet.financial_account_detail', public_id=public_id))

    if not account.is_frozen:
        flash('Account is not frozen.', 'warning')
        return redirect(url_for('wallet.financial_account_detail', public_id=public_id))

    account.is_frozen = False
    account.frozen_reason = None
    account.frozen_at = None
    account.frozen_by = None
    db.session.commit()

    from app.audit.comprehensive_audit import AuditService
    AuditService.security(
        event_type="account_unfrozen",
        severity="INFO",
        description=f"Account {account.id} unfrozen by {current_user.username}",
        user_id=current_user.id,
        extra_data={"target_user_id": user.id}
    )

    flash(f'Account for {user.email} has been unfrozen.', 'success')
    return redirect(url_for('wallet.financial_account_detail', public_id=public_id))
