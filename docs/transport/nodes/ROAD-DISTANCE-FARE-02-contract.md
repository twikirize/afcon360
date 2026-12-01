# Transport Road-Distance Fare Contract (ROAD-DISTANCE-FARE-02)
**Status:** quote-bound route snapshot and Driver route API implementation in progress on draft PR #167
**Scope:** web and native Transport fare quotes, quote acceptance, booking/request persistence, and driver offer presentation.
## 1. Goal
A fare must be calculated from the same resolved driving route the rider reviews. A straight-line measurement is not a substitute for a road route, and a client-supplied distance, duration, geometry, or provider name is never authoritative.
GEO owns the route provider and returns provider-independent \`RouteResult\` values. Transport consumes them through \`app.transport.services.road_distance_service.measure_road_route\`.
## 2. Quote flow
1. The rider enters or selects pickup and destination places. The existing geocoding/place-selection flow resolves both to validated coordinates.
2. \`POST /api/transport/ride-options\` requests one driving route from GEO (\`profile="auto"\`).
3. The response returns \`distance_km\`, \`duration_s\`, \`duration_minutes\`, \`route_provider\`, \`route_geometry\`, and \`distance_basis="road_network"\`.
4. Each vehicle-class fare is calculated from that road distance. Each signed fare quote v3 binds:
   - pickup and destination coordinates;
   - service type and vehicle class;
   - currency, amount and fare-table version;
   - \`distance_basis="road_network"\`;
   - road distance, route duration and provider identity;
   - bounded precision-six encoded route geometry and SHA-256 route identity;
   - quote issue time.
5. The rider UI displays the road distance and estimated driving duration and dispatches the exact response route to the map preview. This replaces the earlier provisional preview route, so map, distance, duration and displayed fare refer to the same provider result.
6. On confirmation, both request-first \`RideRequestService\` and legacy/scheduled \`BookingService\` validate and consume the signed route measurements. Neither asks the provider for a second route nor accepts measurements supplied by the browser.
7. The request/booking stores road distance, duration, encoded route snapshot and route identity in existing JSONB metadata. When a request becomes a Booking on driver acceptance, those exact snapshot values are copied to the Booking and driver offer presentation.
8. The assigned Driver retrieves the same passenger-trip route from GET `/api/transport/drivers/me/trips/<booking_reference>/route` (PWA session) or GET `/api/mobile/v1/driver/trips/<booking_reference>/route` (native bearer). Both use the shared assignment-authorized route service. The API derives driver identity from authentication and filters the Booking by the active assigned profile; a different/unassigned driver receives 404. Missing or invalid stored snapshots fail closed with 503.
9. Driver-to-pickup navigation is a separate calculation and contract. `GET /api/transport/drivers/me/trips/<booking_reference>/pickup-route` (PWA session) and `GET /api/mobile/v1/driver/trips/<booking_reference>/pickup-route` (native bearer) use the authenticated assigned Driver's latest server-recorded GPS location as origin and the persisted Booking pickup as destination. The route is available only before pickup (ASSIGNED or DRIVER_EN_ROUTE), requires a location no older than the existing 300-second TrackingService TTL, calls GEO for a separate driving route, and returns `pickup_eta_minutes` with `distance_basis="driver_to_pickup_road_network"`. It never reuses passenger-trip duration or straight-line matching proximity. Missing/stale location, malformed persisted Driver/pickup coordinates, invalid or unbounded provider geometry, and routing-provider failures return 503 without an ETA/geometry fallback.
## 3. Routing failure policy
There is no Haversine/straight-line fallback for booking-bound fares.
If GEO returns an unresolved route, malformed/non-finite measurements, missing geometry, or no provider identity, the quote endpoint returns \`503 ROUTING_UNAVAILABLE\`. No signed fare quote is issued, no request/booking is created, and no driver search begins. The rider is told the driving route is unavailable and can retry.
This is deliberately fail-closed. Valhalla is disabled by default. Before production booking flows are enabled, configure the runtime with `GEO_VALHALLA_ENABLED=true` and `GEO_VALHALLA_URL=<server-side Valhalla base URL>`, then health-check routing from every web/worker runtime that serves Transport. Do not put the provider URL or credentials in browser code. A disabled, unreachable or unhealthy route provider makes new fare quotes unavailable rather than silently underpricing trips. This PR does not change production environment variables.
## 4. Other estimate endpoint
\`POST /api/transport/fare/estimate\` is a planning endpoint:
- when pickup and destination coordinates are supplied and no explicit distance is supplied, it uses GEO road distance and labels the result \`road_network\`;
- when a caller supplies an explicit distance-only planning value, the response labels it \`explicit_planning_input\`;
- when no distance or route coordinates are supplied, the response labels the default \`planning_default\`.
These planning-only modes do not authorize booking creation. Booking commitment requires a valid, unexpired signed road quote; draft PR #167 upgrades the quote implementation to v3.
## 5. Compatibility and rollout
Quote v1 used the `transport-fare-quote-v1` salt and straight-line distance. Quote v2 bound road distance, duration and provider. PR #167 upgrades the draft implementation to quote v3, which also binds the bounded route snapshot and identity. v1/v2 tokens are intentionally rejected by the v3 branch; a rider must refresh fare options before confirming a ride after deployment. Do not roll out this format until PR #167 passes compatibility and integration tests.
Web and native booking endpoints share the same quote/commitment authority. Native clients obtain a quote from \`/api/mobile/v1/transport/ride-options\` and submit the resulting token and accepted amount to the existing Booking-first or request-first endpoint.
No database migration is required for the proposed snapshot: existing Booking distance/duration columns and JSON request/booking metadata hold the compact encoded route snapshot and identity. PR #167 does not change models or schema.
## 6. Verification required before production
- GEO routing is enabled and reachable from every web/worker runtime that serves Transport.
- \`ride-options\` returns road distance/duration and signs matching route facts.
- unresolved/malformed provider result returns 503 without a fare quote;
- quote tampering, expired tokens, changed endpoints, amount, fare version, geometry, or route identity are rejected;
- the assigned Driver route API returns only the active assigned Driver's accepted passenger route for both session and bearer authentication;
- an unassigned/other Driver cannot retrieve the passenger route; legacy/missing/corrupt route snapshots return an explicit failure and no fabricated geometry;
- pickup-route ETA is calculated separately from a fresh assigned Driver GPS location, only before pickup; stale GPS/provider failures produce no ETA or geometry fallback;
- request-first and Booking-first confirmation consume the exact signed facts;
- driver acceptance preserves road distance/duration on the resulting Booking;
- rider map, distance/duration summary and fare options use the same route response;
- PostgreSQL 15/18 targeted CI suites and browser script/template validation pass.