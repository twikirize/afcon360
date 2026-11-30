import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = relative => fs.readFileSync(path.join(root, relative), "utf8");
const screen = read("apps/user/src/components/ride/RideScreen.tsx");
const choose = read("apps/user/src/components/ride/RideChoose.tsx");
const map = read("apps/user/src/components/maps/MapProvider.tsx");
const search = read("apps/user/src/components/ride/PlaceSearchField.tsx");
const where = read("apps/user/src/components/ride/RideWhere.tsx");
const confirm = read("apps/user/src/components/ride/RideConfirm.tsx");
const readRepository = relative => fs.readFileSync(path.resolve(root, "..", relative), "utf8");
const rideOptionsBackend = readRepository("app/transport/api/ride_options_routes.py");

const checks = [
  ["native fare response requires GEO road-network distance", screen.includes('routeData.distance_basis !== "road_network"')],
  ["native fare response validates real route geometry", screen.includes("validRoadRouteGeometry(routeData.route_geometry)")],
  ["GPS/map selections do not issue a duplicate service-area preflight",
    !screen.includes('"/geo/api/service-area/check"')],
  ["authenticated fare discovery revalidates the session before its single quote request",
    (() => {
      const sessionCheck = screen.indexOf("if (user) await authClient.getMe();");
      const quoteRequest = screen.indexOf('"/api/mobile/v1/transport/ride-options"');
      return sessionCheck >= 0 && quoteRequest > sessionCheck;
    })()],
  ["ride-options backend enforces Transport service area before road measurement",
    (() => {
      const areaCheck = rideOptionsBackend.indexOf("assess_service_area_trip(");
      const unsupportedCheck = rideOptionsBackend.indexOf('if not service_area.get("supported")');
      const routeMeasurement = rideOptionsBackend.indexOf("measure_road_route(pickup, dropoff)");
      return areaCheck >= 0 && areaCheck < unsupportedCheck && unsupportedCheck < routeMeasurement &&
        rideOptionsBackend.includes('service="transport"');
    })()],
  ["server service-area refusal remains understandable to Native Rider",
    screen.includes('quoteErrorCode === "OUTSIDE_SERVICE_AREA"') &&
    screen.includes("This pickup and destination are outside an active Transport service area.")],
  ["server routing failure remains explicit to Native Rider",
    screen.includes('quoteErrorCode === "ROUTING_UNAVAILABLE"') &&
    screen.includes("no straight-line fare is available")],
  ["ride commitment revalidates a live session before the booking/request POST",
    (() => {
      const start = screen.indexOf("const requestRide");
      const end = screen.indexOf("// The picker is a full screen", start);
      const handler = start >= 0 && end > start ? screen.slice(start, end) : "";
      return (
        handler.includes("await authClient.getMe();") &&
        handler.indexOf("await authClient.getMe();") < handler.indexOf("authClient.request<") &&
        handler.indexOf("await authClient.getMe();") < handler.indexOf('setStage("match")')
      );
    })()],
  ["native place search requests fresh Transport annotations", search.includes("/geo/api/geocode?service=transport&q=")],
  ["unsupported search results cannot be selected", search.includes("isUnavailableForTransport(candidate)") && search.includes("disabled={isUnavailableForTransport(place)}")],
  ["native quote screen displays the provider road geometry", choose.includes('testID="ride-road-route-map"') && choose.includes("routeGeometry={routeGeometry}")],
  ["map draws provider road geometry", map.includes("window.__afconSetRoadRoute") && map.includes("L.polyline(points")],
  ["map does not draw a straight endpoint connector", !map.includes("L.polyline([[p.lat,p.lng],[d.lat,d.lng]]")],
  ["native confirm screen shows road distance and duration", confirm.includes("Road route {distanceKm") && confirm.includes("durationLabel")],
  ["native map no longer labels a straight-line measurement", !where.includes("straight-line distance, not road distance")]
];

let failed = false;
for (const [label, passed] of checks) {
  console.log(`${passed ? "PASS" : "FAIL"} ${label}`);
  if (!passed) failed = true;
}
if (failed) process.exit(1);
