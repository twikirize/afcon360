import { readFileSync } from "node:fs";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const screen = read("../apps/user/app/(service)/events.tsx");
const workspaceRoute = read("../apps/user/app/(workspace)/events.tsx");
const serviceRoute = read("../apps/user/app/(service)/events.tsx");
const purchase = read("../apps/user/src/components/events/TicketPurchase.tsx");
const client = read("../packages/core/src/events/event-client.ts");
const offline = read("../apps/user/src/offline/repositories.ts");
const checks = [
  ["Dashboard Events uses the shared attendee Events screen", /EventsScreen dashboardMode/.test(workspaceRoute)],
  ["Regular Events route remains the same attendee screen", /export default function Events/.test(serviceRoute)],
  ["Ticket history is preserved in Dashboard and regular Events", /\{dashboardMode \? ticketHistoryPanel : null\}/.test(screen) && /\{!dashboardMode \? ticketHistoryPanel : null\}/.test(screen)],
  ["Event discovery sends country and category filters to the client", /country: countryFilter\.trim\(\)/.test(screen) && /category: categoryFilter\.trim\(\)/.test(screen)],
  ["Event discovery follows server has_more pagination", /result\.has_more/.test(screen) && /offset,/.test(screen) && /Load more events/.test(screen)],
  ["Public event images and venue timezone are displayed when supplied", /event\.image_url/.test(screen) && /event\.timezone_name/.test(screen)],
  ["Free ticket registration uses the signed ticket selection", /registerFreeTicket\(selectedEvent\.public_id, ticket\.ticket_token\)/.test(screen)],
  ["Free group registration sends guest data with a stable group reference", /group_attendees: group\.attendees/.test(client) && /group_booking_id: group\.groupBookingId/.test(client) && /Crypto\.randomUUID\(\)/.test(screen)],
  ["Free group registration caps guests and validates name and email", /groupAttendees\.length >= 24/.test(screen) && /!attendee\.name \|\| !attendee\.email/.test(screen)],
  ["Group attendee data is cleared when the signed-in account changes", /groupOwnerRef\.current !== currentOwner/.test(screen) && /setGroupAttendees\(\[\]\)/.test(screen) && /setGroupBookingId\(null\)/.test(screen)],

  ["Paid checkout UI does not collect a decorative PIN or call the purchase API", !/TextInput|secureTextEntry|eventClient\.purchaseTicket|payment-options\/options/.test(purchase)],
  ["Native client exposes on-demand access-pass and cancellation requests", /\/access-pass/.test(client) && /\/cancel/.test(client)],
  ["Offline ticket history strips legacy QR credentials before persistence", /qr_code: _legacyQr/.test(offline) && /return safeItem/.test(offline)],
  ["UI requests QR only on demand and refuses offline/stale credentials", /eventClient\.getAccessPass/.test(screen) && /!registrationsLive \|\| isOffline/.test(screen) && /not live-verified/.test(screen)],
  ["Free-ticket cancellation requires live server eligibility", /ticket\.can_cancel && registrationsLive/.test(screen) && /eventClient\.cancelRegistration/.test(screen)],
  ["Account changes clear ticket and QR state", /setAccessPass\(null\)/.test(screen) && /setVisibleTicket\(null\)/.test(screen) && /\[user\?\.public_id, isOffline\]/.test(screen)],
];

let failed = false;
for (const [label, passed] of checks) {
  console.log(`${passed ? "PASS" : "FAIL"} ${label}`);
  if (!passed) failed = true;
}
if (failed) process.exit(1);
console.log(`PASS ${checks.length} native Events/Tickets parity contract checks`);
