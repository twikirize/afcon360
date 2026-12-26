# Tourism Module Contract

**Version**: 1.0  
**Branch**: `feature/tourism`  
**Status**: Design — pending implementation  
**Owner**: Graph Node — Tourism Feature  

---

## 1. Purpose & Scope

The Tourism Module enables government‑anchored group tour formation with escrow‑protected deposits. It is **not** a generic travel‑booking platform; it is a mechanism that ensures a tour only departs when:

1. **Minimum group size is met** — configured per tour type
2. **Sovereign authority confirms** — Uganda Tourism Board (UTB), wildlife authorities, or other certified bodies validate the operator and itinerary
3. **Deposits are released** — tourist money is held in platform escrow and only released to the operator after both conditions above are met

This design protects tourists from fraud and gives governments a digital enforcement layer for existing tourism laws (e.g., Uganda Tourism Act 2008, which already mandates operator performance bonds).

### 1.1 Module Boundaries

| In‑Scope | Out‑Of‑Scope |
|----------|--------------|
| Group tour formation (min‑size + authority confirm) | Individual bookings without group minimum |
| Escrow‑protected deposits via existing wallet infrastructure | Full marketplace with search/SEO/affiliates |
| Certified operator onboarding (UWA, UTB, etc.) | General accommodation booking (handled by Accommodation module) |
| Match‑linked tour scheduling (tours built around match days) | Stand‑alone “any‑day” tours |
| Government‑certified destination/province listing | Real‑time availability calendars (out of scope for V1) |

### 1.2 Core Guarantees

- **No money moves until the group is full AND the authority confirms.** If either condition fails, all deposits refund automatically.
- **Public‑ID only** — never expose internal `id` in APIs or URLs.
- **Module‑off by default** — `ENABLE_TOURISM = False` in production; flag must be explicitly switched on after legal sign‑off.
- **Audit‑full** — every state transition, deposit, and authority action is forensic‑auditable.
- **Multi‑tenant org awareness** — tours belong to certified organisations (tour_operator, hotel, tourism_board).

---

## 2. Design Decisions (Fixed for V1 — no AI negotiation)

These are **not** open questions for the agent. They are pre‑settled to unblock implementation. Any change requires a new graph node.

| Decision | Value | Rationale |
|----------|-------|-----------|
| **Pilot country** | Uganda | Lowest regulatory friction; UTB already mandates performance bonds (law exists, just needs digital enforcement). |
| **Authority** | Uganda Tourism Board (UTB) + UWA for wildlife safaris | Both have legal mandate for operator certification; UTA 2008 already requires bonds. |
| **Bond/deposit type** | Platform‑held escrow (no separate licence needed at launch) | Existing wallet escrow accounts keyed by `service_type` can be reused. No BOU payment service licence required if funds sit in a client account at a regulated commercial bank. |
| **Bond tiers** | 3 tiers (see §4): Solo guide → UGX 500,000; Small operator → UGX 2,000,000; Large agency → UGX 5,000,000 | Matches Uganda Tourism Act schedule; affordable for solo guides, meaningful for agencies. |
| **Group minimum** | 2 tourists (default), configurable per tour | Below 2 is not a “group”; operators can set higher minimums. |
| **Group deadline** | 72 hours before departure | Gives operators time to cancel low‑commitment tours; tourists get refund if deadline passes. |
| **Dispute window** | 48 hours after tour completion | Tourists can flag issues; after 48h, the tour is considered confirmed and deposits release. |
| **Authority auto‑confirm** | For operators with ≥5 years experience + UTB‑verified history | Reduces latency; new operators go through manual review. |
| **Organisation types** | `tour_operator`, `hotel`, `tourism_board` (already in the 39‑type frozen catalogue) | Reuse existing enum values; no new type creation needed. |
| **Public‑ID scheme** | UUID v4, 64‑char string, generated at user/operator onboarding | Consistent with the Dual ID System ( §12.1 ). |
| **Module flag** | `ENABLE_TOURISM` in `.env.local`; off by default | Protects production from accidental enable. |
| **Escrow integration** | Reuse `app/admin/owner/escrow_services.py` with new `service_type = "tourism"` | No new escrow system; extend existing. |
| **State machine** | Every tour goes through: `draft → pending_formation → confirmed → running → completed → refunded_or_released` | Single source of truth; transitions guarded by min‑size + authority. |

---

## 3. Organisation Types (Reuse Existing)

The following organisation types are **already in the frozen 39‑type catalogue** (Item 14 of the reliability register). Do **not** create new enum types; reference these:

| Type Name | Scope | Description |
|-----------|-------|-------------|
| `tour_operator` | global | Certified tour guide/agency operating on the platform. Must hold a performance bond at the configured tier. |
| `hotel` | global | Hotel/lodge property offering accommodation as part of a tour package. |
| `tourism_board` | global | Government tourism agency (e.g., UTB, KTB, NTB) with authority to confirm tours. |

**Usage**: Every tour is owned by a `tour_operator`. Every tour includes optional accommodation from a `hotel`. Every tour may be certified by a `tourism_board`.

---

## 4. Bond/Deposit Tiers (Fixed)

| Tier | Min. Operator Rating | Bond Amount (UGX) | Refund Condition |
|------|---------------------|-------------------|------------------|
| **Solo** | Self‑employed guide, no years‑experience requirement | 500,000 | Refunded to tourist if group not full or authority denies. |
| **Small** | ≤ 5 years experience, ≥ 10 completed tours | 2,000,000 | Partial release after tour completion if no disputes in 48h window. |
| **Large** | > 5 years experience, UTB‑verified, ≥ 50 completed tours | 5,000,000 | Full release after tour completion + 48h dispute window, or early release on authority confirmation. |

**Bond payment flow**: Operator pays the bond into a platform escrow account at launch. The bond is a **performance bond** — it is not "interest‑bearing" money belonging to the platform; it is a reserve that is forfeited if the operator fraudulently confirms a tour that later collapses. In the normal case (tour runs), the bond is returned to the operator after the dispute window.

**Implementation note**: Use the existing wallet escrow mechanism (`app/admin/owner/escrow_services.py`) with `service_type = "tourism_bond"`. The bond is booked as a debit to the operator's wallet and locked; it is released on tour completion or forfeited on verified fraud.

---

## 5. Core Models

### 5.1 Tour (authority‑anchored group tour)

| Field | Type | Default | Notes |
|-------|------|---------|-------|
| `public_id` | String(64) | UUID v4 | Dual ID system |
| `owner_user_id` | BigInteger | — | FK → User (the `tour_operator`) |
| `owner_org_type` | String(20) | `"tour_operator"` | One of the three org types |
| `name` | String(200) | — | Tour name/title |
| `description` | Text | — | Itinerary summary |
| `status` | String(20) | `"draft"` | Enum: `draft, pending_formation, confirmed, running, completed, refunded, released` |
| `min_group_size` | Integer | `2` | Configurable per tour |
| `current_group_size` | Integer | `0` | Count of tourists who have committed |
| `authority_id` | BigInteger | — | FK → User (the `tourism_board` representative who confirmed) |
| `authority_confirmed_at` | DateTime | NULL | When the board confirmed |
| `authority_confirmation_reason` | String(500) | NULL | Free‑text reason for confirmation |
| `departure_date` | DateTime | — | When the tour departs |
| `return_date` | DateTime | — | When the tour returns |
| `created_at` | DateTime | `now()` | — |
| `updated_at` | DateTime | `now()` | — |

**State machine transitions** (guarded, single direction):

```
draft
  └─ min_group_size reached + authority confirm → pending_formation
pending_formation
  └─ authority_confirmed_at set → confirmed
confirmed
  └─ departure_date passed + no disputes → running
  └─ group not full by deadline → refunded
running
  └─ tour completion + 48h dispute window → completed
  └─ verified fraud → refunded
completed
  └─ (terminal)
refunded
  └─ (terminal)
released
  └─ (terminal) — bond released to operator
```

### 5.2 Tourist Commitment (tourist committing to a tour)

| Field | Type | Default | Notes |
|-------|------|---------|-------|
| `public_id` | String(64) | UUID v4 | — |
| `user_id` | BigInteger | — | FK → User (the tourist) |
| `tour_public_id` | String(64) | — | FK → Tour (via public_id) |
| `deposit_amount` | Decimal(12,2) | — | Tour‑specific deposit (usually the bond tier for the operator) |
| `status` | String(20) | `"committed"` | Enum: `committed, refunded, forfeited` |
| `committed_at` | DateTime | `now()` | — |
| `refunded_at` | DateTime | NULL | When refund was processed |
| `refund_reason` | String(500) | NULL | Why was refunded (authority deny, operator cancel, etc.) |

**Invariant**: `deposit_amount` must be one of the three bond tiers for the tour's operator tier.

### 5.3 Tour Destination (optional — for multi‑day tours with stops)

| Field | Type | Default | Notes |
|-------|------|---------|-------|
| `public_id` | String(64) | UUID v4 | — |
| `tour_public_id` | String(64) | — | FK → Tour |
| `name` | String(200) | — | e.g., "Murchison Falls", "Kampala City Tour" |
| `day_number` | Integer | `1` | Sequential day |
| `activity_type` | String(50) | `"sightseeing"` | e.g., `game_drive`, `city_walk`, `boat_ride` |
| `location_description` | Text | — | — |
| `estimated_duration_minutes` | Integer | — | — |

### 5.4 Tour Certification (authority review record)

| Field | Type | Default | Notes |
|-------|------|---------|-------|
| `public_id` | String(64) | UUID v4 | — |
| `tour_public_id` | String(64) | — | FK → Tour |
| `certifier_user_id` | BigInteger | — | FK → User (the board certifier) |
| `certified_at` | DateTime | — | When certification happened |
| `certification_type` | String(50) | `"initial"` | `initial`, `renewal`, `post_incident` |
| `conditions` | Text | NULL | Any conditions attached (e.g., "add safety guide") |
| `valid_from` | DateTime | — | Start of validity period |
| `valid_until` | DateTime | — | End of validity period (usually 12 months) |

---

## 6. Permissions & Roles

### 6.1 New Permissions (add to `app/auth/roles.py` ROLE_PERMISSIONS map)

Add these entries under the existing ROLE_PERMISSIONS dict (after ROLE_USER: []):

```python
ROLE_TOUR_OPERATOR: [
    "tour.create",
    "tour.read_own",
    "tour.update_own",
    "tour.delete_own",
    "tour.commit_deposit",
    "tour.authority_submit",
    "tour.escrow_view",
],
ROLE_TOURIST: [
    "tourist.browse",
    "tourist.commit_deposit",
    "tourist.view_own_commitments",
],
ROLE_TOURISM_BOARD: [
    "tourism_board.view_all",
    "tourism_board.confirm_tour",
    "tourism_board.refund_deposit",
    "tourism_board.revoke_certification",
],
```

### 6.2 Role Assignment (seed_roles.py)

Add role seeds for `tour_operator`, `tourist`, and `tourism_board` global roles. These map to the organisation types above.

**Important**: Do NOT create new PostgreSQL ENUM types. The three global roles are persisted via `UserRole` → `Role` (standard mechanism), not as PostgreSQL enum columns.

### 6.3 Permission Checks (app/auth/helpers.py, app/auth/policy.py)

All permission checks go through the existing `has_global_permission()` / `can()` pattern. No new helper functions are needed beyond what already exists; just add the permission strings to the ROLE_PERMISSIONS map.

---

## 7. Escrow / Deposit Flow (Use Existing Wallet Infrastructure)

The tourism module does **not** create a new escrow system. It reuses the existing wallet escrow accounts keyed by `service_type`.

### 7.1 Flow Diagram

```
Tourist commits deposit → Wallet debit (service_type="tourism_deposit", amount=tier)
  │
  ├─► If min_group_size NOT reached by deadline → Auto‑refund → Wallet credit
  │
  ├─► If authority confirms → Tour status: confirmed
  │
  └─► After tour + 48h dispute window → Auto‑release → Wallet credit to operator
```

### 7.2 Wallet Service Type Strings (add to app/wallet/services/)

```python
# In app/wallet/services/wallet_service.py or a new tourism escrow module
TOURISM_DEPOSIT = "tourism_deposit"
TOURISM_BOND = "tourism_bond"
```

These are **just keys**; the actual escrow logic lives in `app/admin/owner/escrow_services.py` and is shared across modules.

### 7.3 Escrow States (in existing escrow service)

The existing escrow service already has states; tourism uses:

- `deposited` — tourist's money is locked
- `refunded` — money returned to tourist (failed group or authority deny)
- `released` — money released to operator (tour completed, no disputes)

No new states are needed; just new `service_type` values.

---

## 8. API Endpoints (Stubs — to be wired by agent)

All endpoints use `public_id` for tour identification, never internal `id`.

| Method | Path | Endpoint Name | Auth Required | Description |
|--------|------|---------------|---------------|-------------|
| `POST` | `/tourism/tours/` | `tourism.tour_create` | `tour_operator` | Create a tour in `draft` status |
| `GET` | `/tourism/tours/` | `tourism.tour_list` | `tourist` | List tours visible to tourists (filtered by status) |
| `POST` | `/tourism/tours/{public_id}/commit` | `tourism.tour_commit_deposit` | `tourist` | Commit deposit; checks min‑group logic |
| `GET` | `/tourism/tours/{public_id}` | `tourism.tour_detail` | `tourist` | Tour detail page |
| `POST` | `/tourism/tours/{public_id}/authority_confirm` | `tourism.tour_authority_confirm` | `tourism_board` | Authority confirms tour |
| `POST` | `/tourism/tours/{public_id}/authority_refund` | `tourism.tour_authority_refund` | `tourism_board` | Authority denies; refund all deposits |
| `POST` | `/tourism/tours/{public_id}/complete` | `tourism.tour_complete` | `tour_operator` | Mark tour completed; starts 48h dispute window |
| `GET` | `/tourism/tours/{public_id}/escrow` | `tourism.escrow_status` | `tour_operator, tourism_board` | View escrow state |

All responses include `public_id` fields; never raw `id`.

---

## 9. Migration Strategy

**Do not use `db.create_all()`**. All new tables and columns must come from an Alembic migration generated from model changes.

### 7.1 Migration Order

1. **Create `tours` table** — core tour model + state machine columns
2. **Create `tourist_commitments` table** — many‑to‑one to `users` and `tours`
3. **Create `tour_destinations` table** — optional, one‑to‑many to `tours`
4. **Create `tour_certifications` table** — one‑to‑one to `tours`
5. **Add `tourism.*` permissions to `RolePermission` table** — data‑only seed, no migration needed if using RolePermission inserts via seed script
6. **Add `tour_operator`, `tourist`, `tourism_board` global roles to `Role` table** — seeded via `flask seed-roles`

### 7.2 Hand‑Written Migration (for V1 baseline)

Since this is a **one‑time baseline replacement** (not an ordinary incremental change), a hand‑written migration may be used **only** within the narrow exception defined in §20.3.1. The migration must:

- Be deterministic and reproducible from an empty PostgreSQL database
- Not import current application models or call `metadata.create_all()`
- Execute frozen DDL through `bind.exec_driver_sql()`
- Be version‑controlled and independently reviewable

**Do not** manually patch this migration later to "make tests pass." If autogeneration misses something, fix the model source and regenerate.

**The migration header must describe**: captured core schema, H2′ extension, and explicitly state that the baseline is frozen DDL, not runtime-model-derived.

---

## 10. Things That Must Make the Agent Stop & Ask

| Trigger | Required Human Decision |
|---------|------------------------|
| **Bond amount** — Is UGX 500K/2M/5M correct, or should it be local currency? | Legal + finance review |
| **Authority** — Which government body? UTB only? Or also wildlife authorities for safari tours? | Ministry/parliament decision |
| **Bond licence** — Does holding operator funds in escrow require a BOU payment service licence, or is a client account at a regulated bank sufficient? | Legal compliance |
| **Minimum group size** — Should solo‑guide tours allow 1 tourist (flexible) or require ≥2 (strict group)? | Product trade-off |
| **Dispute window** — 48h is arbitrary; should it be 72h, 7d, or variable per tour type? | Risk assessment |
| **Escrow bank** — Which commercial bank will hold the client accounts? | Banking partnership |
| **Organisation type creation** — Should `tour_operator`, `hotel`, `tourism_board` be the only types, or should we add `travel_agent`, `car_rental`? | Roadmap decision |

**Rule**: When any of the above is encountered, the agent must **STOP** and return `STATUS: NEEDS_DECISION` with the specific question. Do not guess or invent values.

---

## 11. Repo Audit Findings (from this session)

| Finding | Status | Fix Required |
|---------|--------|------------|
| `fan` vs `user` role mismatch in `app/tourism/routes.py:39` | ✅ Fixed | Changed `@require_role('fan', 'admin', 'owner')` → `@require_role('user', 'admin', 'owner')` |
| Tourism module flag `ENABLE_TOURISM` off by default | ✅ In place | No code change needed; config gate |
| `TourismListing` model referenced in routes but `app/tourism/models.py` does not exist | ❌ Missing | Must create `app/tourism/models.py` (see §5 models) |
| Two tourism flags: `ENABLE_TOURISM` + `TOURISM_ENABLED` + config.py role list | ⚠️ Reconcile | Unify to single `ENABLE_TOURISM` flag |
| Registration assigns `user` role but seeds use `fan` | ❌ Broken | Fix `register_user` or fix seeds — standardise on `user` |
| Escrow already exists; tourism only needs new `service_type` key | ✅ Reuse | No new escrow code |
| Organisation types `tour_operator`, `hotel`, `tourism_board` already in 39‑type catalogue | ✅ Reuse | Do not create new enums |

---

## 11. Architectural Corrections (Essential)

The following five decisions are **non‑negotiable** foundations. Changing any of them requires a new graph node and explicit owner authorization.

| Issue | Recommended Direction | Rationale |
|-------|----------------------|-----------|
| **Tourist identity** | Preserve existing `User`; use `tourist`/`fan` as **personas**, not separate security roles | The Dual ID System (`id` vs `public_id`) already distinguishes internal vs external exposure. Creating a second user type fractures the identity model and breaks RBAC. "Tourist" and "Fan" are product personas checked at the presentation layer, not database roles. |
| **Hotels** | Extend existing `Accommodation` module; do **not** duplicate inventory or create a second accommodation system | All room inventory, availability, reservations and accommodation payments remain under the Accommodation module. Tourism should only add Tourist‑Hotel badges, package‑inclusion flags and destination‑association — never property tables, duplicate pricing or separate booking flows. |
| **Tourism payments** | Wallet owns all financial movement; Tourism owns the **booking lifecycle** only | Wallet debits/credits, reconciliation, idempotency and audit are exclusively Wallet’s domain. Tourism merely specifies `service_type` keys (`tourism_deposit`, `tourism_bond`) and triggers Wallet operations through its service interfaces. Tourism never directly manipulates Wallet balances. |
| **Group formation** | Activate at the **minimum** group size; maximum capacity is a soft cap, not an activation gate | The core trust rule is: “the tour departs when the minimum commits.” Maximum capacity prevents overselling but does not control activation. A tour with 2/10 participants can already depart if the minimum is 2. Linking activation to maximum would unnecessarily delay tours and reduce operator incentives. |
| **Authority approval** | Authority jurisdiction and statutory requirements **cannot be bypassed** by automatic platform approval | No AI/automation may issue a confirmation that replaces the authority’s statutory sign‑off. The platform may only *verify* that required documents/permits are on file; the final decision always rests with the institutional authority. Automatic “approved” flags are prohibited until legal sign‑off explicitly permits them. |

### Additional Distinction (Critical)

**Operator certification, tour‑listing approval and departure confirmation are three separate decisions** and must not be collapsed into one generic “verified” status.

| Decision | Scope | Independence |
|----------|-------|--------------|
| **Operator certification** | Operator organisation is verified, licensed and bonded. One‑time process; persists across tours. | Governed by authority rules; persists for the operator’s lifetime on platform. |
| **Tour‑listing approval** | Each tour departure is reviewed for permits, destination legitimacy and operator validity. per‑departure. | The listing may be approved even if the operator is already certified; new operators can have individual listings approved. |
| **Departure confirmation** | Final go‑ahead after minimum group is reached + authority confirms. Single departure, one‑off decision. | Even a fully‑certified operator with an approved listing still needs departure confirmation before escrow releases. |

**Why this matters**: collapsing these into a single “verified” status loses the audit trail and legal defensibility. If a tour fails, regulators or courts need to trace: Was the operator certified at creation? Was the listing approved? Was departure confirmed? Each “no” has different liability implications.

**Implementation**: Three independent state‑machine columns (or a single status String with explicit transition logic) must track each decision separately. No route may shortcut any of the three.

---

## 12. Code Conventions (Must Follow)

- **Public IDs only**: All API responses, URLs, and template variables use `public_id` (UUID string). Never serialize `id`.
- **SQLAlchemy 2.0 + Flask-Migrate**: All model changes → `flask db migrate` → inspect → `flask db upgrade`. Never manual DDL in code.
- **`DateTime(timezone=True)`**: All timestamp columns must be timezone‑aware. No naive `DateTime` columns.
- **No new PostgreSQL ENUM types**: Use string columns + check constraints or reuse existing enums. PostgreSQL enums are managed separately and must not be introduced without explicit §48 authorization.
- **Module flag**: `ENABLE_TOURISM` must guard ALL tourism code paths. Routes must `@module_required('tourism')` (or equivalent) and the flag must be `False` in production until legal sign‑off.
- **State machines as column + choices**: Do not use separate `state_machine` tables unless necessary; a `status` String column with explicit transition logic is sufficient for V1.

---

## 13. Next Steps (Agent Brief)

Commit this contract to `docs/tourism/tourism_module_contract.md` on the `feature/tourism` branch. Then the agent will:

**Phase 0**: Fix role mismatch, unify tourism flag, add missing models, add permissions, write hand‑written migration.

**Phase 1**: Implement `app/tourism/models.py` with all tour‑related SQLAlchemy models (Tour, TouristCommitment, TourDestination, TourCertification). Add status enum values and transition logic. Add the three bond-tier constants. Wire escrow service_type keys.

**Phase 2**: Add API endpoint stubs, add seed data for roles/org types, write unit‑state‑machine tests.

**Phase 3**: Full integration test — create tour, commit deposit, simulate group‑size deadline, authority confirm, tour completion, dispute window, refund/release.

After each phase, the agent posts a Phase Report; the human reviews and says "go" for the next phase.

---