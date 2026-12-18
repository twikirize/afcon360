import React, { useCallback, useMemo, useState } from "react";
import {
  ActivityIndicator,
  AppState,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import {
  PamojaActionButton as ActionButton,
  PamojaEmptyState as EmptyState,
  PamojaPageHeader as PageHeader,
  PamojaPanel as Panel,
  PamojaScreen as AppScreen,
  PamojaSectionTitle as SectionTitle,
  PamojaStatusPill as StatusPill,
} from "../PamojaScreen";
import { palette } from "@afcon360/mobile-ui";
import { useAuth } from "../../auth/AuthProvider";
import { SignInScreen } from "../../auth/SignInScreen";
import { authClient } from "../../services/api";
import { formatTripAmount, formatTripDateTime } from "./utils";

type RiderTrip = {
  request_id: string;
  booking_reference?: string;
  kind?: "request" | "booking";
  status: string;
  converted?: boolean;
  booking_status?: string;
  booking_mode?: string;
  service_type?: string;
  created_at?: string;
  pickup_location?: string | null;
  dropoff_location?: string | null;
  pickup_time?: string | null;
  rated?: boolean;
  fare_estimate?: { amount?: number | null; currency?: string | null };
};

const LIVE_BOOKING_STATUSES = new Set([
  "confirmed",
  "assigned",
  "driver_en_route",
  "pickup_arrived",
  "in_progress",
]);
const LIVE_REQUEST_STATUSES = new Set(["searching", "converting"]);
const PAST_PAGE_SIZE = 10;
const NATIVE_ACTIVITY_FEED_LIMIT = 30;

function tripStatus(item: RiderTrip): string {
  return String(item.booking_status || item.status || "unknown").toLowerCase();
}

function isUpcomingTrip(item: RiderTrip, now = Date.now()): boolean {
  const status = tripStatus(item);

  // Request-first Quick Rides remain visible while the server is matching.
  // Once converted, use the canonical Booking status and pickup timestamp.
  if (item.kind === "request" && !item.converted) {
    return LIVE_REQUEST_STATUSES.has(String(item.status || "").toLowerCase());
  }

  if (!LIVE_BOOKING_STATUSES.has(status)) return false;

  const pickup = item.pickup_time ? Date.parse(item.pickup_time) : Number.NaN;
  if (item.booking_mode?.toLowerCase() === "scheduled" && !Number.isFinite(pickup)) {
    return true;
  }

  // Match the PWA My Trips rule: an active booking whose pickup is more than
  // two minutes in the past belongs in Past, not Upcoming.
  return Number.isFinite(pickup) && pickup > now - 120_000;
}

function tripReference(item: RiderTrip): string {
  return item.booking_reference || item.request_id;
}

function tripSearchText(item: RiderTrip): string {
  return [
    tripReference(item),
    item.pickup_location,
    item.dropoff_location,
    item.service_type,
    tripStatus(item),
  ].filter(Boolean).join(" ").toLowerCase();
}

function statusTone(status: string): "green" | "gold" | "neutral" {
  if (LIVE_BOOKING_STATUSES.has(status) || LIVE_REQUEST_STATUSES.has(status) || status === "completed") {
    return "green";
  }
  if (["pending", "pending_payment", "searching", "converting"].includes(status)) {
    return "gold";
  }
  return "neutral";
}

function titleCase(value: string): string {
  return value.replace(/_/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export function RidesScreen() {
  const router = useRouter();
  const { user } = useAuth();
  const [items, setItems] = useState<RiderTrip[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [searchInput, setSearchInput] = useState("");
  const [activeSearch, setActiveSearch] = useState("");
  const [pastPage, setPastPage] = useState(1);

  const load = useCallback(async () => {
    if (!user) {
      setItems([]);
      setError(null);
      setLoading(false);
      return;
    }

    setLoading(true);
    try {
      const response = await authClient.request<{
        success: boolean;
        data: { items: RiderTrip[] };
      }>("/api/mobile/v1/activity");
      setItems(response.data.items ?? []);
      setError(null);
      setPastPage(1);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Your trips could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, [user]);

  useFocusEffect(
    useCallback(() => {
      void load();
      const subscription = AppState.addEventListener("change", (state) => {
        if (state === "active") void load();
      });
      return () => subscription.remove();
    }, [load]),
  );

  const filteredItems = useMemo(() => {
    const query = activeSearch.trim().toLowerCase();
    if (!query) return items;
    return items.filter((item) => tripSearchText(item).includes(query));
  }, [activeSearch, items]);

  const upcomingTrips = useMemo(
    () => filteredItems.filter((item) => isUpcomingTrip(item)),
    [filteredItems],
  );
  const pastTrips = useMemo(
    () => filteredItems.filter((item) => !isUpcomingTrip(item)),
    [filteredItems],
  );
  const visiblePastTrips = pastTrips.slice(0, pastPage * PAST_PAGE_SIZE);
  const hasMorePast = visiblePastTrips.length < pastTrips.length;

  const openTrip = useCallback((item: RiderTrip) => {
    router.push({
      pathname: "/(service)/ride-status/[reference]",
      params: {
        reference: tripReference(item),
        kind: item.kind || "request",
      },
    } as never);
  }, [router]);

  const submitSearch = useCallback(() => {
    setActiveSearch(searchInput.trim());
    setPastPage(1);
  }, [searchInput]);

  const clearSearch = useCallback(() => {
    setSearchInput("");
    setActiveSearch("");
    setPastPage(1);
  }, []);

  if (!user) return <SignInScreen />;

  const tripCount = filteredItems.length;
  const tripCountLabel = tripCount === 0
    ? (activeSearch ? "No trips match your search" : "No trips yet")
    : `${tripCount} ${tripCount === 1 ? "trip" : "trips"}${activeSearch ? " matching your search" : ""}`;

  return (
    <AppScreen>
      <PageHeader
        eyebrow="Rides"
        title="My Trips"
        description="Your upcoming and past rides, requests and booking references."
      />

      <Panel>
        <View style={styles.headerRow}>
          <View style={styles.headerCopy}>
            <Text style={styles.countText}>
              {tripCountLabel}
            </Text>
            {loading ? <Text style={styles.mutedText}>Updating your trips…</Text> : null}
          </View>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Refresh trips"
            disabled={loading}
            onPress={() => void load()}
            style={styles.refreshButton}
          >
            <Text style={styles.refreshText}>Refresh</Text>
          </Pressable>
        </View>
        <ActionButton
          label="Book a Ride"
          onPress={() => router.push("/(service)/ride" as never)}
        />
      </Panel>

      <Panel>
        <SectionTitle>Search trips</SectionTitle>
        <TextInput
          accessibilityLabel="Search route, destination or booking reference"
          value={searchInput}
          onChangeText={setSearchInput}
          onSubmitEditing={submitSearch}
          returnKeyType="search"
          maxLength={64}
          placeholder="Search route, destination or booking reference"
          placeholderTextColor={palette.muted}
          style={styles.searchInput}
        />
        <View style={styles.searchActions}>
          <Pressable
            accessibilityRole="button"
            onPress={submitSearch}
            style={styles.searchButton}
          >
            <Text style={styles.searchButtonText}>Search</Text>
          </Pressable>
          {activeSearch || searchInput ? (
            <Pressable accessibilityRole="button" onPress={clearSearch} style={styles.clearButton}>
              <Text style={styles.clearButtonText}>Clear</Text>
            </Pressable>
          ) : null}
        </View>
      </Panel>

      {loading && items.length === 0 ? (
        <Panel>
          <ActivityIndicator color={palette.green} />
          <Text style={styles.loadingText}>Loading your trips…</Text>
        </Panel>
      ) : null}

      {error ? (
        <Panel>
          <Text accessibilityRole="alert" style={styles.errorText}>
            {items.length > 0 ? "Could not refresh your trips. Your last loaded results are still shown." : error}
          </Text>
          <ActionButton label="Try again" onPress={() => void load()} />
        </Panel>
      ) : null}

      {!loading && !error && filteredItems.length === 0 ? (
        <Panel>
          <EmptyState
            title={activeSearch ? "No matching trips" : "Your ride history starts here"}
            description={activeSearch
              ? "Try a different route, destination or booking reference."
              : "Your ride requests and confirmed bookings will appear here."}
          />
          {activeSearch ? (
            <Pressable accessibilityRole="button" onPress={clearSearch} style={styles.emptyAction}>
              <Text style={styles.refreshText}>Clear search</Text>
            </Pressable>
          ) : (
            <ActionButton
              label="Book your first ride"
              onPress={() => router.push("/(service)/ride" as never)}
            />
          )}
        </Panel>
      ) : null}

      {items.length > 0 && filteredItems.length > 0 ? (
        <>
          <Panel>
            <SectionTitle>Upcoming</SectionTitle>
            {upcomingTrips.length === 0 ? (
              <Text style={styles.emptySectionText}>No upcoming trips.</Text>
            ) : (
              upcomingTrips.map((item) => (
                <TripRow key={(item.kind || "request") + ":" + item.request_id} item={item} onOpen={openTrip} />
              ))
            )}
          </Panel>

          <Panel>
            <SectionTitle>Past</SectionTitle>
            {visiblePastTrips.length === 0 ? (
              <Text style={styles.emptySectionText}>No past trips.</Text>
            ) : (
              visiblePastTrips.map((item) => (
                <TripRow key={(item.kind || "request") + ":" + item.request_id} item={item} onOpen={openTrip} />
              ))
            )}
            {hasMorePast ? (
              <View style={styles.loadMoreWrap}>
                <Pressable
                  accessibilityRole="button"
                  onPress={() => setPastPage((page) => page + 1)}
                  style={styles.loadMoreButton}
                >
                  <Text style={styles.loadMoreText}>Load more past trips</Text>
                </Pressable>
                <Text style={styles.mutedText}>
                  Showing {visiblePastTrips.length} of {pastTrips.length} past trips
                </Text>
              </View>
            ) : null}
          </Panel>
        </>
      ) : null}

      {items.length >= NATIVE_ACTIVITY_FEED_LIMIT ? (
        <Text style={styles.limitNote}>
          Showing the latest {NATIVE_ACTIVITY_FEED_LIMIT} trips available to the app. The PWA supports a larger server-side search and history window; the native API needs matching pagination before this can represent your complete trip history.
        </Text>
      ) : null}
    </AppScreen>
  );
}

function TripRow({
  item,
  onOpen,
}: {
  item: RiderTrip;
  onOpen: (item: RiderTrip) => void;
}) {
  const reference = tripReference(item);
  const status = tripStatus(item);
  const route = [item.pickup_location, item.dropoff_location]
    .filter((value): value is string => Boolean(value))
    .join(" → ");
  const amount = item.fare_estimate?.amount;
  const amountLabel = amount != null && Number.isFinite(Number(amount))
    ? formatTripAmount(amount) + " " + (item.fare_estimate?.currency ?? "")
    : "—";
  const pickupLabel = formatTripDateTime(item.pickup_time);
  const upcoming = isUpcomingTrip(item);

  return (
    <View style={styles.tripRow}>
      <View style={styles.tripHeading}>
        <Text selectable style={styles.referenceText}>{reference}</Text>
        <StatusPill tone={statusTone(status)}>{titleCase(status)}</StatusPill>
      </View>
      {route ? <Text style={styles.routeText}>{route}</Text> : null}
      <Text style={styles.tripMeta}>
        {pickupLabel} · {amountLabel}
        {item.rated ? " · Rated" : ""}
      </Text>
      {item.service_type ? (
        <Text style={styles.tripService}>{titleCase(item.service_type)}</Text>
      ) : null}
      <View style={styles.tripActions}>
        <Pressable accessibilityRole="button" onPress={() => onOpen(item)} style={styles.tripAction}>
          <Text style={styles.tripActionText}>View</Text>
        </Pressable>
        {upcoming ? (
          <Pressable accessibilityRole="button" onPress={() => onOpen(item)} style={styles.tripAction}>
            <Text style={styles.tripActionText}>Track</Text>
          </Pressable>
        ) : null}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  headerRow: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 10 },
  headerCopy: { flex: 1, gap: 3 },
  countText: { color: palette.ink, fontSize: 13, fontWeight: "900" },
  mutedText: { color: palette.muted, fontSize: 11, lineHeight: 16 },
  refreshButton: { minHeight: 40, justifyContent: "center", paddingHorizontal: 10 },
  refreshText: { color: palette.greenDark, fontSize: 12, fontWeight: "900" },
  searchInput: {
    minHeight: 46,
    borderWidth: 1,
    borderColor: palette.border,
    borderRadius: 12,
    backgroundColor: palette.canvas,
    color: palette.ink,
    paddingHorizontal: 12,
    fontSize: 13,
  },
  searchActions: { flexDirection: "row", alignItems: "center", gap: 10, marginTop: 10 },
  searchButton: {
    minHeight: 42,
    minWidth: 90,
    borderRadius: 12,
    backgroundColor: palette.green,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: 16,
  },
  searchButtonText: { color: "#FFFFFF", fontSize: 12, fontWeight: "900" },
  clearButton: { minHeight: 42, justifyContent: "center", paddingHorizontal: 12 },
  clearButtonText: { color: palette.muted, fontSize: 12, fontWeight: "800" },
  loadingText: { color: palette.muted, textAlign: "center", fontSize: 12 },
  errorText: { color: "#9A3A2F", fontSize: 12, lineHeight: 18 },
  emptyAction: { alignItems: "center", paddingVertical: 8 },
  emptySectionText: { color: palette.muted, fontSize: 12, paddingVertical: 12 },
  tripRow: { borderTopWidth: 1, borderTopColor: palette.border, paddingVertical: 13, gap: 6 },
  tripHeading: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 8 },
  referenceText: { flex: 1, minWidth: 0, color: palette.ink, fontSize: 12, fontWeight: "900" },
  routeText: { color: palette.ink, fontSize: 13, fontWeight: "700", lineHeight: 19 },
  tripMeta: { color: palette.muted, fontSize: 11, lineHeight: 16 },
  tripService: { color: palette.muted, fontSize: 10, fontWeight: "700" },
  tripActions: { flexDirection: "row", alignItems: "center", gap: 8, marginTop: 2 },
  tripAction: {
    minHeight: 40,
    minWidth: 68,
    alignItems: "center",
    justifyContent: "center",
    borderWidth: 1,
    borderColor: palette.border,
    borderRadius: 10,
    paddingHorizontal: 12,
    backgroundColor: "#FFFFFF",
  },
  tripActionText: { color: palette.greenDark, fontSize: 11, fontWeight: "900" },
  loadMoreWrap: { alignItems: "center", gap: 6, marginTop: 12 },
  loadMoreButton: {
    minHeight: 44,
    width: "100%",
    maxWidth: 320,
    alignItems: "center",
    justifyContent: "center",
    borderWidth: 1,
    borderColor: palette.border,
    borderRadius: 12,
    backgroundColor: "#FFFFFF",
  },
  loadMoreText: { color: palette.greenDark, fontSize: 12, fontWeight: "900" },
  limitNote: { color: palette.muted, fontSize: 10, lineHeight: 15, paddingHorizontal: 3, paddingBottom: 8 },
});

export default RidesScreen;
