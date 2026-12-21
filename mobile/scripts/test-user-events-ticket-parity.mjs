import { readFileSync } from "node:fs";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const screen = read("../apps/user/app/(service)/events.tsx");
const workspaceRoute = read("../apps/user/app/(workspace)/events.tsx");
const serviceRoute = read("../apps/user/app/(service)/events.tsx");
const walletCheckout = read("../apps/user/src/components/wallet/MarketplaceInvoiceCheckout.tsx");
const walletClient = read("../packages/core/src/wallet/wallet-client.ts");
const client = read("../packages/core/src/events/event-client.ts");
const offline = read("../apps/user/src/offline/repositories.ts");
const openEventStart = screen.indexOf("const openEvent = async");
const openEventEnd = screen.indexOf("const loadMoreEvents", openEventStart);
const openEventBody = screen.slice(openEventStart, openEventEnd);

const checks = [
  ["Dashboard Events uses the shared attendee Events screen",
    workspaceRoute.includes("<EventsScreen dashboardMode />")],
  ["Regular Events route remains the same attendee screen",
    serviceRoute.includes("export default function Events")],
  ["Ticket history is preserved in Dashboard and regular Events",
    screen.includes("{dashboardMode ? ticketHistoryPanel : null}") &&
      screen.includes("{!dashboardMode ? ticketHistoryPanel : null}")],
  ["Event discovery sends city, country and category filters with pagination",
    screen.includes("city: destination.trim()") &&
      screen.includes("country: countryFilter.trim()") &&
      screen.includes("category: categoryFilter.trim()") &&
      screen.includes("limit: 30") &&
      screen.includes("offset,")],
  ["Event discovery follows server has_more pagination",
    screen.includes("Boolean(result.has_more)") &&
      screen.includes("Load more events") &&
      screen.includes("events.length")],
  ["Ticket history can filter by server-derived upcoming and past event phase",
    screen.includes('"all" | "upcoming" | "past"') &&
      screen.includes('ticket.event_phase === "upcoming"') &&
      screen.includes('ticket.event_phase === "past"') &&
      screen.includes("All tickets")],
  ["Public event images and venue timezone are displayed when supplied",
    screen.includes("event.image_url") &&
      screen.includes("selectedEvent.image_url") &&
      screen.includes("event.timezone_name") &&
      screen.includes("selectedEvent.timezone_name")],
  ["Ticket history displays the Events backend's venue-local timeline phase",
    client.includes('"upcoming" | "in_progress" | "past"') &&
      screen.includes("ticket.event_phase")],
  ["Free registration uses the signed server ticket selection",
    screen.includes("eventClient.registerFreeTicket(") &&
      screen.includes("selectedEvent.public_id,") &&
      screen.includes("ticket.ticket_token")],
  ["Free group registration sends attendee details with a stable group reference",
    client.includes("group_attendees: group.attendees") &&
      client.includes("group_booking_id: group.groupBookingId") &&
      screen.includes("Crypto.randomUUID()")],
  ["Free group registration enforces the attendee limit and required name/email",
    screen.includes("attendees.length > 24") &&
      screen.includes("!attendee.name || !attendee.email") &&
      screen.includes("groupAttendees.length >= 24")],
  ["Group attendee state is cleared when the signed-in account changes",
    screen.includes("groupOwnerRef.current !== currentOwner") &&
      screen.includes("setGroupAttendees([])") &&
      screen.includes("setGroupBookingId(null)")],
  ["Group attendee details are not rendered for a different signed-in account",
    screen.includes("groupStateOwnedByCurrentUser") &&
      screen.includes("groupTicket && selectedEvent && groupStateOwnedByCurrentUser")],
  ["Group submission synchronously rejects stale state before calling the API",
    screen.includes("groupOwnerRef.current !== ownerPublicId") &&
      screen.indexOf("groupOwnerRef.current !== ownerPublicId") <
        screen.indexOf("eventClient.registerFreeTicket(")],
  ["PWA-equivalent Someone Else registration is available separately from group booking",
    screen.includes("Register someone else") &&
      screen.includes("Register a group") &&
      screen.includes("beginThirdPartyRegistration")],
  ["Guest-only registration explicitly excludes the authenticated booker",
    client.includes("include_booker: group.includeBooker") &&
      screen.includes('includeBooker: isThirdPartyOnly ? false : undefined') &&
      screen.includes("The ticket for")],
  ["Third-party registration allows exactly one guest and does not add group-only guests",
    screen.includes('groupRegistrationMode === "third_party"') &&
      screen.includes("attendees.length !== 1") &&
      screen.includes('groupRegistrationMode === "group" ?')],
  ["Free group and Someone Else attendee forms support optional PWA identity fields",
    client.includes('id_type?: "passport" | "national_id" | "drivers_license"') &&
      client.includes("id_number?: string") &&
      screen.includes("Identification (optional)") &&
      screen.includes('attendee.id_number ?? ""') &&
      screen.includes('updateGroupAttendee(index, "id_number", value)')],
  ["Paid ticket purchase creates a payer-scoped Events invoice before Wallet checkout",
    screen.includes("eventClient.createPaidTicketPurchase(") &&
      screen.includes("setPendingPaidPurchaseOwner(ownerPublicId)") &&
      client.includes("/purchase") &&
      client.includes("idempotency_key: idempotencyKey")],
  ["Paid checkout uses Wallet-only invoice, methods and PIN-authorized payment APIs",
    walletCheckout.includes("walletClient.getMarketplaceInvoice(invoiceId)") &&
      walletCheckout.includes("walletClient.getMarketplaceInvoiceMethods(invoiceId)") &&
      walletCheckout.includes("walletClient.payMarketplaceInvoice(") &&
      walletCheckout.includes("walletClient.setPin(") &&
      walletClient.includes("/wallet/marketplace/invoices/")],
  ["Wallet invoice renders before optional checkout dependencies resolve", (() => {
    const start = walletCheckout.indexOf("const loadCheckout = useCallback");
    const end = walletCheckout.indexOf("}, [invoiceId]);", start);
    const block = start >= 0 && end > start ? walletCheckout.slice(start, end) : "";
    const invoiceFetch = block.indexOf("walletClient.getMarketplaceInvoice(invoiceId)");
    const invoicePublish = block.indexOf("setInvoice(invoiceResult)");
    const methodsFetch = block.indexOf("walletClient.getMarketplaceInvoiceMethods(invoiceId)");
    return invoiceFetch >= 0 && invoicePublish > invoiceFetch &&
      methodsFetch > invoicePublish && block.includes("setLoading(false)") &&
      block.includes("Promise.allSettled");
  })()],
  ["Paid, closed and non-payable invoices skip methods, PIN and SecureStore lookups", (() => {
    const start = walletCheckout.indexOf("const loadCheckout = useCallback");
    const end = walletCheckout.indexOf("}, [invoiceId]);", start);
    const block = start >= 0 && end > start ? walletCheckout.slice(start, end) : "";
    const guard = block.indexOf("if (terminalStatus || fullyPaid || Number(invoiceResult.outstanding_amount) <= 0)");
    return guard >= 0 &&
      guard < block.indexOf("walletClient.getMarketplaceInvoiceMethods(invoiceId)") &&
      guard < block.indexOf("SecureStore.getItemAsync(requestKeyStoreKey)") &&
      guard < block.indexOf("walletClient.getPinStatus()");
  })()],
  ["Optional Wallet failures are independent and PIN failures never prompt false PIN setup", (() =>
    walletCheckout.includes('methodsResult.status === "fulfilled"') &&
    walletCheckout.includes('savedAttemptKeyResult.status === "fulfilled"') &&
    walletCheckout.includes("pinStatusError ? (") &&
    walletCheckout.includes("No PIN setup or payment was attempted.")
  )()],
  ["Events confirms the ticket only after Wallet reports a fully paid invoice",
    walletCheckout.includes('String(invoice.status).toLowerCase() === "paid"') &&
      screen.includes("eventClient.confirmPaidTicketPurchase(") &&
      client.includes("/confirm")],
  ["Pending paid tickets resume the same payer-owned Wallet invoice",
    screen.includes("ticket.purchase_reference") &&
      screen.includes("eventClient.getPaidTicketPurchase(") &&
      client.includes("/events/purchases/")],
  ["Events never receives or submits the Wallet PIN",
    screen.includes("createPaidTicketPurchase(") &&
      !screen.includes("paymentPin") &&
      !screen.includes("transactionPin") &&
      !screen.includes("pin:") &&
      !client.includes("pin:")],
  ["Wallet checkout withholds unsupported provider collection methods",
    walletCheckout.includes("!walletMethod") &&
      walletCheckout.includes("No payment has been attempted") &&
      walletClient.includes('payment_method: "wallet"')],
  ["Refund-pending Wallet invoices expose verification only and never another payment control",
    walletCheckout.includes("isRefundPending") &&
      walletCheckout.includes("Retry refund verification") &&
      walletCheckout.includes("onRefundPending") &&
      walletCheckout.includes("No further payment can be made")],
  ["Native refund verification delegates the existing refund to Events and Wallet",
    screen.includes("onRefundPending={async") &&
      screen.includes('code !== "ticket_purchase_refunded"') &&
      screen.includes("Wallet confirmed the full refund") &&
      client.includes("confirmPaidTicketPurchase")],
  ["Events screen cannot turn paid checkout responses into confirmed ticket history",
    !screen.includes("onSetBusy={setBusy}") &&
      !screen.includes("onPurchase={(registration)")],
  ["Native client exposes on-demand access-pass and cancellation requests",
    client.includes("/access-pass") && client.includes("/cancel")],
  ["Offline ticket history strips legacy QR credentials before persistence",
    offline.includes("const { qr_code: _legacyQr, ...safeItem } = item") &&
      offline.includes("return safeItem as typeof item") &&
      !offline.includes('qr_code: ""')],
  ["UI requests QR only on demand and refuses offline/stale credentials",
    screen.includes("eventClient.getAccessPass(registrationReference)") &&
      screen.includes("!registrationsLive || isOffline") &&
      screen.includes("not live-verified")],
  ["Free-ticket cancellation requires live server eligibility",
    screen.includes("ticket.can_cancel && registrationsLive") &&
      screen.includes("eventClient.cancelRegistration(ticket.registration_reference)")],
  ["Account transitions clear ticket and QR state and discard late attendee writes",
    screen.includes("setRegistrationsOwner(null)") &&
      screen.includes("setAccessPass(null)") &&
      screen.includes("setVisibleTicket(null)") &&
      screen.includes("activeOwnerRef.current !== ownerPublicId") &&
      screen.includes("[user?.public_id, isOffline]")],
  ["Opening another event clears unfinished group attendee details",
    openEventStart >= 0 && openEventEnd > openEventStart &&
      openEventBody.includes("setGroupTicket(null)") &&
      openEventBody.includes("setGroupAttendees([])") &&
      openEventBody.includes("setGroupBookingId(null)")],
  ["Ambiguous self-registration and cancellation outcomes refresh authoritative ticket history",
    screen.includes("network timeout may follow a successful server-side registration") &&
      screen.includes('await loadRegistrations();\n        setError(serviceErrorMessage(e, "Events"));') &&
      screen.includes('await loadRegistrations();\n                  setError(serviceErrorMessage(e, "ticket cancellation"));')],
];

let failed = false;
for (const [label, passed] of checks) {
  console.log((passed ? "PASS " : "FAIL ") + label);
  if (!passed) failed = true;
}
if (failed) process.exit(1);
console.log("PASS " + checks.length + " native Events/Tickets parity contract checks");
