import { readFileSync } from "node:fs";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const screen = read("../apps/user/app/(service)/events.tsx");
const workspaceRoute = read("../apps/user/app/(workspace)/events.tsx");
const serviceRoute = read("../apps/user/app/(service)/events.tsx");
const purchase = read("../apps/user/src/components/events/TicketPurchase.tsx");
const client = read("../packages/core/src/events/event-client.ts");
const offline = read("../apps/user/src/offline/repositories.ts");
const backendService = read("../../app/events/native_event_service.py");
const backendApi = read("../../app/auth/mobile_api.py");

const purchaseRoute = backendApi.match(
  /def mobile_event_purchase_ticket\([\s\S]*?(?=\n\n# ---------------------------------------------------------------------------\n# Native Accommodation APIs)/
)?.[0] ?? "";
const serializer = backendService.match(
  /def _serialize_registration\([\s\S]*?(?=\n    @classmethod\n    def list_registrations)/
)?.[0] ?? "";
const accessPassService = backendService.match(
  /def get_access_pass\([\s\S]*?(?=\n    @classmethod\n    def cancel_registration)/
)?.[0] ?? "";
const accessPassRoute = backendApi.match(
  /def mobile_event_registration_access_pass\([\s\S]*?(?=\n\n@mobile_api_bp.post\("\/events\/registrations)/
)?.[0] ?? "";

const checks = [
  ["Dashboard Events uses the shared attendee Events screen", /EventsScreen dashboardMode/.test(workspaceRoute)],
  ["Regular Events route remains the same attendee screen", /export default function Events/.test(serviceRoute)],
  ["Ticket history is preserved in Dashboard and regular Events", /\{dashboardMode \? ticketHistoryPanel : null\}/.test(screen) && /\{!dashboardMode \? ticketHistoryPanel : null\}/.test(screen)],
  ["Event discovery sends country and category filters to the client", /country: countryFilter\.trim\(\)/.test(screen) && /category: categoryFilter\.trim\(\)/.test(screen)],
  ["Event discovery follows server has_more pagination", /result\.has_more/.test(screen) && /offset,/.test(screen) && /Load more events/.test(screen)],
  ["Public event images and venue timezone are displayed when supplied", /event\.image_url/.test(screen) && /event\.timezone_name/.test(screen)],
  ["Free ticket registration uses the signed ticket selection", /registerFreeTicket\(selectedEvent\.public_id, ticket\.ticket_token\)/.test(screen)],
  ["Paid checkout UI does not collect a decorative PIN or call the purchase API", !/TextInput|Transaction PIN|eventClient\.purchaseTicket|payment-options\/options/.test(purchase)],
  ["Paid native purchase API fails closed before invoking payment services", /paid_ticket_checkout_unavailable/.test(purchaseRoute) && !/process_ticket_purchase/.test(purchaseRoute)],
  ["Registration history serializer never emits QR credentials", Boolean(serializer) && !/qr_code|qr_token/.test(serializer)],
  ["Access pass generation checks registration and payment state on demand", /status != "confirmed"/.test(accessPassService) && /payment_status not in \{"free", "paid"\}/.test(accessPassService) && /_generate_qr_code/.test(accessPassService)],
  ["Access pass response is private and not cacheable", /Cache-Control/.test(accessPassRoute) && /no-store/.test(accessPassRoute) && /Vary/.test(accessPassRoute)],
  ["Native client exposes owner-scoped access-pass and cancellation routes", /\/access-pass/.test(client) && /\/cancel/.test(client)],
  ["Offline ticket history strips QR credentials before persistence", /qr_code: ""/.test(offline)],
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
