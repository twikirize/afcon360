/* AFCON360 Transport — Rider quote-bound road-route display.
 *
 * This module does not request or calculate a route. It displays only the
 * provider geometry returned by ride-options for the fare quote. The backend
 * remains the sole routing and fare authority.
 */
(function () {
  'use strict';

  var summary = document.getElementById('roadRouteSummary');
  var title = document.getElementById('roadRouteSummaryTitle');
  var note = document.getElementById('roadRouteSummaryNote');

  if (!summary || !title || !note) return;

  var endpointFieldIds = [
    'pickup_latitude',
    'pickup_longitude',
    'dropoff_latitude',
    'dropoff_longitude'
  ];
  var lastEndpointKey = readEndpointKey();

  function readEndpointKey() {
    return endpointFieldIds.map(function (id) {
      var field = document.getElementById(id);
      return field ? String(field.value || '').trim() : '';
    }).join('|');
  }

  function clearRenderedRoute() {
    if (typeof window.__mapClearRoadRoute === 'function') {
      window.__mapClearRoadRoute();
    }
  }

  function setState(state, heading, detail) {
    summary.hidden = state === 'idle';
    summary.setAttribute('data-route-state', state);
    title.textContent = heading || '';
    note.textContent = detail || '';
  }

  function formatDuration(durationSeconds) {
    var totalMinutes = Math.max(0, Math.round(Number(durationSeconds) / 60));
    var hours = Math.floor(totalMinutes / 60);
    var minutes = totalMinutes % 60;
    if (hours && minutes) return hours + 'h ' + minutes + 'm';
    if (hours) return hours + 'h';
    return totalMinutes + ' min';
  }

  function validGeometry(geometry) {
    if (!Array.isArray(geometry) || geometry.length < 2 ||
        geometry.length > 4096) {
      return false;
    }
    return geometry.every(function (point) {
      if (!point || typeof point !== 'object') return false;
      var latitude = Number(point.latitude);
      var longitude = Number(point.longitude);
      return Number.isFinite(latitude) && Number.isFinite(longitude) &&
        latitude >= -90 && latitude <= 90 &&
        longitude >= -180 && longitude <= 180;
    });
  }

  function handleEndpointChange() {
    var nextEndpointKey = readEndpointKey();
    if (nextEndpointKey === lastEndpointKey) return;
    lastEndpointKey = nextEndpointKey;
    clearRenderedRoute();
    setState('idle', '', '');
  }

  function handleFareRouteResolved(event) {
    var data = event && event.detail;
    var distanceKm = data && Number(data.distance_km);
    var durationSeconds = data && Number(data.duration_s);
    var routeIdentityValid = data &&
      typeof data.route_identity === 'string' &&
      /^[a-f0-9]{64}$/.test(data.route_identity);
    var providerValid = data &&
      typeof data.route_provider === 'string' &&
      data.route_provider.trim() !== '' &&
      data.route_provider.trim().toLowerCase() !== 'unresolved';

    if (!data || data.distance_basis !== 'road_network' ||
        !Number.isFinite(distanceKm) || distanceKm <= 0 ||
        !Number.isFinite(durationSeconds) || durationSeconds < 0 ||
        !routeIdentityValid || !providerValid ||
        !validGeometry(data.route_geometry)) {
      clearRenderedRoute();
      setState(
        'unavailable',
        'Driving route unavailable',
        'We could not verify the road route attached to these fare options. Please request a fresh quote.'
      );
      return;
    }

    var rendered = typeof window.__mapRenderRoadRoute === 'function' &&
      window.__mapRenderRoadRoute(data.route_geometry);

    setState(
      'resolved',
      'Driving route · ' + distanceKm.toFixed(1) + ' km · ' +
        formatDuration(durationSeconds),
      rendered
        ? 'This is the exact road route used to calculate the fare options.'
        : 'The server returned the verified road route, but the map could not display its geometry.'
    );
  }

  document.addEventListener('afcon360:ride-route-inputs-changed', handleEndpointChange);
  document.addEventListener('afcon360:fare-route-resolved', handleFareRouteResolved);
  setState('idle', '', '');
})();
