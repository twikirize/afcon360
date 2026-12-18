import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const screen = read("../apps/user/app/(service)/stays.tsx");
const filters = read("../apps/user/src/components/StaysFilters.tsx");
const card = read("../apps/user/src/components/PropertyCard.tsx");
const client = read("../packages/core/src/accommodation/accommodation-client.ts");

const checks = [
  ["Workspace Stays loads full property details", /accommodationClient\.getProperty\(property\.public_id\)/.test(screen)],
  ["Property results consume server pagination metadata", /async \(term = "", offset = 0, append = false\)/.test(screen) && /result\.has_more/.test(screen)],
  ["Dashboard mode renders the guest booking history", /\{bookingHistoryPanel\}/.test(screen) && !/\{dashboardMode\s*\?\s*bookingHistoryPanel/.test(screen)],
  ["Guest booking details use the owner-scoped detail API", /accommodationClient\.getBooking\(reference\)/.test(screen)],
  ["Booking history supports the API limit/offset contract", /listBookings\(50, offset\)/.test(screen) && /loadBookings\(bookingOffset, true\)/.test(screen)],
  ["Wallet PIN entry is masked", /secureTextEntry/.test(screen) && /secureTextEntry\s*\/>/.test(screen)],
  ["Quote expiry is checked before booking submission", /quote\.expires_at/.test(screen) && /Request a fresh quote/.test(screen)],
  ["Account changes clear private booking, wishlist and payment state", /setBookings\(\[\]\);[\s\S]*setWishlist\(\[\]\);[\s\S]*setSelectedBookingDetail\(null\);[\s\S]*setQuote\(null\);[\s\S]*setPin\("\);[\s\S]*setSpecialRequests\(" "\);?[\s\S]*\[user\?\.public_id\]/.test(screen)],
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
