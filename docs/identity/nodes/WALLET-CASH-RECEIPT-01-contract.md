# WALLET-CASH-RECEIPT-01 — External Cash Receipt for Events

## Guarantee

An external cash receipt records money physically received by the host organization. It must not invent a Pamoja Wallet balance transfer. The receipt identifies the invoice, amount, currency, authorized collector, collection point, timestamp and unique receipt number. Repeated requests must not create duplicate receipts. The existing Transport driver cash receipt flow continues to operate unchanged.

## Current Behavior

The Wallet currently records digital payments that shift a customer's balance. No endpoint exists for recording cash received directly by a host cashier, and no receipt number, audit trail or idempotency guard exists for external cash events. Transport driver cash receipts remain driver‑specific and are not reusable for event organizers.

## Scope‑In

- Reusable external cash receipt operation in Wallet that records money received by the host.
- Unique receipt number generation per cash collection event.
- Invoice identification, amount, currency, collector identity, collection point and timestamp storage.
- Idempotency guard so repeated submission of the same receipt does not create duplicate records.
- Preservation of existing Transport driver cash receipt behaviour and model.
- Backend API endpoint `POST /api/wallet/cash-receipts` that accepts the receipt payload and validates idempotency.
- PWA frontend cash‑receipt entry form for authorized cashiers.
- Native User app display of receipt status and ticket entitlement (read‑only).
- Tests covering successful receipt, duplicate rejection, missing fields, and idempotency.

## Scope‑Out

- Creating a Wallet balance entry for the customer (the money is received by the host, not Pamoja).
- Remote customer‑initiated cash promises that reduce capped ticket inventory (intend only, no reservation).
- Modifying existing invoice or payment statuses other than adding the external cash receipt.
- Changing the Transport driver cash receipt flow or its model.
- Allowing unauthenticated or self‑service cash receipt creation.

## Interface Contract

- The cashier uses the PWO or native app to submit a cash receipt payload containing:
  - `invoice_id` (the Pamoja invoice linked to the ticket order)
  - `amount` (the exact amount of cash received, must match the invoice total)
  - `currency` (e.g. UGX)
  - `collector_id` (the authorized cashier's user ID in Pamoja)
  - `collection_point` (the authorized box office or collection point identifier)
  - `timestamp` (ISO‑8601 when the cash was physically received)
  - `receipt_number` (optional; if omitted Pamoja generates a unique one)
- Wallet validates:
  - The invoice exists and is in a state that permits a cash receipt.
  - The amount matches the invoice's outstanding total.
  - The collector_id is an authorized cashier for the associated event/collection point.
  - The payload is idempotent (same `invoice_id` + `collector_id` + `timestamp` must not produce a second receipt).
- On success Wallet:
  - Generates a unique receipt number if not supplied.
  - Records the external cash receipt with all captured fields.
  - Emits a `cash_receipt.recorded` event that Events consumes.
  - Returns the receipt number and a confirmation payload to the caller.
- On failure Wallet returns specific error codes (invalid invoice, amount mismatch, unauthorized collector, duplicate receipt).
- The existing Transport driver cash receipt service continues unchanged; the new operation is additive and does not affect driver records.

## Proof of Done

- Receipt is recorded with all required fields: invoice_id, amount, currency, collector_id, collection_point, timestamp, receipt_number.
- Duplicate submission of the same receipt is rejected (idempotency).
- Receipt cannot be recorded for an invoice not in a cash‑receipt‑eligible state.
- Amount recorded must exactly match the invoice's outstanding total.
- Collector must be an authorized cashier for the event/collection point.
- Transport driver cash receipt flow continues to operate without regression.
- PWA can submit a cash receipt and display the generated receipt number.
- Native User app can view the receipt status and linked ticket entitlement.
- All tests pass against the migration‑built test database.
- No migrations are required unless a new column or constraint is added; any such change is explicitly listed in the contract's Acceptance Criteria.

## Rollback

Revert the Wallet PR that adds the external cash receipt endpoint, receipt model and idempotency guard. No database migration is required unless a new table/column was added; in that case the migration is down‑rated and the receipt record is removed. Existing Transport driver receipts are untouched.

## Constraints

- Delivered as a separate Wallet PR targeting `main`.
- Native app PR targets `feat/native-user-app-integration-20261108` and only consumes the receipt endpoint; it does not modify cashier logic.
- PWA PR targets `main` and provides the cashier entry form.
- The existing Transport driver cash receipt model and API are preserved unchanged.
- No production database, configuration, or deployment changes without explicit authorization.
- The receipt payload must never be accepted from an unauthenticated source; collector identity is verified by the backend.

## Acceptance Criteria

- Wallet records an external cash receipt with all required fields and a unique receipt number.
- Submitting the identical receipt payload twice returns the existing receipt number and does not create a second record (idempotency).
- Wallet rejects a receipt for an invoice not in a cash‑receipt‑eligible state.
- Wallet rejects a receipt where the amount differs from the invoice's outstanding total.
- Wallet rejects a receipt from a collector_id that is not an authorized cashier for the event/collection point.
- The PWA cashier form successfully submits a receipt and displays the generated receipt number.
- The Native User app displays the receipt status and linked ticket entitlement read‑only.
- Existing Transport driver cash receipt tests continue to pass.
- All tests pass against the migration‑built `afcon360_test` database.
- No migrations unless a new column/constraint is needed; any such change is documented in the contract.

## Dependency Note

This contract authorizes the Wallet-side external cash receipt operation. A companion Events node contract (not included here) is required to complete the cash‑intent → POS hold → ticket‑issuance flow. Both contracts must be present before any implementation PR is merged.