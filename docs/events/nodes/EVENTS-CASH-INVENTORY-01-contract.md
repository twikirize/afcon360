# EVENTS-CASH-INVENTORY-01 — Events Cashier‑Authorized Ticket Inventory Contract (Amended)

## Guarantee

The complete cash‑to‑ticket lifecycle is safe and auditable: a purchase is created, inventory is reserved, the cashier is authorized and scoped to the event and collection point, Wallet records physical cash receipt, a durable Events consumer verifies the receipt and fulfils the purchase, and ticket entitlements are issued only after verified cash. No ticket is issued before a confirmed cash receipt. The organiser can assign and revoke cashiers audibly. Two cashiers cannot sell the same remaining seat. Retries, delayed messages, duplicate events and service failures cannot produce duplicate or lost tickets. Every purchase, cashier action, receipt, entitlement, cancellation and reconciliation has a traceable history.

## Current Behavior

Events manages ticket selection, capacity and admission but has no endpoint for cash‑host authorization, no collection‑point permission model and no temporary inventory hold for physical cash sales. Ticket issuance currently follows digital payment confirmation only. There is no way for an authorized cashier to receive cash and have Pamoja issue tickets without also charging a Wallet balance. No POS hold prevents concurrent sales of the same scarce tickets. The existing permission system has no dedicated cash‑collection capability. The reservation function stores an idempotency key without checking whether that key already has a reservation, so retrying a POS request could reserve seats twice. The expired‑hold task releases reservations based on expiry time without first checking whether Wallet recorded cash. The consumer registry has notification, audit, analytics and webhook consumers but no Events business consumer for `cash_receipt.recorded`. Physical cash receipts do not create a customer Wallet balance or transfer, so an unsuccessful ticket fulfilment needs a controlled host‑cash refund/reconciliation process. The existing `confirm_paid_purchase()` expects a `paid` outcome, while a physical receipt produces `cash_received`.

## Scope‑In

- Events‑side cash‑intent creation (online promise that does NOT reserve inventory).
- Cash‑point‑of‑sale (POS) hold: a short, cashier‑controlled inventory hold when the customer is physically present.
- Cashier authorization: Events‑maintained list of authorized cashier user IDs, scoped to the correct event and collection point, with an explicit `ticket.cash_collect` permission.
- Inventory reservation and idempotent re‑use: atomic capacity protection that prevents double‑reservation on retry.
- External cash receipt validation: Events consumes the Wallet `cash_receipt.recorded` event and verifies amount, invoice, collector and collection point before finalizing ticket issuance.
- Ticket issuance after cash receipt: Events issues individual tickets with unique admission codes only after the cash receipt is validated.
- Waitlist and no‑show management: when tickets become available after a cash‑induced no‑show, waitlisted customers are notified but must complete payment.
- Audit trail: every cash receipt, POS hold release, ticket issuance and cancellation is recorded with collector identity, collection point, timestamp and receipt number.
- PWO cashier entry form for authorized cashiers to submit cash receipts and release POS holds.
- Preservation of existing ticket‑sale, capacity and admission logic; new state transitions are additive.

## Scope‑Out

- Creating a Pamoja Wallet balance entry for the customer (the money is received by the host, not Pamoja).
- Remote customer‑initiated cash promises that reduce capped ticket inventory (intend only, no reservation).
- Allowing unauthenticated or self‑service cash receipt creation.
- Modifying existing invoice or payment statuses other than adding the external cash receipt reference.
- Changing the Transport driver cash receipt flow or its model.
- Self‑service ticket cancellation by the attendee without an audited case.
- Introducing a new enum or PostgreSQL type without explicit authorization.
- Online checkout flow or digital payment confirmation (remains governed by PR #289).
- Native User app cashier functionality (remains read‑only on its own baseline).

## Interface Contract

- **Cash‑intent creation** (`POST /api/events/cash-intent`):
  - Payload: `event_id`, `ticket_type_id`, `quantity`, `attendee_details`, `price`, `currency`, `collector_id`, `collection_point_id`, `requested_at`.
  - Events validates the event is open for cash sales, the ticket type has available capacity, and the collector is an authorized cashier for the event and collection point.
  - On success: returns a `purchase_id`, reserves capacity atomically and returns a temporary `hold_id`. The hold expires after a configured timeout (e.g., 10 minutes) if not released.
- **Cashier authorisation check** (`GET /api/events/cashier-authorisation`):
  - Query: `collector_id`, `event_id`, `collection_point_id`.
  - Returns: authorised (`true/false`), `permission` (`ticket.cash_collect`), `active_at`, `organisation_context`.
  - Must not reuse a broad permission check that could authorize a cashier outside their assigned context.
- **Cash receipt submission** (`POST /api/events/cash-receipt`):
  - Payload: `purchase_id`, `receipt_number`, `amount`, `currency`, `collector_id`, `collection_point_id`, `received_at`.
  - Events validates:
    - The `purchase_id` exists and is in a cash‑receipt‑eligible state.
    - The `amount` and `currency` match the original purchase.
    - The `collector_id` has an active `ticket.cash_collect` permission for the event and collection point.
    - The `collection_point_id` matches the original authorisation.
    - The receipt number and timestamp correspond to the Wallet record.
    - The purchase has not already been fulfilled, cancelled or invalidated.
  - On success: updates the purchase state to `cash_received`, releases the POS hold (if still pending), emits `cash_receipt.recorded` through the durable event outbox, and returns confirmation.
  - On failure: returns specific error codes (invalid purchase, amount mismatch, unauthorized collector, collection point mismatch, duplicate receipt).
- **Ticket fulfilment consumer** (durable event processor, idempotent):
  - Subscribes to `cash_receipt.recorded`.
  - On message: checks the purchase has not already been fulfilled, validates invoice, receipt, inventory reservation and attendee details, then issues ticket entitlements with unique QR/access codes.
  - Idempotency: a redelivered message must never issue another ticket, deduct capacity again or create another registration.
  - Emits `tickets.issued` event with ticket identities, receipt number and collector info.
- **POS hold release** (`POST /api/events/pos-hold-release`):
  - Payload: `hold_id`.
  - If the hold is still pending and the purchase has cash_received: release the hold, finalise ticket issuance.
  - If the hold is still pending and no cash received: return inventory to available.
  - If the hold has expired: return inventory to available exactly once.

## Proof of Done

- Only an explicitly authorized cashier (with active `ticket.cash_collect` permission, scoped to the event and collection point) can submit a cash receipt; unauthorized collectors are rejected.
- No ticket is issued before a confirmed cash receipt; the consumer is idempotent and a redelivered event never produces a duplicate ticket.
- Inventory is never oversold; double‑reservation on retry is prevented by the idempotent reservation key.
- An unpaid expired purchase releases its inventory exactly once; a cash‑received purchase is never treated as an ordinary unpaid expired hold.
- Wallet records actual physical cash received without creating a fictional customer balance or transfer.
- Every purchase, cashier action, receipt, entitlement, cancellation and reconciliation has a traceable history with collector, collection point, timestamp and receipt number.
- The PWO cashier form successfully submits a receipt, releases a POS hold and tickets are issued.
- Existing ticket‑sale, capacity and admission tests pass without regression.
- All tests pass against the migration‑built `afcon360_test` database.
- No migrations unless a new column/constraint is needed; any such change is documented in the Acceptance Criteria.

## Rollback

Revert the Events PR that adds the cashier authorization, POS hold, cash receipt validation, durable event consumer and ticket‑issuance flow. If a database migration was added, down‑rate it and remove the cash‑receipt‑related records. Existing ticket‑sale and Transport driver cash‑receipt behaviour remains untouched. Cash receipts already recorded in Wallet are not deleted; they remain as audit records.

## Constraints

- Delivered as a separate Events PR targeting `main`.
- Wallet PR #293 remains independently owned; any additional Wallet functionality, especially physical cash refunds, gets a separately reviewed Wallet contract.
- Native User PR targets `feat/native-user-app-integration-20261108` and is limited to customer receipt and ticket visibility read‑only.
- No production database, configuration, or deployment changes without explicit authorization.
- Collector identity is verified by the backend; client‑supplied `collector_id` or `collection_point` are not trusted.
- The existing Transport driver cash receipt flow is preserved unchanged; no driver model or API changes.
- Where existing schema cannot safely support the lifecycle or idempotency requirements, document the evidence and propose a migration; do not generate or apply a migration without the required authorization.

## Acceptance Criteria

- Only an explicitly authorized cashier (active `ticket.cash_collect` permission, scoped to the event and collection point) can submit a cash receipt; unauthorized collectors are rejected.
- No ticket is issued before a confirmed cash receipt; the consumer is idempotent and a redelivered event never produces a duplicate ticket.
- Inventory is never oversold; double‑reservation on retry is prevented by the idempotent reservation key.
- An unpaid expired purchase releases its inventory exactly once; a cash‑received purchase is never treated as an ordinary unpaid expired hold.
- Wallet records actual physical cash received without creating a fictional customer balance or transfer.
- Every purchase, cashier action, receipt, entitlement, cancellation and reconciliation has a traceable history with collector, collection point, timestamp and receipt number.
- The PWO cashier form successfully submits a receipt, releases a POS hold and tickets are issued.
- Existing ticket‑sale, capacity and admission tests pass without regression.
- All tests pass against the migration‑built `afcon360_test` database.
- No migrations unless a new column/constraint is needed; any such change is documented.

## Non‑Negotiable Guarantees

1. **Authorization integrity** — Only an explicitly authorized cashier can collect cash for an assigned event and collection point.
2. **Inventory integrity** — No overselling, duplicate reservations or release of capacity after verified cash receipt.
3. **Financial integrity** — Wallet records actual physical cash received without creating fictional customer balance or transfer records.
4. **Lifecycle integrity** — Retries, delayed events, duplicate messages and service failures cannot produce duplicate or lost tickets.
5. **Audit integrity** — Every purchase, cashier action, receipt, entitlement, cancellation and reconciliation has a traceable history.

## Test Scenarios (mandatory before PASS)

| Scenario | Required Outcome |
|---|---|
| Unauthorized cashier | Rejected |
| Cashier assigned to another event | Rejected |
| Cashier assigned to another collection point | Rejected |
| Revoked cashier | Rejected |
| Forged collector ID | Rejected |
| Wrong invoice | Rejected |
| Wrong amount or currency | Rejected |
| Duplicate receipt submission | Same receipt returned; no duplicate |
| Duplicate POS purchase | Same reservation returned |
| Same key, changed attendees | Rejected |
| Two cashiers compete for final ticket | Only valid available inventory sold |
| Cash receipt arrives late | No duplicate or lost entitlement |
| Cash receipt event is replayed | No duplicate ticket |
| Cash received, event cancelled | No ticket; reconciliation required |
| Hold expires without cash | Inventory released safely |
| Hold expires after cash receipt | Inventory not silently released |
| Database transaction fails | No partial ticket issuance |
| Redis unavailable | Durable event remains recoverable |
| Full group purchase | Correct attendee count and entitlements |
| Cashier assignment revoked during operation | No unauthorized new collection |

These must include PostgreSQL concurrency and failure‑recovery tests, not merely source‑code assertions.

## Governance

- Backend: `main`, through a dedicated Events implementation PR.
- Wallet: PR #293 independently owned; physical cash refunds get a separately reviewed Wallet contract.
- Native User: separate PR against `feat/native-user-app-integration-20261108`, limited to customer receipt and ticket visibility.
- Database: no migration by default; document evidence and propose migration where needed.
- Production: no deployment, production configuration or data changes without explicit approval.

## Correction Notes (from Review)

**Path** — Contract resides at `docs/events/nodes/EVENTS-CASH-INVENTORY-01-contract.md`, not `docs/identity/nodes/`.

**Receipt number ownership** — Wallet generates and owns the receipt number. Events must never create an independent receipt number; the receipt number supplied in the cash‑receipt payload must be the same number Wallet recorded.

**POS expiry and recovery** — Unpaid, expired POS holds release their inventory exactly once. A cash‑received purchase is never treated as an ordinary unpaid expired hold. The durable event consumer must be idempotent: a redelivered `cash_receipt.recorded` message must never issue another ticket, deduct capacity again or create another registration.

**Invoice and receipt alignment** — Events validates that the `purchase_id` links to an invoice in `cash_received` state. The invoice amount and currency must match the original purchase. The receipt number and timestamp must correspond to the Wallet record. A purchase that has already been fulfilled, cancelled or invalidated is rejected.

**Receipt number reuse** — Submitting an identical receipt payload twice returns the existing receipt number and does not create a second record (idempotency). Events must not generate a new receipt number on retry.

**Cashier permission scoping** — The `ticket.cash_collect` permission must be scoped to the actual event and explicitly assigned to the cashier. Being an organiser, steward, volunteer or co-organiser does not automatically grant permission to collect cash. The contract must identify the authoritative source of truth for cashier‑to‑collection‑point assignment (e.g., an Events‑maintained assignment table or roster).

**Financial integrity** — Wallet records actual physical cash received without creating a customer Wallet balance or transfer record. The receipt records money received by the host organization, not Pamoja.

**Expiry/release race** — The existing expired‑hold task releases reservations based on expiry time. The POS integration must change the relevant Events‑owned lifecycle so that Wallet's cash receipt state is checked before inventory is released. A hold that has cash received must never be silently released just because its expiry time has passed.

**Durable event consumption** — The consumer registry lacks a business consumer for `cash_receipt.recorded`. The new consumer must be replay‑safe and must not issue duplicate tickets. Use the existing durable event infrastructure, including `ProcessedEvent`, rather than inventing another event‑processing system.

**Refund and reconciliation** — A Wallet external cash receipt does not mean that money entered the customer's Pamoja Wallet. If cash has been collected but ticket fulfilment fails: no ticket is issued; the purchase enters a reconciliation exception; the responsible event organisation is identified; the actual physical cash return is independently recorded and auditable; the customer is never told they have been refunded before the cash return has actually been established. The contract must record this as a separate Wallet‑owned dependency. We must not use `WalletService.transfer()` to pretend that cash was physically returned.

**Ticket issuance timing** — Ticket issuance must be explicitly prohibited before verified cash receipt. The contract should require: no usable QR code before entitlement confirmation; no pending purchase appearing as a confirmed ticket; registration records associated with the original purchase; correct attendee ownership for group and third‑party purchases; correct ticket type, quantity and amount; ticket access issued only after successful fulfilment; existing event check‑in rules remain authoritative; the customer must see a clear distinction between pending purchase, confirmed ticket and failed purchase.

**Mandatory acceptance tests** — At minimum, the 28 test scenarios listed in the Acceptance Criteria section must pass, including PostgreSQL concurrency and failure‑recovery tests, not merely source‑code assertions.

**Five non‑negotiable guarantees** (mandatory, not optional):
1. Authorization integrity — Only an explicitly authorized cashier can collect cash for an assigned event and collection point.
2. Inventory integrity — No overselling, duplicate reservations or release of capacity after verified cash receipt.
3. Financial integrity — Wallet records actual physical cash received without creating fictional customer balance or transfer records.
4. Lifecycle integrity — Retries, delayed events, duplicate messages and service failures cannot produce duplicate or lost tickets.
5. Audit integrity — Every purchase, cashier action, receipt, entitlement, cancellation and reconciliation has a traceable history.

**Database and migration boundaries** — The contract should authorize only the changes actually needed. I recommend these boundaries:
- Backend: `main`, through a dedicated Events implementation PR.
- Wallet: PR #293 independently owned; physical cash refunds get a separately reviewed Wallet contract.
- Native User: separate PR against `feat/native-user-app-integration-20261108`, limited to customer receipt and ticket visibility.
- Database: no migration by default. Where existing schema cannot safely support the lifecycle or idempotency requirements, document the evidence and proposed migration. Do not generate or apply a migration without the required authorization.
- Production: no deployment, production configuration or data changes without explicit authorization.