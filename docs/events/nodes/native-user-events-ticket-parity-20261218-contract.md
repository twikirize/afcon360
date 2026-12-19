# Native User Events & Ticket Parity — Contract

**Node:** `native-user-events-ticket-parity-20261218`  
**Owning domain:** Events  
**Target:** React Native Pamoja User app — attendee-facing Events and Tickets  
**Planning revision:** 19 December 2026  
**Human adoption:** Reviewed and adopted by the product owner on 19 December 2026  
**Status:** Planning — blocked pending required prerequisites

---

## 1. Guarantee

An authenticated Pamoja User must be able to discover published events, inspect event and ticket details, register for eligible tickets, review their registrations, and securely access a valid ticket for entry.

The native attendee journey must provide reliable event and ticket information without:

- Charging a user twice for one purchase intent.
- Showing a paid ticket as confirmed before payment is confirmed.
- Exposing QR credentials for unpaid, pending, cancelled, expired, or otherwise invalid registrations.
- Relying on client-supplied user IDs or payment state for authorization.
- Presenting a successful payment as a successful ticket registration when the registration has not been verified.

The Events backend remains authoritative for ticket availability, price, payment state, registration state, cancellation eligibility, and access-pass validity.

The scope is limited to the authenticated Pamoja User attending an event. It does not include event organizers, hosts, staff, partners, or administrators.

**Existing ticket-history behavior is a guarantee to preserve:** the ticket-history panel is already rendered in both the Dashboard Events view and the regular Events service view. It must not be removed or misclassified as a missing feature.

## 2. Current Behavior

The following findings were established by inspecting the native User app and the Events backend/PWA implementation.

### 2.1 Event discovery and details

- Native Events is exposed through `mobile/apps/user/app/(workspace)/events.tsx` and `mobile/apps/user/app/(service)/events.tsx`.
- The native list screen currently requests a limited first page of events and exposes event-name/query and city search.
- `MobileEventClient.listEvents` supports query, city, country, category, limit, and offset. The native screen does not yet expose or use the full supported filter and pagination capability.
- The backend Events listing supports additional filters and pagination metadata, including `has_more`.
- Native event summaries do not currently carry the complete presentation data available in the PWA, including event imagery and explicit event-timezone information.
- Native detail already shows core event information and ticket availability, but full guest-facing parity remains incomplete.

### 2.2 Ticket history and attendee dashboard

- The workspace Events route renders the shared Events screen in dashboard mode.
- The service Events screen renders the ticket-history panel in both dashboard and regular service modes.
- Therefore, ticket history is already present in both views. Preserve this behavior and add regression coverage for both entry points.
- `MyEventsOverview` combines attendee-facing information with other sections, including Host Your Own Event and Wallet Agent/partner promotions. Those provider and promotional sections are not part of this attendee Events node.
- Upcoming reminders and recent activity must not be represented as verified push-notification delivery unless the actual scheduler/producer and delivery path have been traced and tested.

### 2.3 Registration and guest coverage

- The native free-registration route currently supports registration by the authenticated user.
- The PWA supports attendee registration patterns that include registration for other attendees and group bookings.
- The Events payment service already contains group-attendee and group-booking behavior, but the current native API flow does not expose equivalent attendee/group registration capability.
- The native API must derive the booking owner from the authenticated bearer session. A client-supplied user or payer ID must never establish ownership.

### 2.4 Paid checkout — critical security and correctness gap

The current native paid-checkout implementation is not safe to treat as production-ready.

Findings:

1. `TicketPurchase.tsx` loads payment options from `/api/mobile/v1/transport/payment-methods/options`. This is a Transport endpoint being used by Events. Events requires an Events-owned payment-readiness contract aligned with the canonical Events payment policy.
2. The screen collects a Transaction PIN, but the purchase request does not pass that PIN to `eventClient.purchaseTicket`.
3. The mobile purchase route does not parse or validate a PIN.
4. `EventPaymentService.process_ticket_purchase` does not accept a PIN parameter, and its Wallet withdrawal path does not perform PIN validation as part of this Events purchase call.
5. `NativeEventService.register_free_ticket` explicitly rejects paid tickets because paid native checkout is gated pending an approved PIN-authorized settlement contract.
6. The separate mobile paid-purchase route bypasses that guard by directly invoking `EventPaymentService.process_ticket_purchase`.
7. The native client models pending and completed purchase responses, but the current mobile purchase route returns a registration response or an error. A verified native pending-payment status contract was not found.
8. The native UI polls the general registration list for a matching reference as a proxy for payment completion. Registration-list polling is not an acceptable substitute for an authoritative purchase-status endpoint.
9. A new timestamp-based idempotency key is generated for each purchase attempt. An ambiguous network retry can therefore be treated as a new purchase intent.
10. Following a successful paid purchase, the parent callback can re-enter the registration flow. Since the ticket is paid, that flow can reopen the purchase screen instead of leaving the user in a confirmed-ticket state.

**Required safety position:** native paid checkout must remain unavailable until the separate backend prerequisite has closed these gaps and passed its security and settlement tests. The native UI must not imply that collecting a PIN locally authorizes a payment.

### 2.5 Mobile Money reconciliation

The inspected Events payment path can use Mobile Money to deposit funds into the user's Wallet before the Events payment service attempts the Wallet debit.

If the subsequent Events debit or registration step fails, the deposit may remain in the user's Wallet. The native experience must distinguish:

- Mobile Money collection/deposit success.
- Events ticket payment success.
- Ticket registration success.
- Any pending or failed reconciliation.

A Mobile Money deposit into Wallet is not, by itself, a confirmed ticket purchase. The client must not tell the user that a ticket has been purchased unless the backend confirms the registration and settlement outcome.

### 2.6 QR/access-pass handling

- The native registration serializer currently includes QR data in registration serialization.
- Registration-list responses therefore expose QR data before the native screen has independently established that the ticket is valid for entry.
- The native ticket-history UI offers a Show QR action without a sufficiently strict server-confirmed access-pass check.
- The offline repository deliberately strips QR data before persistence and presents offline information as not live-verified. Preserve this security behavior.

QR credentials must become an on-demand, server-authorized access-pass response. General registration history must not be a source of reusable QR credentials.

### 2.7 Cancellation and refunds

- The PWA has an attendee registration-cancellation route.
- An equivalent authenticated native cancellation contract has not been verified.
- Cancellation and refund must be treated as distinct states. Existing cancellation behavior must not be described as a guaranteed paid refund.
- The native app must show the backend's actual cancellation eligibility and refund outcome rather than infer either from a successful cancellation request.

---

## 3. Scope-In

The node covers the following attendee journeys.

### 3.1 Event discovery

- Browse published and eligible events.
- Search using supported query, city, country, and category filters.
- Use backend pagination metadata rather than silently treating the first page as the complete event catalogue.
- Display available event images and event-local date/time information where supplied by the backend.
- Open an event detail view and inspect available ticket types, prices, currencies, registration state, and availability.

### 3.2 Attendee registration

- Register the authenticated user for eligible free tickets.
- Support third-party and group attendee registration where the approved Events backend contract provides it.
- Keep payer/booking ownership tied to the authenticated user.
- Show the registration result only after the backend confirms it.
- Maintain clear separation between free registration and paid purchase.

### 3.3 Ticket history

- Preserve the ticket-history panel in both Dashboard and regular Events entry points.
- Show upcoming and past registrations with server-derived status.
- Refresh registration history without creating another purchase or registration.
- Handle empty, loading, stale, and error states clearly.
- Keep the existing attendee-focused dashboard content separate from organizer and partner features.

### 3.4 Paid ticket readiness and purchase

This portion is gated by the separate backend prerequisite in Section 5.

Once the prerequisite is complete and approved, the native app may:

- Load Events-owned payment-method readiness for the selected event and ticket amount.
- Collect the required payment information securely.
- Submit the server-authorized purchase intent.
- Display completed, pending, failed, or reconciliation-required outcomes based on backend responses.
- Retrieve the confirmed registration without re-entering the purchase flow.

Until that prerequisite is proven, paid native checkout must be disabled or clearly reported as unavailable. It must not invoke the current unguarded paid-purchase path.

### 3.5 QR access pass

- Retrieve a QR/access pass on demand for an eligible registration.
- Show it only after a server-side owner and ticket-validity check.
- Remove or hide the access pass when the server reports that the ticket is no longer valid.
- Never persist QR credentials in the offline repository or ordinary cached registration history.

### 3.6 Cancellation and refund status

- Provide attendee cancellation only where the backend confirms the registration is eligible.
- Display the actual cancellation and refund outcome separately.
- Explain when a refund is not applicable, pending, failed, or requires support.
- Ensure a cancelled or invalidated ticket cannot continue to produce a valid entry pass.

### 3.7 Offline and account transitions

- Preserve non-sensitive event and registration information where existing offline policy permits.
- Clearly label stale or offline data.
- Never show cached QR credentials as valid.
- Clear or fence private account-specific event and ticket data when the authenticated account changes.

---

## 4. Scope-Out

The following work is explicitly excluded:

- Event creation, event publishing, event editing, event hosting, organizer dashboards, organizer settlements, staff operations, door-scanning administration, moderation, or platform administration.
- Host Your Own Event, Wallet Agent, partner acquisition, or other provider/promotion journeys.
- Driver, transport-provider, accommodation-provider, or other partner workflows.
- A general Wallet redesign or changes to Wallet business rules.
- Changes under `app/wallet/**` in this node. If the required PIN authorization cannot be safely delivered using an existing canonical Wallet capability, stop and obtain a separate human-approved Wallet-owned contract.
- KYC or identity-policy changes.
- Database migrations, production configuration changes, production data mutations, deployment, APK publication, or OTA publication.
- A new notification scheduler or push-delivery system. Reminder delivery may only be claimed after its producer, scheduler, and delivery path are independently verified and authorized.
- Unrelated navigation, authentication, shared application-shell, or other module changes.

Backend Events changes needed to unblock native attendee behavior must be implemented in a separate backend PR targeting `main`, not mixed into the native User feature PR.

---

## 5. Interface Contract

### 5.1 Authentication and ownership

- All native attendee operations require the authenticated User bearer context.
- The server derives the acting user and booking owner from that context.
- The client must not authorize an operation by sending a user ID, Wallet account ID, or organization ID.
- Event and ticket identifiers/tokens must be validated by the backend, including event visibility, ticket ownership/selection, price, availability, and eligibility.

### 5.2 Event catalogue and details

The native client must use the Events API as the source of truth for:

- Published-event eligibility.
- Event and ticket availability.
- Event query and filter results.
- Pagination and continuation state.
- Ticket price and currency.
- Event dates, local timezone, venue, and other supplied detail fields.

The client must not invent availability, perform its own ticket-capacity calculation, or infer event-local time from the device timezone.

### 5.3 Free registration

The backend must:

- Accept only valid server-issued event/ticket selection tokens.
- Confirm that the event is eligible for registration.
- Confirm that the selected ticket is genuinely free and available.
- Enforce capacity and duplicate-registration rules.
- Enforce the authenticated booking owner.
- Support approved third-party/group attendee registration without trusting client-supplied ownership.
- Return a confirmed registration only after the registration transaction has succeeded.

A paid ticket must never be accepted through the free-registration route.

### 5.4 Payment-method readiness

The current Transport payment-options endpoint must not be used for Events.

A separate authenticated Events-owned payment-readiness interface must apply the canonical Events payment policy and return method readiness for the relevant event, ticket, amount, and currency.

The response must be authoritative. A client Wallet balance display, selected account, or local payment-method selection does not prove that a payment is ready or authorized.

### 5.5 Paid checkout prerequisite — fail closed

Before paid native checkout can be enabled, the separate backend PR must establish and prove all of the following:

1. The native paid route enforces the Events paid-checkout authorization gate rather than bypassing `NativeEventService`.
2. The backend validates the transaction PIN through an approved canonical Wallet authorization capability. PIN validation must never be client-only.
3. The backend does not log, persist, or expose the PIN.
4. Payment-method readiness is supplied by Events, not borrowed from Transport.
5. Ticket price, currency, quantity, and final amount are calculated or verified by the backend.
6. Payment settlement and ticket creation have a defined transactional and compensation policy.
7. A payment is not represented as a confirmed ticket until settlement and registration are verified.
8. A provider-pending payment has an authoritative, owner-scoped status/reconciliation interface.
9. A failed or ambiguous request can be retried with the same purchase-intent idempotency key without charging twice.
10. Reuse of the same key for a different ticket selection or materially different purchase payload is rejected.
11. Concurrent duplicate requests are covered by persistence-level or equivalent proven concurrency protection, not only a preliminary application query.
12. Mobile Money deposit success and Events purchase success remain distinct states. A failed Events debit after a successful Wallet deposit must produce a truthful, reconciled outcome and must not be described as a ticket purchase.
13. Failure compensation, including refunds or Wallet credits, is recorded and surfaced with an authoritative result.

If this requires changing `app/wallet/**`, the node must stop until a separate Wallet-owned contract explicitly authorizes that work. Do not bypass the restriction.

Until all applicable conditions pass, the mobile paid-purchase endpoint must fail closed for native use and the app must communicate that paid checkout is unavailable.

### 5.6 Idempotency and purchase status

- Generate one idempotency key per confirmed purchase intent, not one per network attempt.
- Reuse the same key for retries of that intent.
- Bind the key to the authenticated owner and the purchase payload.
- Reject conflicting reuse.
- Return an explicit and typed purchase outcome: completed, pending, failed, or reconciliation-required, as appropriate.
- Provide an owner-scoped purchase-status lookup for pending or ambiguous provider outcomes.
- Do not use general registration-list polling as the payment-status API.
- A completed purchase must transition the UI to the confirmed registration state without reopening checkout or submitting another registration request.

### 5.7 Registration history and access passes

- General registration-list and registration-detail responses must not expose reusable QR credentials.
- Provide a separate owner-scoped, on-demand access-pass interface.
- The backend must check that the registration belongs to the authenticated user and that the ticket is currently valid for access.
- The access-pass response must be unavailable for unpaid, pending, cancelled, expired, void, or otherwise invalid registrations.
- The response must not expose another user's registration or QR credential.
- QR data must not be written to offline storage, general caches, analytics, logs, or ordinary registration history.

### 5.8 Cancellation and refund

A native cancellation interface must use backend-derived eligibility and status.

The response must distinguish cancellation from refund and expose the actual refund state where applicable. The client must not promise a refund merely because cancellation succeeded.

### 5.9 Offline behavior

- Preserve the existing removal of QR credentials from offline registration data.
- Show an explicit not-live-verified state when the client cannot confirm current registration or ticket validity.
- Do not permit an offline QR display or offline assumption of payment completion.
- Do not silently replace a server error with a successful local registration state.

---

## 6. Proof of Done

The node cannot pass on type-checking alone. Evidence must cover backend behavior, native behavior, security, and the actual attendee journey.

### 6.1 Separate backend prerequisite

Before native paid checkout work begins, a separate backend PR against `main` must prove:

- The paid native path is gated until approved PIN authorization and settlement are enforced.
- Missing, invalid, or incorrect PIN authorization is rejected server-side.
- Valid authorization is accepted only through the approved canonical capability.
- The Transport payment-method endpoint is no longer the Events dependency.
- Payment readiness reflects the Events payment policy.
- Repeated and concurrent requests with the same purchase key do not create duplicate charges or registrations.
- Conflicting idempotency-key reuse is rejected.
- Pending provider outcomes can be queried by the authenticated owner.
- Mobile Money deposit and Events settlement failures are correctly reconciled and reported.
- Ticket creation and payment state cannot diverge into a false confirmed state.
- Registration-list responses do not expose QR credentials.
- The on-demand access-pass interface rejects invalid, unpaid, pending, cancelled, expired, or foreign registrations.
- Cancellation and refund outcomes are accurately represented.

Run the targeted Events mobile API tests, including the existing `tests/auth/test_mobile_events_api.py` suite, and the impacted Events payment-service tests. Record the exact commands and exit codes in the evidence file. Add focused tests where coverage is missing.

### 6.2 Native automated verification

Required native proof includes:

- `pnpm user:typecheck`
- Focused automated regression coverage for the Events list, event detail, ticket selection, free registration, paid-checkout gating, ticket history, account transitions, and access-pass visibility.
- Tests proving that a successful paid purchase does not reopen checkout or submit a second registration.
- Tests proving that an ambiguous retry reuses its original purchase key.
- Tests proving that offline registration data contains no QR credential.
- Tests for both Dashboard and regular Events routes to prevent ticket-history regression.

Record each command, exit code, and test outcome in the evidence file. A failed assertion must be traced to the test or implementation before making a correction; do not weaken an accurate test simply to make CI green.

### 6.3 Attendee journey verification

Using an authenticated User test account and an isolated test environment:

1. Open Events from Dashboard.
2. Confirm ticket history is visible.
3. Open Events through its regular service route and confirm ticket history is also visible.
4. Search and filter events using supported backend filters.
5. Navigate beyond the first event page.
6. Open an event and inspect its detail and ticket availability.
7. Complete an eligible free registration.
8. Verify that paid checkout remains unavailable until the backend prerequisite is proven.
9. After that prerequisite is approved and merged, verify the paid flow using controlled test payment cases, including pending and failed outcomes.
10. Open the confirmed registration and retrieve its QR/access pass on demand.
11. Verify that an invalid or cancelled registration cannot produce a valid access pass.
12. Verify that account changes and offline mode do not expose another account's tickets or a stale QR credential.

Use the existing development browser/device and test infrastructure. Do not create an APK build, publish an OTA update, install/uninstall the app, or change device settings solely to obtain evidence without the required approval.

### 6.4 CI and acceptance evidence

- All relevant native User CI checks must pass.
- The separate backend PR must pass its relevant CI checks before it is considered a satisfied prerequisite.
- The native PR must target `feat/native-user-app-integration-20261108`.
- Evidence must identify any test that was not run and explain why.
- No claim of full PWA parity is permitted while a scoped attendee journey remains unverified.

---

## 7. Rollback

- Revert the native feature PR through a normal PR if the implementation causes regressions.
- Keep backend changes isolated in their separately reviewed backend PR.
- Do not use a native rollback to reverse completed ticket sales, Wallet transactions, provider collections, refunds, or event registrations.
- Any financial compensation or correction must use the approved Events/Wallet transaction and audit mechanisms.
- Do not delete or rewrite financial or registration history to make rollback appear clean.
- No migration is authorized by this contract. If a migration is found to be necessary, stop and obtain explicit human approval before proceeding.

---

## 8. Constraints

1. Follow the repository workflow: UNDERSTAND → MAP → TRACE → PROVE → MINIMAL CHANGE → VERIFY → GATE → RECORD → NEXT.
2. The human must author, adopt, and commit this contract before implementation begins.
3. The human updates the Events node register. The agent must not update it.
4. Native work must use the authorized feature branch: `feat/native-user-events-ticket-parity-20261218`.
5. The native PR target is: `feat/native-user-app-integration-20261108`.
6. Backend prerequisites must use a separate backend branch and PR targeting `main`.
7. Do not mix Events work with shared navigation, root layout, authentication, Accommodation, Transport, or Wallet redesign work.
8. Do not modify `app/wallet/**`, KYC, shared test fixtures, or `app/models/base.py` within this node.
9. Do not generate or run migrations, alter production data/configuration, deploy, publish APKs/OTAs, or merge PRs without the required human approval.
10. Preserve existing ticket-history visibility in both Dashboard and regular Events views.
11. Keep organizer, host, partner, staff, and administrative workflows out of the authenticated User attendee experience.
12. Do not weaken tests that correctly identify a product or security defect. Establish whether a failure is in the test or implementation before correcting it.
13. Use the backend as the authority for ticket price, capacity, payment, registration, cancellation, refunds, and access-pass validity.

---

## 9. Acceptance Criteria

The node is eligible for PASS only when all applicable criteria below are proven:

- [ ] The native Events screen supports the approved attendee discovery, filtering, pagination, and event-detail journeys.
- [ ] Event times and dates are displayed according to explicit backend event-timezone information; the client does not invent the timezone.
- [ ] Ticket history remains available from both Dashboard Events and regular Events.
- [ ] Free registration is server-authorized, capacity-safe, owner-scoped, and confirmed only after successful registration.
- [ ] Approved third-party and group attendee registration is supported without trusting client-supplied ownership.
- [ ] Paid checkout remains disabled until the separate backend prerequisite is merged and proven.
- [ ] Paid checkout uses Events-owned payment readiness and server-side transaction PIN authorization.
- [ ] A missing or invalid PIN cannot result in a paid ticket.
- [ ] Payment completion, provider-pending status, failure, reconciliation, and ticket registration are represented as distinct states.
- [ ] Mobile Money collection/deposit success is never falsely represented as ticket-purchase success.
- [ ] Retrying a purchase intent cannot create a duplicate charge or registration.
- [ ] A completed paid purchase does not reopen checkout or create a second registration.
- [ ] General registration history does not return QR credentials.
- [ ] A valid access pass is retrieved on demand after server-side owner and ticket-validity checks.
- [ ] Offline storage contains no QR credentials, and offline/stale status is clearly presented.
- [ ] Cancellation eligibility and refund outcome are taken from the backend and are never inferred by the client.
- [ ] Organizer, host, partner, Wallet Agent, staff, and administrative journeys have not entered the attendee scope.
- [ ] Relevant backend tests, native automated tests, CI checks, and attendee journey verification pass with recorded evidence.
- [ ] No out-of-scope Wallet, KYC, migration, production, deployment, APK, or OTA change is included.
- [ ] The human updates the register and confirms the gate before the node proceeds to implementation.

**Blocking rule:** if the separate paid-checkout security and settlement prerequisite is not satisfied, the paid native purchase portion remains blocked. This does not permit the node to claim full paid-ticket parity.
