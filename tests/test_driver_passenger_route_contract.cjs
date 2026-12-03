'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');

const script = fs.readFileSync(
  'static/js/modules/transport/driver-passenger-route.js',
  'utf8'
);
const template = fs.readFileSync(
  'templates/transport/driver/driver_dashboard.html',
  'utf8'
);

assert.match(template, /data-route-url="\/api\/transport\/drivers\/me\/trips\/\{\{ active_trip\.booking_reference \}\}\/route"/);
assert.match(template, /id="driverPassengerRouteMap"/);
assert.match(template, /Passenger trip route/);
assert.match(template, /active_trip\.status in \['assigned', 'driver_en_route'\]/);
assert.match(template, /Driver to pickup/);
assert.match(template, /At passenger pickup/);
assert.match(template, /Passenger trip in progress/);
assert.doesNotMatch(template, /active_trip\.estimated_distance_km/);
assert.match(template, /Driver-to-pickup navigation and pickup ETA are separate/);
assert.match(template, /driver-passenger-route\.js/);

assert.match(script, /distance_basis !== 'road_network'/);
assert.match(script, /IDENTITY_PATTERN = \/\^\[a-f0-9\]\{64\}\$\//);
assert.match(script, /MAX_ROUTE_POINTS = 4096/);
assert.match(script, /route_geometry/);
assert.match(script, /Passenger road distance:/);
assert.match(script, /Estimated passenger trip:/);
assert.match(script, /window\.GeoMap\.init/);
assert.match(script, /window\.L\.polyline/);
assert.match(script, /credentials: 'same-origin'/);
assert.match(script, /cache: 'no-store'/);
assert.match(script, /response\.status === 404/);
assert.match(script, /response\.status === 503/);
assert.match(script, /No substitute route was drawn/);
assert.doesNotMatch(script, /straight[_ -]?line|haversine|OSRM|route preview fallback/i);



const pickupScript = fs.readFileSync(
  'static/js/modules/transport/driver-pickup-route.js',
  'utf8'
);
assert.match(template, /data-route-url="\/api\/transport\/drivers\/me\/trips\/\{\{ active_trip\.booking_reference \}\}\/pickup-route"/);
assert.match(template, /id="driverPickupRouteMap"/);
assert.match(template, /Your road route to passenger pickup/);
assert.match(template, /Driver-to-pickup navigation and pickup ETA are separate/);
assert.match(template, /driver-pickup-route\.js/);

assert.match(pickupScript, /route_type !== 'driver_to_pickup'/);
assert.match(pickupScript, /driver_to_pickup_road_network/);
assert.match(pickupScript, /pickup_eta_minutes/);
assert.match(pickupScript, /driver_location_age_seconds/);
assert.match(pickupScript, /Road distance to pickup:/);
assert.match(pickupScript, /Estimated pickup ETA:/);
assert.match(pickupScript, /window\.GeoMap\.init/);
assert.match(pickupScript, /window\.L\.polyline/);
assert.match(pickupScript, /credentials: 'same-origin'/);
assert.match(pickupScript, /cache: 'no-store'/);
assert.match(pickupScript, /response\.status === 503/);
assert.match(pickupScript, /No substitute ETA was used/);
assert.doesNotMatch(pickupScript, /straight[_ -]?line|haversine|OSRM|route preview fallback/i);

console.log('Driver passenger-route and separate pickup-ETA frontend contract checks passed.');
