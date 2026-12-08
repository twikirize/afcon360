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
import { Map } from "../maps/MapProvider";
import { validLocalSchedule } from "./utils";
import { resolveSuggestion, MAX_SUGGESTION_CHIPS } from "./destinationSuggestions";
import type { SuggestedDestination } from "./destinationSuggestions";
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
  passengerCount: number;
  destinationSuggestions: SuggestedDestination[];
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
  onPassengerCountChange: (value: number) => void;
  onContinue: () => void;
  resetCommitment: () => void;
  onMapMessage: (message: any) => void;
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
  passengerCount,
  destinationSuggestions,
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
  onPassengerCountChange,
  onContinue,
  resetCommitment,
  onMapMessage,
}: RideWhereProps) {
  const { height } = useWindowDimensions();
  // The screen is edge to edge, so the sheet bottom sits behind the system
  // navigation bar unless this screen owns the bottom inset itself.
  const insets = useSafeAreaInsets();
  const [activeField, setActiveField] = useState<"pickup" | "destination" | null>(null);
  const [keyboardHeight, setKeyboardHeight] = useState(0);
  // Focus can survive an Android keyboard dismissal (or arrive without an IME
  // being shown on older API levels). Search layout is active only while the
  // software keyboard is actually visible, so the trip row and CTA stay usable.
  const searchMode = activeField !== null && keyboardHeight > 0;

  // These heights are floors derived from what the sheet actually renders, never
  // ceilings, so a tall screen still gets the proportional sheet it was tuned on.
  // Resting stack: 7 + 9 padding, handle 3 + 6, trip row 34, action bar 6 + 4 +
  // 12 + 43 = 124dp. In search mode the card owns the room and the sheet keeps
  // only its action bar = 90dp. A fixed fraction alone could go below both on a
  // short screen, which clips the primary action instead of shrinking it.
  const restingSheetHeight = Math.max(132, Math.round(height * 0.20));
  // 90 is the exact action-bar stack; the extra 4 is slack for Android's
  // accessibility font scale, which grows the one-line hint above the button.
  const searchSheetHeight = 94;
  const sheetHeight = searchMode ? searchSheetHeight : restingSheetHeight;
  // Keep the two full-size place fields and the primary action intact while
  // giving the map a predictable share of the available screen height.
  const searchHeight = Math.max(140, Math.round(height * 0.22));
  const mapOverlap = Math.max(50, Math.min(68, Math.round(height * 0.085)));
  const mapTop = 9 + searchHeight - mapOverlap;
  // The map is the blur source for both cards, so its edges stay pinned to the
  // resting geometry. Re-deriving them from the shorter search-mode sheet made the
  // blurred viewport resize on every focus change, which reads as the screen
  // jumping while the rider types.
  const mapBottom = restingSheetHeight - mapOverlap;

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

  const chooseLaterSchedule = useCallback(() => {
    onScheduleChange("later");
    openLaterEditor();
  }, [onScheduleChange, openLaterEditor]);

  // A suggestion is a place somebody remembered, not a place AFCON360 has
  // verified right now. Tapping one therefore re-resolves the name through the
  // same transport geocode a typed query uses, so the rider books a current
  // provider result with a live service-area verdict instead of a coordinate
  // that may have moved or fallen out of coverage. When nothing matches, the
  // label is written into the field: that hands the rider the live result list
  // for the same words, which is a truthful next step rather than a dead tap.
  const [resolvingCell, setResolvingCell] = useState<string | null>(null);

  const handleSuggestedDestination = useCallback((item: SuggestedDestination) => {
    setResolvingCell(item.cell);
    void resolveSuggestion(item).then(place => {
      setResolvingCell(current => (current === item.cell ? null : current));
      if (!place) {
        onDropoffTextChange(item.label);
        return;
      }
      onDropoffSelect(place);
      setActiveField(null);
      Keyboard.dismiss();
    });
  }, [onDropoffSelect, onDropoffTextChange]);

  const closeLaterEditor = useCallback(() => {
    setLaterOpen(false);
    // Leaving Later with nothing committed must not leave the segment claiming
    // a schedule the CTA cannot honour.
    if (!validLocalSchedule(scheduledAt)) onScheduleChange("now");
  }, [onScheduleChange, scheduledAt]);

  // The trip row shows one state at a time, so once a time is committed the word
  // "Now" is gone from the screen and this is the route back to it. The button is
  // labelled "Cancel the pickup time", so it clears the time as well as closing
  // the editor; a rider who cancels a scheduled pickup must be left able to ride
  // now, not stranded behind a time they no longer want.
  const cancelLaterSchedule = useCallback(() => {
    setLaterDraft("");
    onScheduledAtChange("");
    onScheduleChange("now");
    resetCommitment();
    setLaterOpen(false);
  }, [onScheduledAtChange, onScheduleChange, resetCommitment]);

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
                resolved={Boolean(pickup)}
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
                resolved={Boolean(dropoff)}
                compact
              />
            </View>

            {activeField === "destination" && dropoffText.trim().length < 2 && destinationSuggestions.length > 0 ? (
              <View style={styles.recentSection}>
                <Text style={styles.recentLabel}>Suggested destinations</Text>
                <ScrollView
                  horizontal
                  showsHorizontalScrollIndicator={false}
                  contentContainerStyle={styles.recentChips}
                  keyboardShouldPersistTaps="handled"
                >
                  {destinationSuggestions.slice(0, MAX_SUGGESTION_CHIPS).map(item => (
                    <Pressable
                      key={item.cell + ":" + item.label}
                      accessibilityRole="button"
                      accessibilityLabel={"Use suggested destination " + item.label}
                      accessibilityHint={item.reason === "popular"
                        ? "Searches for a place riders near you have been going to."
                        : "Searches for a place you go to often."}
                      disabled={resolvingCell !== null}
                      onPress={() => handleSuggestedDestination(item)}
                      style={[styles.recentChip, resolvingCell === item.cell && styles.recentChipBusy]}
                      hitSlop={{ top: 6, bottom: 6, left: 6, right: 6 }}
                    >
                      {resolvingCell === item.cell ? (
                        <ActivityIndicator size="small" color={colors.brand.green} />
                      ) : (
                        // Two marks, two different kinds of knowledge: a place
                        // this rider keeps going back to, and a place the area
                        // has been heading to this week.
                        <Text style={styles.recentChipIcon}>{item.reason === "popular" ? "◎" : "↻"}</Text>
                      )}
                      <Text style={styles.recentChipText} numberOfLines={1}>{item.label}</Text>
                    </Pressable>
                  ))}
                </ScrollView>
              </View>
            ) : null}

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
          style={[styles.sheet, { height: sheetHeight }]}
          contentStyle={styles.sheetInner}
        >
          <View style={styles.sheetHandle} />
          {/* Typing surrenders the schedule row, never the way forward. Hiding the
              whole sheet is what stranded the Android 8 emulator: the keyboard can
              go away without the field losing focus, and with it went Now, Later
              and See Ride Options, leaving no action on the screen at all. */}
          <View style={[styles.tripControls, searchMode && styles.tripControlsHidden]}>
            <View style={styles.passengerControl}>
              <Text style={styles.passengerLabel}>Passengers</Text>
              <View style={styles.passengerStepper}>
                <Pressable
                  accessibilityRole="button"
                  accessibilityLabel="Remove one passenger"
                  accessibilityState={{ disabled: passengerCount <= 1 }}
                  disabled={passengerCount <= 1}
                  onPress={() => onPassengerCountChange(Math.max(1, passengerCount - 1))}
                  style={[styles.stepperButton, passengerCount <= 1 && styles.stepperButtonDisabled]}
                  hitSlop={{ top: 7, bottom: 7, left: 7, right: 7 }}
                >
                  <Text style={styles.stepperGlyph}>−</Text>
                </Pressable>
                <Text style={styles.passengerValue}>{passengerCount}</Text>
                <Pressable
                  accessibilityRole="button"
                  accessibilityLabel="Add one passenger"
                  accessibilityState={{ disabled: passengerCount >= 100 }}
                  disabled={passengerCount >= 100}
                  onPress={() => onPassengerCountChange(Math.min(100, passengerCount + 1))}
                  style={[styles.stepperButton, passengerCount >= 100 && styles.stepperButtonDisabled]}
                  hitSlop={{ top: 7, bottom: 7, left: 7, right: 7 }}
                >
                  <Text style={styles.stepperGlyph}>+</Text>
                </Pressable>
              </View>
            </View>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={schedule === "later" ? "Edit scheduled pickup time" : "Schedule pickup for later"}
              onPress={chooseLaterSchedule}
              style={styles.scheduleAction}
              hitSlop={{ top: 7, bottom: 7, left: 7, right: 7 }}
            >
              <Text style={styles.scheduleCurrent} numberOfLines={1}>{schedule === "later" ? "Later" : "Now"}</Text>
              <Text style={styles.scheduleActionText} numberOfLines={1}>{laterLabel ?? "Schedule"}</Text>
            </Pressable>
          </View>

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
                  onPress={cancelLaterSchedule}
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
  recentSection: { gap: 6, marginTop: 5 },
  recentLabel: { color: "#24342A", fontSize: 13, lineHeight: 17, fontWeight: "800" },
  recentChips: { flexDirection: "row", alignItems: "center", gap: 8, paddingVertical: 2, paddingRight: 8 },
  recentChip: {
    maxWidth: 230,
    minHeight: 38,
    flexDirection: "row",
    alignItems: "center",
    gap: 7,
    paddingHorizontal: 11,
    paddingVertical: 7,
    borderRadius: 13,
    backgroundColor: "#F0F5F1",
    borderWidth: 1,
    borderColor: "#D8E5DA",
  },
  recentChipBusy: { opacity: 0.62 },
  recentChipIcon: { color: colors.brand.green, fontSize: 16, fontWeight: "800" },
  recentChipText: { color: colors.text.ink, fontSize: 13, fontWeight: "700", flexShrink: 1 },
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
  tripControlsHidden: { display: "none" },
  sheetInner: { flex: 1, minHeight: 0, paddingHorizontal: 14, paddingTop: 7, paddingBottom: 9 },
  sheetHandle: {
    alignSelf: "center",
    width: 37,
    height: 3,
    borderRadius: 3,
    backgroundColor: "#C8CEC9",
    marginBottom: 6,
  },
  tripControls: {
    minHeight: 34,
    flexShrink: 0,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
  },
  passengerControl: { flexDirection: "row", alignItems: "center", gap: 8 },
  passengerLabel: { color: "#24342A", fontSize: 13, fontWeight: "800" },
  passengerStepper: { flexDirection: "row", alignItems: "center", gap: 7 },
  stepperButton: {
    width: 30,
    height: 30,
    borderRadius: 15,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "#F0F5F1",
    borderWidth: 1,
    borderColor: "#D8E5DA",
  },
  stepperButtonDisabled: { opacity: 0.4 },
  stepperGlyph: { color: colors.brand.green, fontSize: 18, lineHeight: 22, fontWeight: "900" },
  passengerValue: { minWidth: 18, color: colors.text.ink, fontSize: 14, fontWeight: "900", textAlign: "center" },
  scheduleAction: {
    minHeight: 32,
    // The trip row is a single line on purpose: a wrapped control would be
    // clipped by the fixed-height sheet rather than pushing it taller. The
    // schedule side yields first so the passenger stepper keeps its tap targets
    // at 320–360dp widths.
    flexShrink: 1,
    flexDirection: "row",
    alignItems: "center",
    gap: 7,
    paddingHorizontal: 10,
    borderRadius: 12,
    backgroundColor: "rgba(6,67,34,0.06)",
    borderWidth: 1,
    borderColor: "rgba(6,67,34,0.12)",
  },
  scheduleCurrent: { color: "#064322", fontSize: 14, fontWeight: "900" },
  scheduleActionText: { color: "#33463B", fontSize: 12, fontWeight: "700" },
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
