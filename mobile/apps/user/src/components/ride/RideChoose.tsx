import React, { useCallback, useState } from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from "react-native";
import { colors, spacing, radii, typography } from "../../theme/tokens";
import {
  PamojaActionButton as ActionButton,
  PamojaPanel as Panel,
  PamojaSectionTitle as SectionTitle,
} from "../PamojaScreen";
import { VehicleCard } from "./VehicleCard";
import { Map } from "../maps/MapProvider";
import type { Place, Quote, RoadRoutePoint } from "./types";

type RideChooseProps = {
  quotes: Quote[];
  selectedQuote: Quote | null;
  pickup: Place | null;
  dropoff: Place | null;
  distanceKm: number | null;
  durationSeconds: number | null;
  routeGeometry: RoadRoutePoint[] | null;
  routeProvider: string | null;
  loadingQuotes: boolean;
  quoteError: string | null;
  onQuoteSelect: (quote: Quote) => void;
  onContinue: () => void;
  onBack: () => void;
};

export function RideChoose({
  quotes,
  selectedQuote,
  pickup,
  dropoff,
  distanceKm,
  durationSeconds,
  routeGeometry,
  routeProvider,
  loadingQuotes,
  quoteError,
  onQuoteSelect,
  onContinue,
  onBack,
}: RideChooseProps) {
  const [routeMapUnavailable, setRouteMapUnavailable] = useState(false);
  const onMapReady = useCallback(() => setRouteMapUnavailable(false), []);
  const onMapError = useCallback(() => setRouteMapUnavailable(true), []);
  const onMapMessage = useCallback(() => undefined, []);
  const durationMinutes = durationSeconds == null ? null : Math.max(0, Math.ceil(durationSeconds / 60));
  const durationLabel = durationMinutes == null
    ? null
    : durationMinutes >= 60
      ? Math.floor(durationMinutes / 60) + "h " + (durationMinutes % 60) + "m"
      : durationMinutes + " min";

  return (
    <Panel>
      <SectionTitle>Choose a vehicle class</SectionTitle>
      <View style={styles.roadRouteCard}>
        <View style={styles.roadRouteMap}>
          <Map
            pickup={pickup}
            dropoff={dropoff}
            routeGeometry={routeGeometry}
            onMapReady={onMapReady}
            onMapError={onMapError}
            onMapMessage={onMapMessage}
            style={styles.roadRouteMapSurface}
            testID="ride-road-route-map"
          />
          {routeMapUnavailable ? (
            <View style={styles.roadRouteMapUnavailable}>
              <Text style={styles.roadRouteMapUnavailableText}>
                Map tiles are unavailable. The road distance and fare remain verified by GEO.
              </Text>
            </View>
          ) : null}
        </View>
        <Text style={styles.roadRouteTitle}>
          Driving route · {distanceKm != null ? Number(distanceKm).toFixed(1) + " km" : "distance unavailable"}
          {durationLabel ? " · approx. " + durationLabel : ""}
        </Text>
        {routeProvider ? <Text style={styles.helperText}>Route provider: {routeProvider}</Text> : null}
        <Text style={styles.helperText}>This map displays the road geometry returned with the signed fare options. No straight-line distance is used for pricing.</Text>
      </View>
      <Text style={styles.helperText}>
        Only vehicle classes with currently matchable online Drivers and active assigned vehicles are shown.
        Availability is a snapshot, not a reservation; the selected class is checked again when you confirm.
      </Text>
      {loadingQuotes && <ActivityIndicator color={colors.brand.green} size="large" style={styles.centered} />}
      {quoteError && <Text style={styles.errorText}>{quoteError}</Text>}
      {quotes.map(quote => (
        <VehicleCard
          key={quote.vehicle_class}
          quote={quote}
          selected={selectedQuote?.vehicle_class === quote.vehicle_class}
          onPress={() => onQuoteSelect(quote)}
        />
      ))}
      {!loadingQuotes && !quoteError && quotes.length === 0 && (
        <Text style={styles.helperText}>No fare options are available yet for this route.</Text>
      )}
      <Text style={styles.helperText}>
        These signed quotes use the same road route shown above. No Driver has been contacted and no search has started.
        Confirmation rechecks the selected class before creating your ride. Scheduled pickups are checked again near the pickup window.
      </Text>
      <ActionButton
        label="Review Booking"
        disabled={!selectedQuote || loadingQuotes}
        onPress={onContinue}
      />
      <Pressable onPress={onBack} style={styles.secondaryButton} hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}>
        <Text style={styles.secondaryButtonText}>Edit trip details</Text>
      </Pressable>
    </Panel>
  );
}

const styles = StyleSheet.create({
  roadRouteCard: { marginTop: spacing.sm, marginBottom: spacing.sm, padding: spacing.sm, borderRadius: radii.lg, backgroundColor: colors.surface.canvas, borderWidth: 1, borderColor: colors.border, gap: spacing.xs },
  roadRouteMap: { position: "relative", height: 190, overflow: "hidden", borderRadius: radii.md, backgroundColor: colors.surface.canvas },
  roadRouteMapSurface: { flex: 1 },
  roadRouteMapUnavailable: { ...StyleSheet.absoluteFill, alignItems: "center", justifyContent: "center", padding: spacing.lg, backgroundColor: "rgba(248,250,248,0.94)" },
  roadRouteMapUnavailableText: { color: colors.text.ink, fontSize: 12, fontWeight: "700", textAlign: "center" },
  roadRouteTitle: { color: colors.text.ink, fontSize: 14, fontWeight: "900" },
  centered: { alignSelf: "center", marginVertical: spacing.lg },
  helperText: { color: colors.text.muted, fontSize: typography.caption.fontSize, lineHeight: typography.caption.lineHeight, marginTop: spacing.xs },
  errorText: { color: colors.status.error, fontSize: typography.caption.fontSize, lineHeight: typography.caption.lineHeight, marginTop: spacing.sm },
  secondaryButton: { alignSelf: "center", marginTop: spacing.md, paddingVertical: spacing.sm, paddingHorizontal: spacing.lg },
  secondaryButtonText: { color: colors.brand.green, fontSize: 13, fontWeight: "800" },
});

export default RideChoose;