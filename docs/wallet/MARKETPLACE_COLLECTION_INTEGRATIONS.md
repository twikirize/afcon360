# Wallet marketplace collection integrations

## Ownership boundary

Wallet is the single catalogue and authority for marketplace collection methods.
Transport, Accommodation, Events and Tourism ask Wallet for methods available
for an exact invoice context; they must not maintain provider catalogues or infer
that a provider is ready because its top-up/deposit path exists.

A method is discoverable only when all of the following are true:

1. An enabled and active `PaymentMethodConfig` exists.
2. `marketplace_collection_implemented` is explicitly enabled by Wallet.
3. A Wallet-owned adapter is registered for that exact `method_id`.
4. Its `is_available` method returns exactly `True` for the payer, currency,
   amount, settlement timing, service market and service code.
5. Wallet's configured currency, amount, timing, escrow and market rules pass.

A config flag, provider account, API key, Wallet top-up capability, or provider
brand name alone never makes a marketplace method available. If a registered
adapter fails eligibility or discovery, Wallet hides that method (fail closed).

## Adapter contract

Implement a Wallet-owned adapter with:

- `is_available(**invoice_context) -> bool`
- `collect_invoice(invoice_id, attempt_id, amount, currency, idempotency_key,
  provider_reference, request_id) -> dict`
- `verify_collection(invoice, attempt, transaction, provider_reference) -> bool`
- `verify_terminal_outcome(invoice, attempt, status, provider_reference) -> bool`

Wallet accepts an external `failed`, `cancelled` or `expired` status only
when `verify_terminal_outcome` returns exactly `True`. That verifier must
query the provider's authoritative status and prove the result is definitive
and no collection succeeded. A timeout, unknown reference, pending provider
state or verification error is not terminal: leave the same attempt
`pending` / `requires_action`, reconcile it with the original provider
idempotency key, and do not create a second attempt. Wallet records the
verification timestamp/status with the attempt when a terminal result passes.

Collection must be initiated with the stable Wallet attempt ID and idempotency
key supplied by Wallet. The adapter must not create a second charge on retry.
For an unknown or timed-out provider outcome, it must query/reconcile the same
attempt. It must return `pending` or `requires_action` until the provider
outcome is definitive; it must never report `paid` based only on a client
redirect or unverified callback.

A successful provider result must resolve to a canonical completed Wallet
transfer into the configured service escrow, with metadata bound to the
invoice, service reference, amount, currency, attempt and authorization. Wallet
calls `verify_collection` and validates the ledger facts before allocating the
transaction and marking the invoice paid. Only Wallet may invoke the canonical
invoice completion path.

## Startup registration

`MarketplaceCollectionIntegrationRegistry` is process-local. Each web/API
worker and background worker that serves marketplace availability, collection
or callback reconciliation must register the same adapter during application
startup. Registration belongs in Wallet's integration bootstrap, not in a
marketplace domain service or route.

The adapter must be registered before Wallet advertises it. It must also be
available in the worker that processes callbacks; a registry entry in one
process does not register it in other processes. Tests must cover startup
registration, availability, duplicate callbacks, timeouts, stable attempt
replay, canonical ledger verification, refunds/reconciliation and failure
recovery before enabling the corresponding config flag.

## Current state

This change adds the registry and contract, but it does not register MTN,
Airtel, M-Pesa, Flutterwave or card marketplace adapters. They remain hidden
until Wallet implements and verifies each full invoice-collection lifecycle.
Existing top-up flows must not be reused or advertised as marketplace
collection.
