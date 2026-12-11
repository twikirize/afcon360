import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ActivityIndicator, Text, View } from "react-native";
import { WebView } from "react-native-webview";
import {
  ActionButton,
  Panel,
  SectionTitle,
  StatusPill,
  palette
} from "@afcon360/mobile-ui";
import { authClient } from "../services/api";
import { requestForegroundDriverLocation } from "../location/permissions";

type Point = { latitude: number; longitude: number };

type RouteFacts = {
  distance_basis: string;
  distance_km: number;
  route_duration_s: number;
  pickup_eta_minutes?: number;
  pickup_eta_seconds?: number;
  route_provider: string;
  route_geometry: Point[];
  route_identity: string;
};

type RouteEnvelope = {
  success: boolean;
  data?: RouteFacts;
  error?: string;
  code?: string;
};

type MapConfig = {
  tile_url_template: string;
  tile_attribution: string;
  tile_source_label?: string;
  default_center: Point;
  default_zoom: number;
};

type MapConfigEnvelope = { success: boolean; data?: MapConfig };

function validPoint(point: unknown): point is Point {
  if (!point || typeof point !== "object") return false;
  const value = point as Record<string, unknown>;
  return (
    typeof value.latitude === "number" &&
    Number.isFinite(value.latitude) &&
    value.latitude >= -90 &&
    value.latitude <= 90 &&
    typeof value.longitude === "number" &&
    Number.isFinite(value.longitude) &&
    value.longitude >= -180 &&
    value.longitude <= 180
  );
}

function validateRoute(value: unknown, expectedBasis: string): RouteFacts {
  if (!value || typeof value !== "object") {
    throw new Error("The server did not return a verified road route.");
  }
  const route = value as Partial<RouteFacts>;
  if (
    route.distance_basis !== expectedBasis ||
    typeof route.distance_km !== "number" ||
    !Number.isFinite(route.distance_km) ||
    route.distance_km < 0 ||
    typeof route.route_duration_s !== "number" ||
    !Number.isFinite(route.route_duration_s) ||
    route.route_duration_s < 0 ||
    typeof route.route_provider !== "string" ||
    !route.route_provider.trim() ||
    typeof route.route_identity !== "string" ||
    !/^[a-f0-9]{64}$/i.test(route.route_identity) ||
    !Array.isArray(route.route_geometry) ||
    route.route_geometry.length < 2 ||
    route.route_geometry.length > 4096 ||
    !route.route_geometry.every(validPoint)
  ) {
    throw new Error("The server route could not be verified. No straight-line route is shown.");
  }
  if (
    expectedBasis === "driver_to_pickup_road_network" &&
    (typeof route.pickup_eta_minutes !== "number" ||
      !Number.isInteger(route.pickup_eta_minutes) ||
      route.pickup_eta_minutes < 0)
  ) {
    throw new Error("The server did not return a verified pickup ETA.");
  }
  return route as RouteFacts;
}

function errorMessage(error: unknown, fallback: string) {
  if (error && typeof error === "object" && "payload" in error) {
    const payload = (error as { payload?: unknown }).payload;
    if (payload && typeof payload === "object") {
      const value = payload as { error?: unknown; message?: unknown };
      if (typeof value.error === "string" && value.error.trim()) return value.error;
      if (typeof value.message === "string" && value.message.trim()) return value.message;
    }
  }
  return error instanceof Error ? error.message : fallback;
}

function safeScriptJson(value: unknown) {
  return JSON.stringify(value)
    .replace(/</g, "\\u003c")
    .replace(/>/g, "\\u003e")
    .replace(/&/g, "\\u0026");
}

function buildTripMapHtml(
  config: MapConfig,
  passengerRoute: RouteFacts | null,
  pickupRoute: RouteFacts | null
) {
  const payload = safeScriptJson({ config, passengerRoute, pickupRoute });
  return "<!doctype html>\n" +
    "<html>\n" +
    "<head>\n" +
    "  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no\">\n" +
    "  <link rel=\"stylesheet\" href=\"https://unpkg.com/leaflet@1.9.4/dist/leaflet.css\" integrity=\"sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=\" crossorigin=\"\">\n" +
    "  <style>html,body,#map{height:100%;width:100%;margin:0;padding:0;background:#eef3ef}body{font-family:Arial,sans-serif}.leaflet-control-attribution{font-size:9px}.map-error{padding:18px;color:#34443a;font-size:14px}</style>\n" +
    "  <script src=\"https://unpkg.com/leaflet@1.9.4/dist/leaflet.js\" integrity=\"sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=\" crossorigin=\"\"></script>\n" +
    "</head>\n" +
    "<body>\n" +
    "<div id=\"map\"><div class=\"map-error\">Loading verified trip routes…</div></div>\n" +
    "<script>\n" +
    "(function(){\n" +
    "  const data = " + payload + ";\n" +
    "  if (!window.L) { document.getElementById(\"map\").innerHTML = '<div class=\"map-error\">The map could not load. Verified route facts remain available below.</div>'; return; }\n" +
    "  const config = data.config;\n" +
    "  const map = L.map(\"map\", {zoomControl:true, attributionControl:true}).setView([config.default_center.latitude, config.default_center.longitude], config.default_zoom);\n" +
    "  L.tileLayer(config.tile_url_template, {maxZoom:19, attribution:config.tile_attribution}).addTo(map);\n" +
    "  const bounds = [];\n" +
    "  function drawRoute(route, color, label) {\n" +
    "    if (!route || !Array.isArray(route.route_geometry) || route.route_geometry.length < 2) return;\n" +
    "    const points = route.route_geometry.map(function(point) { return [point.latitude, point.longitude]; });\n" +
    "    const line = L.polyline(points, {color:color, weight:6, opacity:0.9, lineCap:\"round\", lineJoin:\"round\"}).addTo(map);\n" +
    "    line.bindTooltip(label, {sticky:true});\n" +
    "    const start = L.circleMarker(points[0], {radius:7, color:color, weight:2, fillColor:\"#ffffff\", fillOpacity:1}).addTo(map);\n" +
    "    const end = L.circleMarker(points[points.length - 1], {radius:7, color:color, weight:2, fillColor:color, fillOpacity:1}).addTo(map);\n" +
    "    start.bindPopup(label + \" · start\"); end.bindPopup(label + \" · end\");\n" +
    "    points.forEach(function(point) { bounds.push(point); });\n" +
    "  }\n" +
    "  drawRoute(data.passengerRoute, \"#087A4B\", \"Accepted passenger trip route\");\n" +
    "  drawRoute(data.pickupRoute, \"#C56B0A\", \"Separate Driver-to-pickup route\");\n" +
    "  if (bounds.length) map.fitBounds(bounds, {padding:[24,24], maxZoom:16});\n" +
    "  setTimeout(function(){ map.invalidateSize(); }, 150);\n" +
    "})();\n" +
    "</script>\n" +
    "</body>\n" +
    "</html>";
}

function formatDuration(seconds: number) {
  return Math.ceil(seconds / 60) + " min";
}

export function DriverTripRoutePanel({
  bookingReference,
  status
}: {
  bookingReference: string;
  status: string;
}) {
  const [mapConfig, setMapConfig] = useState<MapConfig | null>(null);
  const [passengerRoute, setPassengerRoute] = useState<RouteFacts | null>(null);
  const [pickupRoute, setPickupRoute] = useState<RouteFacts | null>(null);
  const [passengerError, setPassengerError] = useState<string | null>(null);
  const [pickupError, setPickupError] = useState<string | null>(null);
  const [mapError, setMapError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshingPickup, setRefreshingPickup] = useState(false);

  const canNavigateToPickup = ["assigned", "driver_en_route"].includes(status.toLowerCase());

  const loadMapConfig = useCallback(async () => {
    try {
      const response = await authClient.request<MapConfigEnvelope>(
        "/api/mobile/v1/driver/map-config",
        { cache: "no-store" }
      );
      const config = response.data;
      if (
        !response.success ||
        !config ||
        typeof config.tile_url_template !== "string" ||
        !config.tile_url_template.trim() ||
        !validPoint(config.default_center) ||
        typeof config.default_zoom !== "number" ||
        !Number.isFinite(config.default_zoom) ||
        typeof config.tile_attribution !== "string"
      ) {
        throw new Error("The route map settings could not be verified.");
      }
      setMapConfig(config);
      setMapError(null);
    } catch (error) {
      setMapConfig(null);
      setMapError(errorMessage(error, "The route map is unavailable."));
    }
  }, []);

  const loadPassengerRoute = useCallback(async () => {
    try {
      const response = await authClient.request<RouteEnvelope>(
        "/api/mobile/v1/driver/trips/" +
          encodeURIComponent(bookingReference) +
          "/route",
        { cache: "no-store" }
      );
      if (!response.success || !response.data) {
        throw new Error(response.error || "The accepted passenger route is unavailable.");
      }
      setPassengerRoute(validateRoute(response.data, "road_network"));
      setPassengerError(null);
    } catch (error) {
      setPassengerRoute(null);
      setPassengerError(errorMessage(error, "The accepted passenger route could not be loaded."));
    }
  }, [bookingReference]);

  const loadPickupRoute = useCallback(async () => {
    if (!canNavigateToPickup) {
      setPickupRoute(null);
      setPickupError("Pickup navigation ends when you arrive. The passenger trip route remains available.");
      return;
    }
    try {
      const response = await authClient.request<RouteEnvelope>(
        "/api/mobile/v1/driver/trips/" +
          encodeURIComponent(bookingReference) +
          "/pickup-route",
        { cache: "no-store" }
      );
      if (!response.success || !response.data) {
        throw new Error(response.error || "A fresh Driver-to-pickup route is unavailable.");
      }
      setPickupRoute(validateRoute(response.data, "driver_to_pickup_road_network"));
      setPickupError(null);
    } catch (error) {
      setPickupRoute(null);
      setPickupError(errorMessage(error, "A fresh Driver-to-pickup road route is unavailable."));
    }
  }, [bookingReference, canNavigateToPickup]);

  const refreshRoutes = useCallback(async () => {
    setLoading(true);
    await Promise.all([loadMapConfig(), loadPassengerRoute(), loadPickupRoute()]);
    setLoading(false);
  }, [loadMapConfig, loadPassengerRoute, loadPickupRoute]);

  useEffect(() => {
    void refreshRoutes();
  }, [refreshRoutes]);

  const refreshPickupFromCurrentLocation = async () => {
    setRefreshingPickup(true);
    try {
      const result = await requestForegroundDriverLocation();
      if (!result.granted) {
        throw new Error("Allow location while using AFCON360 Driver to refresh the pickup ETA.");
      }
      await authClient.request("/api/mobile/v1/driver/location", {
        method: "POST",
        body: {
          ...result.location,
          client_ts: result.location.observedAt
        }
      });
      await loadPickupRoute();
    } catch (error) {
      setPickupRoute(null);
      setPickupError(errorMessage(error, "Your current location could not be sent to refresh the pickup ETA."));
    } finally {
      setRefreshingPickup(false);
    }
  };

  const mapHtml = useMemo(
    () => mapConfig ? buildTripMapHtml(mapConfig, passengerRoute, pickupRoute) : undefined,
    [mapConfig, passengerRoute, pickupRoute]
  );

  return (
    <Panel>
      <View style={{ flexDirection:"row", alignItems:"center", justifyContent:"space-between", gap:8 }}>
        <SectionTitle>Verified road routes</SectionTitle>
        <StatusPill tone={passengerRoute ? "green" : "neutral"}>
          {passengerRoute ? "Passenger route verified" : "Route unavailable"}
        </StatusPill>
      </View>

      {passengerRoute ? (
        <View style={{ gap:4 }}>
          <Text style={{ color:palette.ink, fontSize:13, fontWeight:"800" }}>
            Passenger pickup to destination
          </Text>
          <Text style={{ color:palette.muted, fontSize:12, lineHeight:18 }}>
            {passengerRoute.distance_km.toFixed(2)} km · {formatDuration(passengerRoute.route_duration_s)} · {passengerRoute.route_provider}
          </Text>
          <Text style={{ color:palette.muted, fontSize:11, lineHeight:16 }}>
            This is the same route snapshot bound to the rider’s accepted fare.
          </Text>
        </View>
      ) : passengerError ? (
        <Text accessibilityRole="alert" style={{ color:"#9A3A2F", fontSize:12, lineHeight:18 }}>
          {passengerError}
        </Text>
      ) : null}

      <View style={{ height:250, overflow:"hidden", borderRadius:14, borderWidth:1, borderColor:palette.border }}>
        {loading || !mapHtml ? (
          <View style={{ flex:1, alignItems:"center", justifyContent:"center", gap:8 }}>
            {loading ? <ActivityIndicator color={palette.green} /> : null}
            <Text style={{ color:palette.muted, fontSize:12 }}>
              {loading ? "Loading route map…" : mapError || "The route map is unavailable. No substitute route is drawn."}
            </Text>
          </View>
        ) : (
          <WebView
            // Inline HTML requires the wildcard origin whitelist; keep all
            // subsequent top-level navigation inside the initial about:blank
            // document. Leaflet CSS/JS and raster tiles are subresource loads.
            originWhitelist={["*"]}
            source={{ html:mapHtml }}
            javaScriptEnabled
            setSupportMultipleWindows={false}
            onShouldStartLoadWithRequest={(request) => request.url === "about:blank"}
            onError={() => setMapError("The route map could not be loaded. Verified route facts remain available.")}
          />
        )}
      </View>

      {mapConfig?.tile_source_label ? (
        <Text style={{ color:palette.muted, fontSize:10 }}>
          Map tiles: {mapConfig.tile_source_label}
        </Text>
      ) : null}

      {canNavigateToPickup ? (
        <View style={{ gap:5 }}>
          <Text style={{ color:palette.ink, fontSize:13, fontWeight:"800" }}>
            Separate Driver-to-pickup road route
          </Text>
          {pickupRoute ? (
            <>
              <Text style={{ color:palette.muted, fontSize:12, lineHeight:18 }}>
                {pickupRoute.distance_km.toFixed(2)} km · pickup ETA {pickupRoute.pickup_eta_minutes} min · {pickupRoute.route_provider}
              </Text>
              <Text style={{ color:palette.muted, fontSize:11, lineHeight:16 }}>
                Calculated from your latest location. This ETA is not the passenger’s trip duration.
              </Text>
            </>
          ) : pickupError ? (
            <Text accessibilityRole="alert" style={{ color:"#9A3A2F", fontSize:12, lineHeight:18 }}>
              {pickupError}
            </Text>
          ) : null}
          <ActionButton
            label={refreshingPickup ? "Updating location…" : "Update my location and pickup ETA"}
            disabled={refreshingPickup}
            onPress={() => { void refreshPickupFromCurrentLocation(); }}
          />
        </View>
      ) : (
        <Text style={{ color:palette.muted, fontSize:11, lineHeight:16 }}>
          Driver-to-pickup ETA is not shown after arrival. The passenger route remains separate.
        </Text>
      )}

      <ActionButton
        label={loading ? "Refreshing routes…" : "Refresh passenger route"}
        disabled={loading}
        variant="secondary"
        onPress={() => { void refreshRoutes(); }}
      />
    </Panel>
  );
}
