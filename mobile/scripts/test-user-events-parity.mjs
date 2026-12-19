import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const root = process.cwd();
const read = (file) => readFileSync(resolve(root, file), "utf8");
const screen = read("apps/user/app/(service)/events.tsx");
const dashboardRoute = read("apps/user/app/(workspace)/events.tsx");
const client = read("packages/core/src/events/event-client.ts");
const offline = read("apps/user/src/offline/repositories.ts");
const checkout = read("apps/user/src/components/events/TicketPurchase.tsx");

const checks = [
  [
    "Dashboard Events uses the shared attendee Events screen in dashboard mode",
    dashboardRoute.includes('import EventsScreen from "../(service)/events"') &&
      dashboardRoute.includes("<EventsScreen dashboardMode />"),
  ],
  [
    "Ticket history remains rendered in both Dashboard and regular Events views",
    screen.includes("{dashboardMode ? ticketHistoryPanel : null}") &&
      screen.includes("{!dashboardMode ? ticketHistoryPanel : null}"),
  ],
  [
    "Event discovery uses backend query, city, country, category and offset/limit",
    screen.includes("country: countryFilter.trim()") &&
      screen.includes("category: categoryFilter.trim()") &&
      screen.includes("offset,") &&
      screen.includes("limit: 30"),
  ],
  [
    "Event discovery follows backend pagination metadata",
    screen.includes("Boolean(result.has_more)") &&
      screen.includes("Load more events") &&
      screen.includes("events.length"),
  ],
  [
    "Event presentation uses backend-supplied timezone and event image",
    screen.includes("event.image_url") &&
      screen.includes("selectedEvent.image_url") &&
      screen.includes("event.timezone_name") &&
      screen.includes("selectedEvent.timezone_name"),
  ],
  [
    "Group registration reuses one stable intent key and limits attendee input",
    screen.includes("Crypto.randomUUID()") &&
      screen.includes("groupBookingId") &&
      screen.includes("attendees.length > 24") &&
      screen.includes("submitGroupRegistration"),
  ],
  [
    "Free registration refreshes the authoritative server-owned ticket record",
    screen.includes("await loadRegistrations()") &&
      screen.includes("eventClient.registerFreeTicket"),
  ],
  [
    "QR is retrieved on demand and only while the account has live verified history",
    screen.includes("eventClient.getAccessPass(registrationReference)") &&
      screen.includes("!registrationsLive || isOffline") &&
      screen.includes("Show secure entry QR"),
  ],
  [
    "Ticket cancellation is shown only when the backend says it is eligible",
    screen.includes("ticket.can_cancel && registrationsLive") &&
      screen.includes("eventClient.cancelRegistration(ticket.registration_reference)"),
  ],
  [
    "Account transitions clear account-specific group registration and ticket state",
    screen.includes("registrationsRequestId.current") &&
      screen.includes("groupOwnerRef.current !== currentOwner") &&
      screen.includes("setRegistrationsOwner(null)"),
  ],
  [
    "Offline ticket history never stores QR payloads",
    offline.includes('items: (response.items ?? []).map(item => ({ ...item, qr_code: "" }))'),
  ],
  [
    "Paid checkout is visibly unavailable and does not collect or submit a PIN",
    checkout.includes("Paid ticket purchase unavailable") &&
      checkout.includes("No payment has been attempted") &&
      !checkout.includes("<TextInput") &&
      !checkout.includes("eventClient.purchaseTicket") &&
      !checkout.includes("/api/mobile/v1/transport/payment-methods/options"),
  ],
];

for (const [label, passed] of checks) {
  if (!passed) {
    console.error(`FAIL ${label}`);
    process.exitCode = 1;
  } else {
    console.log(`PASS ${label}`);
  }
}

console.log(`User Events parity contract checks: ${checks.filter(([, ok]) => ok).length - checks.filter(([, ok]) => !ok).length}/${checks.length} passed`);
