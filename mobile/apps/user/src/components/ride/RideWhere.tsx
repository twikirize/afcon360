import React, { useCallback, useEffect, useRef, useState } from "react";
import type { ComponentRef } from "react";
import {
  ActivityIndicator,
  Keyboard,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
  useWindowDimensions,
} from "react-native";
import { BlurTargetView } from "expo-blur";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import Svg, { Circle, Path } from "react-native-svg";
import { colors, radii } from "../../theme/tokens";
import { GlassView } from "../GlassView";
import { PlaceSearchField } from "./PlaceSearchField";
import { ScheduleSelector } from "./ScheduleSelector";
import { Map } from "../maps/MapProvider";
import { validLocalSchedule } from "./utils";
import type { Place, RideSchedule, RideServiceType, RideVip } from "./types";

type RideWhereProps = {
  pickup: Place | null;
  dropoff: Place | null;
  pickupText: string;
  dropoffText: string;
  serviceType: RideServiceType;
  vip: RideVip;
  schedule: RideSchedule;
  scheduledAt: string;
  locationBusy: boolean;
  locationMessage: string | null;
  reverseAttribution: string | null;
  onPickupTextChange: (value: string) => void;
  onDropoffTextChange: (value: string) => void;
  onPickupSelect: (place: Place) => void;
  onDropoffSelect: (place: Place) => void;
  onUseCurrentLocation: () => void;
  onSwapLocations: () => void;
  onServiceTypeChange: (serviceType: RideServiceType, vip: RideVip) => void;
  onScheduleChange: (schedule: RideSchedule) => void;
  onScheduledAtChange: (value: string) => void;
  onContinue: () => void;
  resetCommitment: () => void;
  onMapMessage: (message: any) => void;
  popularDestinations?: string[];
};

function LocationPin({ color }: { color: string }) {
  return (
    <Svg width={21} height={24} viewBox="0 0 24 28" fill="none">
      <Path
        d="M12 26s9-8.4 9-15A9 9 0 1 0 3 11c0 6.6 9 15 9 15Z"
        fill={color}
      />
      <Circle cx={12} cy={11} r={3.2} fill="#FFFFFF" />
    </Svg>
  );
}

/** AFCON360 rider picker: floating search, map and fixed booking sheet. */
export function RideWhere({
  pickup,
  dropoff,
  pickupText,
  dropoffText,
  schedule,
  scheduledAt,
  locationBusy,
  locationMessage,
  onPickupTextChange,
  onDropoffTextChange,
  onPickupSelect,
  onDropoffSelect,
  onUseCurrentLocation,
  onSwapLocations,
  onScheduleChange,
  onScheduledAtChange,
  onContinue,
  resetCommitment,
  onMapMessage,
  popularDestinations = [
    "Mandela National Stadium, Namboole",
    "Lugogo Cricket Oval, Kampala",
    "Nile Independence Stadium",
  ],
}: RideWhereProps) {
  const { height } = useWindowDimensions();
  // The screen is edge to edge, so the sheet bottom sits behind the system
  // navigation bar unless this screen owns the bottom inset itself.
  const insets = useSafeAreaInsets();
  const compact = height < 760;
  const veryCompact = height < 680;
  // The brand row, the service-type block and the floating locate pill are not
  // part of this screen, so the sheet carries only the schedule and the action.
  const sheetHeight = veryCompact ? 210 : compact ? 232 : height < 860 ? 252 : 272;
  // Two label and input pairs need about 164dp; the popular-destination row
  // adds about 58dp below the destination field.
  const searchHeight = veryCompact ? 232 : compact ? 238 : 244;
  const mapOverlap = veryCompact ? 60 : 78;
  const mapTop = 10 + searchHeight - mapOverlap;
  const mapBottom = sheetHeight - mapOverlap;

  // The software keyboard takes the window down to roughly the brand row plus
  // the action bar. While a field owns the keyboard the search card takes the
  // room and the sheet keeps only its action bar, so the results the rider is
  // reading and the next step both stay on screen.
  const [activeField, setActiveField] = useState<"pickup" | "destination" | null>(null);
  const searchMode = activeField !== null;

  // This build draws edge to edge and its Android window is not resized for the
  // keyboard, so the overlay lifts by whatever the keyboard covers. When a
  // device does resize the window, the shrink is subtracted and nothing doubles.
  const [keyboardHeight, setKeyboardHeight] = useState(0);
  const idleWindowHeight = useRef(height);
  useEffect(() => {
    if (keyboardHeight === 0) idleWindowHeight.current = height;
  }, [height, keyboardHeight]);
  useEffect(() => {
    const shown = Keyboard.addListener("keyboardDidShow", event =>
      setKeyboardHeight(Math.max(0, Math.round(event.endCoordinates.height))));
    const hidden = Keyboard.addListener("keyboardDidHide", () => {
      setKeyboardHeight(0);
      // Dismissing the keyboard with the back gesture does not always blur the
      // field, and search mode exists only while the keyboard is up.
      setActiveField(null);
    });
    return () => {
      shown.remove();
      hidden.remove();
    };
  }, []);
  const keyboardInset = Math.max(
    0,
    keyboardHeight - Math.max(0, idleWindowHeight.current - height)
  );

  const mapBlurTarget = useRef<ComponentRef<typeof View>>(null!);
  const [mapReady, setMapReady] = useState(false);
  const [mapError, setMapError] = useState<string | null>(null);
  const [mapReloadKey, setMapReloadKey] = useState(0);

  const handleMapReady = useCallback(() => {
    setMapReady(true);
    setMapError(null);
  }, []);

  const handleMapError = useCallback((error: string) => {
    setMapReady(false);
    setMapError(error);
  }, []);

  const handleMapMessage = useCallback((message: any) => {
    if (message.type === "map_ready" || message.type === "map_tiles_ready") {
      handleMapReady();
      return;
    }
    onMapMessage(message);
  }, [handleMapReady, onMapMessage]);

  const retryMap = useCallback(() => {
    setMapError(null);
    setMapReady(false);
    setMapReloadKey(key => key + 1);
  }, []);

  const handlePopularDestination = useCallback((name: string) => {
    onDropoffTextChange(name);
    resetCommitment();
  }, [onDropoffTextChange, resetCommitment]);

  const scheduleValid = schedule === "now" || validLocalSchedule(scheduledAt);
  const canContinue = Boolean(pickup && dropoff && scheduleValid);
  const ctaHint = !pickup && !dropoff
    ? "Select pickup + destination to continue. Your fare appears next."
    : !pickup
      ? "Select a pickup point to continue."
      : !dropoff
        ? "Select a destination to continue."
        : !scheduleValid
          ? "Enter a valid pickup date and time."
          : "Fare and ride options are shown next. Nothing is charged yet.";

  return (
    <View style={styles.root}>
      <BlurTargetView
        ref={mapBlurTarget}
        style={[styles.mapLayer, { top: mapTop, bottom: mapBottom }]}
      >
        {mapError ? (
          // A failed map keeps only its neutral background. The status and the
          // retry action live in the gap row; centring them in this box put them
          // behind the search card and the sheet at 360x640.
          <View style={styles.mapFallback} />
        ) : (
          <Map
            key={mapReloadKey}
            pickup={pickup}
            dropoff={dropoff}
            onMapMessage={handleMapMessage}
            onMapReady={handleMapReady}
            onMapError={handleMapError}
            style={styles.map}
            testID="ride-request-map"
          />
        )}

        {!mapReady && !mapError ? (
          <View style={styles.mapLoading} pointerEvents="none">
            <Text style={styles.mapLoadingText}>Loading map…</Text>
          </View>
        ) : null}
      </BlurTargetView>

      <View
        style={[styles.overlay, { paddingBottom: 7 + insets.bottom + keyboardInset }]}
        pointerEvents="box-none"
      >
        <GlassView
          radius={23}
          blurAmount={24}
          blurTarget={mapBlurTarget}
          tint="rgba(255,255,255,0.72)"
          style={[styles.searchCard, searchMode ? styles.searchCardExpanded : { height: searchHeight }]}
          contentStyle={styles.searchGlassContent}
        >
          <ScrollView
            style={styles.searchScroll}
            contentContainerStyle={styles.searchScrollContent}
            keyboardShouldPersistTaps="handled"
            nestedScrollEnabled
            showsVerticalScrollIndicator={false}
          >
            <PlaceSearchField
              label="Pickup"
              value={pickupText}
              placeholder="Search pickup"
              onValue={onPickupTextChange}
              onSelect={onPickupSelect}
              onFocus={() => setActiveField("pickup")}
              onBlur={() => setActiveField(current => (current === "pickup" ? null : current))}
              leading={<LocationPin color="#29A96B" />}
              trailing={
                <View style={styles.pickupActions}>
                  <Pressable
                    accessibilityRole="button"
                    accessibilityLabel="Use my current location as pickup"
                    accessibilityState={{ disabled: locationBusy }}
                    disabled={locationBusy}
                    onPress={onUseCurrentLocation}
                    style={styles.fieldAction}
                    hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
                  >
                    {locationBusy ? (
                      <ActivityIndicator color={colors.brand.emerald} size="small" />
                    ) : (
                      <Text style={styles.fieldActionGlyph}>◎</Text>
                    )}
                  </Pressable>
                  <Pressable
                    accessibilityRole="button"
                    accessibilityLabel="Swap pickup and destination"
                    onPress={onSwapLocations}
                    style={styles.fieldAction}
                    hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
                  >
                    <Text style={styles.fieldActionGlyph}>↕</Text>
                  </Pressable>
                </View>
              }
            />
            <PlaceSearchField
              label="Destination"
              value={dropoffText}
              placeholder="Where to?"
              onValue={onDropoffTextChange}
              onSelect={onDropoffSelect}
              onFocus={() => setActiveField("destination")}
              onBlur={() => setActiveField(current => (current === "destination" ? null : current))}
              leading={<LocationPin color="#DF645C" />}
            />

            <Text style={styles.popularLabel}>Popular destinations</Text>
            <ScrollView
              horizontal
              showsHorizontalScrollIndicator={false}
              contentContainerStyle={styles.chips}
              keyboardShouldPersistTaps="handled"
            >
              {popularDestinations.map((name, index) => (
                <Pressable
                  key={name}
                  accessibilityRole="button"
                  accessibilityLabel={"Search " + name + " as destination"}
                  onPress={() => handlePopularDestination(name)}
                  style={styles.chip}
                  hitSlop={{ top: 6, bottom: 6, left: 6, right: 6 }}
                >
                  <Text style={styles.chipIcon}>{["▤", "⚽", "△"][index] ?? "•"}</Text>
                  <Text style={styles.chipText} numberOfLines={1}>
                    {["Namboole Stadium", "Lugogo Oval", "Nile Independence"][index] ?? name}
                  </Text>
                </Pressable>
              ))}
            </ScrollView>

            {(pickup || dropoff) ? (
              <Text style={styles.sourceText}>
                {[pickup, dropoff].filter(Boolean).map(place => {
                  const label = place === pickup ? "Pickup" : "Destination";
                  const source = place!.source === "gps"
                    ? "current device location"
                    : place!.source === "map"
                      ? "selected on map"
                      : "verified search result";
                  return label + ": " + source;
                }).join("  ·  ")}
              </Text>
            ) : null}
          </ScrollView>
        </GlassView>

        {!searchMode ? (
          <View style={styles.mapGap} pointerEvents="box-none">
            {locationMessage ? (
              // The card is a fixed-height scroll view, so a status line placed
              // inside it sat below the fold at 360x640 and the rider saw a
              // button that appeared to do nothing. The map band is the one
              // region that is always visible above the sheet.
              <View
                style={styles.mapStatus}
                accessibilityRole="summary"
                accessibilityLiveRegion="polite"
              >
                <Text style={styles.mapStatusText} numberOfLines={3}>{locationMessage}</Text>
              </View>
            ) : null}
            {mapError ? (
              <View style={styles.mapStatus} accessibilityRole="summary">
                <Text style={styles.mapStatusText} numberOfLines={2}>
                  Map unavailable. Search for a place or use your current location.
                </Text>
                <Pressable
                  accessibilityRole="button"
                  accessibilityLabel="Retry loading the map"
                  onPress={retryMap}
                  style={styles.mapRetry}
                  hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
                >
                  <Text style={styles.mapRetryText}>Retry map</Text>
                </Pressable>
              </View>
            ) : null}
          </View>
        ) : null}

        {!searchMode && !mapError ? (
          <Text style={styles.mapFootnote} numberOfLines={1} pointerEvents="none">
            © OpenStreetMap contributors · Driving route and road distance appear with ride options
          </Text>
        ) : null}

        <GlassView
          radius={28}
          blurAmount={22}
          blurTarget={mapBlurTarget}
          tint="rgba(255,255,255,0.72)"
          style={[styles.sheet, { height: sheetHeight }, searchMode && styles.hidden]}
          contentStyle={styles.sheetInner}
        >
          <View style={styles.sheetHandle} />
          <ScrollView
            style={styles.sheetScroll}
            contentContainerStyle={styles.sheetScrollContent}
            keyboardShouldPersistTaps="handled"
            nestedScrollEnabled
            showsVerticalScrollIndicator={false}
          >
            <ScheduleSelector
              schedule={schedule}
              scheduledAt={scheduledAt}
              onScheduleChange={onScheduleChange}
              onScheduledAtChange={onScheduledAtChange}
              resetCommitment={resetCommitment}
            />
          </ScrollView>

          <View style={styles.ctaBar}>
            <Text style={styles.ctaHint} numberOfLines={2}>{ctaHint}</Text>
            <Pressable
              accessibilityRole="button"
              accessibilityState={{ disabled: !canContinue }}
              disabled={!canContinue}
              onPress={onContinue}
              style={({ pressed }) => [
                styles.ctaButton,
                !canContinue && styles.ctaButtonDisabled,
                pressed && canContinue && styles.ctaButtonPressed,
              ]}
            >
              <Text style={styles.ctaButtonText}>See Ride Options</Text>
            </Pressable>
          </View>
        </GlassView>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, minHeight: 0, backgroundColor: colors.surface.canvas },
  mapLayer: {
    position: "absolute",
    left: 12,
    right: 12,
    borderRadius: 22,
    borderWidth: 1,
    borderColor: colors.border,
    overflow: "hidden",
    backgroundColor: "#E6ECE8",
  },
  map: { flex: 1 },
  mapLoading: { position: "absolute", left: 0, right: 0, bottom: 9, alignItems: "center" },
  mapLoadingText: {
    color: colors.text.ink,
    fontSize: 11,
    fontWeight: "700",
    backgroundColor: "rgba(255,255,255,0.94)",
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: radii.pill,
    overflow: "hidden",
  },
  mapFallback: { flex: 1, backgroundColor: colors.surface.canvas },

  overlay: {
    flex: 1,
    paddingTop: 10,
    paddingHorizontal: 12,
    paddingBottom: 7,
    gap: 6,
  },
  searchCard: { flexShrink: 0, minHeight: 132 },
  searchCardExpanded: { flex: 1, flexShrink: 1, minHeight: 0 },
  searchGlassContent: { flex: 1, paddingHorizontal: 13, paddingVertical: 9 },
  searchScroll: { flex: 1, minHeight: 0 },
  searchScrollContent: { gap: 6, paddingBottom: 4 },
  pickupActions: { flexDirection: "row", alignItems: "center", gap: 4 },
  fieldAction: {
    width: 32,
    height: 30,
    borderRadius: 15,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "#F1F8F3",
    borderWidth: 1,
    borderColor: "#CFE8D8",
  },
  fieldActionGlyph: { color: colors.brand.emerald, fontSize: 17, lineHeight: 20, fontWeight: "900" },
  popularLabel: { color: "#56665B", fontSize: 10, lineHeight: 13, fontWeight: "700", marginTop: 2 },
  sourceText: { color: colors.text.ink, fontSize: 9, fontWeight: "600", marginTop: 1 },

  mapGap: {
    flex: 1,
    minHeight: 24,
    justifyContent: "flex-end",
    paddingBottom: 3,
    gap: 6,
  },
  mapStatus: {
    alignSelf: "flex-start",
    maxWidth: "92%",
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    paddingHorizontal: 10,
    paddingVertical: 6,
    borderRadius: 12,
    backgroundColor: "rgba(255,255,255,0.94)",
    borderWidth: 1,
    borderColor: "rgba(225,232,226,0.96)",
  },
  mapStatusText: { flexShrink: 1, color: "#33463B", fontSize: 10, lineHeight: 13, fontWeight: "700" },
  mapRetry: {
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: radii.pill,
    backgroundColor: colors.brand.greenSoft,
    borderWidth: 1,
    borderColor: colors.brand.green,
  },
  mapRetryText: { color: colors.brand.green, fontSize: 11, fontWeight: "800" },
  mapFootnote: { color: "#56665B", fontSize: 9, lineHeight: 12, paddingHorizontal: 3, marginTop: -1 },

  sheet: { flexShrink: 0, minHeight: 0 },
  hidden: { display: "none" },
  sheetInner: { flex: 1, minHeight: 0, paddingHorizontal: 15, paddingTop: 8, paddingBottom: 10 },
  sheetHandle: {
    alignSelf: "center",
    width: 38,
    height: 4,
    borderRadius: 4,
    backgroundColor: "#C8CEC9",
    marginBottom: 7,
  },
  sheetScroll: { flex: 1, minHeight: 0 },
  sheetScrollContent: { gap: 4, paddingBottom: 8 },
  chips: { flexDirection: "row", alignItems: "center", gap: 6, paddingVertical: 4, paddingRight: 6 },
  chip: {
    maxWidth: 160,
    minHeight: 32,
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    paddingHorizontal: 9,
    paddingVertical: 6,
    borderRadius: 11,
    backgroundColor: "#F0F1F0",
    borderWidth: 1,
    borderColor: "#E5E8E5",
  },
  chipIcon: { color: "#647067", fontSize: 11, fontWeight: "700" },
  chipText: { color: colors.text.ink, fontSize: 10, fontWeight: "700", flexShrink: 1 },
  ctaBar: {
    flexShrink: 0,
    gap: 5,
    paddingTop: 7,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: "rgba(34,63,44,0.12)",
  },
  ctaHint: { color: "#24342A", fontSize: 10, lineHeight: 13, fontWeight: "700" },
  ctaButton: {
    minHeight: 49,
    alignItems: "center",
    justifyContent: "center",
    borderRadius: 15,
    backgroundColor: "#0E9F5B",
    paddingHorizontal: 16,
  },
  ctaButtonDisabled: { backgroundColor: "#AEBBB2" },
  ctaButtonPressed: { opacity: 0.86 },
  ctaButtonText: { color: "#FFFFFF", fontSize: 16, fontWeight: "900" },
});

export default RideWhere;
