import { readFileSync } from "node:fs";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const screen = read("../apps/user/app/(service)/stays.tsx");
const filters = read("../apps/user/src/components/StaysFilters.tsx");
const card = read("../apps/user/src/components/PropertyCard.tsx");
const client = read("../packages/core/src/accommodation/accommodation-client.ts");
// Match the effect by its React dependency contract, not by a comment or
// formatting. This keeps the test stable when explanatory text is edited.
const accountResetEffect = screen.match(
  /useEffect\s*\(\s*\(\s*\)\s*=>\s*\{([\s\S]*?)\}\s*,\s*\[\s*user\?\.\s*public_id\s*\]\s*\)\s*;/
);
const accountScopeReset = accountResetEffect?.[1] ?? "";

// Booking history must remain owner-scoped: signed-out users clear private
// state and return before the bearer-authenticated list request can run.
const bookingLoaderMatch = screen.match(
  /const\s+loadBookings\s*=\s*useCallback\s*\(\s*async\s*\(\s*offset\s*=\s*0\s*,\s*append\s*=\s*false\s*\)\s*=>\s*\{([\s\S]*?)\}\s*,\s*\[\s*user\?\.\s*public_id\s*\]\s*\)\s*;/
);
const bookingLoader = bookingLoaderMatch?.[1] ?? "";
const signedOutGuardMatch = bookingLoader.match(
  /if\s*\(\s*!user\?\.\s*public_id\s*\)\s*\{([\s\S]*?)\}/
);
const signedOutGuard = signedOutGuardMatch?.[1] ?? "";
const bookingRequestIndex = bookingLoader.indexOf("accommodationClient.listBookings");
const signedOutBookingAccessGuard =
  Boolean(signedOutGuardMatch) &&
  [
    /setBookings\s*\(\s*\[\s*\]\s*\)\s*;/,
    /setBookingsError\s*\(\s*null\s*\)\s*;/,
    /setBookingsHasMore\s*\(\s*false\s*\)\s*;/,
    /setBookingsLoading\s*\(\s*false\s*\)\s*;/,
    /setBookingsLoadingMore\s*\(\s*false\s*\)\s*;/,
    /\breturn\s*;/,
  ].every((pattern) => pattern.test(signedOutGuard)) &&
  bookingRequestIndex > bookingLoader.indexOf(signedOutGuardMatch?.[0] ?? "");
const accountScopeResetComplete = [
  "setBookings([]);",
  "setBookingsError(null);",
  "setBookingsHasMore(false);",
  "setBookingOffset(0);",
  "setWishlist([]);",
  "setSelectedBookingDetail(null);",
  "setBookingDetailError(null);",
  "setQuote(null);",
  'setPin("");',
  'setSpecialRequests("");',
].every((snippet) => accountScopeReset.includes(snippet));

const checks = [
  ["Workspace Stays loads full property details", /accommodationClient\.getProperty\(property\.public_id\)/.test(screen)],
  ["Property results consume server pagination metadata", /async \(term = "", offset = 0, append = false\)/.test(screen) && /result\.has_more/.test(screen)],
  ["Dashboard mode renders the guest booking history", /\{\s*bookingHistoryPanel\s*\}/.test(screen) && !/\{\s*dashboardMode\s*\?\s*bookingHistoryPanel/.test(screen)],
  ["Signed-out booking history clears private state before fetching", signedOutBookingAccessGuard],
  ["Signed-out visitors are prompted to log in before booking", screen.includes('"Login to Book"')],
  ["Guest booking details use the owner-scoped detail API", /accommodationClient\.getBooking\(reference\)/.test(screen)],
  ["Booking history supports the API limit/offset contract", /listBookings\(50, offset\)/.test(screen) && /loadBookings\(bookingOffset, true\)/.test(screen)],
  ["Wallet PIN entry is masked", /secureTextEntry/.test(screen) && /secureTextEntry\s*\/>/.test(screen)],
  ["Quote expiry is checked before booking submission", /quote\.expires_at/.test(screen) && /Request a fresh quote/.test(screen)],
  ["Account changes clear private booking, wishlist and payment state", accountScopeResetComplete],
  ["Property-type filters use canonical lower-case API values", /property\.property_type\s*\|\|\s*""\)\.toLowerCase/.test(filters) && /PROPERTY_TYPE_LABELS/.test(filters)],
  ["No amenity filter is offered without API amenity data", !/AMENITIES|selectedAmenities|toggleAmenity/.test(filters) && /does not return amenity data/.test(filters)],
  ["Property cards expose server verification status", /property\.verified/.test(card) && /✓ Verified/.test(card)],
  ["Native client keeps the existing accommodation routes", /\/api\/mobile\/v1\/accommodation\/properties/.test(client) && /\/api\/mobile\/v1\/accommodation\/quotes/.test(client) && /\/api\/mobile\/v1\/accommodation\/bookings/.test(client)],
];

let failed = false;
for (const [label, passed] of checks) {
  console.log(`${passed ? "PASS" : "FAIL"} ${label}`);
  if (!passed) failed = true;
}
if (failed) process.exit(1);
console.log(`PASS ${checks.length} native Accommodation/Stays contract checks`);
