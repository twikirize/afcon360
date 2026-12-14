"""Rider quote-bound road-route display contract checks."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _read(path):
    return (ROOT / path).read_text(encoding="utf-8-sig")


def test_rider_page_loads_quote_bound_route_display_without_preview_endpoint():
    template = _read("templates/transport/new_home.html")
    assert "css/modules/transport/road-route-preview.css" in template
    assert "js/modules/transport/road-route-preview.js" in template
    assert 'id="roadRouteSummary"' in template
    assert "transport_api.route_preview" not in template
    assert 'id="roadRouteRetry"' not in template
    assert "afcon360:ride-route-inputs-changed" in template
    assert "afcon360:fare-route-resolved" in template


def test_route_display_client_only_consumes_quote_route_and_never_requests_routing():
    client = _read("static/js/modules/transport/road-route-preview.js")
    assert "afcon360:fare-route-resolved" in client
    assert "afcon360:ride-route-inputs-changed" in client
    assert "window.__mapRenderRoadRoute(data.route_geometry)" in client
    assert "window.__mapClearRoadRoute()" in client
    assert "distance_basis !== 'road_network'" in client
    assert "route_identity" in client
    assert "route_provider" in client
    assert "fetch(" not in client
    assert "XMLHttpRequest" not in client
    assert "AbortController" not in client
    assert "valhalla" not in client.lower()
    assert "straight_line" not in client


def test_route_display_invalidates_stale_geometry_when_endpoints_change():
    client = _read("static/js/modules/transport/road-route-preview.js")
    assert "function readEndpointKey()" in client
    assert "function handleEndpointChange()" in client
    assert "nextEndpointKey === lastEndpointKey" in client
    assert "clearRenderedRoute();" in client
    assert "setState('idle', '', '')" in client


def test_rider_map_draws_only_provider_geometry_not_endpoint_connector():
    template = _read("templates/transport/new_home.html")
    start = template.index("window.__mapRenderRoadRoute = function(geometry)")
    end = template.index("function writeFields()", start)
    map_adapter = template[start:end]
    assert "L.polyline(points" in map_adapter
    assert "point.latitude" in map_adapter
    assert "point.longitude" in map_adapter
    assert "L.polyline([[p.lat, p.lng], [d.lat, d.lng]]" not in template
    assert "dashArray: '8 8'" not in template
    assert "afcon360:ride-route-inputs-changed" in template


def test_route_display_is_responsive_and_identifies_the_quote_bound_route():
    css = _read("static/css/modules/transport/road-route-preview.css")
    template = _read("templates/transport/new_home.html")
    client = _read("static/js/modules/transport/road-route-preview.js")
    assert "@media (max-width: 420px)" in css
    assert '.road-route-summary[hidden]' in css
    assert "Preliminary road route" not in client
    assert "This is the exact road route used to calculate the fare options" in client
    assert "fare estimates continue to use straight-line distance" not in template


def test_ride_options_enforces_service_area_and_uses_one_server_road_measurement():
    ride_options = _read("app/transport/api/ride_options_routes.py")
    area_check = ride_options.index("assess_service_area_trip(")
    unsupported_check = ride_options.index('if not service_area.get("supported")')
    route_measurement = ride_options.index("measure_road_route(pickup, dropoff)")
    assert 0 <= area_check < unsupported_check < route_measurement
    assert 'service="transport"' in ride_options
    assert 'distance_basis = route["distance_basis"]' in ride_options
    assert "build_route_snapshot(" in ride_options
    assert 'route_geometry=route["geometry"]' in ride_options
    assert 'route_duration_s=route["duration_s"]' in ride_options
    assert 'route_provider=route_snapshot["route_provider"]' in ride_options
    assert 'route_geometry=route_snapshot["route_geometry"]' in ride_options
    assert '"route_identity": route_snapshot["route_identity"]' in ride_options
    assert "issue_fare_quote(" in ride_options
    assert "straight_line" not in ride_options



def test_website_ignores_late_quote_responses_for_changed_ride_inputs():
    template = _read("templates/transport/new_home.html")
    assert "var rideOptionsRequestSequence = 0;" in template
    assert "function currentRideOptionsInputKey()" in template
    assert "state.svcType || 'on_demand'" in template
    assert "state.vip ? 'vip' : 'standard'" in template
    assert "requestSequence !== rideOptionsRequestSequence" in template
    assert "requestInputKey !== currentRideOptionsInputKey()" in template
    assert "document.dispatchEvent(new CustomEvent('afcon360:fare-route-resolved'" in template
