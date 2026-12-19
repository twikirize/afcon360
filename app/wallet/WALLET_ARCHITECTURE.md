# AFCON360 Wallet Architecture

## Purpose

This document is the **single source of truth** for the AFCON360 wallet module.
It explains the data model, account lifecycle, payment integration points,
and the rules every engineer must follow when touching wallet code.

**Audience:** Backend engineers, security auditors, compliance reviewers.
**Last updated:** 2026-09-06

---

## 1. Core Principles

| Principle | Rule |
|-----------|------|
| **No auto-creation** | Wallet accounts are **never** created automatically during checkout, payment, or any guest-facing flow. |
| **Explicit onboarding** | Accounts are created only during deliberate wallet onboarding/activation. |
| **Double-entry ledger** | Every debit must have a matching credit. Balances are **derived**, never stored. |
| **Internal vs Public IDs** | `user.id` (BIGINT) is for DB relations only. `public_id` (UUID) is for APIs/URLs/sessions. |
| **Owner types** | Accounts can belong to `USER`, `ORGANISATION`, `PLATFORM`, or `SYSTEM`. Platform accounts are explicitly flagged. |
| **Ownership reference** | Organisation-owned accounts reference `organisations.id` via `organisation_id` and MUST leave `user_id` NULL (CHECK-enforced). User/platform/system accounts use `user_id` and MUST leave `organisation_id` NULL. |

---

## 2. Data Model

```
AccountModel (accounts table)
├── id                   UUID (primary key)
├── account_number       VARCHAR(20) — financial account code (e.g. 00000001)
├── account_name         VARCHAR(200)
├── account_description  VARCHAR(500)
├── account_type         VARCHAR(30) — revenue, escrow, operations, settlement, reserve, user_wallet, org_wallet
├── owner_type           VARCHAR(20) — user, organisation, platform, system
├── user_id              BIGINT NULL (FK → users.id, ON DELETE RESTRICT) — user/platform/system accounts; NULL for organisation-owned
├── organisation_id      BIGINT NULL (FK → organisations.id, ON DELETE RESTRICT) — organisation-owned accounts; NULL for user/platform/system
├── platform_account     BOOLEAN — true for platform-owned accounts
├── status               VARCHAR(20) — active, frozen, closed, suspended
├── currency             VARCHAR(10), default 'USD'
├── is_frozen            BOOLEAN
├── frozen_at            TIMESTAMP
├── frozen_by            BIGINT (FK → users.id, ON DELETE SET NULL)
├── daily_volume         NUMERIC
├── monthly_volume       NUMERIC
├── daily_volume_limit   NUMERIC
├── monthly_volume_limit NUMERIC
├── per_transaction_limit NUMERIC
├── require_dual_authorization BOOLEAN
├── chart_of_accounts_code VARCHAR(20)
├── ifrs_category        VARCHAR(50)
├── verified             BOOLEAN
├── terms_accepted_at    TIMESTAMP
├── extra_data           JSONB
├── created_at           TIMESTAMP
├── updated_at           TIMESTAMP
└── [NO balance column]

**Ownership rules (CHECK-enforced at DB level, `ck_accounts_*`):**
- Single owner: `user_id IS NULL OR organisation_id IS NULL`.
- Owner-type consistency: a `user`/`platform`/`system` account owns via `user_id` (and leaves
  `organisation_id` NULL); an `organisation` account owns via `organisation_id` (legacy
  `user_id`-only rows created before this change remain valid via the tolerance branch).
- Uniqueness: one organisation wallet per currency, enforced by partial unique index
  `uq_accounts_org_owner_currency (organisation_id, currency)` where `owner_type='organisation'`.

**Payment identities (`payment_identities`) mirror the same rules** via `ck_payment_identities_*`
(`owner_id` ↔ `organisation_id`, index `ix_payment_identity_org_owner`).

LedgerEntryModel (ledger_entries table)
├── id               UUID
├── account_id        UUID (FK → accounts.id, ON DELETE CASCADE)
├── amount            NUMERIC (positive = credit, negative = debit)
├── currency          VARCHAR(10)
├── entry_type        VARCHAR(10) — DEBIT, CREDIT
├── transaction_id    UUID (FK → transactions.id, ON DELETE CASCADE)
├── created_at        TIMESTAMP
└── meta              JSONB

WalletCreationEventModel (wallet_creation_events table)
├── id               UUID (primary key)
├── user_id          BIGINT (FK → users.id, ON DELETE SET NULL)
├── account_id       UUID (FK → accounts.id, ON DELETE SET NULL)
├── event            VARCHAR(50) — initiated, email_verified, terms_accepted, kyc_checked, account_created, account_verified, activation_pending, activated, completed, failed
├── step_order       BIGINT
├── step_metadata    JSONB
├── session_id       VARCHAR(128)
├── ip_address       VARCHAR(45)
├── user_agent       TEXT
└── created_at       TIMESTAMP
```

**Balance calculation:**
```python
balance = sum(ledger.amount for ledger in LedgerEntryModel
              where account_id=account.id and currency=account.currency)
```

---

## 3. Account Types & Platform Accounts

### 3.1 Account Types

| Type | Purpose | Owner |
|------|---------|-------|
| `user_wallet` | Individual user wallet | USER |
| `org_wallet` | Organisation wallet | ORGANISATION |
| `revenue` | Platform commission collection | PLATFORM |
| `escrow` | Guest payment holding | PLATFORM |
| `operations` | Operating expenses | PLATFORM |
| `settlement` | Bulk payouts | PLATFORM |
| `reserve` | Contingency funds | PLATFORM |

### 3.2 Platform Account Structure

```
PLATFORM ACCOUNTS
├── 00000001 – PLATFORM_REVENUE (Commission collection)
├── 00000002 – PLATFORM_ESCROW (Guest payment holding)
├── 00000003 – PLATFORM_OPERATIONS (Operating expenses)
├── 00000004 – PLATFORM_SETTLEMENT (Bulk payouts)
└── 00000005 – PLATFORM_RESERVE (Contingency funds)
```

Platform accounts are created via `scripts/setup_platform_escrow.py` and are managed
through `/admin/owner/platform-accounts` (owner-only).

---

## 4. Account Lifecycle

```
                      ┌──────────────┐
                      │  No Account   │
                      └──────┬───────┘
                             │
                      Onboarding / Activation
                             │
                      ┌──────▼───────┐
                      │   Account     │
                      │  (inactive)   │
                      └──────┬───────┘
                             │
                      KYC + Terms Accepted
                             │
                      ┌──────▼───────┐
                      │   Account     │
                      │   (active)    │
                      └──────┬───────┘
                             │
                      Freeze / Unfreeze
                      (admin/compliance)
```

### 4.1 No Account
- User has never created a wallet.
- `AccountRepository.get_by_user_id()` returns `None`.
- Checkout must **not** create an account. User must choose a non-wallet payment method or complete wallet activation first.

### 4.2 Account Creation (Explicit Only)
- Triggered by: wallet activation page, admin console, or setup script.
- **Never** triggered by: checkout, payment processor, API client.
- Created via: `AccountRepository` direct insert or `OrganisationRegistrationService.create_org_wallet()`.
- Every creation step is tracked by `WalletCreationTracker` (session + database) for audit trail.

### 4.3 Active Account
- Supports deposits, transfers, withdrawals, and payments.
- Can be frozen by admin/compliance without deletion.

### 4.4 Wallet Creation Tracker
- `WalletCreationTracker` (`app/wallet/services/wallet_creation_tracker.py`) provides step-by-step traceability of the wallet creation lifecycle.
- Events are persisted to both Flask session (user-facing) and `wallet_creation_events` table (admin-facing).
- Events tracked: `initiated`, `email_verified`, `terms_accepted`, `kyc_checked`, `account_created`, `account_verified`, `activation_pending`, `activated`, `completed`, `failed`.
- Anti-hijacking: session binding with IP/user-agent tracking and ownership verification.
- Admins can view the complete creation timeline in the financial account detail page (`/wallet/financial/account/<public_id>`).

---

## 5. Platform Account Setup

Accommodation and event payments flow through platform accounts.

```
Guest Wallet  ──(transfer)──>  Platform Escrow  ──(payout)──>  Host Wallet
     │                              │
     │         commission           │
     └──────────────────────────────┘
```

### 5.1 Setup (One-Time)

Run the setup script:

```bash
python scripts/setup_platform_escrow.py
```

This script:
1. Creates the platform `Organisation` with `org_id="PLATFORM"` if missing.
2. Creates five `AccountModel` records with `owner_type=PLATFORM`.
3. Prints `PLATFORM_ORG_ID=<org.id>` to stdout.

**Copy `PLATFORM_ORG_ID` into your `.env` or deployment config.**

### 5.2 Runtime Lookup

`MarketplaceService._get_platform_account_id(currency)`:
1. Reads `PLATFORM_ORG_ID` from `current_app.config`.
2. Queries `AccountModel` by `user_id=PLATFORM_ORG_ID` and `currency`.
3. Because auto-creation is disabled, raises `RuntimeError` if the account
   does not exist. **This is intentional** — it prevents silent failures.

### 5.3 Environment Variable

| Variable | Description | Example |
|----------|-------------|---------|
| `PLATFORM_ORG_ID` | Internal BIGINT `id` of the platform organisation | `42` |
| `PLATFORM_COMMISSION_PCT` | Platform commission percentage | `10.0` |

---

## 6. Marketplace Invoice and Payment Execution Rules

### 6.1 Domain modules create payment obligations

Accommodation, Transport, Events and other marketplace modules own their service records and business rules. When a service requires payment, the domain module:

- Calculates the payable amount from its authoritative service data.
- Confirms the payer, currency, service reference and applicable payment timing.
- Creates or retrieves a Wallet-owned marketplace invoice using a stable idempotency key.
- Keeps the service order or inventory reservation in a pending-payment state until Wallet confirms settlement.

Creating an invoice records an obligation. **It does not debit a wallet, contact a provider, verify a transaction PIN or prove payment.** Domain modules must not create financial transactions or call payment providers directly.

The invoice must identify the service (for example, `events`), immutable service reference, payer, amount, currency, settlement timing and idempotency identity. The customer chooses the actual payment method in Wallet checkout, not in the domain module.

**Current implementation gap:** `MarketplaceInvoiceService.create_invoice()` currently requires a `payment_method` at invoice creation, and `MarketplaceInvoice.payment_method` is non-nullable. That does not yet implement the agreed method-selection-after-invoice flow. The Wallet-owned invoice contract and implementation must be extended before domain modules can create method-neutral invoices. Do not work around this by letting Events or another domain module collect payment.

### 6.2 Wallet owns checkout, method selection and authorization

Wallet is the only owner of:

- Global payment-method configuration and service-specific eligibility.
- The customer checkout experience attached to a marketplace invoice.
- Selection of Wallet balance, Mobile Money, card or another enabled and implemented payment source.
- Wallet account, currency, balance, frozen-state, limits, fraud and compliance checks.
- Transaction-PIN collection and verification for customer-authorized Wallet actions.
- Provider credentials, provider requests, payment attempts, callback verification and retries.

Where the Wallet balance is insufficient, Wallet owns the decision and user journey to offer an eligible alternative, such as adding funds or selecting another supported payment method. An external provider PIN (for example, a Mobile Money SIM prompt) is distinct from the AFCON360 transaction PIN; both remain within their respective Wallet/provider authorization journeys.

A transaction PIN must never be sent to Events, Transport, Accommodation or another service module, stored in an invoice, returned in an API response, or written to logs. Wallet must verify the PIN against the authenticated payer and apply its lockout and failed-attempt controls as part of the protected financial operation.

A server-initiated/system transfer is not a substitute for customer authorization. Wallet must not use a PIN-bypassing system-initiated path to collect a customer payment merely because a domain module requested settlement.

### 6.3 Wallet alone confirms settlement

A provider response that only acknowledges or accepts a payment request is **pending**, not paid. Wallet must independently verify the final provider result and create or reconcile the canonical Wallet transaction before marking an invoice paid.

For every successful payment:

1. Wallet records the canonical financial event in `TransactionModel` and the ledger (where the payment is an on-ledger movement).
2. Wallet links the transaction and any provider reference to the invoice and payment attempt.
3. Wallet verifies payer, invoice, amount, currency, destination/service allocation and final transaction status.
4. Wallet marks the invoice `paid` only after those checks succeed.
5. Wallet makes the authoritative invoice/payment status available to the originating domain through an authenticated, idempotent status API or a verifiable server-to-server notification, with reconciliation for missed notifications.

Pending, failed, cancelled, expired, disputed or unverified attempts must never be presented to a domain module as successful payment. A browser or mobile client must not be trusted to report a payment as successful.

### 6.4 Payment-method eligibility

Wallet computes available methods from the global `PaymentMethodConfig`, supported currency, amount limits, country/market configuration, settlement timing, provider readiness and the service's permitted-method policy. A configured method is not selectable merely because a row exists: Wallet must have a working collection, verification and reconciliation path for it.

An event organiser or property may define which methods the service accepts, but that policy is an input to Wallet eligibility. It does not transfer payment execution, PIN handling or settlement authority to the service module.

### 6.5 Domain modules consume the payment result

The domain module stores only the references and service projection needed to operate its own workflow, such as `wallet_invoice_id`, `wallet_txn_id` when available, and a cached `payment_status`. The invoice, payment attempt, provider details, amount/currency settlement facts and canonical transaction remain Wallet-owned.

The service module must verify the Wallet result against its own payer, service reference and expected amount/currency before fulfilling the service:

- Events finalizes paid ticket registrations and makes ticket access credentials available only after Wallet confirms the relevant invoice is paid.
- Accommodation confirms the paid booking only after Wallet confirms the relevant invoice is paid.
- Transport updates the booking/payment projection from the Wallet invoice and canonical transaction.

Free Event registration is not a payment: Events can complete it through its own registration flow without creating a Wallet invoice.

For asynchronous payments, the service must keep a pending order and any necessary inventory hold while payment is pending. Failure or expiry releases the hold. A payment that succeeds but whose notification is missed must be recovered by querying Wallet and reconciling the invoice; it must not cause a duplicate charge or ticket/booking.

---

## 7. Repository Rules

### 7.1 AccountRepository

| Method | Behavior |
|--------|----------|
| `get_by_id(account_id)` | Returns `AccountModel` or `None`. Never creates. |
| `get_by_user_id(user_id, currency)` | Returns `AccountModel` or `None`. Never creates. |
| `get_or_create(user_id, currency)` | Returns `AccountModel` or `None`. **Does not create.** |
| `get_wallets_for_update(user_ids)` | Returns list with row locks. Missing wallets are omitted. |

### 7.2 WalletRepository (Wrapper)

| Method | Behavior |
|--------|----------|
| `get_by_user_id(user_id)` | Delegates to `AccountRepository.get_by_user_id()`. |
| `get_or_create_by_user_id(user_id)` | Delegates to `AccountRepository.get_or_create()`. Returns `Optional[AccountModel]`. |
| `get_balance(user_id)` | Returns balance dict. If no account, returns `exists=False, balance=0`. |

---

## 8. Security & Compliance Rules

1. **Never expose `user.id` (BIGINT) externally.** Use `public_id` (UUID) in APIs and URLs.
2. **All ledger writes use idempotency keys** (`client_request_id`) to prevent double-charges.
3. **AML checks** are enforced via `app.compliance.aml_service` for transactions above thresholds.
4. **Frozen accounts** cannot send, withdraw, or pay. `AccountRepository.freeze_account()` sets the flag.
5. **Forensic audit logging** must use real entity IDs. Never call audit log with `entity_id=None` on page views.
6. **Platform accounts** require `owner_type=PLATFORM` and `platform_account=True`. Never create platform accounts via user-facing flows.
7. **IDGuardMixin** validates FK assignments at runtime. UUID FK columns (ledger `account_id`, `transaction_id`, transaction `account_id`) are accepted as `uuid.UUID` objects. BIGINT FK columns (`user_id`, `frozen_by`) must be integers. String FK exceptions (`UserProfile.user_id`) accept UUID strings.
8. **FK constraints** are enforced at the database level: `accounts.user_id → users.id` (RESTRICT), `accounts.frozen_by → users.id` (SET NULL), `ledger_entries.account_id → accounts.id` (CASCADE), `ledger_entries.transaction_id → transactions.id` (CASCADE).

---

## 9. Testing Rules

- Tests that need wallet accounts must create them **explicitly** in fixtures.
- Do not rely on `get_or_create()` auto-creating accounts in tests.
- Use `AccountModel(user_id=..., owner_type=..., currency=...)` and add to session.
- Platform accounts should be created in test setup using `AccountModel(user_id=org.id, owner_type=AccountOwnerType.PLATFORM, platform_account=True, ...)`.

---

## 10. Cross-Module Payment Integration

### 10.1 Wallet is the financial source of truth

Wallet owns every actual movement of money and every canonical payment decision.

```
Wallet Module (financial authority)
├── MarketplaceInvoice             ← service payment obligation and status
├── MarketplacePaymentAttempt      ← each checkout/provider attempt
├── MarketplaceAllocation          ← links successful transactions to invoices
├── TransactionModel               ← canonical financial transaction
├── LedgerEntryModel                ← double-entry financial records
├── AccountModel                    ← accounts; balances derived from ledger
└── PaymentMethodConfig             ← global payment catalogue and capability flags

Accommodation       Transport          Events
├── service order   ├── ride/booking   ├── ticket purchase/order
├── invoice ref     ├── invoice ref    ├── invoice ref
├── payment cache   ├── payment cache  ├── payment cache
└── fulfilment      └── fulfilment     └── registration/access pass
```

**Ownership rule:** Domain modules own the service, price calculation, inventory and fulfilment. Wallet owns invoice collection, checkout, payment method, PIN authorization, provider integrations, settlement, refunds and the authoritative financial status. A domain module may cache the Wallet invoice/transaction references and payment state for its own workflow; it must not maintain a competing ledger.

### 10.2 Agreed marketplace payment sequence

1. **Quote and reserve:** The domain module calculates the authoritative service amount and reserves the required inventory/order capacity where appropriate. For Events, this means validating the ticket type and reserving the ticket quantity for a bounded payment window.
2. **Create invoice:** The domain module asks Wallet to create an idempotent invoice containing the service code/reference, authenticated payer, immutable amount, currency, settlement timing and relevant service metadata. Invoice creation does not move money.
3. **Open Wallet checkout:** The user enters Wallet checkout for that invoice. Wallet validates the invoice and computes available payment choices. The invoice is not tied to an Events-owned payment execution path.
4. **Choose and authorize:** The user chooses an eligible Wallet balance or external payment method in Wallet. Wallet performs all account/funds checks and transaction-PIN authorization. External provider authentication, such as a Mobile Money prompt, is also initiated and managed by Wallet.
5. **Verify and settle:** Wallet verifies final provider success or completes the internal Wallet ledger movement. A provider acceptance response alone is not settlement.
6. **Confirm invoice:** Wallet records the canonical transaction/attempt and marks the invoice `paid` only after validating the payer, service reference, amount, currency and transaction outcome.
7. **Notify/reconcile:** Wallet exposes the authoritative invoice status to the domain through authenticated status retrieval and/or a verifiable idempotent server-to-server notification. The domain can recover missed notifications by reconciliation.
8. **Fulfil:** The domain validates the Wallet invoice result and completes its own service workflow. Events creates/activates paid registrations and exposes ticket access only after confirmed payment. Failed or expired payments do not create paid registrations; pending inventory holds are released or reconciled safely.

The client is never the authority for payment success. The domain must not trust a client-supplied `payment_status=paid`, provider reference or screenshot.

### 10.3 Events integration contract

Events owns event publication, ticket types/prices, registration windows, attendee details, capacity, ticket holds, registrations, cancellation policy and access-pass issuance.

For a paid ticket purchase, Events must:

- Validate the event, ticket, quantity, payer and registration eligibility.
- Calculate the amount and currency from server-side ticket data.
- Reserve capacity for the payment window and create a stable purchase/order reference.
- Request a Wallet invoice with `service_code="events"`, the purchase reference, payer, amount, currency and idempotency key. Events must not supply or process the customer's transaction PIN.
- Send the attendee into Wallet checkout for payment-method selection and authorization.
- Keep the purchase pending until Wallet's authoritative invoice status is `paid`.
- Verify the Wallet invoice reference, payer, amount, currency and successful transaction before finalizing EventRegistration.
- Release capacity on verified failure/expiry; reconcile a late successful payment before releasing or refunding so the customer is not charged without a valid ticket.
- Issue QR/access credentials only for a valid, confirmed registration, through an owner-authorized Events access-pass endpoint.

Free tickets remain an Events-only registration operation and do not need a Wallet invoice.

Legacy `EventPaymentService` code that calls `WalletService.withdraw()` or `MobileMoneyService.process_deposit()` directly is not the target integration contract. It must be replaced by Wallet invoice consumption; do not add new callers or extend that legacy path.

### 10.4 Accommodation and Transport integration

Accommodation and Transport follow the same invoice ownership contract:

- Each module owns service validation, pricing/quote, reservation and fulfilment.
- Each module creates or retrieves an idempotent Wallet invoice using a stable service reference.
- Wallet owns payment-method eligibility, PIN/security checks, collection, provider callbacks, canonical transaction and paid/unpaid status.
- Each module stores the Wallet invoice reference and a local payment-status projection only. A local cache is not a substitute for checking Wallet's authoritative status.

Transport already uses `MarketplaceInvoiceService` for invoice creation and settlement. Accommodation has legacy module-level payment processors and a placeholder Wallet adapter in parts of its checkout path; those are migration gaps, not permission for Accommodation to become a separate financial authority. New or revised marketplace collection paths should use the Wallet-owned invoice contract.

### 10.5 Transaction PIN and provider security boundary

- The AFCON360 transaction PIN belongs exclusively to Wallet.
- Wallet collects and verifies the PIN for user-authorized Wallet actions, applies lockout and failed-attempt policy, and binds authorization to the authenticated payer and exact invoice/payment attempt.
- Events, Accommodation and Transport do not collect, validate, store, hash or forward a transaction PIN.
- Service modules never receive provider secrets, card security data or Mobile Money PINs.
- `system_initiated=True` or another privileged service path must not be used to bypass customer PIN authorization for a customer-funded payment.
- Provider callbacks are signature-verified, replay/idempotency protected and reconciled by Wallet before the invoice is marked paid.

### 10.6 Current implementation gaps (do not mistake target architecture for shipped capability)

The marketplace invoice boundary is present, but its current implementation does not yet satisfy the complete cross-module contract:

1. `MarketplaceInvoiceService.create_invoice()` currently requires `payment_method`, and the invoice model stores it as non-nullable. Wallet must support an invoice that exists before the user chooses a payment method in Wallet checkout.
2. `MarketplaceInvoiceService.list_available_methods()` filters by `marketplace_collection_implemented`. A configured payment method must remain unavailable until Wallet owns a working initiation, verification, settlement and reconciliation implementation.
3. `MarketplaceInvoiceService.settle_after_completion()` currently handles Wallet-balance settlement and cash receipt; it rejects other marketplace methods such as Mobile Money until Wallet implements their invoice-linked payment lifecycle.
4. The current marketplace settlement helper resolves a Transport-specific escrow account and tags settlement metadata as Transport. It must become service-aware before it can settle Events or Accommodation invoices; Events must not use Transport escrow by accident.
5. The current Transport invoice flow hides Wallet balance as an option when the payer has a configured transaction PIN because customer PIN pre-authorization is not yet supported for that deferred flow. The settlement call's system-initiated transfer path must not be mistaken for a compliant customer PIN authorization flow.
6. The existing Mobile Money deposit intent/webhook path credits a user's Wallet. That is a Wallet top-up flow, not proof that a particular Events invoice has been paid. Wallet must link and settle an invoice explicitly before Events fulfils the ticket.
7. Events still has a legacy direct-debit/direct-provider path. Native paid Events checkout must remain fail-closed until it consumes the Wallet-owned invoice and settlement contract.

These gaps require Wallet-owned implementation and tests. Do not solve them by adding PIN verification, provider calls, ledger writes or payment-status authority to a domain module. Any schema change or migration requires its own reviewed scope and approval.

### 10.7 No duplicate domain payment ledger

The existing Wallet marketplace invoice, attempt, allocation, transaction and ledger models are the financial record. Domain-specific payment rows or booking fields are references/projections for service operations, not independent ledgers. Do not introduce another cross-module `payment_events` ledger without an explicit architecture decision and migration plan. Where legacy module payment indexes exist, retain them until a separately approved migration replaces them; do not hand-edit or delete applied schema history.

---

## 11. Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `RuntimeError: Wallet account not found` | User selected wallet but has no account | User must activate wallet or choose another payment method |
| `RuntimeError: Platform escrow account not found` | `PLATFORM_ORG_ID` not set or account missing | Run `scripts/setup_platform_escrow.py` and set env var |
| `Insufficient wallet balance` | Account balance < charge amount | User must top up wallet or choose another payment method |
| `AccountRepository.get_or_create()` returns `None` | Account does not exist and auto-creation is disabled | Create account explicitly via onboarding or setup script |
| `NameError: name 'datetime' is not defined` | Pre-existing bug in `availability_service.py` | Unrelated to wallet changes; fix in that module |

---

## 12. Related Files

| File | Purpose |
|------|---------|
| `app/wallet/models/ledger.py` | `AccountModel`, `LedgerEntryModel`, `AccountOwnerType`, `AccountStatus`, `AccountType` |
| `app/wallet/models/creation_tracker.py` | `WalletCreationEventModel` — persisted wallet creation lifecycle events |
| `app/wallet/models/__init__.py` | Wallet model exports including `WalletCreationEventModel` |
| `app/wallet/repositories/account_repository.py` | Account DB operations |
| `app/wallet/repositories/wallet_repository.py` | Wallet service wrapper |
| `app/wallet/services/wallet_service.py` | Core ledger operations, balance, PIN-authorized transfers and account controls |
| `app/wallet/services/wallet_creation_tracker.py` | `WalletCreationTracker` — step-by-step creation traceability with anti-hijacking |
| `app/wallet/services/wallet_status_service.py` | Wallet status, sidebar items, action buttons |
| `app/wallet/services/currency_service.py` | Currency conversion and rate management |
| `app/wallet/services/commission_service.py` | Platform commission recording |
| `app/utils/id_guard.py` | `IDGuard` — runtime FK assignment validation with UUID support |
| `app/accommodation/services/marketplace_service.py` | Booking payment/refund integration |
| `app/accommodation/services/payment_processors/wallet_processor.py` | Legacy/transition processor; marketplace collection belongs to Wallet invoice settlement |
| `app/accommodation/models/booking_payment.py` | Thin accommodation payment index (linked to TransactionModel via wallet_txn_id) |
| `app/transport/models.py` | Transport BookingPayment (thin index with wallet_txn_id) |
| `app/wallet/models/marketplace_invoice.py` | Wallet-owned marketplace invoice, payment attempt and allocation records |
| `app/wallet/services/marketplace_invoice_service.py` | Wallet-owned invoice creation, eligibility, settlement and payment certificate boundary |
| `app/events/payment_service.py` | Legacy Event payment orchestration; must transition to Wallet marketplace invoices |
| `scripts/setup_platform_escrow.py` | One-time platform org + all platform accounts creation |
| `app/admin/owner/routes.py` | Owner-only platform account management routes |
| `templates/owner/platform_accounts/` | Platform account management templates |
| `app/wallet/AFCON360_WALLET_PRODUCTION_GUIDE.md` | Operational runbook |

---

## 13. Change Log

| Date | Change | Author |
|------|--------|--------|
| 2026-12-19 | Harmonised cross-module integration around Wallet-owned marketplace invoices. Domain modules create service obligations; Wallet owns checkout, method selection, PIN/provider authorization, settlement and authoritative payment status. Documented current invoice, PIN, provider and Transport-escrow implementation gaps. | Engineering |
| 2026-07-30 | Added FK constraints to `accounts.user_id` (RESTRICT) and `accounts.frozen_by` (SET NULL). Added `WalletCreationEventModel` for persisted tracker events. Updated `IDGuardMixin` to handle native UUID FK columns (`LedgerEntryModel.transaction_id`, `LedgerEntryModel.account_id`, `TransactionModel.account_id`). Added `get_events_for_account()` and `get_events_for_user()` to `WalletCreationTracker`. Added wallet creation events section to financial account detail template. Fixed sidebar endpoint names (`deposit_page` → `deposit`, `send_page` → `send`, `withdraw_page` → `withdraw`). Fixed UUID slicing in dashboard and account detail templates. | Engineering |
| 2026-07-28 | Historical baseline: documented direct `WalletService.withdraw()` consumption by Events and a future `payment_events` table. Superseded by the Wallet-owned marketplace invoice contract recorded on 2026-12-19. | Engineering |
| 2026-07-26 | Added platform account structure: `AccountStatus`, `AccountType`, `account_number`, `account_type`, `status`, `platform_account`, financial controls, and `freeze()`/`unfreeze()` methods to `AccountModel`. Disabled auto-creation in `AccountRepository.get_or_create()`. Added mandatory payment method validation in checkout. Added owner-only platform account management routes and templates. | Engineering |

---

*Questions? Tag `@wallet-maintainer` in the engineering Slack channel.*
