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

const checks = [
  ["native fare response requires GEO road-network distance", screen.includes('routeData.distance_basis !== "road_network"')],
  ["native fare response validates real route geometry", screen.includes("validRoadRouteGeometry(routeData.route_geometry)")],
  ["GPS/map selections receive a fresh Transport-area check", screen.includes('"/geo/api/service-area/check"') && screen.includes('service: "transport"')],
  ["authenticated fare discovery revalidates a live session before service-area and quote requests",
    screen.includes("if (user) await authClient.getMe();") &&
    screen.indexOf("await authClient.getMe();") < screen.indexOf('"/geo/api/service-area/check"')],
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
