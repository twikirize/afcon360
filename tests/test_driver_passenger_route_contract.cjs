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
assert.match(template, /Driver-to-pickup navigation and live pickup ETA are separate/);
assert.match(template, /driver-passenger-route\.js/);

assert.match(script, /distance_basis !== 'road_network'/);
assert.match(script, /IDENTITY_PATTERN = \/\^\[a-f0-9\]\{64\}\$\//);
assert.match(script, /MAX_ROUTE_POINTS = 4096/);
assert.match(script, /route_geometry/);
assert.match(script, /window\.GeoMap\.init/);
assert.match(script, /window\.L\.polyline/);
assert.match(script, /credentials: 'same-origin'/);
assert.match(script, /cache: 'no-store'/);
assert.match(script, /response\.status === 404/);
assert.match(script, /response\.status === 503/);
assert.match(script, /No substitute route was drawn/);
assert.doesNotMatch(script, /straight[_ -]?line|haversine|OSRM|route preview fallback/i);

console.log('Driver passenger-route frontend contract checks passed.');
