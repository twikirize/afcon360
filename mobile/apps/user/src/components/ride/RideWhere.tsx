import React, { useCallback, useEffect, useRef, useState } from "react";
import type { ComponentRef } from "react";
import {
  ActivityIndicator,
  BackHandler,
  Keyboard,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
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

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** 2026-12-02T18:30 -> "2 Dec, 18:30", the rider's own wall clock. */
function laterTimeLabel(value: string) {
  const day = String(Number(value.slice(8, 10)));
  const month = MONTHS[Number(value.slice(5, 7)) - 1] ?? "";
  return day + " " + month + ", " + value.slice(11, 16);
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
  const sheetHeight = veryCompact ? 140 : compact ? 150 : height < 860 ? 162 : 176;
  // Two inline-labelled inputs need 99dp, the popular-destination caption and
  // chip row 46dp, and the source line 12dp once a place is chosen. Every text,
  // container and button in this stack was trimmed by one point, and the height
  // that freed is handed to the map instead of kept as slack.
  const searchHeight = veryCompact ? 188 : compact ? 192 : 198;
  const mapOverlap = veryCompact ? 60 : 78;
  const mapTop = 9 + searchHeight - mapOverlap;
  const mapBottom = sheetHeight - mapOverlap;

  // The software keyboard takes the window down to roughly the brand row plus
  // the action bar. While a field owns the keyboard the search card takes the
  // room and the sheet keeps only its action bar, so the results the rider is
  // reading and the next step both stay on screen.
  const [activeField, setActiveField] = useState<"pickup" | "destination" | null>(null);
  const searchMode = activeField !== null;

  const pickupInputRef = useRef<ComponentRef<typeof TextInput>>(null);
  const dropoffInputRef = useRef<ComponentRef<typeof TextInput>>(null);

  // The header names the bar the keyboard is attached to, so swapping from the
  // header has to move the keyboard as well as the two values. After the swap
  // the text the rider had just typed sits in the other bar, and focus follows
  // it there; otherwise the header would name one field while keystrokes
  // landed in another.
  const handleHeaderSwap = useCallback(() => {
    const next = activeField === "pickup" ? "destination" : "pickup";
    onSwapLocations();
    setActiveField(next);
    (next === "pickup" ? pickupInputRef : dropoffInputRef).current?.focus();
  }, [activeField, onSwapLocations]);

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
  const laterLabel = schedule === "later" && validLocalSchedule(scheduledAt)
    ? laterTimeLabel(scheduledAt)
    : null;
  const canContinue = Boolean(pickup && dropoff && scheduleValid);
  const ctaHint = laterLabel
    // A committed time wins the one line the sheet has: the rider has just
    // typed it in a pop-up that then closed, so the sheet is the only place
    // that can confirm the time was taken.
    ? "Later · " + laterLabel + (pickup && dropoff ? " · fare appears next." : " · add both places to continue.")
    : !pickup && !dropoff
      ? "Select pickup + destination to continue."
      : !pickup
        ? "Select a pickup point to continue."
        : !dropoff
          ? "Select a destination to continue."
          : !scheduleValid
            ? "Enter a valid pickup date and time."
            : "Fare appears next. Nothing is charged yet.";

  // The Later editor floats over the screen instead of sitting in the sheet:
  // the sheet is a fixed-height box and anything below its fold could only be
  // found by scrolling. The draft is local on purpose, so the time the CTA
  // trusts moves only when Set commits a value that actually parses.
  const [laterOpen, setLaterOpen] = useState(false);
  const [laterDraft, setLaterDraft] = useState(scheduledAt);

  const openLaterEditor = useCallback(() => {
    setLaterDraft(scheduledAt);
    setLaterOpen(true);
  }, [scheduledAt]);

  const closeLaterEditor = useCallback(() => {
    setLaterOpen(false);
    // Leaving Later with nothing committed must not leave the segment claiming
    // a schedule the CTA cannot honour.
    if (!validLocalSchedule(scheduledAt)) onScheduleChange("now");
  }, [onScheduleChange, scheduledAt]);

  const commitLater = useCallback(() => {
    if (!validLocalSchedule(laterDraft)) return;
    onScheduledAtChange(laterDraft);
    resetCommitment();
    setLaterOpen(false);
  }, [laterDraft, onScheduledAtChange, resetCommitment]);

  useEffect(() => {
    if (!laterOpen) return;
    const sub = BackHandler.addEventListener("hardwareBackPress", () => {
      closeLaterEditor();
      return true;
    });
    return () => sub.remove();
  }, [laterOpen, closeLaterEditor]);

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
        style={[styles.overlay, { paddingBottom: 6 + insets.bottom + keyboardInset }]}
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
          {/* The field's name and the swap control live here, and only while a
              field owns the keyboard. The resting card is therefore left with
              just two bars at the full width of the glass, with nothing beside
              or over them. */}
          {searchMode ? (
            <View style={styles.searchHeader}>
              <Text style={styles.searchHeaderLabel} numberOfLines={1}>
                {activeField === "destination" ? "Destination" : "Pickup"}
              </Text>
              <Pressable
                accessibilityRole="button"
                accessibilityLabel="Swap pickup and destination"
                accessibilityHint="Swaps the two values and keeps the keyboard on the field you were typing"
                onPress={handleHeaderSwap}
                style={({ pressed }) => [styles.searchSwap, pressed && styles.searchSwapPressed]}
                hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
              >
                <Text style={styles.searchSwapGlyph}>↕</Text>
              </Pressable>
            </View>
          ) : null}
          <ScrollView
            style={styles.searchScroll}
            contentContainerStyle={styles.searchScrollContent}
            keyboardShouldPersistTaps="handled"
            nestedScrollEnabled
            showsVerticalScrollIndicator={false}
          >
            <View style={styles.fieldsStack}>
              {/* Located-as-pickup appears inside the pickup bar, and only
                  while the rider is entering a pickup, so it can never cover
                  the suggestions or the typed text. */}
              <PlaceSearchField
                label="Pickup"
                value={pickupText}
                placeholder="Search pickup"
                onValue={onPickupTextChange}
                onSelect={onPickupSelect}
                onFocus={() => setActiveField("pickup")}
                onBlur={() => setActiveField(current => (current === "pickup" ? null : current))}
                leading={<LocationPin color="#29A96B" />}
                inputRef={pickupInputRef}
                trailing={
                  activeField === "pickup" || locationBusy ? (
                    <Pressable
                      accessibilityRole="button"
                      accessibilityLabel="Use my current location as pickup"
                      accessibilityState={{ disabled: locationBusy }}
                      disabled={locationBusy}
                      onPress={onUseCurrentLocation}
                      style={styles.barAction}
                      hitSlop={{ top: 12, bottom: 12, left: 12, right: 12 }}
                    >
                      {locationBusy ? (
                        <ActivityIndicator color={colors.brand.emerald} size="small" />
                      ) : (
                        <Text style={styles.barGlyph}>◎</Text>
                      )}
                    </Pressable>
                  ) : undefined
                }
                compact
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
                inputRef={dropoffInputRef}
                compact
              />
            </View>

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
          {/* Nothing in the sheet scrolls any more: the schedule block is the
              whole sheet and the pickup-time editor is a pop-up. The spacer
              takes the room the removed scroll view used to give the action
              bar, so the action keeps sitting on the bottom edge. */}
          <ScheduleSelector
            schedule={schedule}
            onScheduleChange={onScheduleChange}
            onEditLater={openLaterEditor}
            resetCommitment={resetCommitment}
          />
          <View style={styles.sheetSpacer} />

          <View style={styles.ctaBar}>
            <Text style={styles.ctaHint} numberOfLines={1}>{ctaHint}</Text>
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

      {/* The pickup-time editor floats here rather than inside the sheet. The
          sheet is a fixed-height box, so the input and its instruction could
          only ever be found by scrolling that box; from here they open over
          both cards, and the panel lifts with the keyboard exactly as the
          overlay does. The scrim closes without committing, which also drops
          the segment back to Now if no valid time was ever set. */}
      {laterOpen ? (
        <View style={styles.laterLayer}>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Close the pickup time editor"
            onPress={closeLaterEditor}
            style={StyleSheet.absoluteFill}
          />
          <View style={[styles.laterStack, { paddingBottom: insets.bottom + keyboardInset + 10 }]}>
            <View style={styles.laterPanel} accessibilityViewIsModal>
              <Text style={styles.laterTitle}>Pickup time</Text>
              <TextInput
                style={styles.laterInput}
                value={laterDraft}
                onChangeText={setLaterDraft}
                placeholder="2026-12-02T18:30"
                placeholderTextColor="#8A968D"
                autoFocus
                autoCapitalize="none"
                autoCorrect={false}
                returnKeyType="done"
                onSubmitEditing={commitLater}
                accessibilityLabel="Pickup date and time"
                accessibilityHint="Type year, month and day, then the letter T, then the hour and minute"
              />
              <Text style={styles.laterInstruction}>
                Type the pickup moment as year-month-day, the letter T, then 24-hour time.
              </Text>
              <Text style={styles.laterExample}>Example: 2026-12-02T18:30 = 2 Dec, 6:30 pm local.</Text>
              {laterDraft.trim().length > 0 ? (
                validLocalSchedule(laterDraft) ? (
                  <Text style={styles.laterExample}>Reads as {laterTimeLabel(laterDraft)} on your clock.</Text>
                ) : (
                  <Text style={styles.laterError}>Not a valid date and time yet.</Text>
                )
              ) : null}
              <View style={styles.laterActions}>
                <Pressable
                  accessibilityRole="button"
                  accessibilityLabel="Cancel the pickup time"
                  onPress={closeLaterEditor}
                  style={({ pressed }) => [styles.laterCancel, pressed && styles.laterPressed]}
                >
                  <Text style={styles.laterCancelText}>Cancel</Text>
                </Pressable>
                <Pressable
                  accessibilityRole="button"
                  accessibilityState={{ disabled: !validLocalSchedule(laterDraft) }}
                  disabled={!validLocalSchedule(laterDraft)}
                  onPress={commitLater}
                  style={({ pressed }) => [
                    styles.laterSave,
                    !validLocalSchedule(laterDraft) && styles.ctaButtonDisabled,
                    pressed && validLocalSchedule(laterDraft) && styles.laterPressed,
                  ]}
                >
                  <Text style={styles.laterSaveText}>Set time</Text>
                </Pressable>
              </View>
            </View>
          </View>
        </View>
      ) : null}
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
  mapLoading: { position: "absolute", left: 0, right: 0, bottom: 8, alignItems: "center" },
  mapLoadingText: {
    color: colors.text.ink,
    fontSize: 10,
    fontWeight: "700",
    backgroundColor: "rgba(255,255,255,0.94)",
    paddingHorizontal: 11,
    paddingVertical: 5,
    borderRadius: radii.pill,
    overflow: "hidden",
  },
  mapFallback: { flex: 1, backgroundColor: colors.surface.canvas },

  overlay: {
    flex: 1,
    paddingTop: 9,
    paddingHorizontal: 12,
    paddingBottom: 6,
    gap: 5,
  },
  searchCard: { flexShrink: 0, minHeight: 132 },
  searchCardExpanded: { flex: 1, flexShrink: 1, minHeight: 0 },
  searchGlassContent: { flex: 1, paddingHorizontal: 11, paddingVertical: 6 },
  searchScroll: { flex: 1, minHeight: 0 },
  searchScrollContent: { gap: 4, paddingBottom: 3 },
  // Both bars span the full width of the glass: nothing sits beside them while
  // the card is at rest.
  fieldsStack: { gap: 9 },
  // The header is mounted only while a field owns the keyboard, so it costs the
  // resting card nothing. It names the field being edited and holds the swap,
  // which is why the bars no longer reserve a lane for it.
  searchHeader: {
    flexShrink: 0,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
    paddingBottom: 4,
  },
  searchHeaderLabel: {
    flexShrink: 1,
    color: "#064322",
    fontSize: 11,
    lineHeight: 14,
    fontWeight: "900",
    letterSpacing: 0.2,
  },
  searchSwap: {
    width: 40,
    height: 32,
    alignItems: "center",
    justifyContent: "center",
    borderRadius: 10,
    backgroundColor: "rgba(241,248,243,0.97)",
    borderWidth: 1,
    borderColor: "#CFE8D8",
  },
  searchSwapPressed: { opacity: 0.8 },
  searchSwapGlyph: { color: colors.brand.emerald, fontSize: 17, lineHeight: 21, fontWeight: "900" },
  barAction: {
    width: 24,
    height: 24,
    borderRadius: 12,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "rgba(241,248,243,0.97)",
    borderWidth: 1,
    borderColor: "#CFE8D8",
  },
  barGlyph: { color: colors.brand.emerald, fontSize: 13, lineHeight: 16, fontWeight: "900" },
  popularLabel: { color: "#56665B", fontSize: 9, lineHeight: 12, fontWeight: "700", marginTop: 1 },
  sourceText: { color: colors.text.ink, fontSize: 8, fontWeight: "600", marginTop: 1 },

  mapGap: {
    flex: 1,
    minHeight: 23,
    justifyContent: "flex-end",
    paddingBottom: 2,
    gap: 5,
  },
  mapStatus: {
    alignSelf: "flex-start",
    maxWidth: "92%",
    flexDirection: "row",
    alignItems: "center",
    gap: 7,
    paddingHorizontal: 9,
    paddingVertical: 5,
    borderRadius: 11,
    backgroundColor: "rgba(255,255,255,0.94)",
    borderWidth: 1,
    borderColor: "rgba(225,232,226,0.96)",
  },
  mapStatusText: { flexShrink: 1, color: "#33463B", fontSize: 9, lineHeight: 12, fontWeight: "700" },
  mapRetry: {
    paddingHorizontal: 9,
    paddingVertical: 3,
    borderRadius: radii.pill,
    backgroundColor: colors.brand.greenSoft,
    borderWidth: 1,
    borderColor: colors.brand.green,
  },
  mapRetryText: { color: colors.brand.green, fontSize: 10, fontWeight: "800" },
  mapFootnote: { color: "#56665B", fontSize: 8, lineHeight: 11, paddingHorizontal: 3, marginTop: -1 },

  sheet: { flexShrink: 0, minHeight: 0 },
  hidden: { display: "none" },
  sheetInner: { flex: 1, minHeight: 0, paddingHorizontal: 14, paddingTop: 7, paddingBottom: 9 },
  sheetHandle: {
    alignSelf: "center",
    width: 37,
    height: 3,
    borderRadius: 3,
    backgroundColor: "#C8CEC9",
    marginBottom: 6,
  },
  sheetSpacer: { flex: 1, minHeight: 0 },
  chips: { flexDirection: "row", alignItems: "center", gap: 5, paddingVertical: 2, paddingRight: 5 },
  chip: {
    maxWidth: 158,
    minHeight: 29,
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderRadius: 10,
    backgroundColor: "#F0F1F0",
    borderWidth: 1,
    borderColor: "#E5E8E5",
  },
  chipIcon: { color: "#647067", fontSize: 10, fontWeight: "700" },
  chipText: { color: colors.text.ink, fontSize: 9, fontWeight: "700", flexShrink: 1 },
  ctaBar: {
    flexShrink: 0,
    gap: 4,
    paddingTop: 6,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: "rgba(34,63,44,0.12)",
  },
  ctaHint: { color: "#24342A", fontSize: 9, lineHeight: 12, fontWeight: "700" },
  ctaButton: {
    minHeight: 43,
    alignItems: "center",
    justifyContent: "center",
    borderRadius: 15,
    backgroundColor: "#0E9F5B",
    paddingHorizontal: 16,
  },
  ctaButtonDisabled: { backgroundColor: "#AEBBB2" },
  ctaButtonPressed: { opacity: 0.86 },
  ctaButtonText: { color: "#FFFFFF", fontSize: 15, fontWeight: "900" },

  laterLayer: {
    position: "absolute",
    top: 0,
    left: 0,
    right: 0,
    bottom: 0,
    zIndex: 20,
    backgroundColor: "rgba(9,38,22,0.38)",
  },
  laterStack: { flex: 1, justifyContent: "flex-end", paddingHorizontal: 12 },
  laterPanel: {
    gap: 6,
    paddingHorizontal: 14,
    paddingTop: 12,
    paddingBottom: 12,
    borderRadius: 22,
    backgroundColor: "#FFFFFF",
    borderWidth: 1,
    borderColor: "rgba(6,67,34,0.12)",
  },
  laterTitle: { color: "#064322", fontSize: 15, lineHeight: 19, fontWeight: "900" },
  laterInput: {
    minHeight: 45,
    borderRadius: 15,
    borderWidth: 1,
    borderColor: "#CFE8D8",
    backgroundColor: "#F7FAF8",
    paddingHorizontal: 12,
    color: colors.text.ink,
    fontSize: 15,
  },
  laterInstruction: { color: "#33463B", fontSize: 11, lineHeight: 15, fontWeight: "600" },
  laterExample: { color: "#56665B", fontSize: 11, lineHeight: 15 },
  laterError: { color: "#B3261E", fontSize: 10, lineHeight: 14, fontWeight: "700" },
  laterActions: { flexDirection: "row", gap: 8, marginTop: 2 },
  laterCancel: {
    flex: 1,
    minHeight: 43,
    alignItems: "center",
    justifyContent: "center",
    borderRadius: 15,
    borderWidth: 1,
    borderColor: "rgba(6,67,34,0.18)",
    backgroundColor: "#F4F8F5",
  },
  laterCancelText: { color: "#064322", fontSize: 14, fontWeight: "800" },
  laterSave: {
    flex: 1,
    minHeight: 43,
    alignItems: "center",
    justifyContent: "center",
    borderRadius: 15,
    backgroundColor: "#0E9F5B",
    paddingHorizontal: 12,
  },
  laterSaveText: { color: "#FFFFFF", fontSize: 14, fontWeight: "900" },
  laterPressed: { opacity: 0.86 },
});

export default RideWhere;
