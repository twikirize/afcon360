# Secrets, Salt and Keys — How Cryptography Works in Pamoja (AFCON360)

**Audience:** anyone who needs to explain or defend the security architecture in a meeting.
**Last verified:** 2026-12-06, against the code in this repository.
**Contains no credential values.** Not now, not ever — add none.
**Companion:** [WALLET_SECURITY_ARCHITECTURE.md](WALLET_SECURITY_ARCHITECTURE.md) — how the money path is protected end to end.

---

## Part 1 — The 60-second mental model

The system uses secrets for exactly **three different jobs**. Most confusion comes from mixing them up. If you remember only this, remember this:

| Job | Question it answers | Tool used in this system | Example |
|---|---|---|---|
| **Identification** | "Are you really you?" | One-way **hashing** | Your password in the database |
| **Integrity / authenticity** | "Did *we* make this, and has nobody changed it?" | **Signing** (HMAC) | Session cookies, reset links, QR tickets |
| **Confidentiality** | "Can we store this and still read it later, while nobody else can?" | **Symmetric encryption** (Fernet) | MFA seeds, provider API keys |

> **Say this in a meeting:** *"We separate proving, signing and encrypting. Passwords are hashed so they can never be read back. Anything the browser carries — cookies, reset links, tickets — is signed so tampering is detectable. Anything we must read again later is encrypted with a dedicated key that never appears in code."*

---

## Part 2 — Vocabulary, in plain language

**Secret / root key** — a long random string that only the server knows. It is the "master stamp". If it leaks, an attacker can forge anything made with it.

**Hash** — one-way fingerprint. You can check a password against it, but you can never recover the password. Our passwords use Werkzeug's `scrypt` hash ([user.py:305](../../app/identity/models/user.py#L305)).

**Salt** — a random value mixed in so two identical passwords produce different hashes, and so a stolen hash table can't be pre-computed. *Two different salts exist here and they are not the same thing* — see Part 6.

**Pepper** — a salt that lives on the server rather than in the database row. `SECURITY_SALT` is close to this idea but is **not** used on passwords.

**HMAC / signature** — "hash plus secret". Lets us verify a value was produced by us and not altered. Deterministic, does not encrypt — the content stays visible.

**Symmetric encryption (Fernet)** — reversible scrambling with a key. Content is unreadable without the key, and recoverable with it. Fernet also authenticates, so tampering fails loudly instead of producing garbage.

**Envelope** — the small JSON wrapper we store instead of plaintext: `{"__afcon360_encrypted_json_v1__": 1, "payload": "<ciphertext>"}` ([crypto.py:14](../../app/utils/crypto.py#L14)).

**Token** — a short-lived signed object, usually carrying a user ID and purpose, used in an email link.

---

## Part 3 — The cast list (every key in the system)

| Name | Job | What it protects | Where it is read |
|---|---|---|---|
| `SECRET_KEY` | Signing | Session cookies, CSRF, and the base of email/reset tokens | [config.py:250](../../app/config.py#L250), [tokens.py:15](../../app/auth/tokens.py#L15) |
| `SECURITY_SALT` | Salt for signing | The `salt=` argument of the token serializer — separates our tokens from generic Flask ones | [config.py:255](../../app/config.py#L255), [tokens.py:15](../../app/auth/tokens.py#L15) |
| `ENCRYPTION_KEY` | Encryption | All at-rest secrets: MFA seeds, backup codes, provider credentials, beneficiary PII, driver licences | [security.py:108-158](../../app/utils/security.py#L108-L158) |
| `QR_SECRET_KEY` | Signing (HMAC) | Event ticket QR signatures at the gate | [events/models.py:814](../../app/events/models.py#L811-L816), [events/services.py:1835](../../app/events/services.py#L1832-L1838) |
| `REFUND_POLICY_SIGNING_KEY` | Signing (HMAC) | Refund-policy evidence, so a price/refund dispute can be proven authentic | [config.py:254](../../app/config.py#L249-L254), [marketplace_service.py:134](../../app/accommodation/services/marketplace_service.py#L132-L136) |
| `DB_ENCRYPTION_KEY` | Encryption | *Intended* for wallet provider-config encryption — **currently unset, so it silently falls back to a `SECRET_KEY` derivation.** Our weakest link. Full trace: [WALLET_SECURITY_ARCHITECTURE.md Part 6](WALLET_SECURITY_ARCHITECTURE.md). | [wallet/models/config.py:127-134](../../app/wallet/models/config.py#L124-L136) |
| `REGULATOR_ENCRYPTION_KEY` | Encryption | Regulatory reporting; unset ⇒ that feature stores nothing encrypted | [regulator_service.py:64](../../app/wallet/services/regulator_service.py#L61-L66) |
| `WEBHOOK_PAYLOAD_ENCRYPTION_KEY` | Encryption | Raw payment webhook bodies; unset ⇒ bodies fall back to plaintext | [webhooks.py:93](../../app/wallet/api/webhooks.py#L91-L94) |
| `MFA_ENCRYPTION_KEY` | — | **Nothing.** Named in docs and env, referenced by no code. Real MFA secrets use `ENCRYPTION_KEY`. | [env.example:16](../../env.example#L16) |
| PostgreSQL password | Authentication | Database | **Never in config** — resolved by libpq from `pgpass.conf` ([AGENTS.md §9](../../AGENTS.md)) |

### The one-line summary of each

- `SECRET_KEY` = the server's signature pen.
- `SECURITY_SALT` = a label on the pen so our signatures can't be replayed in other Flask apps.
- `ENCRYPTION_KEY` = the safe's combination. Different pen, different door.
- `QR_SECRET_KEY` = the wristband stamp.
- `DB_ENCRYPTION_KEY` = an empty slot that is quietly borrowing `SECRET_KEY`'s pen. Fix this.

---

## Part 4 — What protects what

```mermaid
graph TD
    subgraph AuthN["IDENTIFICATION — never reversible"]
        PW["Password → scrypt hash + per-user random salt<br/>(stored in users.password_hash)"]
    end

    subgraph Sign["AUTHENTICITY — visible but tamper-evident"]
        SK["SECRET_KEY"] --> SESS["Session cookie + CSRF"]
        SK --> TOK["URLSafeTimedSerializer tokens"]
        SS["SECURITY_SALT"] --> TOK
        TOK --> EMAIL["Email verify / password reset links"]
        QRK["QR_SECRET_KEY"] --> QR["Event ticket QR codes"]
        RPS["REFUND_POLICY_SIGNING_KEY"] --> REFUND["Refund policy evidence"]
    end

    subgraph Enc["CONFIDENTIALITY — reversible with the key"]
        EK["ENCRYPTION_KEY"] --> FER["Fernet (single global instance)"]
        FER --> MFA["users.secret — TOTP seeds"]
        FER --> BC["users.backup_codes"]
        FER --> COMMS["communication_settings.credentials"]
        FER --> SYSC["system_configs secret values"]
        FER --> PII["Withdrawal beneficiary phone/name"]
        FER --> LIC["Driver licence numbers"]
        SK -.->|"FALLBACK, because<br/>DB_ENCRYPTION_KEY unset"| DER["sha256(SECRET_KEY)"]
        DER --> PPC["payment_provider_configs<br/>API keys + webhook secrets"]
    end

    EK -.->|"must be identical on<br/>every web + worker node"| WORKERS["Server 1 web / Server 2 worker+beat"]
```

The dashed red edge is the one to watch: it means **rotating `SECRET_KEY` can also strand encrypted payment credentials.**

---

## Part 5 — Four short stories (how it actually runs)

### Story 1 — A user logs in
1. Password is checked against the `scrypt` hash in the row. The password itself is never stored, anywhere.
2. Flask-Login marks the session. Session **data** lives in Redis (`SESSION_TYPE = "redis"`, [config.py:317](../../app/config.py#L316-L325)); the browser only gets a cookie holding the session ID, **signed with `SECRET_KEY`**.
3. `SESSION_COOKIE_HTTPONLY`, `SameSite=Strict`, `Secure` are set ([config.py:321-323](../../app/config.py#L321-L323)) so JavaScript can't read the cookie and it isn't sent over plain HTTP.

**If `SECRET_KEY` changes:** every cookie's signature fails → everybody signs in again. No data is lost. Annoying, not dangerous.

### Story 2 — A user forgot their password
1. `generate_reset_token(user_id)` builds `{uid, purpose:"reset", iat}` and signs it with `URLSafeTimedSerializer(SECRET_KEY, salt=SECURITY_SALT)` ([tokens.py:37-39](../../app/auth/tokens.py#L37-L43)).
2. The email link contains that token. It is **readable** (base64) but **unforgeable** — this is signing, not encryption. Never put secrets in tokens.
3. On use, we verify the signature and `max_age`, and compare `iat` against `password_reset_at` so a consumed token can't be reused.

**If `SECRET_KEY` or `SECURITY_SALT` changes:** outstanding links stop working. Users request a fresh link.

### Story 3 — Enabling MFA
1. The TOTP seed is Fernet-encrypted with `ENCRYPTION_KEY` and stored with an `enc:`-style prefix ([user.py:1127-1130](../../app/identity/models/user.py#L1127-L1130)).
2. Each login decrypts it in memory, checks the code, discards it.
3. Encryption is **fail-closed**: undecryptable data raises instead of returning ciphertext ([crypto.py:51-56](../../app/utils/crypto.py#L40-L61)).

**If `ENCRYPTION_KEY` changes without re-encryption:** every MFA seed and backup code becomes permanently unreadable, and those users are locked out with no recovery path. This is the highest-stakes key we hold.

### Story 4 — Scanning a ticket at the gate
1. On booking we build `AFCON360:<ref>:<seq>` and append `HMAC-SHA256(QR_SECRET_KEY)` truncated to 24 hex chars ([events/models.py:813-816](../../app/events/models.py#L811-L816)).
2. At the gate we recompute and `hmac.compare_digest` — constant-time, so timing tells an attacker nothing ([events/services.py:1838](../../app/events/services.py#L1832-L1838)).
3. No database round-trip needed to prove authenticity — that's why it scales to a stadium gate.

**If `QR_SECRET_KEY` changes:** every already-issued ticket fails to scan. Rotate only with a re-sign pass or a two-key verifier.

### Story 5 — Money moves through the wallet
Covered in depth in the companion document; the cryptographic part in one line: the transfer is authorised by a session signed with `SECRET_KEY` + `SECURITY_SALT`, confirmed by a scrypt-hashed transaction PIN, and the provider credentials it calls out to are Fernet-encrypted with a key that *should* be `DB_ENCRYPTION_KEY` but today falls back to a derivation of `SECRET_KEY` ([wallet/models/config.py:124-136](../../app/wallet/models/config.py#L124-L136)). Inbound provider webhooks are HMAC-verified and fail closed when the secret is missing ([wallet/api/webhooks.py:44-46](../../app/wallet/api/webhooks.py#L42-L54)).

---

## Part 6 — The confusion that gets you challenged in a review

**`SECURITY_SALT` is NOT the password salt.**

| | Where the salt comes from | Stored where | Effect if changed |
|---|---|---|---|
| **Password hashing** | Fresh `os.urandom` per hash, embedded inside the hash string | In the same DB column as the hash | None. Old hashes keep verifying. |
| **`SECURITY_SALT`** | One global value from the environment | In `.env`, never in the DB | All outstanding email/reset tokens die. |

Because each password carries its own salt inside the hash, **rotating global secrets never breaks login.** That is a deliberate, good design property — say it out loud when asked.

`SECURITY_PASSWORD_SALT` (the Flask-Security one) is unset, so it does nothing here ([config.py:425](../../app/config.py#L425)).

---

## Part 7 — Where secrets live, and how they get into the process

```mermaid
flowchart LR
    A["Process env"] --> B[".env (base defaults)"]
    B --> C{".env.{APP_ENV}<br/>local | docker | prod | testing"}
    C --> D["config.py class attributes"]
    D --> E["app.config"]
    E --> F["Runtime: sessions, Fernet, HMAC"]
    G["pgpass.conf"] -.->|"libpq resolves DB password,<br/>never env or URL"| H["PostgreSQL"]
```

Rules we follow:

1. Layered loading: `.env`, then `.env.{APP_ENV}` overrides ([app/\_\_init\_\_.py:37-48](../../app/__init__.py#L36-L49)).
2. Database passwords live **only** in `pgpass.conf`. Every DSN is deliberately passwordless: `postgresql://user@host/db`. No password in `.env`, URLs, `PGPASSWORD`, commands or logs ([AGENTS.md §9](../../AGENTS.md)).
3. Production startup refuses to boot with a missing or placeholder secret ([config.py:619-625](../../app/config.py#L619-L626)). Fail closed at boot, not at first use.
4. In dev only, a missing `ENCRYPTION_KEY` may generate an ephemeral key with a loud warning — never in a deployed environment ([security.py:108-126](../../app/utils/security.py#L105-L126)).

---

## Part 8 — Defence in depth (the layer people forget to mention)

Before any log line is formatted, a `LogRecord` factory scrubs registered secret values, credential-looking assignments, `Bearer`/`Basic` headers, URL passwords and nested secret-named fields ([log_redaction.py:180-183](../../app/utils/log_redaction.py#L180-L186), [log_redaction.py:59-87](../../app/utils/log_redaction.py#L59-L87)).

It is installed at import time ([app/\_\_init\_\_.py:25-29](../../app/__init__.py#L25-L29)) — before any application code can log — and the actual credential values are captured right after config load, held only in memory ([app/\_\_init\_\_.py:629-633](../../app/__init__.py#L629-L633)).

Encrypted JSON also registers its own plaintext on both encrypt and decrypt, so a future accidental `logger.info(credentials)` is scrubbed too ([crypto.py:31](../../app/utils/crypto.py#L25-L37)).

**State the limit honestly:** redaction is defence in depth, not a permission to log secrets. It cannot scrub shell `echo`, proxy logs, or a value already pasted into chat.

---

## Part 9 — Rotation impact ladder

If asked "what happens if you rotate your secrets?", answer with this ladder:

| Tier | Keys | Blast radius | Coordination needed |
|---|---|---|---|
| **Free** | `MFA_ENCRYPTION_KEY` | Nothing (unused) | None |
| **Low** | `DEEPSEEK_API_KEY`, `SECURITY_SALT` | In-flight AI calls; outstanding email links | Pick a quiet window |
| **Medium** | `SECRET_KEY` | All sessions drop; CSRF tokens dead; **plus the wallet fallback trap** | Announced maintenance window |
| **Medium-high** | `QR_SECRET_KEY` | Existing tickets stop scanning | Re-sign or dual-key verifier |
| **High** | `ENCRYPTION_KEY` | **Permanent data loss without a re-encryption pass** | Backup + drill + reviewed plan ([PRODUCTION_SECRET_MANAGEMENT.md:36](../operations/PRODUCTION_SECRET_MANAGEMENT.md#L36)) |

Two structural facts that make rotation harder than it looks:

- **No key versioning.** One global `Fernet`, built once ([security.py:165-173](../../app/utils/security.py#L165-L173)). No `MultiFernet`, no key ID, no old-key window ⇒ rotation is a hard cutover, and web + workers must switch simultaneously.
- **A silent plaintext fallback.** `encrypt_field()` returns the input unchanged if encryption raises ([security.py:190-193](../../app/utils/security.py#L188-L193)). A botched rotation could store driver licences unencrypted rather than failing loudly. `native_withdrawal_service.py:59-61` deliberately avoids this helper for exactly that reason.

---

## Part 10 — Known gaps (our own honest register)

Do not present the system as perfect; present it as **understood**. Say these are known, tracked, and ranked.

1. **One key set shared across all environments.** `.env`, `.env.local`, `.env.docker`, `.env.prod` were verified (by SHA-256 fingerprint, values never displayed) to carry *identical* `SECRET_KEY`/`ENCRYPTION_KEY`/salt values. No environment isolation ⇒ one leak is every leak.
2. **`DB_ENCRYPTION_KEY` unset** ⇒ payment credentials ride on `SECRET_KEY`. Nine further wallet-specific gaps are traced in [WALLET_SECURITY_ARCHITECTURE.md Part 8](WALLET_SECURITY_ARCHITECTURE.md).
3. **`MFA_ENCRYPTION_KEY` is documented but dead** — a misleading inventory entry.
4. **`encrypt_field()` fails open to plaintext.**
5. **`QR_SECRET_KEY` falls back to a literal dev secret** if the env var is missing ([events/models.py:814](../../app/events/models.py#L814)) — a forgeable-ticket risk, not just a rotation risk.
6. **`WEBHOOK_PAYLOAD_ENCRYPTION_KEY` unset** ⇒ raw webhook bodies stored plaintext by design fallback.
7. **Secrets appeared in git history** (`.env.docker`, `.env.prod`, still reachable from `main`). See the incident record; remediation order is rotate → decouple → clean.

---

## Part 11 — Say it out loud

### The 90-second answer

> "We keep three cryptographic concerns separate. **Passwords are hashed** with scrypt and a per-user salt, so they're unrecoverable and rotation of our global secrets never affects login. **Anything the outside world carries** — session cookies, email reset links, ticket QR codes — is **signed, not encrypted**, with purpose-scoped keys, so it's tamper-evident and verifiable without a database hit. **Anything we must read again later** — MFA seeds, provider credentials, payout beneficiary details — is **Fernet-encrypted at rest** with a dedicated `ENCRYPTION_KEY` that is never in code or logs.
>
> Secrets reach the process through layered environment files, validated fail-closed at boot. Database passwords are the exception by design: they live only in a libpq `pgpass` file, so no connection string anywhere carries a credential. As a last layer, a log-record factory scrubs registered secret values before formatting.
>
> Our two honest weaknesses are that the same key values are currently shared across environments, and wallet provider credentials still derive from the session key because their dedicated key was never provisioned. Both are known, ranked, and on the remediation list."

### Crib sheet — the ten questions you'll actually be asked

| Question | Answer |
|---|---|
| "How do you store passwords?" | Werkzeug `scrypt` hash, random per-hash salt, nothing reversible ([user.py:305](../../app/identity/models/user.py#L305)). |
| "Can you read a user's password?" | No, and that's the point. |
| "What if `SECRET_KEY` leaks?" | Session forgery and token forgery. Rotate ⇒ everyone re-logs in; no data loss. |
| "What if `ENCRYPTION_KEY` leaks?" | Worst case. Rotate **only** with a re-encryption plan, or data is destroyed. |
| "Why isn't the DB password in `.env`?" | Deliberate: `pgpass` only, DSN stays passwordless (AGENTS.md §9). |
| "Are secrets in logs?" | Scrubbed by a `LogRecord` factory; still never deliberately logged. |
| "Do you have key rotation?" | Not automated. Single-key Fernet, no versioning — a known gap. |
| "Is encryption the same as hashing here?" | No: encryption is reversible for at-rest data; hashing is one-way for passwords. |
| "How do you stop replay across apps?" | `SECURITY_SALT` namespaces our signed tokens. |
| "Multi-tenant / per-org keys?" | Per-organisation **authorisation**, not per-org **keys** — a single platform key set. |

---

## Part 12 — Where to look in the code

| Concern | File |
|---|---|
| Fernet key resolution + guards | [app/utils/security.py](../../app/utils/security.py) |
| Encrypted JSON envelope | [app/utils/crypto.py](../../app/utils/crypto.py) |
| Signed tokens | [app/auth/tokens.py](../../app/auth/tokens.py) |
| MFA seed / backup-code crypto | [app/identity/models/user.py](../../app/identity/models/user.py) |
| Secret inventory + production validation | [app/config.py](../../app/config.py) |
| Log redaction | [app/utils/log_redaction.py](../../app/utils/log_redaction.py) |
| QR ticket signing/verifying | [app/events/models.py](../../app/events/models.py), [app/events/services.py](../../app/events/services.py) |
| Wallet provider crypto | [app/wallet/models/config.py](../../app/wallet/models/config.py) |
| Wallet security architecture (companion doc) | [docs/architecture/WALLET_SECURITY_ARCHITECTURE.md](WALLET_SECURITY_ARCHITECTURE.md) |
| Operational infrastructure credential rotation runbook | [docs/operations/PRODUCTION_CREDENTIAL_ROTATION.md](../operations/PRODUCTION_CREDENTIAL_ROTATION.md) |
| Application secret/key rotation runbook | [docs/operations/APPLICATION_SECRET_ROTATION.md](../operations/APPLICATION_SECRET_ROTATION.md) |
| Secret-management policy | [docs/operations/PRODUCTION_SECRET_MANAGEMENT.md](../operations/PRODUCTION_SECRET_MANAGEMENT.md) |

---

## Part 13 — Scope

This document describes **how the cryptographic machinery is arranged**. It is not a node contract, not an incident report, and contains no credential values by design. Line references were verified against the working tree on the date above; if the code moves, update them rather than trusting this file.

*Related: [PRODUCTION_SECRET_MANAGEMENT.md](../operations/PRODUCTION_SECRET_MANAGEMENT.md) for policy, [PRODUCTION_CREDENTIAL_ROTATION.md](../operations/PRODUCTION_CREDENTIAL_ROTATION.md) for infrastructure credential rotation, and [APPLICATION_SECRET_ROTATION.md](../operations/APPLICATION_SECRET_ROTATION.md) for application key rotation and encrypted-store re-encryption.*
