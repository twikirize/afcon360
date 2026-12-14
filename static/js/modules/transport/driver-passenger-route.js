/* AFCON360 Driver — accepted passenger-trip route display.
 *
 * This map is intentionally separate from the driver's last-known location
 * map and from any driver-to-pickup navigation/ETA. It renders only the
 * server-stored road route bound to the fare accepted by the Rider.
 */
(function () {
  'use strict';

  var MAX_ROUTE_POINTS = 4096;
  var IDENTITY_PATTERN = /^[a-f0-9]{64}$/;

  function byId(id) {
    return document.getElementById(id);
  }

  function setState(message, isError) {
    var state = byId('driverPassengerRouteState');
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

  function validateRoute(data) {
    if (!data || data.distance_basis !== 'road_network') {
      throw new Error('The server did not return a passenger road route.');
    }

    var distanceKm = Number(data.distance_km);
    var durationSeconds = Number(data.route_duration_s);
    if (!Number.isFinite(distanceKm) || distanceKm <= 0 ||
        !Number.isFinite(durationSeconds) || durationSeconds <= 0) {
      throw new Error('The passenger route measurements are invalid.');
    }

    if (typeof data.route_provider !== 'string' ||
        !data.route_provider.trim() ||
        data.route_provider.trim().toLowerCase() === 'unresolved') {
      throw new Error('The passenger route provider is not verified.');
    }

    if (typeof data.route_identity !== 'string' ||
        !IDENTITY_PATTERN.test(data.route_identity)) {
      throw new Error('The passenger route identity is invalid.');
    }

    if (!Array.isArray(data.route_geometry) ||
        data.route_geometry.length < 2 ||
        data.route_geometry.length > MAX_ROUTE_POINTS) {
      throw new Error('The passenger route geometry is unavailable.');
    }

    var points = data.route_geometry.map(function (point) {
      var latitude = finiteCoordinate(point && point.latitude, -90, 90);
      var longitude = finiteCoordinate(point && point.longitude, -180, 180);
      if (latitude === null || longitude === null) {
        throw new Error('The passenger route contains invalid coordinates.');
      }
      return [latitude, longitude];
    });

    var durationMinutes = Number(data.estimated_duration_minutes);
    if (!Number.isFinite(durationMinutes) || durationMinutes <= 0) {
      durationMinutes = Math.ceil(durationSeconds / 60);
    }

    return {
      points: points,
      distanceKm: distanceKm,
      durationMinutes: durationMinutes
    };
  }

  function renderFacts(route) {
    var container = byId('driverPassengerRouteFacts');
    if (!container) return;
    container.replaceChildren();

    var distance = document.createElement('span');
    distance.textContent = 'Passenger road distance: ' +
      route.distanceKm.toFixed(1) + ' km';

    var duration = document.createElement('span');
    duration.textContent = 'Estimated passenger trip: ' +
      Math.round(route.durationMinutes) + ' min';

    container.appendChild(distance);
    container.appendChild(duration);
  }

  function renderMap(root, route) {
    var container = byId('driverPassengerRouteMap');
    if (!container) {
      throw new Error('The passenger route map container is missing.');
    }
    if (!window.GeoMap || typeof window.GeoMap.init !== 'function' ||
        !window.L || typeof window.L.polyline !== 'function') {
      throw new Error('The shared map renderer is unavailable.');
    }

    var mapHandle = window.GeoMap.init(container.id, {
      tileUrl: root.dataset.tileUrl || '',
      attribution: root.dataset.tileAttribution || '',
      center: {
        latitude: route.points[0][0],
        longitude: route.points[0][1]
      },
      zoom: 12,
      markers: []
    });

    if (!mapHandle || mapHandle.status !== 'rendered' || !mapHandle.map) {
      throw new Error('The passenger route map could not be initialized.');
    }

    var routeLine = window.L.polyline(route.points, {
      color: '#1d4ed8',
      weight: 5,
      opacity: 0.88,
      lineCap: 'round',
      lineJoin: 'round'
    }).addTo(mapHandle.map);

    window.L.circleMarker(route.points[0], {
      radius: 6,
      color: '#ffffff',
      weight: 2,
      fillColor: '#15803d',
      fillOpacity: 1
    }).bindTooltip('Passenger pickup').addTo(mapHandle.map);

    window.L.circleMarker(route.points[route.points.length - 1], {
      radius: 6,
      color: '#ffffff',
      weight: 2,
      fillColor: '#b91c1c',
      fillOpacity: 1
    }).bindTooltip('Passenger destination').addTo(mapHandle.map);

    mapHandle.map.fitBounds(routeLine.getBounds(), {
      padding: [24, 24],
      maxZoom: 15
    });

    window.setTimeout(function () {
      try {
        mapHandle.map.invalidateSize({ pan: false });
      } catch (error) {
        /* A route panel can be removed during a workspace navigation. */
      }
    }, 100);
  }

  async function loadPassengerRoute(root, refreshButton) {
    var routeUrl = root.dataset.routeUrl;
    if (!routeUrl || typeof window.fetch !== 'function') {
      setState('The assigned passenger route endpoint is unavailable.', true);
      return;
    }

    if (refreshButton) refreshButton.disabled = true;
    setState('Verifying the accepted passenger route…', false);

    var facts = byId('driverPassengerRouteFacts');
    if (facts) facts.replaceChildren();

    try {
      var response = await window.fetch(routeUrl, {
        method: 'GET',
        credentials: 'same-origin',
        cache: 'no-store',
        headers: { Accept: 'application/json' }
      });

      if (response.status === 404) {
        throw new Error('No active passenger route is assigned to this Driver trip.');
      }
      if (response.status === 503) {
        throw new Error('The accepted passenger route is temporarily unavailable. No substitute route was drawn.');
      }
      if (!response.ok) {
        throw new Error('The accepted passenger route could not be verified.');
      }

      var payload = await response.json();
      if (!payload || payload.success !== true || !payload.data) {
        throw new Error('The accepted passenger route response is invalid.');
      }

      var route = validateRoute(payload.data);
      renderFacts(route);
      renderMap(root, route);
      setState('Showing the passenger route attached to the accepted fare.', false);
    } catch (error) {
      setState(
        error && error.message
          ? error.message
          : 'The passenger route could not be loaded. No substitute route was drawn.',
        true
      );
    } finally {
      if (refreshButton) refreshButton.disabled = false;
    }
  }

  function boot() {
    var root = byId('driverPassengerRoute');
    if (!root || root.dataset.routeBooted === '1') return;
    root.dataset.routeBooted = '1';

    var refreshButton = byId('driverPassengerRouteRefresh');
    if (refreshButton) {
      refreshButton.addEventListener('click', function () {
        loadPassengerRoute(root, refreshButton);
      });
    }
    loadPassengerRoute(root, refreshButton);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot, { once: true });
  } else {
    boot();
  }
})();
