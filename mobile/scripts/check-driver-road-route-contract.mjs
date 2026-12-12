import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(here, "../..");
const read = relative => readFileSync(path.join(repoRoot, relative), "utf8");
const component = read("mobile/apps/driver/src/map/DriverTripRoutePanel.tsx");
const trips = read("mobile/apps/driver/app/(tabs)/trips.tsx");
const appPackage = JSON.parse(read("mobile/apps/driver/package.json"));
const lockfilePath = path.join(repoRoot, "mobile/pnpm-lock.yaml");
const lockfile = existsSync(lockfilePath) ? readFileSync(lockfilePath, "utf8") : null;

const checks = [
  ["Trips screen mounts the route panel", trips.includes("<DriverTripRoutePanel bookingReference={trip.booking_reference} status={trip.status} />")],
  ["Passenger route uses the authenticated booking-reference endpoint", component.includes('"/api/mobile/v1/driver/trips/"') && component.includes('"/route"')],
  ["Pickup route uses its separate authenticated endpoint", component.includes('"/pickup-route"')],
  ["Passenger route requires road_network basis", component.includes('validateRoute(response.data, "road_network")')],
  ["Pickup route requires driver_to_pickup_road_network basis", component.includes('validateRoute(response.data, "driver_to_pickup_road_network")')],
  ["Route distance and duration are finite and nonnegative", component.includes("Number.isFinite(route.distance_km)") && component.includes("Number.isFinite(route.route_duration_s)")],
  ["Route identity is a SHA-256 hex digest", component.includes('/^[a-f0-9]{64}$/i.test(route.route_identity)')],
  ["Geometry is bounded and every coordinate is checked", component.includes("route.route_geometry.length > 4096") && component.includes("route.route_geometry.every(validPoint)")],
  ["Map draws server route geometry, not a client-created connector", component.includes("route.route_geometry.map") && component.includes("L.polyline(points")],
  ["Passenger and pickup routes are drawn separately", component.includes("Accepted passenger trip route") && component.includes("Separate Driver-to-pickup route")],
  ["Pickup ETA is limited to pre-pickup states", component.includes('["assigned", "driver_en_route"].includes(status.toLowerCase())')],
  ["Pickup ETA refresh requests foreground location", component.includes("requestForegroundDriverLocation()")],
  ["Pickup ETA refresh posts the existing Driver location endpoint", component.includes('"/api/mobile/v1/driver/location"') && component.includes("client_ts: result.location.observedAt")],
  ["No background tracking is started by route panel", !component.includes("startLocationUpdatesAsync") && !component.includes("watchPositionAsync")],
  ["Route errors never produce straight-line fallback", component.includes("No straight-line route is shown") && component.includes("setPassengerRoute(null)") && component.includes("setPickupRoute(null)")],
  ["Inline map WebView blocks non-about:blank top-level navigation", component.includes('onShouldStartLoadWithRequest={(request) => request.url === "about:blank"}')],
  ["Map WebView does not enable DOM storage", !component.includes("domStorageEnabled")],
  ["WebView dependency is declared in the Driver app", appPackage.dependencies?.["react-native-webview"] === "14.0.1"],
  ...(lockfile ? [[ "WebView dependency is present in Driver lockfile importer", (() => { const start = lockfile.indexOf("  apps/driver:"); const next = start >= 0 ? lockfile.indexOf("\n  apps/", start + 1) : -1; const importer = start >= 0 ? lockfile.slice(start, next >= 0 ? next : undefined) : ""; return importer.includes("react-native-webview:"); })() ]] : [])
];

let failed = 0;
for (const [label, passed] of checks) {
  process.stdout.write((passed ? "PASS " : "FAIL ") + label + "\n");
  if (!passed) failed += 1;
}
if (!lockfile) {
  process.stdout.write("SKIP WebView lockfile importer assertion: mobile/pnpm-lock.yaml is not yet committed on the Driver canonical branch.\n");
}
if (failed) {
  process.stderr.write(String(failed) + " Driver road-route contract check(s) failed.\n");
  process.exitCode = 1;
} else {
  process.stdout.write("All " + checks.length + " Driver road-route contract checks passed.\n");
}
