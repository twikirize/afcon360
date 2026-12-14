# How the Wallet Is Secured — Pamoja (AFCON360)

Companion to [SECRETS_AND_KEYS_ARCHITECTURE.md](SECRETS_AND_KEYS_ARCHITECTURE.md). That document explains the keys; this one explains what protects the money.

Every claim below is traced to code at `file:line`, verified 6 December 2026. No credential values appear anywhere in this file. Read the secrets doc first if terms like `SECRET_KEY`, Fernet or HMAC are not yet familiar.

---

## Part 1 — The five questions a wallet has to answer

A wallet is not "secured" in one place. It is secured by five independent answers, and an attacker only needs one of them to be wrong.

| # | Question | Short answer | Where |
|---|---|---|---|
| 1 | Can money appear or disappear without a record? | No — there is no balance number to edit; it is added up from history | [ledger.py:58-78](../../app/wallet/models/ledger.py#L58-L78) |
| 2 | Can the same instruction spend twice? | No — the database enforces one key, one transaction | [transaction.py:38-71](../../app/wallet/models/transaction.py#L38-L71) |
| 3 | Can someone else move my money? | Blocked at four places: login, ownership, freeze, PIN | [wallet_service.py:1037-1086](../../app/wallet/services/wallet_service.py#L1037-L1086) |
| 4 | Can we exceed what the rules allow? | Limits are re-derived from the ledger on every move | [wallet_service.py:119-165](../../app/wallet/services/wallet_service.py#L119-L165) |
| 5 | Can the outside world lie to us? | Provider webhooks are signature-verified and fail closed | [webhooks.py:42-81](../../app/wallet/api/webhooks.py#L42-L81) |

---

## Part 2 — Layer 1: there is no balance column to hack

The single most important design decision in the wallet: **a balance is an answer to a question, not a stored fact.**

> `Balance is ALWAYS derived from these entries, never stored.` — [ledger.py:63](../../app/wallet/models/ledger.py#L63)
> `All balance queries are derived from ledger_entries - never stored.` — [ledger_repository.py:20](../../app/wallet/repositories/ledger_repository.py#L20)

Every move of money writes at least two rows — a debit somewhere and a credit somewhere else ([ledger.py:62](../../app/wallet/models/ledger.py#L62)). Reading a balance then adds them up: credits minus debits, per account, per currency, optionally as of a moment in time ([ledger_repository.py:39-89](../../app/wallet/repositories/ledger_repository.py#L39-L89)).

The database itself refuses nonsense:

| Guard | Rule | Where |
|---|---|---|
| `ck_ledger_amount_positive` | `amount > 0` — a ledger line can never be negative or zero | [ledger.py:67](../../app/wallet/models/ledger.py#L67) |
| `ck_ledger_entry_type_valid` | must be `DEBIT` or `CREDIT` | [ledger.py:68-71](../../app/wallet/models/ledger.py#L68-L71) |
| `ck_transaction_amount_positive` | same for the transaction record | [transaction.py:50](../../app/wallet/models/transaction.py#L50) |
| `ck_transaction_status_valid` | status limited to `pending/completed/failed/cancelled` | [transaction.py:46-49](../../app/wallet/models/transaction.py#L46-L49) |

**Why this matters in plain language.** There is no `UPDATE wallets SET balance = balance + 1000` anywhere to get wrong, no counter that can drift from reality after a crash, and no way for a bug to "make numbers add up" by rewriting the total. To fake money you would have to forge a row of history — and every history row points at a transaction ([ledger.py:73](../../app/wallet/models/ledger.py#L73)).

The same principle extends to compliance: daily and monthly volume is also recomputed from the ledger, never read from a stored counter column ([wallet_service.py:133-134](../../app/wallet/services/wallet_service.py#L133-L134), [`156-157`](../../app/wallet/services/wallet_service.py#L156-L157), [ledger_repository.py:128-178](../../app/wallet/repositories/ledger_repository.py#L128-L178)).

---

## Part 3 — Layer 2: one instruction, one spend

Money moves are the classic double-execution target: a user taps "send" twice, a client retries after a timeout, a worker crashes mid-way and replays. Three mechanisms close that.

**1. A unique key, enforced by the database.**
Every transaction carries a `client_request_id` that is `nullable=False, unique=True, index=True` ([transaction.py:66-71](../../app/wallet/models/transaction.py#L66-L71)). The model comment states the intent exactly: *"attempts to insert duplicates will fail at the database level, eliminating TOCTOU races"* ([transaction.py:40-41](../../app/wallet/models/transaction.py#L40-L41)). No application race can beat a unique index.

**2. The API refuses to move money without one.**
Deposit, withdraw and transfer each call `extract_idempotency_key()` — header first, then `idempotency_key`, then legacy `client_request_id` ([validators.py:57-79](../../app/wallet/validators.py#L57-L79)) — and return `400 IDEMPOTENCY_KEY_REQUIRED` if none is supplied ([wallet_api.py:609-615](../../app/wallet/api/wallet_api.py#L609-L615) deposit, [`751`→`781`](../../app/wallet/api/wallet_api.py#L751) withdraw, [`890`→`926`](../../app/wallet/api/wallet_api.py#L890) transfer).

**3. Replay is resolved *before* the money logic, and it is suspicious.**
In `transfer()`, an existing transaction for that key is looked up under a row lock and returned instead of re-debiting — deliberately placed *before* balance and volume checks, because a prior attempt may already have committed ([wallet_service.py:1153-1157](../../app/wallet/services/wallet_service.py#L1153-L1157)). But it does not blindly trust the key:

- the stored terms are compared to the request; a reused key trying to change payer, recipient or invoice is rejected ([wallet_service.py:1159-1163](../../app/wallet/services/wallet_service.py#L1159-L1163), [`1273-1279`](../../app/wallet/services/wallet_service.py#L1273-L1279));
- a key already owned by a `pending`/`failed`/`cancelled` transaction refuses to post new ledger entries ([wallet_service.py:1167-1172](../../app/wallet/services/wallet_service.py#L1167-L1172)).

Alongside this: row locks (`with_for_update`) on the transaction, user and account rows during withdrawal and reversal ([native_withdrawal_service.py:386-390](../../app/wallet/services/native_withdrawal_service.py#L386-L390), [`411`](../../app/wallet/services/native_withdrawal_service.py#L411), [`444`](../../app/wallet/services/native_withdrawal_service.py#L444), [`790-799`](../../app/wallet/services/native_withdrawal_service.py#L790-L799)), the whole move wrapped in a single `db.begin()` transaction, and `@retry_on_deadlock` on deposit/withdraw/transfer so lock contention fails safely rather than partially ([wallet_service.py:517](../../app/wallet/services/wallet_service.py#L517), [`758`](../../app/wallet/services/wallet_service.py#L758)).

> **Honest note.** There is also an HTTP-layer `IdempotencyMiddleware` with Redis + Postgres caching ([idempotency.py:20-183](../../app/wallet/middleware/idempotency.py#L20-L183)). It is instantiated ([idempotency.py:235](../../app/wallet/middleware/idempotency.py#L235)) and exported ([middleware/\_\_init\_\_.py:3](../../app/wallet/middleware/__init__.py#L3)) but **`init_app()` is never called anywhere in the repository** — the app-wide grep for `idempotency.init_app` returns nothing. The protection that actually runs is the explicit check plus the unique index above. Worth knowing before anyone claims the middleware is a live control. (Its docstring also records a real fix: `pickle` was replaced with `JSON` to remove an RCE risk — [idempotency.py:5-8](../../app/wallet/middleware/idempotency.py#L5-L8).)

---

## Part 4 — Layer 3: who is allowed to move this money

Four gates, in order. Any one of them stopping is enough.

| Gate | HTML routes (`/wallet/...`) | JSON API (`/api/wallet/...`) |
|---|---|---|
| Authenticated | `@login_required` ([routes.py:763](../../app/wallet/routes.py#L763), [`1018-1021`](../../app/wallet/routes.py#L1018-L1021), [`1139-1142`](../../app/wallet/routes.py#L1139-L1142)) | `@login_required` ([wallet_api.py:557](../../app/wallet/api/wallet_api.py#L557)) |
| Wallet eligible | `@require_send_access` / `@require_withdraw_access` / `@require_deposit_access` — checks activation + KYC, redirects with a reason ([wallet_check.py:10-57](../../app/wallet/middleware/wallet_check.py#L10-L57)) | — |
| Fresh + not frozen | `@require_fresh_user` ([auth/decorators.py:85](../../app/auth/decorators.py#L85)) + `@require_no_freeze` ([decorators.py:112-129](../../app/wallet/decorators.py#L112-L129)) | `@require_not_frozen` → 403 `WALLET_FROZEN` ([wallet_api.py:55-69](../../app/wallet/api/wallet_api.py#L55-L69)) |
| Request integrity | Flask-WTF CSRF on the form POST | `@validate_csrf_token`, header required, **403 when missing or invalid** ([wallet_api.py:89-122](../../app/wallet/api/wallet_api.py#L89-L122)) |
| Volume control | global limiter | per-user `@limiter.limit`: deposit/transfer 10/min + 50/hr, **withdraw 5/min + 20/hr** ([wallet_api.py:560-561](../../app/wallet/api/wallet_api.py#L560-L561), [`702-703`](../../app/wallet/api/wallet_api.py#L702-L703), [`842-843`](../../app/wallet/api/wallet_api.py#L842-L843)) |

**Ownership is checked inside the transaction, not before it.** In `transfer()`, before the PIN is even mentioned, the sender account's owner is compared to the authenticated user, and a non-owner is rejected *without revealing whether a PIN is configured* ([wallet_service.py:1050-1057](../../app/wallet/services/wallet_service.py#L1050-L1057)). The user row is then locked, re-checked for activity/deletion, and the `authorized_user_id` is verified against the PIN owner ([`1059-1070`](../../app/wallet/services/wallet_service.py#L1059-L1070)).

**The transaction PIN** is a second factor the attacker cannot lift from the database:

- hashed with werkzeug `scrypt`, never stored as digits ([user.py:327](../../app/identity/models/user.py#L327));
- wrong guesses increment a counter and can lock the PIN for a window ([user.py:328-329](../../app/identity/models/user.py#L328-L329), [`336-348`](../../app/identity/models/user.py#L336-L348));
- verification happens *inside* `db.begin()` specifically "to avoid TOCTOU" ([wallet_service.py:1037-1041](../../app/wallet/services/wallet_service.py#L1037-L1041));
- **fail closed**: any unexpected error during verification becomes `TransactionPINError`, it does not wave the request through ([`1078-1086`](../../app/wallet/services/wallet_service.py#L1078-L1086));
- set/verify/reset endpoints are rate limited at 10/minute ([routes_pin.py:22-24](../../app/wallet/routes_pin.py#L22-L24), [`87-90`](../../app/wallet/routes_pin.py#L87-L90), [`155-158`](../../app/wallet/routes_pin.py#L155-L158), [`198-201`](../../app/wallet/routes_pin.py#L198-L201)).

Only explicitly `system_initiated` transfers skip the PIN ([wallet_service.py:1038-1041](../../app/wallet/services/wallet_service.py#L1038-L1041)) — so the trust boundary for platform-side money movement is "which code called this, with which flag", not "who is logged in".

**MFA is a login gate, not a withdrawal gate.** Second-factor state lives in the session (`mfa_verified`, [auth/routes.py:901-903](../../app/auth/routes.py#L901-L903)) and is enforced app-wide, including retroactively on old owner sessions ([app/\_\_init\_\_.py:1507-1568](../../app/__init__.py#L1507-L1568)). Nothing in the wallet code path asks for a fresh second factor at the moment of withdrawal — the step-up there is the PIN.

---

## Part 5 — Layer 4: limits and the compliance rails

Two separate limit systems run in parallel, and the stricter one wins:

| Stack | Lives in | Enforced by |
|---|---|---|
| Operational ceilings | `WalletSystemConfig` row: max deposit 1M / withdrawal 500K / transfer 1M, daily 5M, monthly 50M, fee percentages, large-transaction threshold 10K ([config.py:296-314](../../app/wallet/models/config.py#L296-L314)) | `_check_daily_limit` / `_check_monthly_limit`, raising `LimitExceededError` before posting ([wallet_service.py:119-165](../../app/wallet/services/wallet_service.py#L119-L165), [`651-660`](../../app/wallet/services/wallet_service.py#L651-L660)) |
| Regulatory KYC limits | `kyc_config_schema` | `KYCLimitService`; effective limit = `min(regulatory, operational)` ([kyc_limit_service.py:387-391](../../app/wallet/services/kyc_limit_service.py#L387-L391), [`507-535`](../../app/wallet/services/kyc_limit_service.py#L507-L535)) |

Around that sit the rails a regulator would ask about, each its own module:

- **Travel Rule** (originator/beneficiary data for transfers) — [models/travel_rule.py](../../app/wallet/models/travel_rule.py), [services/travel_rule_service.py](../../app/wallet/services/travel_rule_service.py)
- **Regulatory volume + reporting** — [models/regulatory_volume.py](../../app/wallet/models/regulatory_volume.py), [services/regulatory_volume_calculator.py](../../app/wallet/services/regulatory_volume_calculator.py), [services/regulatory_reporting.py](../../app/wallet/services/regulatory_reporting.py), [services/compliance_engine.py](../../app/wallet/services/compliance_engine.py)
- **Fraud and suspicious activity** — [services/fraud_detection_service.py](../../app/wallet/services/fraud_detection_service.py), [models/fraud_alert.py](../../app/wallet/models/fraud_alert.py), [services/suspicious_activity_service.py](../../app/wallet/services/suspicious_activity_service.py)
- **Replay protection via nonces** — a per-user nonce with expiry and a used flag ([models/nonce_protection.py:11-66](../../app/wallet/models/nonce_protection.py#L11-L66)), marked consumed on use ([nonce_protection_service.py:194-198](../../app/wallet/services/nonce_protection_service.py#L194-L198))
- **Audit trails** — transaction audit + admin audit + adjustments ([models/audit.py](../../app/wallet/models/audit.py), [models/admin_audit.py](../../app/wallet/models/admin_audit.py), [models/adjustment.py](../../app/wallet/models/adjustment.py)); manual admin adjustments require `_is_admin()` **and** a non-empty reason ([wallet_service.py:1473-1485](../../app/wallet/services/wallet_service.py#L1473-L1485))
- **KYC gating decorators** — `@require_sufficient_kyc` and `@require_transaction_verification` ([decorators.py:51-109](../../app/wallet/decorators.py#L51-L109))

---

## Part 6 — Layer 5: the outside world

Money enters and leaves through third parties, and third parties are untrusted input.

**Outbound — our credentials to them.** Provider API keys are stored in `payment_provider_configs` encrypted with Fernet ([models/config.py](../../app/wallet/models/config.py)). The key used is the important detail: the code tries `DB_ENCRYPTION_KEY` first, and when that is unset it derives the key from `SECRET_KEY` ([config.py:124-136](../../app/wallet/models/config.py#L124-L136)). `DB_ENCRYPTION_KEY` is not set in any environment file, so today **payment credentials are protected by the session secret**. See Part 8, gap 1.

**Inbound — their webhooks to us.** The order of operations is correct, and it is the order that matters:

1. signature check **first**, on the raw body, before any money logic — `401 Invalid signature` on failure ([webhooks.py:72-81](../../app/wallet/api/webhooks.py#L72-L81));
2. Flutterwave HMAC-SHA256 against the `verif-hash` header ([webhooks.py:42-54](../../app/wallet/api/webhooks.py#L42-L54)), Paystack HMAC-SHA512 ([`57-69`](../../app/wallet/api/webhooks.py#L57-L69));
3. **fail closed if the secret is missing** — `if not secret: return False`, so an unset config variable disables the endpoint rather than trusting the payload ([`45-46`](../../app/wallet/api/webhooks.py#L45-L46), [`60-61`](../../app/wallet/api/webhooks.py#L60-L61));
4. constant-time comparison with `hmac.compare_digest`, never `==`;
5. card data scrubbed recursively before the payload is stored ([`23-40`](../../app/wallet/api/webhooks.py#L23-L40)), with raw body and signature retained for forensics ([`108-111`](../../app/wallet/api/webhooks.py#L108-L111)).

The gateway layer repeats the same verification for its own handler path ([payment_gateway.py:435-445](../../app/wallet/services/payment_gateway.py#L435-L445) Flutterwave, [`747-757`](../../app/wallet/services/payment_gateway.py#L747-L757) Paystack), and payout status verification **fails closed** — if verification cannot be completed it returns an explicit `verification_unavailable` error instead of assuming success ([payment_gateway.py:428-433](../../app/wallet/services/payment_gateway.py#L428-L433)).

**Outbound to aggregators/regulators** — events are signed with HMAC-SHA256 over canonical sorted-key JSON and sent in `X-Aggregator-Signature` ([regulator_service.py:648-655](../../app/wallet/services/regulator_service.py#L648-L655), [`386-401`](../../app/wallet/services/regulator_service.py#L386-L401)); aggregator secrets are excluded from serialised output by default ([models/aggregator.py:86-113](../../app/wallet/models/aggregator.py#L86-L113)).

---

## Part 7 — One transfer, start to finish

What actually happens when a user sends money:

1. `POST /wallet/send` → `@login_required`, `@require_send_access`, `@require_fresh_user`, `@require_no_freeze` ([routes.py:1018-1021](../../app/wallet/routes.py#L1018-L1021)).
2. Amount parsed as `Decimal`, never float; zero/negative rejected ([validators.py:11-40](../../app/wallet/validators.py#L11-L40)).
3. Single DB transaction opened ([wallet_service.py:1036](../../app/wallet/services/wallet_service.py#L1036)).
4. Sender account loaded; **ownership** verified; recipient side likewise ([`1046-1057`](../../app/wallet/services/wallet_service.py#L1046-L1057)).
5. User row locked; active + not-deleted + PIN-owner match ([`1059-1070`](../../app/wallet/services/wallet_service.py#L1059-L1070)).
6. PIN verified inside the transaction; any error fails closed ([`1071-1086`](../../app/wallet/services/wallet_service.py#L1071-L1086)).
7. Idempotency replay resolved under lock **before** balance/limit math, with term comparison ([`1153-1172`](../../app/wallet/services/wallet_service.py#L1153-L1172)).
8. Balance check against the *derived* balance; `InsufficientBalanceError` if short.
9. Daily/monthly operational limits and regulatory KYC limits, volumes derived from the ledger ([`119-165`](../../app/wallet/services/wallet_service.py#L119-L165), [kyc_limit_service.py:507-535](../../app/wallet/services/kyc_limit_service.py#L507-L535)).
10. Transaction row created atomically by unique `client_request_id` ([`1262-1270`](../../app/wallet/services/wallet_service.py#L1262-L1270)).
11. Debit + credit ledger entries posted inside the same transaction ([ledger_repository.py:26-37](../../app/wallet/repositories/ledger_repository.py#L26-L37)); platform fee posted as its own entry.
12. Commit. Anything failing at any step rolls the whole thing back ([`779`](../../app/wallet/services/wallet_service.py#L779)).

There is no window in which the money has left one account and not arrived at the other.

---

## Part 8 — What is genuinely weak (honest register)

| # | Finding | Evidence | Consequence |
|---|---|---|---|
| 1 | **Payment provider credentials ride on `SECRET_KEY`.** `DB_ENCRYPTION_KEY` is unset, so the wallet's Fernet key is `sha256(SECRET_KEY)` | [config.py:124-136](../../app/wallet/models/config.py#L124-L136) | Rotating `SECRET_KEY` for a session/CSRF reason silently destroys gateway secrets; deposits and withdrawals fail. Fix: set `DB_ENCRYPTION_KEY`, re-save provider configs, *then* rotate `SECRET_KEY`. |
| 2 | **`encrypt_field()` falls back to plaintext.** On any failure it prints and returns the input | [security.py:188-193](../../app/utils/security.py#L188-L193) | A broken key can write *unencrypted* PII instead of erroring. The withdrawal code already warns against using it ([native_withdrawal_service.py:57-59](../../app/wallet/services/native_withdrawal_service.py#L57-L59)) |
| 3 | **No key versioning.** One global single-key `Fernet`, built once | [security.py:165-173](../../app/utils/security.py#L165-L173) | No `MultiFernet`, no key id, no old-key fallback, no re-encryption script in the repo → rotation is a hard cutover that must hit web and workers simultaneously |
| 4 | **The kill switch does not cover `/api/wallet/*`.** The module gate matches on the *first* path segment against a fixed list containing `wallet` | [app/\_\_init\_\_.py:3230-3234](../../app/__init__.py#L3230-L3234) | `/wallet/...` pages stop; `/api/wallet/deposit|withdraw|transfer` keep running, because `require_wallet_enabled` was removed from the API ([wallet_api.py:24](../../app/wallet/api/wallet_api.py#L24) `# DELETED`) |
| 5 | **`WALLET_ENABLED` in `.env` is inert.** Nothing reads it; the real switch is `ENABLE_WALLET`, and at runtime the DB toggle wins | [config.py:344-354](../../app/config.py#L344-L354), [kill_switch.py:11-16](../../app/wallet/middleware/kill_switch.py#L11-L16), [admin/owner/routes.py:889](../../app/admin/owner/routes.py#L889) | Setting `WALLET_ENABLED=false` and believing the wallet is off |
| 6 | **`WALLET_*_ENABLED` / `withdraw.require_verification` do not gate the routes.** Feature access comes from activation + KYC level, not these flags | [wallet_status_service.py:224-244](../../app/wallet/services/wallet_status_service.py#L224-L244) vs [config.py:357-370](../../app/config.py#L357-L370) | A feature switched "off" in config remains reachable |
| 7 | **Admin wallet toggles are in-memory only.** They mutate `current_app.config` and never persist or propagate | [admin/routes.py:1162-1188](../../app/admin/routes.py#L1162-L1188), [`1191-1213`](../../app/admin/routes.py#L1191-L1213) | Per-process, lost on restart; a DB-persisting variant exists at root [`admin_route.py`](../../admin_route.py) but nothing imports it (repo-wide grep: 0) |
| 8 | **MFA is not a withdrawal step-up** | [app/\_\_init\_\_.py:1507-1568](../../app/__init__.py#L1507-L1568) | Stolen session + known PIN = money out; there is no second factor at the moment of payment |
| 9 | **HTTP idempotency middleware never initialised** | [idempotency.py:235](../../app/wallet/middleware/idempotency.py#L235), [middleware/\_\_init\_\_.py:3](../../app/wallet/middleware/__init__.py#L3) | Dead code that reads like a control; the live controls are in Parts 3 items 1-3 |

**Not traced in this pass — do not present these as verified:** authorisation coverage of [api/admin_api.py](../../app/wallet/api/admin_api.py) (635 lines) and [routes/regulator_api.py](../../app/wallet/routes/regulator_api.py) `verify_webhook_signature` (line 64), money paths in [marketplace_invoice_service.py](../../app/wallet/services/marketplace_invoice_service.py) (1,423 lines) and the agent cash-in/cash-out services, FX rounding behaviour, and webhook replay/duplicate ordering inside the queued handler.

---

## Part 9 — Say it out loud

**The 60-second answer.** "The wallet is secured in five layers. First, money is never a stored number — every balance is added up from an immutable double-entry ledger, with the database enforcing positive amounts, so nothing can drift or be edited. Second, every instruction carries a unique idempotency key backed by a database unique constraint, and replays are resolved under row locks before any balance maths. Third, authority is checked in four places — session, wallet eligibility, freeze status and a per-user scrypt transaction PIN verified inside the database transaction, which fails closed. Fourth, limits are re-derived from the ledger on each move, taking the stricter of operational and regulatory. Fifth, payment providers are untrusted input: webhooks are signature-verified before touching money, with constant-time comparison and a fail-closed check when a secret is missing. The weak points I'd name myself: our payment-provider credentials are currently derived from `SECRET_KEY` rather than a dedicated key, and `encrypt_field()` can fall back to plaintext."

**Crib sheet.**

| They ask | You say |
|---|---|
| Where are balances stored? | Nowhere — derived from `ledger_entries` ([ledger.py:63](../../app/wallet/models/ledger.py#L63)) |
| What stops double-spend? | DB-enforced unique `client_request_id` + replay resolution before limits ([transaction.py:66-71](../../app/wallet/models/transaction.py#L66-L71), [wallet_service.py:1153-1172](../../app/wallet/services/wallet_service.py#L1153-L1172)) |
| What stops someone spending a balance they can't see? | Ownership check before PIN, row locks, balance read from the ledger |
| What is the PIN, cryptographically? | scrypt hash with failed-attempt counter and timed lockout ([user.py:327-348](../../app/identity/models/user.py#L327-L348)) |
| Does a withdrawal need MFA? | No — PIN. MFA gates login/sessions |
| Which key protects gateway secrets? | Intended `DB_ENCRYPTION_KEY`; actual `sha256(SECRET_KEY)` because the intended one is unset |
| Can a fake webhook credit a wallet? | Blocked: verify signature first, 401 on failure, fail closed if secret missing ([webhooks.py:44-46](../../app/wallet/api/webhooks.py#L44-L46), [`72-81`](../../app/wallet/api/webhooks.py#L72-L81)) |
| Is the wallet PII encrypted? | Yes — Fernet at rest for beneficiary and licence data, *except* `encrypt_field()`'s plaintext fallback is a live risk ([security.py:188-193](../../app/utils/security.py#L188-L193)) |
| Turn the wallet off — how? | `ENABLE_WALLET` / DB module toggle for `/wallet/*`; be aware `/api/wallet/*` is not covered by that path rule |
| What would you fix first? | Set `DB_ENCRYPTION_KEY` and decouple the wallet, then make `encrypt_field()` fail closed, then close the `/api/wallet` kill-switch gap |

---

## Part 10 — Where to look in the code

| Question | File |
|---|---|
| Ledger model + constraints | [app/wallet/models/ledger.py](../../app/wallet/models/ledger.py) |
| Balance / volume derivation | [app/wallet/repositories/ledger_repository.py](../../app/wallet/repositories/ledger_repository.py) |
| Transaction record + idempotency column | [app/wallet/models/transaction.py](../../app/wallet/models/transaction.py) |
| Money movement (deposit/withdraw/transfer) | [app/wallet/services/wallet_service.py](../../app/wallet/services/wallet_service.py) |
| Native withdrawal + reversal | [app/wallet/services/native_withdrawal_service.py](../../app/wallet/services/native_withdrawal_service.py) |
| HTTP endpoints and their guards | [app/wallet/routes.py](../../app/wallet/routes.py), [app/wallet/api/wallet_api.py](../../app/wallet/api/wallet_api.py) |
| Feature/eligibility gates | [app/wallet/middleware/wallet_check.py](../../app/wallet/middleware/wallet_check.py), [app/wallet/decorators.py](../../app/wallet/decorators.py), [app/wallet/services/wallet_status_service.py](../../app/wallet/services/wallet_status_service.py) |
| Kill switch | [app/wallet/middleware/kill_switch.py](../../app/wallet/middleware/kill_switch.py), [app/utils/module_guard.py](../../app/utils/module_guard.py) |
| Provider integrations + webhooks | [app/wallet/services/payment_gateway.py](../../app/wallet/services/payment_gateway.py), [app/wallet/api/webhooks.py](../../app/wallet/api/webhooks.py), [app/wallet/payments/](../../app/wallet/payments/) |
| Provider credential storage | [app/wallet/models/config.py](../../app/wallet/models/config.py) |
| Limits / KYC / AML | [app/wallet/services/kyc_limit_service.py](../../app/wallet/services/kyc_limit_service.py), [app/wallet/services/travel_rule_service.py](../../app/wallet/services/travel_rule_service.py), [app/wallet/services/compliance_engine.py](../../app/wallet/services/compliance_engine.py) |

---

## Part 11 — Scope

Covers `app/wallet/**` security-relevant paths plus the identity, auth and admin code that gates them, as of 6 December 2026 on the checked-out working tree. It describes protections as implemented, not as intended. Financial-policy content (fee schedules, settlement rules, reconciliation outcomes) is out of scope. `app/wallet/**` is a protected path under AGENTS.md §5 — this document was written read-only; no wallet code was modified.
