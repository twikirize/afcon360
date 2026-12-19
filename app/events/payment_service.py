"""
Event Payment Service - Integration with wallet and mobile money systems
"""
from decimal import Decimal
from datetime import datetime, timezone
from typing import Dict, Optional, List
from flask import current_app, request

from app.wallet.services.wallet_service import WalletService
from app.wallet.payments.mobile_money import MobileMoneyService
from app.audit.comprehensive_audit import AuditService, TransactionType, APICallStatus, AuditSeverity
from app.events.constants import BookingType
from app.events.models import Event, TicketType, EventRegistration
from app.wallet import PaymentMethodConfig, EventPaymentPreference
from app.events.attendee_accounts import find_or_create_attendee_user
from app.extensions import db
from app.identity.models.user import User
import uuid
import logging

logger = logging.getLogger(__name__)


class EventPaymentService:
    """Payment service for event ticket purchases"""

    def __init__(self):
        # Wallet services are created only when a paid flow selects wallet
        # payment or requires a compensating refund.
        self.wallet_service = None

    def process_ticket_purchase(
        self,
        user_id: int,
        event_id: int,
        ticket_type_id: int,
        quantity: int = 1,
        payment_method: str = "wallet",
        mobile_money_operator: Optional[str] = None,
        mobile_money_phone: Optional[str] = None,
        group_attendees: Optional[List[Dict]] = None,
        create_primary_for_payer: bool = True,
        group_booking_id: Optional[str] = None,
        group_label: Optional[str] = None,
        unit_price_override: Optional[Decimal] = None,
        idempotency_key: Optional[str] = None,
        wallet_client_request_id: Optional[str] = None,
        purchase_payload_fingerprint: Optional[str] = None,
    ) -> Dict:
        """
        Process ticket purchase with payment integration.
        """
        try:
            # Get event and ticket type
            event = db.session.get(Event, event_id)
            ticket_type = db.session.get(TicketType, ticket_type_id)

            if not event or not ticket_type:
                return {"success": False, "error": "Event or ticket type not found"}

            if ticket_type.event_id != event_id:
                return {"success": False, "error": "Ticket type doesn't belong to this event"}

            from app.events.services import EventService
            gate_error = EventService._registration_gate_error(event, ticket_type_id)
            if gate_error:
                return {"success": False, "error": gate_error}

            # Normalize and validate expected registration count.
            # If create_primary_for_payer=True, the payer is included as the
            # first registration and group_attendees are additional attendees.
            # If create_primary_for_payer=False, quantity must match the number
            # of group_attendees exactly.
            attendee_count = len(group_attendees or [])
            expected_registrations = quantity
            if create_primary_for_payer:
                expected_registrations += attendee_count
            elif attendee_count != quantity:
                return {
                    "success": False,
                    "error": "Quantity must match the number of group attendees"
                }

            if create_primary_for_payer:
                existing = EventRegistration.query.filter_by(
                    event_id=event_id,
                    user_id=user_id
                ).first()
                if existing:
                    return {
                        "success": False,
                        "error": "You are already registered for this event"
                    }

            # Calculate total price
            unit_price = unit_price_override if unit_price_override is not None else Decimal(str(ticket_type.price))
            total_price = unit_price * expected_registrations

            # Derive a stable provider/wallet request reference when the caller
            # supplies an idempotency key. Scope it to the owner and purchase
            # parameters so retries of the same operation reuse the same key.
            if idempotency_key:
                import hashlib
                idempotency_scope = "|".join((
                    str(user_id),
                    str(event_id),
                    str(ticket_type_id),
                    str(quantity),
                    str(payment_method or "wallet").strip().lower(),
                    str(mobile_money_operator or "").strip().lower(),
                    str(idempotency_key).strip(),
                ))
                stable_suffix = hashlib.sha256(
                    idempotency_scope.encode("utf-8")
                ).hexdigest()[:12].upper()
                audit_transaction_id = f"TKT-{stable_suffix}"
            else:
                audit_transaction_id = f"TKT-{uuid.uuid4().hex[:12].upper()}"

            if idempotency_key and self._purchase_was_compensated(
                user_id, audit_transaction_id
            ):
                return {
                    "success": False,
                    "error": (
                        "This purchase request was already returned to your wallet. "
                        "Start a new purchase with a new request key."
                    ),
                }

            # Check capacity using correct remaining seats interpretation.
            if ticket_type.capacity and ticket_type.capacity > 0:
                available = (
                    ticket_type.available_seats
                    if ticket_type.available_seats is not None
                    else ticket_type.capacity
                )
                if available < expected_registrations:
                    return {"success": False, "error": f"Only {available} tickets available"}

            # Pre-check duplicate group attendee emails before payment to avoid
            # paying and then failing on unique constraint.
            for attendee_data in group_attendees or []:
                email = (attendee_data.get("email") or "").strip().lower()
                if email and EventRegistration.query.filter_by(
                    event_id=event_id,
                    email=email,
                ).first():
                    return {
                        "success": False,
                        "error": f"{email} is already registered for this event"
                    }

            # Free tickets are registrations, not financial transactions.
            is_free_purchase = total_price <= Decimal("0.00")
            payment_result = {"success": True, "payment_reference": None, "amount": 0}
            if not is_free_purchase:
                # Validate payment method against event preferences and platform config.
                event_preference = EventPaymentPreference.query.filter_by(event_id=event_id).first()
                available_methods = PaymentMethodConfig.get_available_methods(event.currency)

                if event_preference:
                    accepted_methods = event_preference.accepted_methods or []
                    if payment_method == "mobile_money":
                        country = self._get_country_from_currency(event.currency)
                        accepts_method = any(
                            method.method_id in accepted_methods
                            and method.method_type == "mobile_money"
                            and method.provider_name.lower() == (mobile_money_operator or "").lower()
                            and method.country_code.upper() == (country or "").upper()
                            for method in available_methods
                        )
                    else:
                        accepts_method = (
                            payment_method in accepted_methods
                            and any(method.method_id == payment_method for method in available_methods)
                        )
                    if not accepts_method:
                        return {
                            "success": False,
                            "error": f"Payment method '{payment_method}' is not accepted for this event"
                        }
                elif payment_method == "mobile_money":
                    country = self._get_country_from_currency(event.currency)
                    if not any(
                        method.method_type == "mobile_money"
                        and method.provider_name.lower() == (mobile_money_operator or "").lower()
                        and method.country_code.upper() == (country or "").upper()
                        for method in available_methods
                    ):
                        return {
                            "success": False,
                            "error": f"Payment method '{payment_method}' is not available"
                        }
                elif not any(method.method_id == payment_method for method in available_methods):
                    return {
                        "success": False,
                        "error": f"Payment method '{payment_method}' is not available"
                    }

                if payment_method == "wallet":
                    payment_result = self._process_wallet_payment(
                        user_id,
                        total_price,
                        event.currency,
                        audit_transaction_id,
                        wallet_client_request_id=wallet_client_request_id,
                        purchase_payload_fingerprint=purchase_payload_fingerprint,
                    )
                elif payment_method == "mobile_money":
                    if not mobile_money_operator or not mobile_money_phone:
                        return {"success": False, "error": "Mobile money operator and phone required"}
                    payment_result = self._process_mobile_money_payment(
                        user_id, total_price, event.currency, mobile_money_operator,
                        mobile_money_phone, audit_transaction_id
                    )
                else:
                    return {"success": False, "error": "Unsupported payment method"}

            if not payment_result.get("success"):
                return payment_result

            # A second concurrent native request can reach this point after
            # the first request completed the Wallet debit but before its
            # registration commit became visible. It must never reserve a
            # second seat or create a second registration. Return the existing
            # confirmed registration if it is already committed; otherwise
            # expose reconciliation-required and let the first request finish.
            if wallet_client_request_id and payment_result.get("already_processed"):
                from app.events.models import EventRegistration

                existing_rows = EventRegistration.query.filter_by(
                    event_id=event_id,
                    booked_by_user_id=int(user_id),
                    group_booking_id=group_booking_id,
                ).order_by(EventRegistration.group_index.asc()).all()
                confirmed_rows = [
                    row for row in existing_rows
                    if int(row.ticket_type_id) == int(ticket_type_id)
                    and str(row.status or "").lower() == "confirmed"
                    and str(row.payment_status or "").lower() == "paid"
                ]
                if len(confirmed_rows) == expected_registrations:
                    return {
                        "success": True,
                        "already_processed": True,
                        "payment_reference": payment_result.get("payment_reference"),
                        "audit_transaction_id": audit_transaction_id,
                        "amount": float(total_price),
                        "currency": str(event.currency or "USD").upper(),
                        "registrations": [
                            {"registration_ref": row.registration_ref}
                            for row in confirmed_rows
                        ],
                    }
                return {
                    "success": False,
                    "code": "purchase_reconciliation_required",
                    "error": (
                        "This purchase key already has a completed Wallet debit, "
                        "but its ticket registration is not yet confirmed. Do not pay again."
                    ),
                }

            # Atomic capacity reservation BEFORE creating registrations so we
            # never oversell. Mirrors the reserve-then-pay invariant; on
            # exhaustion we compensate with a refund instead of leaving a seat
            # stuck or a registration orphaned.
            if ticket_type.capacity and ticket_type.capacity > 0:
                from app.events.inventory import decrement_capacity, ReservationInventoryError
                try:
                    decrement_capacity(
                        ticket_type.id, expected_registrations, event_id=ticket_type.event_id
                    )
                except ReservationInventoryError as exc:
                    refund_result = None
                    if not is_free_purchase and payment_method in {"wallet", "mobile_money"}:
                        refund_result = self._refund_payment(
                            user_id=user_id,
                            amount=total_price,
                            currency=event.currency,
                            original_payment_ref=payment_result.get("payment_reference"),
                            reason=f"Capacity exhausted: {exc}",
                            audit_transaction_id=audit_transaction_id,
                        )
                        if not refund_result.get("success"):
                            logger.critical(
                                "REFUND FAILED after event capacity exhaustion for user %s: %s",
                                user_id,
                                refund_result.get("error"),
                            )
                            return {
                                "success": False,
                                "error": (
                                    "Ticket capacity was exhausted after payment, and the "
                                    "wallet refund could not be confirmed. Contact support "
                                    "before retrying."
                                ),
                            }
                    capacity_message = f"Capacity exhausted: {exc}"
                    if refund_result and refund_result.get("success"):
                        capacity_message += " The payment was returned to your wallet."
                    return {"success": False, "error": capacity_message}

            # Order invariant: capacity reservation -> payment -> registration creation.
            # On registration failure, refund + release are attempted (compensating).
            try:
                registrations = self._create_registrations(
                    user_id=user_id,
                    event_id=event_id,
                    ticket_type_id=ticket_type_id,
                    quantity=expected_registrations,
                    payment_reference=payment_result.get("payment_reference"),
                    group_attendees=group_attendees,
                    create_primary_for_payer=create_primary_for_payer,
                    group_booking_id=group_booking_id,
                    group_label=group_label,
                    unit_price_override=unit_price_override
                )

                db.session.commit()

                return {
                    "success": True,
                    "registrations": registrations,
                    "payment_reference": payment_result.get("payment_reference"),
                    "total_paid": float(total_price),
                    "audit_transaction_id": audit_transaction_id
                }
            except Exception as reg_exc:
                db.session.rollback()
                logger.error(f"Error creating registrations or reserving seats: {reg_exc}")

                # Release the inventory we reserved above so the seat is not
                # stranded after a failed registration (capacity is NOT lost).
                if ticket_type.capacity and ticket_type.capacity > 0:
                    from app.events.inventory import increment_capacity
                    try:
                        increment_capacity(ticket_type.id, expected_registrations)
                    except Exception as rel_exc:
                        logger.warning(f"Failed to release capacity after registration error: {rel_exc}")

                # A concurrent request with the same owner-scoped purchase key
                # may have won the registration insert after both requests passed
                # the initial idempotency lookup. Return that confirmed ticket
                # rather than refunding a debit shared by the winning request.
                if create_primary_for_payer and group_booking_id:
                    winning_registration = EventRegistration.query.filter_by(
                        event_id=event_id,
                        user_id=user_id,
                        booked_by_user_id=user_id,
                        ticket_type_id=ticket_type_id,
                        group_booking_id=group_booking_id,
                    ).first()
                    if winning_registration is not None:
                        return {
                            "success": True,
                            "registrations": [{
                                "registration_ref": winning_registration.registration_ref,
                            }],
                            "payment_reference": getattr(winning_registration, "wallet_txn_id", None),
                            "total_paid": float(total_price),
                            "audit_transaction_id": audit_transaction_id,
                            "already_processed": True,
                        }

                if is_free_purchase:
                    return {"success": False, "error": f"Registration failed: {str(reg_exc)}"}

                # Compensating refund for wallet payment.
                refund_result = None
                if payment_method in {"wallet", "mobile_money"}:
                    refund_result = self._refund_payment(
                        user_id=user_id,
                        amount=total_price,
                        currency=event.currency,
                        original_payment_ref=payment_result.get("payment_reference"),
                        reason=f"Registration failed: {str(reg_exc)}",
                        audit_transaction_id=audit_transaction_id
                    )

                if refund_result and refund_result.get("success"):
                    return {
                        "success": False,
                        "error": (
                            "Payment was returned to your wallet after a registration "
                            f"error. Please try again. Details: {str(reg_exc)}"
                        ),
                    }

                if refund_result:
                    logger.critical("REFUND FAILED for user %s: %s", user_id, refund_result.get("error"))
                    return {
                        "success": False,
                        "error": "Critical error: Payment processed but registration failed. Support notified."
                    }

                return {"success": False, "error": "Payment processed but registration failed. Support notified."}

        except Exception as e:
            db.session.rollback()
            logger.error(f"Error processing ticket purchase: {e}")
            return {"success": False, "error": str(e)}

    @staticmethod
    def _purchase_was_compensated(user_id: int, audit_transaction_id: str) -> bool:
        """Reject reuse of a purchase key after its wallet refund has completed."""
        from app.wallet.models.transaction import TransactionStatus

        refund_request_id = f"EVT-PAY-REFUND-{audit_transaction_id}-{user_id}"
        refund_transaction = WalletService().tx_repo.get_by_client_request_id(
            refund_request_id
        )
        if refund_transaction is None:
            return False
        return refund_transaction.status in {
            TransactionStatus.PENDING,
            TransactionStatus.COMPLETED,
        }

    def _refund_payment(
        self,
        user_id: int,
        amount: Decimal,
        currency: str,
        original_payment_ref: str,
        reason: str,
        audit_transaction_id: str
    ) -> Dict:
        """Refund a failed ticket purchase with a compensating wallet deposit."""
        try:
            wallet_service = WalletService()
            account = wallet_service.account_repo.get_by_user_id(user_id, currency)
            if not account:
                return {"success": False, "error": "Wallet account not found"}

            client_request_id = f"EVT-PAY-REFUND-{audit_transaction_id}-{user_id}"
            refund_result = wallet_service.deposit(
                account_id=str(account.id),
                amount=amount,
                currency=currency,
                client_request_id=client_request_id,
                metadata={
                    "event_ticket_refund": True,
                    "reference": original_payment_ref,
                    "audit_transaction_id": audit_transaction_id
                }
            )
            if refund_result.get("status") != "success" and refund_result.get("success") is not True:
                return {
                    "success": False,
                    "error": refund_result.get("error") or "Wallet refund was not completed",
                }

            AuditService.financial(
                transaction_id=audit_transaction_id,
                transaction_type=TransactionType.REFUND,
                amount=amount,
                currency=currency,
                status="reversed",
                from_user_id=user_id,
                payment_method="wallet",
                payment_provider="afcon360_wallet",
                metadata={"reason": reason}
            )

            logger.info("Refunded %s %s to user %s", amount, currency, user_id)
            return {"success": True, "refund_reference": client_request_id}

        except Exception as e:
            logger.error("Refund error for user %s: %s", user_id, e)
            return {"success": False, "error": str(e)}

    def _process_wallet_payment(
        self,
        user_id: int,
        amount: Decimal,
        currency: str,
        audit_transaction_id: str,
        payment_method: str = "wallet",
        payment_provider: str = "afcon360_wallet",
        wallet_client_request_id: Optional[str] = None,
        purchase_payload_fingerprint: Optional[str] = None,
    ) -> Dict:
        """Process Wallet payment, with DB-enforced native purchase idempotency.

        Native Events supplies a client_request_id derived only from the
        authenticated owner and purchase-intent key. The immutable Wallet
        transaction stores a fingerprint of the full server-derived payload.
        This makes concurrent/retried requests share one unique debit while
        rejecting reuse of that key for a different ticket/amount/event.
        Ordinary PWA callers retain the existing reference-based behavior.
        """
        import hashlib

        try:
            wallet_service = WalletService()
            account = wallet_service.account_repo.get_by_user_id(user_id, currency)
            if not account:
                return {"success": False, "error": f"No wallet found for {currency}"}

            client_request_id = (
                wallet_client_request_id
                or f"EVT-PAY-{audit_transaction_id}-{user_id}"
            )
            if wallet_client_request_id and not purchase_payload_fingerprint:
                return {
                    "success": False,
                    "code": "idempotency_payload_required",
                    "error": "A purchase payload fingerprint is required for native payment retries.",
                }

            def existing_native_result(transaction, *, retry_pending=False):
                if transaction is None or not wallet_client_request_id:
                    return None
                metadata = transaction.tx_metadata or {}
                if (
                    int(transaction.user_id or 0) != int(user_id)
                    or Decimal(str(transaction.amount)) != Decimal(str(amount))
                    or str(transaction.currency or "").upper() != str(currency).upper()
                    or metadata.get("purchase_payload_fingerprint") != purchase_payload_fingerprint
                ):
                    return {
                        "success": False,
                        "code": "idempotency_key_conflict",
                        "error": "This purchase key was already used for a different event, ticket, amount, or payment intent.",
                    }

                transaction_status = str(
                    getattr(transaction.status, "value", transaction.status) or ""
                ).lower()
                payment_reference = metadata.get("payment_reference") or metadata.get("reference") or (
                    f"WALLET-{str(transaction.id).replace('-', '')[:12].upper()}"
                )
                if transaction_status == "completed":
                    return {
                        "success": True,
                        "payment_reference": payment_reference,
                        "amount": float(amount),
                        "already_processed": True,
                    }
                if transaction_status == "pending":
                    if retry_pending:
                        return None
                    return {
                        "success": False,
                        "code": "purchase_pending",
                        "status": "pending",
                        "error": "This Wallet payment is still being finalised. Check its status before trying another payment.",
                    }
                if transaction_status == "cancelled":
                    return {
                        "success": False,
                        "code": "purchase_key_closed",
                        "error": "This purchase intent has been closed. Start a new purchase with a new key.",
                    }
                # A failed Wallet transaction can safely be retried with the
                # same key: WalletService performs the debit atomically and
                # the same unique transaction row is reused.
                return None

            if wallet_client_request_id:
                existing = wallet_service.tx_repo.get_by_client_request_id(client_request_id)
                reused = existing_native_result(existing, retry_pending=True)
                if reused is not None:
                    return reused

            payment_reference = (
                f"WALLET-{uuid.uuid4().hex[:12].upper()}"
                if not wallet_client_request_id
                else f"WALLET-{hashlib.sha256(wallet_client_request_id.encode('utf-8')).hexdigest()[:12].upper()}"
            )
            wallet_metadata = {
                "event_ticket_purchase": True,
                "reference": payment_reference,
                "audit_transaction_id": audit_transaction_id,
            }
            if wallet_client_request_id:
                wallet_metadata["purchase_payload_fingerprint"] = purchase_payload_fingerprint

                # Reserve the owner-scoped key in Wallet's existing UNIQUE
                # client_request_id ledger before balance checks. A failed
                # attempt therefore still binds the key to this exact payload,
                # while WalletService.withdraw later reuses the same row under
                # its account lock to perform the atomic debit.
                from app.wallet.models.transaction import TransactionType
                reserved = wallet_service.tx_repo.get_or_create(
                    client_request_id=client_request_id,
                    tx_type=TransactionType.WITHDRAW,
                    amount=amount,
                    currency=currency,
                    user_id=int(user_id),
                    metadata=wallet_metadata,
                )
                db.session.commit()
                reserved_result = existing_native_result(reserved, retry_pending=True)
                if reserved_result is not None:
                    return reserved_result

            balance = wallet_service.ledger_repo.get_balance(account.id, currency)
            if balance < amount:
                if wallet_client_request_id:
                    reserved = wallet_service.tx_repo.get_by_client_request_id(client_request_id)
                    if reserved is not None:
                        from app.wallet.models.transaction import TransactionStatus
                        reserved.status = TransactionStatus.FAILED
                        db.session.commit()
                return {"success": False, "error": "Insufficient wallet balance"}

            AuditService.financial(
                transaction_id=audit_transaction_id,
                transaction_type=TransactionType.PAYMENT,
                amount=amount,
                currency=currency,
                status="pending",
                from_user_id=user_id,
                from_balance_before=float(balance),
                payment_method=payment_method,
                payment_provider=payment_provider,
                ip_address=request.remote_addr if request else None,
                user_agent=request.user_agent.string if request else None,
                metadata={
                    "payment_reference": payment_reference,
                    "purpose": "event_ticket_purchase",
                },
            )

            try:
                debit_result = wallet_service.withdraw(
                    account_id=str(account.id),
                    amount=amount,
                    currency=currency,
                    client_request_id=client_request_id,
                    payment_method=payment_method,
                    payment_provider=payment_provider,
                    metadata=wallet_metadata,
                )
            except Exception as exc:
                debit_result = {"status": "failed", "error": str(exc)}

            # Re-read after the account-row lock and unique client_request_id
            # have resolved any concurrent request using the same intent.
            if wallet_client_request_id:
                existing_after = wallet_service.tx_repo.get_by_client_request_id(client_request_id)
                if (
                    existing_after is not None
                    and str(getattr(existing_after.status, "value", existing_after.status)).lower() == "pending"
                    and debit_result.get("status") != "success"
                ):
                    from app.wallet.models.transaction import TransactionStatus
                    existing_after.status = TransactionStatus.FAILED
                    db.session.commit()
                    existing_after = wallet_service.tx_repo.get_by_client_request_id(client_request_id)
                reused_after = existing_native_result(existing_after)
                if reused_after is not None:
                    if reused_after.get("success"):
                        # The post-debit lookup confirms that the durable
                        # transaction is completed. Preserve WalletService's
                        # own result to distinguish the first debit from a
                        # concurrent/replayed request that found it already
                        # completed before entering withdraw().
                        reused_after["already_processed"] = bool(
                            debit_result.get("already_processed")
                        )
                        new_balance = wallet_service.ledger_repo.get_balance(account.id, currency)
                        AuditService.financial(
                            transaction_id=audit_transaction_id,
                            transaction_type=TransactionType.PAYMENT,
                            amount=amount,
                            currency=currency,
                            status="completed",
                            from_user_id=user_id,
                            from_balance_before=float(balance),
                            from_balance_after=float(new_balance),
                            payment_method=payment_method,
                            payment_provider=payment_provider,
                            ip_address=request.remote_addr if request else None,
                            user_agent=request.user_agent.string if request else None,
                            metadata={"payment_reference": reused_after["payment_reference"]},
                        )
                    elif reused_after.get("code") != "purchase_pending":
                        AuditService.financial(
                            transaction_id=audit_transaction_id,
                            transaction_type=TransactionType.PAYMENT,
                            amount=amount,
                            currency=currency,
                            status="failed",
                            from_user_id=user_id,
                            from_balance_before=float(balance),
                            payment_method=payment_method,
                            payment_provider=payment_provider,
                            ip_address=request.remote_addr if request else None,
                            user_agent=request.user_agent.string if request else None,
                            metadata={"error": reused_after.get("error")},
                        )
                    return reused_after

            if debit_result.get("status") != "success":
                AuditService.financial(
                    transaction_id=audit_transaction_id,
                    transaction_type=TransactionType.PAYMENT,
                    amount=amount,
                    currency=currency,
                    status="failed",
                    from_user_id=user_id,
                    from_balance_before=float(balance),
                    payment_method=payment_method,
                    payment_provider=payment_provider,
                    ip_address=request.remote_addr if request else None,
                    user_agent=request.user_agent.string if request else None,
                    metadata={"error": debit_result.get("error")},
                )
                return {"success": False, "error": debit_result.get("error") or "Wallet payment failed"}

            new_balance = wallet_service.ledger_repo.get_balance(account.id, currency)
            AuditService.financial(
                transaction_id=audit_transaction_id,
                transaction_type=TransactionType.PAYMENT,
                amount=amount,
                currency=currency,
                status="completed",
                from_user_id=user_id,
                from_balance_before=float(balance),
                from_balance_after=float(new_balance),
                payment_method=payment_method,
                payment_provider=payment_provider,
                ip_address=request.remote_addr if request else None,
                user_agent=request.user_agent.string if request else None,
                metadata={"payment_reference": payment_reference},
            )

            return {
                "success": True,
                "payment_reference": payment_reference,
                "amount": float(amount),
                "already_processed": bool(debit_result.get("already_processed")),
            }

        except Exception as e:
            logger.error("Wallet payment error: %s", e)
            return {"success": False, "error": str(e)}

    def _process_mobile_money_payment(
        self,
        user_id: int,
        amount: Decimal,
        currency: str,
        operator: str,
        phone: str,
        audit_transaction_id: str
    ) -> Dict:
        """Process payment using mobile money."""
        try:
            country = self._get_country_from_currency(currency)
            if not country:
                return {"success": False, "error": "Unsupported currency for mobile money"}

            # The existing MobileMoneyService deposit flow credits the user's
            # wallet. Verify that a wallet exists before initiating a provider
            # charge, then debit that credited amount as the event settlement.
            wallet_service = WalletService()
            account = wallet_service.account_repo.get_by_user_id(user_id, currency)
            if not account:
                return {"success": False, "error": f"No wallet found for {currency}"}

            mobile_service = MobileMoneyService(operator, country)
            deposit_result = mobile_service.process_deposit(
                user_id, amount, currency, phone, audit_transaction_id
            )
            if not deposit_result.get("success"):
                return deposit_result

            settlement_result = self._process_wallet_payment(
                user_id,
                amount,
                currency,
                audit_transaction_id,
                payment_method="mobile_money",
                payment_provider=f"{operator}_{country}",
            )
            if settlement_result.get("success"):
                settlement_result["mobile_money_provider_reference"] = (
                    deposit_result.get("provider_reference")
                )
            else:
                # The provider deposit has reached the wallet, so a failed
                # event debit leaves the funds available in the user's wallet.
                settlement_result["error"] = (
                    "Mobile Money was received into your wallet, but the event "
                    "payment could not be completed. The funds remain in your wallet."
                )
            return settlement_result

        except Exception as e:
            logger.error(f"Mobile money payment error: {e}")
            return {"success": False, "error": str(e)}

    def _get_country_from_currency(self, currency: str) -> Optional[str]:
        """Map currency to country for mobile money."""
        currency_country_map = {
            "UGX": "UG",
            "KES": "KE",
            "NGN": "NG"
        }
        return currency_country_map.get(currency.upper())

    def _create_registrations(
        self,
        user_id: int,
        event_id: int,
        ticket_type_id: int,
        quantity: int,
        payment_reference: str,
        group_attendees: Optional[List[Dict]] = None,
        create_primary_for_payer: bool = True,
        group_booking_id: Optional[str] = None,
        group_label: Optional[str] = None,
        unit_price_override: Optional[Decimal] = None
    ) -> List[Dict]:
        """Create event registrations."""
        registrations = []

        # Primary registrant (payer) if requested (self-registration use case).
        if create_primary_for_payer:
            primary_index = 0 if group_booking_id else None
            primary_registration = self._create_single_registration(
                user_id=user_id,
                event_id=event_id,
                ticket_type_id=ticket_type_id,
                payment_reference=payment_reference,
                attendee_data=None,
                booked_by_user_id=user_id,
                booking_type=BookingType.SELF.value if not group_booking_id else BookingType.GROUP.value,
                group_booking_id=group_booking_id,
                group_index=primary_index,
                group_label=group_label,
                unit_price_override=unit_price_override
            )
            registrations.append(primary_registration)

        # Group attendees.
        if group_attendees:
            errors = []
            for idx, attendee_data in enumerate(group_attendees, start=1):
                email = attendee_data.get("email") or ""
                name = attendee_data.get("name") or attendee_data.get("full_name") or ""
                phone = attendee_data.get("phone") or ""

                if not email.strip() or not name.strip():
                    errors.append(f"Missing name or email for attendee #{idx}")
                    continue

                # Resolve an existing attendee account, but do NOT auto-create
                # one.  A paid group guest does not require an AFCON360 account;
                # if no account exists, leave user_id/attendee_user_id as NULL.
                attendee_user_id, error = find_or_create_attendee_user(
                    email=email,
                    name=name,
                    phone=phone,
                    create_guest_account=False,
                )
                if error:
                    errors.append(f"{name}: {error}")
                    continue

                g_idx = attendee_data.get("group_index", idx)
                registration = self._create_single_registration(
                    user_id=attendee_user_id,
                    event_id=event_id,
                    ticket_type_id=ticket_type_id,
                    payment_reference=payment_reference,
                    attendee_data=attendee_data,
                    booked_by_user_id=user_id,
                    booking_type=BookingType.THIRD_PARTY.value,
                    group_booking_id=group_booking_id,
                    group_index=g_idx,
                    group_label=group_label,
                    unit_price_override=unit_price_override
                )
                registrations.append(registration)

            if errors:
                raise ValueError(f"Failed to create registrations: {'; '.join(errors)}")

        return registrations

    def _create_single_registration(
        self,
        user_id: int,
        event_id: int,
        ticket_type_id: int,
        payment_reference: str,
        attendee_data: Optional[Dict] = None,
        booked_by_user_id: Optional[int] = None,
        booking_type: str = BookingType.SELF.value,
        group_booking_id: Optional[str] = None,
        group_index: Optional[int] = None,
        group_label: Optional[str] = None,
        unit_price_override: Optional[Decimal] = None
    ) -> Dict:
        """Create a single event registration."""
        full_name = None
        email = None
        phone = None
        nationality = None
        id_type = None
        id_number = None
        if attendee_data:
            full_name = attendee_data.get("name") or attendee_data.get("full_name")
            email = attendee_data.get("email")
            phone = attendee_data.get("phone")
            nationality = attendee_data.get("nationality")
            id_type = attendee_data.get("id_type")
            id_number = attendee_data.get("id_number")
        else:
            user = db.session.get(User, user_id)
            if user:
                from app.profile.services.canonical_identity import get_canonical_identity
                identity = get_canonical_identity(user)
                full_name = (
                    identity.full_name
                    or getattr(user, "username", None)
                    or user.email
                )
                email = identity.email or user.email
                phone = identity.phone or getattr(user, "phone", None)
                nationality = identity.nationality

        ticket_type = db.session.get(TicketType, ticket_type_id)
        if not ticket_type:
            raise ValueError("Ticket type not found")

        price = unit_price_override if unit_price_override is not None else Decimal(str(ticket_type.price))
        is_free_registration = price <= Decimal("0.00")
        registration = EventRegistration(
            event_id=event_id,
            ticket_type_id=ticket_type_id,
            user_id=user_id,
            full_name=full_name or "",
            email=(email or "").lower(),
            phone=phone,
            nationality=nationality,
            id_type=id_type,
            id_number=id_number,
            payment_status="free" if is_free_registration else "paid",
            status="confirmed",
            registered_by=booking_type,
            booked_by_user_id=booked_by_user_id,
            booking_type=booking_type,
            group_booking_id=group_booking_id,
            group_label=group_label,
            attendee_user_id=user_id if booking_type != BookingType.SELF.value else None,
            group_index=group_index,
            wallet_txn_id=None if is_free_registration else payment_reference,
            registration_fee=float(price)
        )

        event = db.session.get(Event, event_id)
        if event:
            reg_count = db.session.query(db.func.count(EventRegistration.id)).filter_by(
                event_id=event_id
            ).scalar() or 0
            sequence = reg_count + 1
            registration.generate_refs(event.slug, sequence)
        else:
            registration.generate_refs("UNKNOWN", 1)

        db.session.add(registration)
        db.session.flush()

        return {
            "id": registration.id,
            "registration_ref": registration.registration_ref,
            "ticket_number": registration.ticket_number,
            "qr_token": registration.qr_token
        }

    def get_available_payment_methods(self, event_currency: str, event_id: Optional[int] = None) -> List[Dict]:
        """Get available payment methods for an event based on admin configuration."""
        methods = []

        event_preference = None
        if event_id:
            event_preference = EventPaymentPreference.query.filter_by(event_id=event_id).first()

        configured_methods = PaymentMethodConfig.get_available_methods(event_currency)

        for method in configured_methods:
            if event_preference and not event_preference.accepts_method(method.method_id):
                continue

            method_dict = {
                "id": method.method_id,
                "name": method.display_name,
                "description": f"Pay with {method.display_name}",
                "icon": self._get_method_icon(method.method_type),
                "available": method.is_available,
                "min_amount": float(method.min_amount),
                "max_amount": float(method.max_amount),
                "transaction_fee": method.calculate_fee(1.0)
            }

            if method.method_type == "mobile_money":
                method_dict.update({
                    "operator": method.provider_name,
                    "country": method.country_code,
                    "requires_phone": method.requires_phone
                })

            if not method.is_available:
                if not method.is_enabled:
                    method_dict["disabled_reason"] = "Payment method disabled by administrator"
                elif not method.is_active:
                    method_dict["disabled_reason"] = "Payment method not active"
                elif not method.supports_currency(event_currency):
                    method_dict["disabled_reason"] = f"Does not support {event_currency}"
                else:
                    method_dict["disabled_reason"] = "Payment method unavailable"

            methods.append(method_dict)

        methods.append({
            "id": "card",
            "name": "Credit/Debit Card",
            "description": "Pay with credit or debit card",
            "icon": "💳",
            "available": False,
            "disabled_reason": "Card payments coming soon"
        })

        return methods

    def _get_method_icon(self, method_type: str) -> str:
        icon_map = {
            "wallet": "💳",
            "mobile_money": "📱",
            "card": "💳",
            "bank_transfer": "🏦"
        }
        return icon_map.get(method_type, "💳")