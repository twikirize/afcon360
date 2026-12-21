# EVENTS-CASH-INVENTORY-01 — Cashier‑Authorized Ticket Inventory and Issuance

## Guarantee

Ticket inventory is allocated and tickets are issued only after a verified external cash receipt has been recorded by an authorized event host cashier. No ticket may be issued without a confirmed cash receipt. The cash‑intent→POS hold→cash receipt→ticket issuance flow is auditable, idempotent and does not create a Pamoja Wallet balance transfer. The existing Transport driver cash‑receipt flow is preserved unchanged.

## Current Behavior

The Events service manages ticket selection, capacity and admission but has no endpoint for cash‑host authorization, no collection‑point permission model and no temporary inventory hold for physical cash sales. Ticket issuance currently follows digital payment confirmation only. There is no way for an authorized cashier to receive cash and have Pamoja issue tickets without also charging a Wallet balance. No POS hold prevents concurrent sales of the same scarce tickets.

## Scope‑In

- Events‑side cash‑intent creation (online promise that does NOT reserve inventory).
- Cash‑point‑of‑sale (POS) hold: a short, cashier‑controlled inventory hold when the customer is physically present.
- Cashier authorization: Events‑maintained list of authorized cashier user IDs and collection‑point IDs per event.
- External cash receipt validation: Events consumes the Wallet `cash_receipt.recorded` event and verifies amount, invoice and collector before finalizing ticket issuance.
- Ticket issuance after cash receipt: Events issues individual tickets with unique admission codes only after the cash receipt is validated.
- Waitlist and no‑show management: when tickets become available after a cash‑induced no‑show, waitlisted customers are notified but must complete payment.
- Audit trail: every cash receipt, POS hold release, ticket issuance and cancellation is recorded with collector identity, collection point, timestamp and receipt number.
- PWA cashier entry form for authorized cashiers to submit cash receipts and release POS holds.
- Preservation of existing ticket‑sale, capacity and admission logic; no changes to relationship or foreign‑key contracts unless explicitly listed.

## Scope‑Out

- Creating a Pamoja Wallet balance entry for the customer (the money is received by the host, not Pamoja).
- Remote customer‑initiated cash promises that reduce capped ticket inventory (intend only, no reservation).
- Allowing unauthenticated or self‑service cash receipt creation.
- Modifying existing invoice or payment statuses other than adding the external cash receipt reference.
- Changing the Transport driver cash receipt flow or its model.
- Self‑service ticket cancellation by the attendee without an audited case.
- Introducing a new enum or PostgreSQL type without explicit authorization.

## Interface Contract

- The cashier uses the PWO cashier dashboard (or an authorized internal tool) to submit a cash receipt payload containing:
  - `invoice_id` (the Pamoja invoice linked to the ticket order)
  - `amount` (the exact amount of cash received, must match the invoice total)
  - `currency` (e.g. UGX)
  - `collector_id` (the authorized cashier's user ID in Events/Pamoja)
  - `collection_point` (the authorized box office or collection point identifier)
  - `timestamp` (ISO‑8601 when the cash was physically received)
  - `receipt_number` (optional; if omitted Events generates a unique one)
  - `cash_pos_hold_id` (the ID of the temporary POS hold being released)
- Events validates:
  - The invoice exists and is in a cash‑receipt‑eligible state.
  - The amount matches the invoice's outstanding total.
  - The `collector_id` is in the authorized cashier list for the event and collection point.
  - The `collection_point` is approved for this event.
  - If a `cash_pos_hold_id` is supplied, it exists, is in `pending` state and belongs to the same event/collection point.
  - The payload is idempotent (same `invoice_id` + `collector_id` + `timestamp` must not produce a second receipt).
- On success Events:
  - Consumes the Wallet `cash_receipt.recorded` event (already recorded by Wallet).
  - If a `cash_pos_hold_id` is supplied, updates the hold state to `released`.
  - Finalizes the ticket allocation: changes ticket status from `paid` (unissued) to `issued` with unique admission QR codes.
  - Emits `tickets.issued` event with ticket identities, receipt number and collector info.
  - Returns confirmation payload to the caller (PWO dashboard).
- On failure Events returns specific error codes (invalid invoice, amount mismatch, unauthorized collector, ineligible POS hold, duplicate receipt).
- The POS hold automatically expires after a configured timeout (e.g., 10 minutes) if not released, returning the tickets to available inventory.
- The existing ticket‑sale and admission logic remains untouched; new state transitions are additive.

## Proof of Done

- Cash receipt is validated by Events after Wallet records it; no ticket is issued without a confirmed receipt.
- POS hold prevents concurrent sales of the same scarce tickets while the cashier receives cash; it expires and releases inventory if not completed.
- Only authorized cashiers (as maintained in Events configuration) can submit cash receipts for their assigned collection points.
- Tickets are issued with unique admission codes only after cash receipt validation.
- Waitlisted customers are notified when tickets become available after a cash‑induced no‑show, but must complete payment; no automatic allocation.
- Every cash receipt, POS hold release, ticket issuance and cancellation is auditable (collector, collection point, timestamp, receipt number).
- PWO cashier form successfully submits a receipt and releases a POS hold; tickets are issued.
- Existing ticket‑sale and admission tests continue to pass without regression.
- All tests pass against the migration‑built `afcon360_test` database.
- No migrations unless a new column/constraint is needed; any such change is documented in the Acceptance Criteria.

## Rollback

Revert the Events PR that adds the cashier authorization, POS hold, cash receipt validation and ticket‑issuance flow. If a database migration was added, down‑rate it and remove the cash‑receipt‑related records. Existing ticket‑sale and Transport driver cash‑receipt behaviour remains untouched.

## Constraints

- Delivered as a separate Events PR targeting `main`.
- The PWO cashier dashboard PR targets `main` and provides the entry form; it must not modify Wallet model or migration.
- Native User app PR targets `feat/native-user-app-integration-20261108` and only displays receipt status and ticket entitlement read‑only; no cashier actions.
- The existing Transport driver cash receipt flow is preserved unchanged; no driver model or API changes.
- No production database, configuration, or deployment changes without explicit authorization.
- Collector identity is verified by the backend; client‑supplied `collector_id` or `collection_point` are not trusted.

## Acceptance Criteria

- Events validates a cash receipt payload and either accepts or rejects with specific error codes.
- Submitting the identical receipt payload twice returns the existing receipt and does not create a second record (idempotency).
- A POS hold created by an authorized cashier prevents concurrent sales of the same tickets; it expires after timeout and releases inventory.
- Only cashiers in the authorized list for the event/collection point can submit receipts.
- Tickets are issued with unique admission QR codes only after a validated cash receipt.
- Waitlisted customers are notified when tickets become available after a cash‑induced no‑show, but must complete payment; no automatic allocation.
- PWO cashier dashboard successfully submits a receipt, releases a POS hold and tickets are issued.
- Existing ticket‑sale, capacity and admission tests pass without regression.
- All tests pass against the migration‑built `afcon360_test` database.
- No migrations unless a new column/constraint is needed; any such change is documented.

## Dependency Note

This contract is the companion to WALLET‑CASH‑RECEIPT‑01 (PR #292, merged). WALLET‑CASH‑RECEIPT‑01 provides the Wallet‑side external cash receipt recording, unique receipt number and idempotency. EVENTS‑CASH‑INVENTORY‑01 provides the Events‑side cashier authorization, POS hold, receipt validation and ticket‑issuance flow. Both contracts must be present and approved before any implementation PR is merged that touches ticket inventory or cash handling.

## Dependency Note (Branch Governance)

- Wallet PR (cash receipt) targets `main`.
- Events PR (cashier authorization, POS hold, ticket issuance) targets `main`.
- Native User app PR (receipt display) targets `feat/native-user-app-integration-20261108`.
- No merging, rebasing or cherry‑picking one baseline into another.