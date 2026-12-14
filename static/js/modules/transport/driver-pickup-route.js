/* AFCON360 Driver — separate road route and ETA from Driver to pickup. */
(function () {
  'use strict';

  var MAX_ROUTE_POINTS = 4096;
  var IDENTITY_PATTERN = /^[a-f0-9]{64}$/;

  function byId(id) {
    return document.getElementById(id);
  }

  function setState(message, isError) {
    var state = byId('driverPickupRouteState');
    if (!state) return;
    state.textContent = message;
    state.dataset.error = isError ? 'true' : 'false';
  }

  function finiteCoordinate(value, minimum, maximum) {
    if (typeof value !== 'number' || !Number.isFinite(value) ||
        value < minimum || value > maximum) {
      return null;
    }
    return value;
  }

  function validatePickupRoute(data) {
    if (!data || data.route_type !== 'driver_to_pickup' ||
        data.distance_basis !== 'driver_to_pickup_road_network') {
      throw new Error('The server did not return a Driver-to-pickup road route.');
    }

    var distanceKm = Number(data.distance_km);
    var etaMinutes = Number(data.pickup_eta_minutes);
    if (!Number.isFinite(distanceKm) || distanceKm <= 0 ||
        !Number.isFinite(etaMinutes) || etaMinutes <= 0) {
      throw new Error('The Driver-to-pickup distance or ETA is invalid.');
    }

    if (typeof data.route_provider !== 'string' ||
        !data.route_provider.trim() ||
        data.route_provider.trim().toLowerCase() === 'unresolved') {
      throw new Error('The Driver-to-pickup route provider is not verified.');
    }

    if (typeof data.route_identity !== 'string' ||
        !IDENTITY_PATTERN.test(data.route_identity)) {
      throw new Error('The Driver-to-pickup route identity is invalid.');
    }

    if (!Array.isArray(data.route_geometry) ||
        data.route_geometry.length < 2 ||
        data.route_geometry.length > MAX_ROUTE_POINTS) {
      throw new Error('The Driver-to-pickup road geometry is unavailable.');
    }

    var points = data.route_geometry.map(function (point) {
      var latitude = finiteCoordinate(point && point.latitude, -90, 90);
      var longitude = finiteCoordinate(point && point.longitude, -180, 180);
      if (latitude === null || longitude === null) {
        throw new Error('The Driver-to-pickup route contains invalid coordinates.');
      }
      return [latitude, longitude];
    });

    var age = Number(data.driver_location_age_seconds);
    if (!Number.isFinite(age) || age < 0 || age > 300) {
      throw new Error('The latest Driver GPS location is no longer fresh.');
    }

    return { points: points, distanceKm: distanceKm, etaMinutes: etaMinutes };
  }

  function renderFacts(route) {
    var container = byId('driverPickupRouteFacts');
    if (!container) return;
    container.replaceChildren();

    var distance = document.createElement('span');
    distance.textContent = 'Road distance to pickup: ' +
      route.distanceKm.toFixed(1) + ' km';

    var eta = document.createElement('span');
    eta.textContent = 'Estimated pickup ETA: ' +
      Math.round(route.etaMinutes) + ' min';

    container.appendChild(distance);
    container.appendChild(eta);
  }

  function renderMap(root, route) {
    var container = byId('driverPickupRouteMap');
    if (!container) throw new Error('The pickup route map container is missing.');
    if (!window.GeoMap || typeof window.GeoMap.init !== 'function' ||
        !window.L || typeof window.L.polyline !== 'function') {
      throw new Error('The shared map renderer is unavailable.');
    }

    var handle = window.GeoMap.init(container.id, {
      tileUrl: root.dataset.tileUrl || '',
      attribution: root.dataset.tileAttribution || '',
      center: {
        latitude: route.points[0][0],
        longitude: route.points[0][1]
      },
      zoom: 12,
      markers: []
    });

    if (!handle || handle.status !== 'rendered' || !handle.map) {
      throw new Error('The Driver-to-pickup map could not be initialized.');
    }

    var line = window.L.polyline(route.points, {
      color: '#0f766e',
      weight: 5,
      opacity: 0.9,
      lineCap: 'round',
      lineJoin: 'round'
    }).addTo(handle.map);

    window.L.circleMarker(route.points[0], {
      radius: 6,
      color: '#ffffff',
      weight: 2,
      fillColor: '#2563eb',
      fillOpacity: 1
    }).bindTooltip('Your latest Driver location').addTo(handle.map);

    window.L.circleMarker(route.points[route.points.length - 1], {
      radius: 6,
      color: '#ffffff',
      weight: 2,
      fillColor: '#b91c1c',
      fillOpacity: 1
    }).bindTooltip('Passenger pickup').addTo(handle.map);

    handle.map.fitBounds(line.getBounds(), { padding: [24, 24], maxZoom: 15 });
    window.setTimeout(function () {
      try { handle.map.invalidateSize({ pan: false }); } catch (error) { /* panel closed */ }
    }, 100);
  }

  async function loadPickupRoute(root, refreshButton) {
    var routeUrl = root.dataset.routeUrl;
    if (!routeUrl || typeof window.fetch !== 'function') {
      setState('The Driver-to-pickup route endpoint is unavailable.', true);
      return;
    }

    if (refreshButton) refreshButton.disabled = true;
    setState('Checking Driver location freshness and pickup route…', false);
    var facts = byId('driverPickupRouteFacts');
    if (facts) facts.replaceChildren();

    try {
      var response = await window.fetch(routeUrl, {
        method: 'GET',
        credentials: 'same-origin',
        cache: 'no-store',
        headers: { Accept: 'application/json' }
      });

      if (response.status === 404) {
        throw new Error('No active assigned trip was found for this pickup route.');
      }
      if (response.status === 503) {
        throw new Error('A fresh Driver location or road route is unavailable. No substitute ETA was used.');
      }
      if (!response.ok) {
        throw new Error('The Driver-to-pickup route could not be verified.');
      }

      var payload = await response.json();
      if (!payload || payload.success !== true || !payload.data) {
        throw new Error('The Driver-to-pickup route response is invalid.');
      }

      var route = validatePickupRoute(payload.data);
      renderFacts(route);
      renderMap(root, route);
      setState('Showing the road route from your latest location to passenger pickup.', false);
    } catch (error) {
      setState(
        error && error.message
          ? error.message
          : 'The Driver-to-pickup route is unavailable. No substitute ETA was used.',
        true
      );
    } finally {
      if (refreshButton) refreshButton.disabled = false;
    }
  }

  function boot() {
    var root = byId('driverPickupRoute');
    if (!root || root.dataset.pickupRouteBooted === '1') return;
    root.dataset.pickupRouteBooted = '1';
    var button = byId('driverPickupRouteRefresh');
    if (button) button.addEventListener('click', function () {
      loadPickupRoute(root, button);
    });
    loadPickupRoute(root, button);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot, { once: true });
  } else {
    boot();
  }
})();
