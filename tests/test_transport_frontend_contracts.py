"""Cross-layer browser contract guards for the transport rider/driver UI."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def test_driver_offer_poller_consumes_standard_api_envelope():
    poller = _read("static/js/modules/transport/offer-poller.js")
    callback = _read("static/js/modules/transport/driver_offer_poll.js")
    assert "res.data && Array.isArray(res.data.offers)" in poller
    assert "res.offers || []" not in poller
    assert "res && res.data && res.data.offers" in callback


def test_driver_offer_refresh_baseline_advances_after_snapshot():
    callback = _read("static/js/modules/transport/driver_offer_poll.js")
    assert "baseline = nextKey;" in callback
    assert "baselineRefs = refsList(nextKey);" in callback


def test_post_confirmation_matching_does_not_infer_live_supply_from_quotes():
    matching = _read("static/js/modules/transport/rider_matching.js")
    template = _read("templates/transport/rides/show.html")
    assert "ride-options" not in matching
    assert "available_count" not in matching
    assert "No vehicles available nearby" not in matching
    assert "data-options-url" not in template
    assert "Driver and vehicle details appear after acceptance." in template
    assert "A driver and vehicle are confirmed only after a driver accepts." in template
    assert "var DRIVER_ACCEPTED =" in matching
    assert "if (DRIVER_ACCEPTED[st])" in matching
    assert "optionsUrl" not in matching


def test_wallet_commitment_requires_ready_status():
    service = _read("app/transport/services/ride_request_service.py")
    assert 'if str(method.get("status") or "").strip().lower() == "ready"' in service


def test_geo_tracking_has_owner_scoped_http_fallback():
    route = _read("app/geo/routes.py")
    client = _read("static/js/geo/geo-realtime.js")
    template = _read("templates/transport/rides/show.html")
    assert '@geo_bp.get("/api/booking/<booking_reference>/location")' in route
    assert "TrackingService.get_rider_tracking_subject(" in route
    assert "build_location_event(" in route
    assert "pollUrl: '/geo/api/booking/'" in template
    assert "function startPolling()" in client
    assert "sse-retry-budget-exhausted" in client
    assert "terminalState = error.terminalState || 'unavailable'" in client
    assert "auth-required" in client
    assert "access-denied" in client
    assert "Session expired — sign in again" in template
    assert "Location access denied" in template
    assert "Live tracking unavailable" in template
    assert 'response.headers["Cache-Control"] = "private, no-store, max-age=0"' in route
    assert 'response.headers["Vary"] = "Cookie"' in route


def test_request_first_tracker_polls_single_flight_and_stops_cleanly():
    template = _read("templates/transport/rides/request_show.html")
    assert "var inFlight = false;" in template
    assert "REQUEST_TIMEOUT_MS = 10000" in template
    assert "signal: controller ? controller.signal : undefined" in template
    assert "document.addEventListener('visibilitychange'" in template
    assert "window.setInterval(poll, 4000)" not in template
    assert "if (!stopped && !document.hidden) schedulePoll(nextDelay);" in template


def test_cancellation_copy_never_claims_a_refund_was_processed():
    template = _read("templates/transport/rides/show.html")
    assert "Calculated potential refund:" in template
    assert "No refund was processed; any eligible refund requires separate Wallet processing." in template
    assert "Refund due:" not in template


def test_rider_progress_includes_no_show_and_dispute_states():
    sync = _read("static/js/modules/transport/rider_status_sync.js")
    assert "'no_show'" in sync
    assert "'disputed'" in sync
    assert "No-show" in sync
    assert "Disputed — under review" in sync


def test_completed_trip_hides_the_live_driver_tracking_card():
    sync = _read("static/js/modules/transport/rider_status_sync.js")
    assert "status === 'completed' ? 'Trip Completed'" in sync
    assert "if (serverCard) serverCard.style.display = 'none';" in sync
    assert "if (serverCard) serverCard.style.display = '';" in sync

def test_driver_dashboard_map_uses_shared_geo_renderer_without_duplicate_publisher():
    template = _read("templates/transport/driver/driver_dashboard.html")
    route = _read("app/transport/routes.py")
    adapter = _read("static/js/modules/transport/driver-dashboard-map.js")
    assert "build_public_map_config(load_geo_config(current_app))" in route
    assert "map_config=map_config" in route
    assert 'id="driverMap"' in template
    assert 'data-geo-map-status="pending"' in template
    assert "cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.css" in template
    assert "cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.js" in template
    assert "js/geo/geo-map.js" in template
    assert "driver-dashboard-map.js" in template
    assert "maplibre" not in template.lower()
    assert "window.GeoMap.init" in adapter
    assert "navigator.geolocation.getCurrentPosition" in adapter
    # This adapter may fetch only the read-only, driver-scoped demand
    # snapshot. It never publishes location or starts a second GPS watch.
    # driver-dashboard.js remains the sole owner of server publishing.
    assert "container.dataset.demandUrl" in adapter
    assert "method: 'GET'" in adapter
    assert "credentials: 'same-origin'" in adapter
    assert "XMLHttpRequest" not in adapter
    assert "navigator.geolocation.watchPosition" not in adapter
    assert "driver_demand_cells" in template
    assert 'id="driverDemandRefreshBtn"' in template
    assert "last 24 hours" in adapter



def test_driver_map_search_uses_geo_geocoder_and_displays_attribution():
    template = _read("templates/transport/driver/driver_dashboard.html")
    adapter = _read("static/js/modules/transport/driver-dashboard-map.js")
    assert "url_for('geo.geocode_search')" in template
    assert 'id="driverMapSearch"' in template
    assert 'id="driverMapSearchBtn"' in template
    assert 'id="driverMapSearchResults"' in template
    assert 'id="driverMapAttribution"' in template
    assert "container.dataset.geocodeUrl" in adapter
    assert "payload.attribution" in adapter
    assert "credentials: 'same-origin'" in adapter
    assert "encodeURIComponent(query)" in adapter
    assert "button.textContent = String(item.label" in adapter
    assert "popupContent.textContent = label" in adapter


def test_driver_map_demand_filter_uses_only_real_aggregated_request_counts():
    template = _read("templates/transport/driver/driver_dashboard.html")
    adapter = _read("static/js/modules/transport/driver-dashboard-map.js")
    assert 'id="driverDemandFilter"' in template
    assert 'value="high"' in template
    assert 'value="medium"' in template
    assert 'value="low"' in template
    assert "function bandForCount(count)" in adapter
    assert "if (count >= 10) return 'high';" in adapter
    assert "if (count >= 6) return 'medium';" in adapter
    assert "return 'low';" in adapter
    assert "cell.request_count" in adapter
    assert "container.dataset.demandUrl" in adapter

def test_csrf_refresh_does_not_rotate_session_seed():
    app_init = _read("app/__init__.py")
    start = app_init.index("def issue_csrf_token():")
    end = app_init.index("@app.errorhandler(CSRFError)", start)
    refresh = app_init[start:end]
    assert "generate_csrf()" in refresh
    assert "session.pop('csrf_token'" not in refresh
    assert 'Cache-Control"] = "private, no-store, max-age=0"' in refresh
    assert 'Vary"] = "Cookie"' in refresh

def test_driver_cash_receipt_and_reserved_arrears_ui_are_explicit():
    template = _read("templates/transport/driver/driver_dashboard.html")
    client = _read("static/js/modules/transport/driver-dashboard.js")

    # Driver's explicit post-trip cash confirmation is the only UI action
    # that asks Wallet to issue the system receipt.
    assert "Confirm cash received" in template
    assert "/payment/confirm-cash" in template
    assert "response.data.cash_receipt" in client
    assert "receipt.receipt_number" in client
    assert "Cash receipt ' + receiptNumber + ' issued" in client
    assert "cash was paid directly to you" in client

    # Once an old cash debt is reserved against a future digital ride,
    # the driver must not be offered another manual payment or cash handover.
    assert "{% if item.recovery_reserved %}" in template
    assert "{% if not item.recovery_reserved %}" in template
    assert "Reserved for recovery from upcoming digital earnings" in template
    owner_share_ui = template.split(
        "{% if settlement.get('cash_vehicle_owner_items') %}", 1
    )[1].split(
        "{% if settlement.get('cash_vehicle_owner_funded_items') %}", 1
    )[0]
    assert owner_share_ui.index("{% if not item.recovery_reserved %}") < owner_share_ui.index(
        "driver_pay_cash_vehicle_owner_share"
    )
    assert "do not pay or hand them over again" in template

def test_driver_trip_history_exposes_only_verified_cash_receipt_fields():
    service = _read("app/transport/services/booking_service.py")
    template = _read("templates/transport/driver/driver_dashboard.html")

    assert 'raw_receipt.get("collection_channel") == "direct_cash_to_driver"' in service
    assert "receipt_driver_profile_id == completed_driver_profile_id" in service
    assert 'receipt_number.startswith("TRC-")' in service
    assert '"cash_receipt": cash_receipt' in service
    assert "b.cash_receipt.receipt_number" in template
    assert "b.cash_receipt.amount" in template


def test_rider_my_trips_and_driver_all_trips_keep_cash_receipt_accessible():
    rider_panel = _read("templates/transport/bookings/_trips_panel.html")
    driver_panel = _read("templates/transport/driver/driver_dashboard.html")
    booking_projection = _read("app/transport/services/booking_service.py")

    assert '"cash_receipt": cash_receipt' in booking_projection
    assert 'metadata.get("wallet_invoice_status")' in booking_projection
    assert 'receipt_driver_id == completed_driver_id' in booking_projection
    assert 'data-cash-receipt-number="{{ ride.cash_receipt.receipt_number }}"' in rider_panel
    assert "View trip & receipt" in rider_panel
    assert "Paid directly to the driver" in rider_panel
    assert 'data-cash-receipt-number="{{ b.cash_receipt.receipt_number }}"' in driver_panel
    assert "Cash paid directly to you" in driver_panel
    rider_web_route = _read("app/transport/routes.py")
    rider_api_route = _read("app/transport/api/booking_routes.py")
    assert "service_reference=invoice_reference" in rider_web_route
    assert 'cash_receipt["booking_reference"] = str(booking_model.booking_reference)' in rider_web_route
    assert 'cash_receipt["booking_reference"] = str(booking.booking_reference)' in rider_api_route



def test_mobile_trip_history_contracts_expose_only_safe_cash_receipt_summaries():
    mobile_api = _read("app/auth/mobile_api.py")
    booking_service = _read("app/transport/services/booking_service.py")

    assert 'if isinstance(row.get("cash_receipt"), dict):' in mobile_api
    assert 'item["cash_receipt"] = row["cash_receipt"]' in mobile_api
    assert 'trip_item["cash_receipt"] = row["cash_receipt"]' in mobile_api
    assert 'metadata.get("wallet_invoice_status")' in booking_service
    assert 'receipt_driver_profile_id == completed_driver_profile_id' in booking_service
    assert 'raw_receipt.get("wallet_invoice_id") or "") == invoice_id' in booking_service
