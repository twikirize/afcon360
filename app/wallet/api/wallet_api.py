"""
app/wallet/api/wallet_api.py
REST API endpoints for wallet operations with security fixes.

Fixed vulnerabilities:
- CORS: Uses ALLOWED_ORIGINS from config instead of wildcard *
- Added @require_not_frozen decorator
- Commission recording moved inside transaction boundary
"""

from datetime import datetime, timezone
from decimal import Decimal
from functools import wraps
import uuid
from flask import Blueprint, request, jsonify, current_app
from flask_login import login_required, current_user

# SECURITY: Rate limiting for financial endpoints
from app.extensions import db, limiter

from app.wallet.services.wallet_service import WalletService
from app.wallet.services.currency_service import CurrencyService
from app.wallet.validators import DepositRequest, WithdrawRequest, TransferRequest, extract_idempotency_key
from app.utils.id_validator import assert_internal_id
# from app.wallet.middleware.kill_switch import require_wallet_enabled  # DELETED
from app.wallet.exceptions import (
    InsufficientBalanceError,
    UnsupportedCurrencyError,
    WalletNotFoundError,
    LimitExceededError,
    DuplicateTransactionError,
    WalletFrozenError,
    ConversionError,
    TransactionPINError
)
from app.wallet.exceptions import TransactionPINError
from app.wallet.services.commission_service import CommissionService
from app.wallet.services.payout_service import PayoutService
from app.wallet.services.payment_identity_service import resolve_payment_recipient
from app.wallet.services.marketplace_invoice_service import (
    MarketplaceInvoiceService,
    MarketplaceInvoiceError,
)

# Create blueprint
wallet_api_bp = Blueprint('wallet_api', __name__, url_prefix='/api/wallet')




# ============================================================================
# ============================================================================
# SECURITY DECORATORS
# ============================================================================

def require_not_frozen(f):
    """Decorator to check if user's wallet is not frozen."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        service = WalletService()
        # Check if wallet is frozen
        wallet = service.wallet_repo.get_by_user_id(current_user.id)
        if wallet and wallet.is_frozen:
            return jsonify({
                "status": "error",
                "code": "WALLET_FROZEN",
                "message": f"Wallet is frozen: {wallet.frozen_reason or 'No reason provided'}"
            }), 403
        return f(*args, **kwargs)
    return decorated_function


def require_role(*allowed_roles):
    """Decorator to check if user has required role."""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            # Simple role check - enhance based on your auth system
            if not hasattr(current_user, 'role') or current_user.role not in allowed_roles:
                return jsonify({
                    "status": "error",
                    "code": "FORBIDDEN",
                    "message": "Insufficient permissions"
                }), 403
            return f(*args, **kwargs)
        return decorated_function
    return decorator


def validate_csrf_token(f):
    """
    Decorator to validate CSRF token for state-changing operations.
    
    SECURITY: This prevents cross-site request forgery attacks.
    Token must be provided in X-CSRF-Token header.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        from flask_wtf.csrf import validate_csrf
        from flask import session
        
        # Get CSRF token from header
        csrf_token = request.headers.get('X-CSRF-Token') or request.headers.get('X-CSRFToken')
        
        if not csrf_token:
            return jsonify({
                "status": "error",
                "code": "CSRF_TOKEN_REQUIRED",
                "message": "X-CSRF-Token header is required for this operation"
            }), 403
        
        try:
            validate_csrf(csrf_token)
        except Exception as e:
            current_app.logger.warning(f"CSRF validation failed: {e}")
            return jsonify({
                "status": "error",
                "code": "INVALID_CSRF_TOKEN",
                "message": "Invalid or expired CSRF token"
            }), 403
        
        return f(*args, **kwargs)
    return decorated_function




# ---------------------------------------------------------------------------
# External host cash receipts (Events)
# ---------------------------------------------------------------------------

@wallet_api_bp.route('/cash-receipts', methods=['POST'])
@login_required
@validate_csrf_token
@limiter.limit("10 per minute")
def record_external_cash_receipt():
    """Record physical cash received by an authorized event cashier.

    The collector must be the authenticated session user. Events registers the
    server-side authorization callback in app.extensions; without it this
    endpoint fails closed. Wallet never trusts a client-supplied collector or
    collection-point identifier as proof of authorization.
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "code": "invalid_payload",
            "message": "A JSON cash receipt payload is required.",
        }), 400

    required_fields = (
        "invoice_id",
        "amount",
        "currency",
        "collector_id",
        "collection_point",
        "timestamp",
    )
    missing = [
        field for field in required_fields
        if data.get(field) is None or str(data.get(field)).strip() == ""
    ]
    if missing:
        return jsonify({
            "success": False,
            "code": "missing_fields",
            "message": "Required receipt fields are missing.",
            "fields": missing,
        }), 400

    raw_collector_id = data.get("collector_id")
    try:
        collector_id = int(raw_collector_id)
    except (TypeError, ValueError):
        return jsonify({
            "success": False,
            "code": "invalid_collector",
            "message": "A valid authenticated cashier is required.",
        }), 400
    if isinstance(raw_collector_id, bool) or collector_id <= 0:
        return jsonify({
            "success": False,
            "code": "invalid_collector",
            "message": "A valid authenticated cashier is required.",
        }), 400
    if collector_id != int(current_user.id):
        return jsonify({
            "success": False,
            "code": "collector_mismatch",
            "message": "The collector must match the authenticated user.",
        }), 403

    authorizer = current_app.extensions.get("pamoja_cash_receipt_authorizer")
    try:
        result = MarketplaceInvoiceService.record_external_cash_receipt(
            invoice_id=data.get("invoice_id"),
            amount=data.get("amount"),
            currency=data.get("currency"),
            collector_user_id=collector_id,
            collection_point=data.get("collection_point"),
            received_at=data.get("timestamp"),
            receipt_number=data.get("receipt_number"),
            authorize_collector=authorizer,
        )
        response = jsonify({"success": True, "data": result})
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        return response, 200 if result.get("already_processed") else 201
    except MarketplaceInvoiceError as exc:
        db.session.rollback()
        status_by_code = {
            "invoice_not_found": 404,
            "collector_unauthorized": 403,
            "cashier_authorization_unavailable": 503,
            "cash_receipt_event_failed": 503,
            "duplicate_receipt": 409,
            "receipt_number_conflict": 409,
            "amount_mismatch": 409,
            "invoice_not_eligible": 409,
            "cash_method_required": 409,
            "invalid_invoice_service": 409,
            "currency_mismatch": 409,
            "invalid_amount": 400,
            "invalid_currency": 400,
            "invalid_timestamp": 400,
            "invalid_collection_point": 400,
            "invalid_receipt_number": 400,
            "invalid_collector": 400,
        }
        return jsonify({
            "success": False,
            "code": exc.code,
            "message": exc.message,
        }), status_by_code.get(exc.code, 400)
    except Exception:
        db.session.rollback()
        current_app.logger.exception("External Events cash receipt failed")
        return jsonify({
            "success": False,
            "code": "cash_receipt_unavailable",
            "message": "The cash receipt could not be recorded. No ticket should be issued.",
        }), 503





@wallet_api_bp.route(
    '/marketplace/invoices/<invoice_id>/fare-authorization',
    methods=['GET'],
)
@login_required
@require_not_frozen
def get_marketplace_invoice_fare_authorization(invoice_id):
    """Return the current payer's authorization state without exposing audit internals."""
    try:
        parsed_invoice_id = uuid.UUID(str(invoice_id))
        invoice = MarketplaceInvoiceService.get_invoice(parsed_invoice_id)
        if int(invoice.payer_user_id) != int(current_user.id):
            return jsonify({
                "success": False,
                "code": "invoice_not_found",
                "message": "Wallet invoice not found.",
            }), 404
        from app.wallet.models.marketplace_invoice import MarketplaceInvoiceAuthorization
        authorization = (
            MarketplaceInvoiceAuthorization.query
            .filter_by(invoice_id=invoice.id, payer_user_id=int(current_user.id))
            .order_by(MarketplaceInvoiceAuthorization.authorized_at.desc())
            .first()
        )
        now = datetime.now(timezone.utc)
        active = bool(
            authorization is not None
            and authorization.status == "active"
            and authorization.expires_at > now
            and authorization.max_amount >= invoice.amount
        )
        return jsonify({
            "success": True,
            "data": {
                "invoice_id": str(invoice.id),
                "quoted_amount": str(
                    getattr(invoice, "quoted_amount", None) or invoice.amount
                ),
                "current_invoice_amount": str(invoice.amount),
                "currency": invoice.currency,
                "authorized": active,
                "authorization": ({
                    "authorization_id": str(authorization.id),
                    "maximum_amount": str(authorization.max_amount),
                    "status": (
                        "expired" if authorization.status == "active"
                        and authorization.expires_at <= now
                        else authorization.status
                    ),
                    "authorization_method": authorization.authorization_method,
                    "expires_at": authorization.expires_at.isoformat(),
                } if authorization else None),
                "funds_reserved": False,
                "payment_collected": invoice.status == "paid",
            },
        }), 200
    except (ValueError, TypeError, AttributeError):
        return jsonify({
            "success": False,
            "code": "invalid_invoice_id",
            "message": "Wallet invoice reference is invalid.",
        }), 400
    except Exception:
        db.session.rollback()
        current_app.logger.exception(
            "Marketplace fare authorization lookup failed for invoice %s",
            invoice_id,
        )
        return jsonify({
            "success": False,
            "code": "fare_authorization_unavailable",
            "message": "Wallet could not retrieve the fare authorization.",
        }), 503


@wallet_api_bp.route(
    '/marketplace/invoices/<invoice_id>/authorize-fare',
    methods=['POST'],
)
@login_required
@require_not_frozen
@limiter.limit("5 per minute")
def authorize_marketplace_invoice_fare(invoice_id):
    """Record a rider's bounded fare consent; this never reserves or moves funds."""
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "code": "invalid_request",
            "message": "A JSON object is required.",
        }), 400
    try:
        try:
            parsed_invoice_id = uuid.UUID(str(invoice_id))
        except (ValueError, TypeError, AttributeError):
            return jsonify({
                "success": False,
                "code": "invalid_invoice_id",
                "message": "Wallet invoice reference is invalid.",
            }), 400

        idempotency_key = str(
            request.headers.get("Idempotency-Key")
            or data.get("idempotency_key")
            or ""
        ).strip()
        if not idempotency_key:
            return jsonify({
                "success": False,
                "code": "idempotency_key_required",
                "message": "A fare authorization idempotency key is required.",
            }), 400

        invoice = MarketplaceInvoiceService.get_invoice(parsed_invoice_id)
        if int(invoice.payer_user_id) != int(current_user.id):
            return jsonify({
                "success": False,
                "code": "not_invoice_payer",
                "message": "Only the rider who owns this invoice can authorize its fare.",
            }), 404

        metadata = (
            invoice.invoice_metadata
            if isinstance(invoice.invoice_metadata, dict)
            else {}
        )
        authorization = MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=int(current_user.id),
            maximum_amount=data.get("maximum_amount"),
            currency=data.get("currency") or invoice.currency,
            idempotency_key=idempotency_key,
            transaction_pin=data.get("transaction_pin"),
            consent_confirmed=data.get("consent_confirmed") is True,
            pricing_policy_version=(
                str(metadata.get("fare_version") or "").strip() or None
            ),
            pricing_policy_digest=(
                str(metadata.get("fare_policy_digest") or "").strip() or None
            ),
            authorization_metadata={
                "service_code": invoice.service_code,
                "service_reference": invoice.service_reference,
                "quoted_amount": str(
                    getattr(invoice, "quoted_amount", None) or invoice.amount
                ),
                "settlement_timing": invoice.settlement_timing,
            },
            ttl_seconds=data.get("ttl_seconds", 86400),
        )
        return jsonify({
            "success": True,
            "data": {
                "authorization_id": str(authorization.id),
                "invoice_id": str(invoice.id),
                "quoted_amount": str(
                    getattr(invoice, "quoted_amount", None) or invoice.amount
                ),
                "current_invoice_amount": str(invoice.amount),
                "maximum_amount": str(authorization.max_amount),
                "currency": authorization.currency,
                "pricing_policy_version": authorization.pricing_policy_version,
                "pricing_policy_digest": authorization.pricing_policy_digest,
                "status": authorization.status,
                "authorization_method": authorization.authorization_method,
                "expires_at": authorization.expires_at.isoformat(),
                "funds_reserved": False,
                "payment_collected": False,
            },
        }), 200
    except MarketplaceInvoiceError as exc:
        db.session.rollback()
        status_by_code = {
            "access_denied": 403,
            "not_invoice_payer": 404,
            "transaction_pin_required": 403,
            "transaction_pin_not_set": 403,
            "transaction_pin_invalid": 403,
            "fare_authorization_required": 409,
            "fare_authorization_expired": 409,
            "authorization_limit_exceeded": 409,
            "rider_consent_required": 400,
            "authorization_below_quote": 409,
            "authorization_idempotency_conflict": 409,
            "invoice_not_authorizable": 409,
            "currency_mismatch": 400,
            "invalid_amount": 400,
            "invalid_idempotency_key": 400,
        }
        return jsonify({
            "success": False,
            "code": exc.code,
            "message": exc.message,
        }), status_by_code.get(exc.code, 400)
    except Exception:
        db.session.rollback()
        current_app.logger.exception(
            "Marketplace invoice fare authorization failed for invoice %s",
            invoice_id,
        )
        return jsonify({
            "success": False,
            "code": "fare_authorization_unavailable",
            "message": "Wallet could not record this fare authorization. No payment was collected.",
        }), 503


# MARKETPLACE INVOICE CERTIFICATE ENDPOINTS
# ============================================================================

@wallet_api_bp.route('/marketplace/invoices/<invoice_id>/certificate', methods=['GET'])
@login_required
@require_not_frozen
def get_marketplace_payment_certificate(invoice_id):
    """
    Get authoritative payment certificate for a marketplace invoice.

    GET /api/wallet/marketplace/invoices/<invoice_id>/certificate

    Returns a tamper-evident, comprehensive payment certificate containing:
    * Core payment facts (amount, currency, method, status, dates)
    * All parties (payer, payee/driver, platform escrow)
    * Method-specific details (cash collection info, wallet escrow, MoMo provider, etc.)
    * Full ledger trail (canonical transactions, refunds)
    * All payment attempts with provider references
    * All allocations linking transactions to the invoice
    * Context (service, country, metadata, idempotency key)
    * Verification checksum for tamper detection

    Access Control (enforced by Wallet):
    * Payer (invoice.payer_user_id) -> full certificate
    * Payee (cash_received_by_user_id OR driver linked via service_reference) -> full certificate
    * Platform roles: owner, super_admin, finance, auditor -> full certificate
    * Third-party auditor with explicit scope -> full certificate
    * Others -> 403

    Response:
    {
        "status": "success",
        "data": {
            "certificate_id": "PAY-CERT-uuid",
            "issued_at": "2026-10-29T14:30:00Z",
            "version": 1,
            "payment": {...},
            "parties": {...},
            "method_details": {...},
            "ledger": {...},
            "attempts": [...],
            "allocations": [...],
            "context": {...},
            "verification": {...}
        }
    }
    """
    try:
        # Parse UUID
        try:
            parsed_invoice_id = uuid.UUID(str(invoice_id))
        except (ValueError, TypeError, AttributeError):
            return jsonify({
                "status": "error",
                "code": "INVALID_INVOICE_ID",
                "message": "Invalid invoice ID format"
            }), 400

        # Get certificate - service enforces access control
        result = MarketplaceInvoiceService.get_payment_certificate(
            invoice_id=parsed_invoice_id,
            requesting_user_id=current_user.id
        )

        return jsonify(result), 200

    except MarketplaceInvoiceError as e:
        return jsonify({
            "status": "error",
            "code": e.code,
            "message": e.message
        }), 403 if e.code == "access_denied" else 404

    except Exception as e:
        current_app.logger.error(f"Marketplace invoice certificate error: {e}")
        return jsonify({
            "status": "error",
            "code": "INTERNAL_ERROR",
            "message": "Unable to retrieve payment certificate"
        }), 500


# ============================================================================
# MARKETPLACE INVOICE LIST (Admin/Finance)
# ============================================================================

@wallet_api_bp.route('/marketplace/invoices', methods=['GET'])
@login_required
@require_not_frozen
def list_marketplace_invoices():
    """
    List marketplace invoices for Wallet Admin and higher platform roles; auditors are read-only.

    GET /api/wallet/marketplace/invoices?service_code=transport&status=paid&limit=50&offset=0

    Requires: owner, super_admin, admin, wallet_admin, or auditor global role.
    """
    try:
        # Check admin roles
        allowed = False
        if hasattr(current_user, 'has_global_role'):
            try:
                if (current_user.has_global_role('owner') or
                    current_user.has_global_role('super_admin') or
                    current_user.has_global_role('admin') or
                    current_user.has_global_role('wallet_admin') or
                    current_user.has_global_role('auditor')):
                    allowed = True
            except Exception:
                pass

        if not allowed:
            return jsonify({
                "status": "error",
                "code": "FORBIDDEN",
                "message": "Wallet Admin, higher platform role, or auditor role required"
            }), 403

        # Parse filters
        service_code = request.args.get('service_code')
        status = request.args.get('status')
        payment_method = request.args.get('payment_method')
        payer_id = request.args.get('payer_id', type=int)
        date_from = request.args.get('date_from')
        date_to = request.args.get('date_to')
        limit = min(request.args.get('limit', 50, type=int), 200)
        offset = request.args.get('offset', 0, type=int)

        # Build query
        from app.wallet.models.marketplace_invoice import MarketplaceInvoice
        query = MarketplaceInvoice.query.filter_by(is_deleted=False)

        if service_code:
            query = query.filter(MarketplaceInvoice.service_code == service_code)
        if status:
            query = query.filter(MarketplaceInvoice.status == status)
        if payment_method:
            query = query.filter(MarketplaceInvoice.payment_method == payment_method)
        if payer_id:
            query = query.filter(MarketplaceInvoice.payer_user_id == payer_id)
        if date_from:
            try:
                dt_from = datetime.fromisoformat(date_from.replace('Z', '+00:00'))
                query = query.filter(MarketplaceInvoice.created_at >= dt_from)
            except:
                pass
        if date_to:
            try:
                dt_to = datetime.fromisoformat(date_to.replace('Z', '+00:00'))
                query = query.filter(MarketplaceInvoice.created_at <= dt_to)
            except:
                pass

        total = query.count()
        invoices = query.order_by(MarketplaceInvoice.created_at.desc()).offset(offset).limit(limit).all()

        return jsonify({
            "status": "success",
            "data": {
                "invoices": [
                    {
                        "invoice_id": str(inv.id),
                        "service_code": inv.service_code,
                        "service_reference": inv.service_reference,
                        "payer_user_id": inv.payer_user_id,
                        "amount": str(inv.amount),
                        "currency": inv.currency,
                        "payment_method": inv.payment_method,
                        "status": inv.status,
                        "created_at": inv.created_at.isoformat(),
                        "paid_at": inv.paid_at.isoformat() if inv.paid_at else None,
                        "cash_received_at": (
                            inv.cash_received_at.isoformat()
                            if inv.cash_received_at else None
                        ),
                        "cash_receipt": (
                            {
                                "receipt_number": inv.receipt_metadata.get("receipt_number"),
                                "receipt_type": inv.receipt_metadata.get("receipt_type"),
                                "confirmed_at": (
                                    inv.receipt_metadata.get("confirmed_at")
                                    or inv.receipt_metadata.get("received_at")
                                ),
                                "collection_channel": inv.receipt_metadata.get("collection_channel"),
                                "driver_code": inv.receipt_metadata.get("driver_code"),
                            }
                            if (
                                inv.status == "cash_received"
                                and isinstance(inv.receipt_metadata, dict)
                                and inv.receipt_metadata.get("receipt_number")
                            )
                            else None
                        ),
                    }
                    for inv in invoices
                ],
                "total": total,
                "limit": limit,
                "offset": offset,
                "has_more": (offset + limit) < total
            }
        }), 200

    except Exception as e:
        current_app.logger.error(f"Marketplace invoice list error: {e}")
        return jsonify({
            "status": "error",
            "code": "INTERNAL_ERROR",
            "message": "Unable to list marketplace invoices"
        }), 500




# ============================================================================
# WALLET CREATION ENDPOINT
# ============================================================================

@wallet_api_bp.route('/create', methods=['POST'])
@login_required
@validate_csrf_token
def create_wallet():
    """
    Create a new wallet for the current user.

    POST /api/wallet/create

    Response:
    {
        "status": "success",
        "data": {
            "account_id": "uuid",
            "currency": "resolved home currency",
            "created_at": "2025-01-01T00:00:00+00:00"
        }
    }
    """
    try:
        from app.wallet.models.ledger import AccountModel, AccountOwnerType
        from app.extensions import db

        # Check if wallet already exists (filter by owner_type for users)
        existing = AccountModel.query.filter_by(
            user_id=current_user.id,
            owner_type=AccountOwnerType.USER
        ).first()
        if existing:
            return jsonify({
                "status": "error",
                "code": "WALLET_ALREADY_EXISTS",
                "message": "You already have a wallet account."
            }), 409

        # Use the same home-currency resolver as browser onboarding. The caller
        # may request a supported currency explicitly; otherwise Wallet derives
        # the first account currency from the user's profile country.
        from app.wallet.services.home_currency_service import resolve_home_currency
        data = request.get_json(silent=True) or {}
        if not isinstance(data, dict):
            return jsonify({
                'status': 'error',
                'code': 'INVALID_REQUEST',
                'message': 'A JSON object is required.'
            }), 400
        currency = resolve_home_currency(
            current_user,
            requested_currency=data.get('currency'),
        )
        account = AccountModel(
            user_id=current_user.id,
            currency=currency
        )
        db.session.add(account)
        db.session.commit()

        return jsonify({
            "status": "success",
            "data": {
                "account_id": str(account.id),
                "currency": account.currency,
                "created_at": account.created_at.isoformat() if account.created_at else None
            }
        }), 201

    except ValueError as e:
        db.session.rollback()
        return jsonify({
            "status": "error",
            "code": "UNSUPPORTED_HOME_CURRENCY",
            "message": str(e)
        }), 400
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Wallet creation error for user {current_user.public_id}: {e}")
        return jsonify({
            "status": "error",
            "code": "INTERNAL_ERROR",
            "message": "Unable to create wallet. Please try again."
        }), 500


# ============================================================================
# RECIPIENT RESOLUTION ENDPOINTS
# ============================================================================

@wallet_api_bp.route('/recipients/resolve', methods=['POST'])
@login_required
def resolve_recipient():
    """
    Resolve a payment recipient from a human-supplied identifier.

    POST /api/wallet/recipients/resolve

    Body:
        {"identifier": "+256700123456"}

    Response (success):
        {
          "found": true,
          "trusted": true,
          "recipient": {
            "recipient_type": "user",
            "display_name": "Alice Kagisha",
            "identity_type": "PHONE",
            "masked_identifier": "+256 *** ***456",
            "account_number": "ACC-UGX-7F42K9",
            "currency": "UGX"
          }
        }

    Security:
        - This endpoint ONLY answers "WHO IS THIS?" (address resolution).
        - It does NOT debit, authorize, or expose internal account IDs.
        - Unverified/inactive identities are returned with trusted=false and
          must not be used as transfer destinations.
    """
    try:
        data = request.get_json(silent=True) or {}
        identifier = (data.get('identifier') or '').strip()
        if not identifier:
            return jsonify({
                "status": "error",
                "code": "INVALID_REQUEST",
                "message": "identifier is required"
            }), 400

        result = resolve_payment_recipient(identifier)

        if not result.get('found'):
            return jsonify({
                "status": "success",
                "found": False,
                "reason": result.get('reason', 'not_found')
            }), 404

        if not result.get('trusted'):
            # Found but not a trusted destination (unverified/inactive/no account).
            return jsonify({
                "status": "success",
                "found": True,
                "trusted": False,
                "reason": result.get('reason', 'not_trusted'),
                "recipient": {
                    "identity_type": result.get('identity_type'),
                    "masked_identifier": result.get('masked_identifier'),
                    "account_number": result.get('account_number'),
                    "status": result.get('status'),
                }
            }), 200

        return jsonify({
            "status": "success",
            "found": True,
            "trusted": True,
            "recipient": {
                "recipient_type": result.get('recipient_type'),
                "display_name": result.get('display_name'),
                "identity_type": result.get('identity_type'),
                "masked_identifier": result.get('masked_identifier'),
                "account_number": result.get('account_number'),
                "currency": result.get('currency'),
                "status": result.get('status'),
            }
        }), 200

    except Exception as e:
        current_app.logger.error(f"Recipient resolution error: {e}")
        return jsonify({
            "status": "error",
            "code": "INTERNAL_ERROR",
            "message": "Unable to resolve recipient"
        }), 500


# ============================================================================
# WALLET BALANCE ENDPOINTS
# ============================================================================

def _public_wallet_data(payload):
    """Strip internal identifiers (internal user_id) from the API-facing payload.

    The service/repository layers return user_id internally; it must never
    cross the public API boundary (§12.1 dual-ID system).
    """
    if isinstance(payload, dict):
        payload = dict(payload)
        payload.pop("user_id", None)
    return payload


@wallet_api_bp.route('/me', methods=['GET'])
@login_required

def get_my_wallet():
    """
    Get current user's wallet balance.

    GET /api/wallet/me

    Response:
    {
        "status": "success",
        "data": {
            "exists": true,
            "balance": "1000.00",
            "currency": "USD",
            "is_frozen": false
        }
    }
    """
    try:
        internal_user_id = assert_internal_id(current_user.id)
        service = WalletService()
        balance = service.get_balance(internal_user_id)

        return jsonify({
            "status": "success",
            "data": _public_wallet_data(balance)
        })
    except Exception as e:
        current_app.logger.error(f"Wallet balance error: {e}")
        return jsonify({
            "status": "error",
            "code": "INTERNAL_ERROR",
            "message": "Unable to retrieve wallet balance"
        }), 500


# ============================================================================
# DEPOSIT ENDPOINTS
# ============================================================================

@wallet_api_bp.route('/deposit', methods=['POST'])
@login_required
@validate_csrf_token
@require_not_frozen
@limiter.limit("10 per minute", key_func=lambda: current_user.id)
@limiter.limit("50 per hour", key_func=lambda: current_user.id)
def deposit():
    """
    Deposit funds into wallet.

    POST /api/wallet/deposit
    Headers:
        X-Idempotency-Key: unique_client_generated_key

    Body:
    {
        "amount": "100.00",
        "currency": "USD",
        "payment_method": "mobile_money",
        "payment_provider": "flutterwave",
        "external_reference": "ref_123"
    }

    Response:
    {
        "status": "success",
        "data": {
            "transaction_id": "tx_abc123",
            "amount": "100.00",
            "currency": "USD",
            "new_balance": "1100.00"
        }
    }
    """
    try:
        # Validate request
        data = request.get_json()
        if not data:
            return jsonify({
                "status": "error",
                "code": "INVALID_REQUEST",
                "message": "Request body is required"
            }), 400

        validated, error = DepositRequest.validate(data)
        if error:
            return jsonify({
                "status": "error",
                "code": "VALIDATION_ERROR",
                "message": error
            }), 400

        # Get idempotency key from header (priority) or body
        idempotency_key = extract_idempotency_key()
        if not idempotency_key:
            return jsonify({
                "status": "error",
                "code": "IDEMPOTENCY_KEY_REQUIRED",
                "message": "X-Idempotency-Key header is required"
            }), 400

        # Validate internal ID
        internal_user_id = assert_internal_id(current_user.id)

        # Process deposit
        service = WalletService()
        result = service.deposit(
            user_id=internal_user_id,
            amount=validated['amount'],
            currency=validated['currency'],
            client_request_id=idempotency_key,
            metadata=validated.get('metadata', {}),
            payment_method=data.get('payment_method'),
            payment_provider=data.get('payment_provider'),
            external_reference=data.get('external_reference')
        )

        return jsonify({
            "status": "success",
            "data": _public_wallet_data(result)
        }), 200

    except DuplicateTransactionError as e:
        return jsonify({
            "status": "error",
            "code": "DUPLICATE_REQUEST",
            "message": str(e),
            "existing_transaction_id": e.existing_transaction_id
        }), 409

    except UnsupportedCurrencyError as e:
        return jsonify({
            "status": "error",
            "code": "UNSUPPORTED_CURRENCY",
            "message": str(e),
            "supported_currencies": e.supported
        }), 400

    except LimitExceededError as e:
        return jsonify({
            "status": "error",
            "code": "LIMIT_EXCEEDED",
            "message": str(e),
            "limit_type": e.limit_type,
            "limit": float(e.limit),
            "current": float(e.current)
        }), 429

    except WalletNotFoundError as e:
        return jsonify({
            "status": "error",
            "code": "WALLET_NOT_FOUND",
            "message": str(e)
        }), 404

    except WalletFrozenError as e:
        return jsonify({
            "status": "error",
            "code": "WALLET_FROZEN",
            "message": str(e)
        }), 403

    except ValueError as e:
        return jsonify({
            "status": "error",
            "code": "VALIDATION_ERROR",
            "message": str(e)
        }), 400

    except Exception as e:
        current_app.logger.error(f"Deposit error for user {current_user.public_id}: {e}")
        return jsonify({
            "status": "error",
            "code": "INTERNAL_ERROR",
            "message": "Deposit processing failed. Please try again."
        }), 500


# ============================================================================
# WITHDRAWAL ENDPOINTS
# ============================================================================

@wallet_api_bp.route('/withdraw', methods=['POST'])
@login_required
@validate_csrf_token
@require_not_frozen
@limiter.limit("5 per minute", key_func=lambda: current_user.id)
@limiter.limit("20 per hour", key_func=lambda: current_user.id)
def withdraw():
    """
    Withdraw funds from wallet.

    POST /api/wallet/withdraw
    Headers:
        X-Idempotency-Key: unique_client_generated_key

    Body:
    {
        "amount": "50.00",
        "currency": "UGX",
        "destination_type": "mobile_money",
        "destination_details": {
            "phone": "256700000000",
            "provider": "mtn"
        }
    }

    Response:
    {
        "status": "success",
        "data": {
            "transaction_id": "tx_abc123",
            "amount": "50.00",
            "currency": "UGX",
            "new_balance": "950.00"
        }
    }
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({
                "status": "error",
                "code": "INVALID_REQUEST",
                "message": "Request body is required"
            }), 400

        validated, error = WithdrawRequest.validate(data)
        if error:
            return jsonify({
                "status": "error",
                "code": "VALIDATION_ERROR",
                "message": error
            }), 400

        idempotency_key = extract_idempotency_key()
        if not idempotency_key:
            return jsonify({
                "status": "error",
                "code": "IDEMPOTENCY_KEY_REQUIRED",
                "message": "X-Idempotency-Key header is required"
            }), 400

        internal_user_id = assert_internal_id(current_user.id)

        service = WalletService()

        # Resolve the account to debit from the authenticated user + requested
        # currency on the SERVER side (never from client input; see §12.1 dual-ID
        # system and §18.1 ownership). WalletService.withdraw() takes an
        # ``account_id`` (Account UUID), not a ``user_id``, so the API must
        # resolve the account before calling it - passing ``user_id=`` raised
        # TypeError -> 500 on every withdrawal.
        account = service.account_repo.get_by_user_id(
            internal_user_id, validated['currency']
        )
        if not account:
            raise WalletNotFoundError(
                wallet_ref=f"user:{internal_user_id}:{validated['currency']}"
            )

        result = service.withdraw(
            account_id=str(account.id),
            amount=validated['amount'],
            currency=validated['currency'],
            client_request_id=idempotency_key,
            metadata=validated.get('metadata', {}),
            destination_type=data.get('destination_type'),
            destination_details=data.get('destination_details'),
            payment_method=data.get('payment_method'),
            payment_provider=data.get('payment_provider')
        )

        return jsonify({
            "status": "success",
            "data": _public_wallet_data(result)
        }), 200

    except InsufficientBalanceError as e:
        return jsonify({
            "status": "error",
            "code": "INSUFFICIENT_BALANCE",
            "message": str(e),
            "required": e.required,
            "available": e.available,
            "currency": e.currency
        }), 402

    except DuplicateTransactionError as e:
        return jsonify({
            "status": "error",
            "code": "DUPLICATE_REQUEST",
            "message": str(e)
        }), 409

    except WalletNotFoundError as e:
        return jsonify({
            "status": "error",
            "code": "WALLET_NOT_FOUND",
            "message": str(e)
        }), 404

    except WalletFrozenError as e:
        return jsonify({
            "status": "error",
            "code": "WALLET_FROZEN",
            "message": str(e)
        }), 403

    except Exception as e:
        current_app.logger.error(f"Withdrawal error for user {current_user.public_id}: {e}")
        return jsonify({
            "status": "error",
            "code": "INTERNAL_ERROR",
            "message": "Withdrawal processing failed. Please try again."
        }), 500


# ============================================================================
# TRANSFER ENDPOINTS
# ============================================================================

@wallet_api_bp.route('/transfer', methods=['POST'])
@login_required
@validate_csrf_token
@require_not_frozen
@limiter.limit("10 per minute", key_func=lambda: current_user.id)
@limiter.limit("50 per hour", key_func=lambda: current_user.id)
def transfer():
    """
    Transfer funds to another user.

    POST /api/wallet/transfer
    Headers:
        X-Idempotency-Key: unique_client_generated_key

    Body:
    {
        "to_user_id": 12345,
        "amount": "25.00",
        "currency": "USD",
        "note": "Payment for services",
        "platform_fee": "0.50"
    }

    Response:
    {
        "status": "success",
        "data": {
            "transaction_id": "tx_abc123",
            "amount": "25.00",
            "currency": "USD",
            "new_balance_from": "975.00",
            "new_balance_to": "1025.00"
        }
    }
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({
                "status": "error",
                "code": "INVALID_REQUEST",
                "message": "Request body is required"
            }), 400

        validated, error = TransferRequest.validate(data)
        if error:
            return jsonify({
                "status": "error",
                "code": "VALIDATION_ERROR",
                "message": error
            }), 400

        idempotency_key = extract_idempotency_key()
        if not idempotency_key:
            return jsonify({
                "status": "error",
                "code": "IDEMPOTENCY_KEY_REQUIRED",
                "message": "X-Idempotency-Key header is required"
            }), 400

        # Parse platform fee if provided
        platform_fee = None
        fee_currency = None
        if data.get('platform_fee'):
            try:
                platform_fee = Decimal(str(data.get('platform_fee')))
                fee_currency = data.get('fee_currency', validated['currency'])
            except:
                pass

        internal_user_id = assert_internal_id(current_user.id)

        service = WalletService()
        
        # Verify receiver has an account before proceeding
        receiver_account = service.ensure_account_exists(validated['to_user_id'], validated['currency'])
        if not receiver_account:
            return jsonify({
                "status": "error",
                "code": "RECEIVER_NO_WALLET",
                "message": "Recipient does not have a wallet account. Please ask them to create one first."
            }), 404
        
        result = service.transfer(
            from_user_id=internal_user_id,
            to_user_id=validated['to_user_id'],
            amount=validated['amount'],
            currency=validated['currency'],
            client_request_id=idempotency_key,
            note=validated.get('note'),
            metadata=validated.get('metadata', {}),
            platform_fee=platform_fee,
            fee_currency=fee_currency,
            pin=data.get('pin')
        )

        # Commission recording is now INSIDE the transfer transaction
        # This is handled by the service layer, not here
        # If platform_fee was provided, the service handles it atomically

        return jsonify({
            "status": "success",
            "data": result
        }), 200

    except InsufficientBalanceError as e:
        return jsonify({
            "status": "error",
            "code": "INSUFFICIENT_BALANCE",
            "message": str(e),
            "required": e.required,
            "available": e.available,
            "currency": e.currency
        }), 402

    except DuplicateTransactionError as e:
        return jsonify({
            "status": "error",
            "code": "DUPLICATE_REQUEST",
            "message": str(e)
        }), 409

    except WalletNotFoundError as e:
        return jsonify({
            "status": "error",
            "code": "WALLET_NOT_FOUND",
            "message": str(e)
        }), 404

    except ValueError as e:
        return jsonify({
            "status": "error",
            "code": "VALIDATION_ERROR",
            "message": str(e)
        }), 400

    except TransactionPINError as e:
        return jsonify({
            "status": "error",
            "code": "INVALID_PIN",
            "message": str(e)
        }), 403
    except Exception as e:
        current_app.logger.error(f"Transfer error from user {current_user.public_id}: {e}")
        return jsonify({
            "status": "error",
            "code": "INTERNAL_ERROR",
            "message": "Transfer failed. Please try again."
        }), 500


# ============================================================================
# TRANSACTION HISTORY ENDPOINTS
# ============================================================================

@wallet_api_bp.route('/transactions', methods=['GET'])
@login_required

def get_transactions():
    """
    Get transaction history.

    GET /api/wallet/transactions?limit=50&offset=0&type=deposit

    Response:
    {
        "status": "success",
        "data": {
            "transactions": [...],
            "total": 150,
            "limit": 50,
            "offset": 0,
            "has_more": true
        }
    }
    """
    try:
        limit = request.args.get('limit', 50, type=int)
        offset = request.args.get('offset', 0, type=int)
        transaction_type = request.args.get('type')

        # Cap limit
        limit = min(limit, 100)

        internal_user_id = assert_internal_id(current_user.id)

        service = WalletService()
        result = service.get_transaction_history(
            user_id=internal_user_id,
            limit=limit,
            offset=offset,
            transaction_type=transaction_type
        )

        return jsonify({
            "status": "success",
            "data": result
        })

    except Exception as e:
        current_app.logger.error(f"Transaction history error for user {current_user.public_id}: {e}")
        return jsonify({
            "status": "error",
            "code": "INTERNAL_ERROR",
            "message": "Unable to retrieve transaction history"
        }), 500


# ============================================================================
# COMMISSION ENDPOINTS
# ============================================================================

@wallet_api_bp.route('/commissions', methods=['GET'])
@login_required

def get_commissions():
    """
    Get agent commissions.

    GET /api/wallet/commissions?status=pending&limit=50
    """
    try:
        status = request.args.get('status')
        limit = request.args.get('limit', 50, type=int)
        offset = request.args.get('offset', 0, type=int)

        internal_user_id = assert_internal_id(current_user.id)

        commission_service = CommissionService()

        # Get summary
        summary = commission_service.get_commission_summary(internal_user_id)

        # Get list
        commissions = commission_service.get_agent_commissions(
            agent_id=internal_user_id,
            status=status,
            limit=limit,
            offset=offset
        )

        return jsonify({
            "status": "success",
            "data": {
                "summary": summary,
                "commissions": commissions,
                "limit": limit,
                "offset": offset
            }
        })

    except Exception as e:
        current_app.logger.error(f"Commissions error for user {current_user.public_id}: {e}")
        return jsonify({
            "status": "error",
            "code": "INTERNAL_ERROR",
            "message": "Unable to retrieve commissions"
        }), 500


# ============================================================================
# PAYOUT ENDPOINTS
# ============================================================================

@wallet_api_bp.route('/payouts', methods=['POST'])
@login_required

@require_not_frozen
def create_payout():
    """
    Create a payout request.

    POST /api/wallet/payouts

    Body:
    {
        "amount": "100.00",
        "currency": "UGX",
        "payment_method": "bank",
        "payment_details": {
            "bank_name": "Stanbic",
            "account_number": "1234567890",
            "account_name": "John Doe"
        }
    }
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({
                "status": "error",
                "code": "INVALID_REQUEST",
                "message": "Request body is required"
            }), 400

        amount = data.get('amount')
        currency = data.get('currency', 'UGX')
        payment_method = data.get('payment_method', 'bank')
        payment_details = data.get('payment_details', {})

        if not amount:
            return jsonify({
                "status": "error",
                "code": "VALIDATION_ERROR",
                "message": "Amount is required"
            }), 400

        try:
            amount_dec = Decimal(str(amount))
        except:
            return jsonify({
                "status": "error",
                "code": "VALIDATION_ERROR",
                "message": "Invalid amount format"
            }), 400

        internal_user_id = assert_internal_id(current_user.id)

        payout_service = PayoutService()
        result = payout_service.create_request(
            agent_id=internal_user_id,
            amount=amount_dec,
            currency=currency,
            payment_method=payment_method,
            payment_details=payment_details,
            metadata=data.get('metadata')
        )

        return jsonify({
            "status": "success",
            "data": result
        }), 201

    except ValueError as e:
        return jsonify({
            "status": "error",
            "code": "VALIDATION_ERROR",
            "message": str(e)
        }), 400
    except Exception as e:
        current_app.logger.error(f"Payout creation error for user {current_user.public_id}: {e}")
        return jsonify({
            "status": "error",
            "code": "INTERNAL_ERROR",
            "message": "Unable to create payout request"
        }), 500


@wallet_api_bp.route('/payouts', methods=['GET'])
@login_required

def list_payouts():
    """
    List payout requests for the current user.

    GET /api/wallet/payouts?status=pending&limit=50
    """
    try:
        status = request.args.get('status')
        limit = request.args.get('limit', 50, type=int)
        offset = request.args.get('offset', 0, type=int)

        internal_user_id = assert_internal_id(current_user.id)

        payout_service = PayoutService()
        payouts = payout_service.list_requests(
            agent_id=internal_user_id,
            status=status,
            limit=limit,
            offset=offset
        )

        summary = payout_service.get_agent_payout_summary(internal_user_id)

        return jsonify({
            "status": "success",
            "data": {
                "summary": summary,
                "payouts": payouts,
                "limit": limit,
                "offset": offset
            }
        })

    except Exception as e:
        current_app.logger.error(f"Payout list error for user {current_user.public_id}: {e}")
        return jsonify({
            "status": "error",
            "code": "INTERNAL_ERROR",
            "message": "Unable to retrieve payouts"
        }), 500


# ============================================================================
# CURRENCY ENDPOINTS
# ============================================================================

@wallet_api_bp.route('/currencies', methods=['GET'])
@login_required
def get_supported_currencies():
    """
    Get list of supported currencies and current rates.

    GET /api/wallet/currencies
    """
    try:
        currency_service = CurrencyService()

        rates = {}
        home = current_app.config.get("HOME_CURRENCY_DEFAULT", "USD")
        local = current_app.config.get("LOCAL_CURRENCY_DEFAULT", "UGX")

        # Get current rates
        rate_home_to_local = currency_service.get_rate(home, local)
        if rate_home_to_local:
            rates[f"{home}_TO_{local}"] = str(rate_home_to_local)

        rate_local_to_home = currency_service.get_rate(local, home)
        if rate_local_to_home:
            rates[f"{local}_TO_{home}"] = str(rate_local_to_home)

        return jsonify({
            "status": "success",
            "data": {
                "supported": currency_service.get_supported_currencies(),
                "home_currency": home,
                "local_currency": local,
                "rates": rates,
                "last_updated": datetime.now(timezone.utc).isoformat()
            }
        })

    except Exception as e:
        current_app.logger.error(f"Currency list error: {e}")
        return jsonify({
            "status": "error",
            "code": "INTERNAL_ERROR",
            "message": "Unable to retrieve currency information"
        }), 500


@wallet_api_bp.route('/convert', methods=['POST'])
@login_required

def convert_currency():
    """
    Convert an amount between currencies (estimate, not actual transaction).

    POST /api/wallet/convert

    Body:
    {
        "amount": "100.00",
        "from_currency": "USD",
        "to_currency": "UGX"
    }
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({
                "status": "error",
                "code": "INVALID_REQUEST",
                "message": "Request body is required"
            }), 400

        amount = data.get('amount')
        from_currency = data.get('from_currency', '').upper()
        to_currency = data.get('to_currency', '').upper()

        if not amount or not from_currency or not to_currency:
            return jsonify({
                "status": "error",
                "code": "VALIDATION_ERROR",
                "message": "amount, from_currency, and to_currency are required"
            }), 400

        try:
            amount_dec = Decimal(str(amount))
        except:
            return jsonify({
                "status": "error",
                "code": "VALIDATION_ERROR",
                "message": "Invalid amount format"
            }), 400

        if amount_dec <= 0:
            return jsonify({
                "status": "error",
                "code": "VALIDATION_ERROR",
                "message": "Amount must be greater than zero"
            }), 400

        currency_service = CurrencyService()

        if not currency_service.validate_currency(from_currency):
            return jsonify({
                "status": "error",
                "code": "UNSUPPORTED_CURRENCY",
                "message": f"Unsupported currency: {from_currency}"
            }), 400

        if not currency_service.validate_currency(to_currency):
            return jsonify({
                "status": "error",
                "code": "UNSUPPORTED_CURRENCY",
                "message": f"Unsupported currency: {to_currency}"
            }), 400

        converted, rate, fee = currency_service.convert(
            amount_dec, from_currency, to_currency, apply_fee=True
        )

        return jsonify({
            "status": "success",
            "data": {
                "original_amount": str(amount_dec),
                "original_currency": from_currency,
                "converted_amount": str(converted),
                "target_currency": to_currency,
                "rate": str(rate),
                "fee": str(fee),
                "net_amount": str(converted)
            }
        })

    except Exception as e:
        current_app.logger.error(f"Currency conversion error: {e}")
        return jsonify({
            "status": "error",
            "code": "CONVERSION_ERROR",
            "message": str(e)
        }), 400


# ============================================================================
# HEALTH CHECK ENDPOINT
# ============================================================================

@wallet_api_bp.route('/home', methods=['GET'])
def wallet_home():
    """
    Wallet home page endpoint.

    GET /api/wallet/home
    """
    # Log access - not a specific entity, so pass None for entity_id
    try:
        from flask_login import current_user
        from flask import request
        from app.audit.forensic_audit import ForensicAuditService
        if current_user.is_authenticated:
            ForensicAuditService.log_attempt(
                entity_type="wallet",
                entity_id=None,  # Not a specific entity, so pass None
                action="view_home_api",
                user_id=current_user.id,
                ip_address=request.remote_addr,
                user_agent=request.user_agent.string if request.user_agent else None
            )
    except Exception:
        pass  # Don't block response if logging fails
    return jsonify({
        "status": "success",
        "message": "Wallet home"
    }), 200


@wallet_api_bp.route('/health', methods=['GET'])
def health_check():
    """
    Health check endpoint for wallet API.

    GET /api/wallet/health
    """
    from app.wallet.middleware.kill_switch import wallet_enabled

    return jsonify({
        "status": "healthy",
        "wallet_enabled": wallet_enabled(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": "3.0.0"  # New version for ledger rebuild
    }), 200


# ============================================================================
# CORS HEADERS (SECURE CONFIGURATION)
# ============================================================================

@wallet_api_bp.after_request
def add_cors_headers(response):
    """
    Add CORS headers for external access.
    
    FIXED: Uses ALLOWED_ORIGINS from config instead of wildcard *
    """
    allowed_origins = current_app.config.get('ALLOWED_ORIGINS', ['http://localhost:5000'])
    origin = request.headers.get('Origin')
    
    # Only allow specific origins from config
    if origin in allowed_origins:
        response.headers['Access-Control-Allow-Origin'] = origin
    
    response.headers['Access-Control-Allow-Headers'] = 'Authorization, Content-Type, X-Idempotency-Key, X-CSRF-Token'
    response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS'
    response.headers['Access-Control-Allow-Credentials'] = 'true'
    
    return response


