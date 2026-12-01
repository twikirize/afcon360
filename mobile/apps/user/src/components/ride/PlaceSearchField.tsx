import React, { useEffect, useRef, useState } from "react";
import { View, Text, TextInput, Pressable, ActivityIndicator, StyleSheet, Keyboard } from "react-native";
import { colors, spacing, radii, typography } from "../../theme/tokens";
import { authClient } from "../../services/api";
import type { Place, GeocodeCandidate, PlaceSearchState } from "./types";
import {
  normalizePlaceSearchQuery,
  EMPTY_PLACE_SEARCH_STATE,
  validGeocodeCandidate,
  friendlyError,
} from "./utils";

type PlaceSearchFieldProps = {
  label: string;
  value: string;
  placeholder: string;
  onValue: (value: string) => void;
  onSelect: (place: Place) => void;
  /** Optional control on the label row. */
  accessory?: React.ReactNode;
  /** Optional leading mark and trailing action inside the input. */
  leading?: React.ReactNode;
  trailing?: React.ReactNode;
  /** Lets the host screen react to the software keyboard taking the window. */
  onFocus?: () => void;
  onBlur?: () => void;
};

export function PlaceSearchField({ label, value, placeholder, onValue, onSelect, accessory, leading, trailing, onFocus, onBlur }: PlaceSearchFieldProps) {
  const [searchState, setSearchState] = useState<PlaceSearchState>(EMPTY_PLACE_SEARCH_STATE);
  const selectedLabelQuery = useRef<string | null>(null);
  const query = value.trim().replace(/\s+/g, " ");
  const queryKey = normalizePlaceSearchQuery(query);
  const visibleState = searchState.query === queryKey
    ? searchState
    : { ...EMPTY_PLACE_SEARCH_STATE, query: queryKey };

  useEffect(() => {
    if (query.length < 2) {
      setSearchState({ ...EMPTY_PLACE_SEARCH_STATE, query: queryKey });
      return;
    }

    if (selectedLabelQuery.current === queryKey) {
      selectedLabelQuery.current = null;
      setSearchState({ ...EMPTY_PLACE_SEARCH_STATE, query: queryKey });
      return;
    }

    let active = true;
    const controller = new AbortController();
    setSearchState({
      query: queryKey,
      status: "loading",
      results: [],
      attribution: null,
      error: null
    });

    const timer = setTimeout(() => {
      void authClient.request<{
        success?: unknown;
        results?: unknown;
        attribution?: unknown;
      }>(
        "/geo/api/geocode?service=transport&q=" + encodeURIComponent(query) + "&limit=5",
        { signal: controller.signal }
      ).then((data) => {
          if (!active) return;
          if (data.success !== true || !Array.isArray(data.results)) {
            throw new Error("AFCON360 could not read the place-search results. Search again.");
          }

          const candidates = data.results.filter(validGeocodeCandidate);
          if (data.results.length > 0 && candidates.length === 0) {
            throw new Error("AFCON360 could not verify the returned place results. Search again.");
          }
          const hasFreshTransportVerdicts = candidates.every(candidate =>
            candidate.service_area &&
            typeof candidate.service_area.enabled === "boolean" &&
            typeof candidate.service_area.supported === "boolean"
          );
          if (candidates.length > 0 && !hasFreshTransportVerdicts) {
            throw new Error("AFCON360 could not verify current ride service-area availability. Search again.");
          }

          // GEO caches provider geocoding server-side, then attaches a fresh
          // service-area verdict to every response. Do not cache that verdict
          // in the app: an owner can change a boundary at any time.
          const attribution = typeof data.attribution === "string" ? data.attribution : null;
          setSearchState({
            query: queryKey,
            status: "success",
            results: candidates,
            attribution,
            error: null
          });
        }).catch((error) => {
          if (!active || controller.signal.aborted) return;
          setSearchState({
            query: queryKey,
            status: "error",
            results: [],
            attribution: null,
            error: friendlyError(error, "Place search is temporarily unavailable. Check your connection and try again.")
          });
        });
    }, 300);

    return () => {
      active = false;
      clearTimeout(timer);
      controller.abort();
    };
  }, [query, queryKey]);

  const isUnavailableForTransport = (candidate: GeocodeCandidate) =>
    candidate.service_area?.enabled === true && candidate.service_area.supported === false;

  const selectCandidate = (candidate: GeocodeCandidate) => {
    if (isUnavailableForTransport(candidate)) return;
    const geocode = { ...candidate };
    selectedLabelQuery.current = normalizePlaceSearchQuery(candidate.label);
    setSearchState({ ...EMPTY_PLACE_SEARCH_STATE, query: selectedLabelQuery.current });
    onSelect({ ...geocode, source: "search", geocode });
    Keyboard.dismiss();
  };

  return (
    <View style={styles.fieldGroup}>
      <View style={styles.labelRow}>
        <Text style={styles.fieldLabel}>{label}</Text>
        {accessory}
      </View>
      <View style={styles.inputShell}>
        {leading ? <View style={styles.leading}>{leading}</View> : null}
        <TextInput
          value={value}
          onChangeText={nextValue => {
            selectedLabelQuery.current = null;
            onValue(nextValue);
          }}
          onSubmitEditing={() => {
            if (visibleState.status === "success") {
              const firstAvailable = visibleState.results.find(
                candidate => !isUnavailableForTransport(candidate)
              );
              if (firstAvailable) selectCandidate(firstAvailable);
            }
          }}
          style={styles.input}
          placeholder={placeholder}
          placeholderTextColor={colors.text.muted}
          onFocus={onFocus}
          onBlur={onBlur}
          accessibilityLabel={label}
          accessibilityHint="Enter at least two characters, then choose a verified place from the suggestions."
          autoCorrect={false}
          returnKeyType="search"
        />
        {trailing ? <View style={styles.trailing}>{trailing}</View> : null}
      </View>
      {visibleState.status === "loading" ? (
        <View style={styles.searchStatus}>
          <ActivityIndicator color={colors.brand.green} />
          <Text style={styles.helperText}>Searching AFCON360 places…</Text>
        </View>
      ) : null}
      {visibleState.status === "error" ? (
        <Text style={styles.errorText} accessibilityLiveRegion="polite">
          {visibleState.error ?? "Place search is temporarily unavailable. Check your connection and try again."}
        </Text>
      ) : null}
      {visibleState.status === "success" && visibleState.results.length === 0 ? (
        <Text style={styles.helperText} accessibilityLiveRegion="polite">
          No matching places were found. Try a nearby landmark or a more specific address.
        </Text>
      ) : null}
      {visibleState.status === "success" && visibleState.results.length > 0 ? (
        <View style={styles.searchResults}>
          {visibleState.results.map((place, index) => (
            <Pressable
              key={place.provider + ":" + (place.osm_type ?? "") + ":" +
                (place.osm_id ?? place.latitude + "," + place.longitude) + ":" + index}
              accessibilityRole="button"
              accessibilityState={{ disabled: isUnavailableForTransport(place) }}
              accessibilityLabel={place.label + (isUnavailableForTransport(place) ? ", not available for rides" : "")}
              accessibilityHint={"Select this result as your " + label.toLowerCase() + "."}
              disabled={isUnavailableForTransport(place)}
              onPress={() => selectCandidate(place)}
              style={[styles.searchResult, isUnavailableForTransport(place) && styles.searchResultUnavailable]}
            >
              <Text style={styles.searchResultTitle}>
                {place.label}{isUnavailableForTransport(place) ? " — Not available for rides" : ""}
              </Text>
              <Text style={styles.helperText}>
                {isUnavailableForTransport(place)
                  ? place.service_area?.message ?? "Outside an active Transport service area."
                  : place.provider}
              </Text>
            </Pressable>
          ))}
        </View>
      ) : null}
      {visibleState.status === "success" && visibleState.attribution ? (
        <Text style={styles.attribution}>{visibleState.attribution}</Text>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  fieldGroup: { gap: spacing.sm },
  labelRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: spacing.sm,
  },
  fieldLabel: { color: colors.text.ink, fontWeight: "700", fontSize: 13 },
  inputShell: {
    minHeight: 44,
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    backgroundColor: "rgba(255,255,255,0.94)",
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 15,
    paddingLeft: 11,
    paddingRight: 7,
  },
  leading: { alignItems: "center", justifyContent: "center" },
  trailing: { alignItems: "center", justifyContent: "center" },
  input: {
    flex: 1,
    minWidth: 0,
    backgroundColor: "transparent",
    borderWidth: 0,
    paddingHorizontal: 0,
    paddingVertical: 9,
    color: colors.text.ink,
    fontSize: 15,
  },
  searchStatus: { flexDirection: "row", alignItems: "center", gap: spacing.xs, marginTop: spacing.xs },
  helperText: { color: colors.text.muted, fontSize: typography.caption.fontSize, lineHeight: typography.caption.lineHeight },
  errorText: { color: colors.status.error, fontSize: typography.caption.fontSize, lineHeight: typography.caption.lineHeight },
  searchResults: { gap: spacing.xs, marginTop: spacing.xs },
  searchResult: { padding: spacing.sm, backgroundColor: colors.surface.canvas, borderRadius: radii.md, borderWidth: 1, borderColor: colors.border },
  searchResultUnavailable: { opacity: 0.58 },
  searchResultTitle: { color: colors.text.ink, fontSize: 14, fontWeight: "700" },
  attribution: { color: colors.text.muted, fontSize: 10, marginTop: spacing.xs },
});

export default PlaceSearchField;