import React, { useCallback, useRef, useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { LinearGradient } from "expo-linear-gradient";
import { Ionicons } from "@expo/vector-icons";
import { useFocusEffect, useRouter } from "expo-router";
import { useAuth } from "../../auth/AuthProvider";
import { authClient } from "../../services/api";
import { userOfflineRepository } from "../../offline/repositories";
import { homeDesign, radii, spacing } from "../../theme/tokens";
import { WalletCard, AdventureFeed, HomeSectionHeader } from "../home";
import { formatTripAmount, formatTripDateTime } from "../ride/utils";
import { WorkspaceLandscapeIllustration } from "./WorkspaceLandscapeIllustration";
import { useWorkspaceTypography } from "./WorkspaceTypography";

const INK = "#0F2A1D";
const MUTED = "#58695F";
const BG = "#F1F5F1";
const FOREST_DEEP = "#0B3A27";
const GOLD = "#F2B21A";

type ActivityItem = {
  request_id: string;
  booking_reference: string;
  kind?: "request" | "booking";
  status: string;
  converted?: boolean;
  booking_status?: string;
  service_type?: string;
  created_at?: string;
  pickup_location?: string | null;
  dropoff_location?: string | null;
  pickup_time?: string | null;
  rated?: boolean;
  fare_estimate?: { amount?: number | null; currency?: string | null };
};

export function WorkspaceHomeView() {
  const router = useRouter();
  const fontsLoaded = useWorkspaceTypography();
  const {
    user,
    isOffline,
    lastVerifiedAt,
    offlineStorageError,
    retryRestoreSession,
  } = useAuth();
  const [refreshing, setRefreshing] = useState(false);
  const [cachedFeedAt, setCachedFeedAt] = useState<number | null>(null);
  const [activityItems, setActivityItems] = useState<ActivityItem[]>([]);
  const [activityLoading, setActivityLoading] = useState(true);
  const [activityError, setActivityError] = useState<string | null>(null);
  const requestInFlight = useRef(false);

  const loadActivity = useCallback(async () => {
    if (!user) {
      setActivityItems([]);
      setActivityError(null);
      setActivityLoading(false);
      return;
    }

    setActivityLoading(true);
    try {
      const response = await authClient.request<{
        success: boolean;
        data: { items: ActivityItem[] };
      }>("/api/mobile/v1/activity");
      setActivityItems(response.data.items ?? []);
      setActivityError(null);
    } catch (error) {
      setActivityError(
        error instanceof Error ? error.message : "Recent activity could not be loaded."
      );
    } finally {
      setActivityLoading(false);
    }
  }, [user]);

  useFocusEffect(
    useCallback(() => {
      void loadActivity();
      return undefined;
    }, [loadActivity])
  );

  const onRefresh = useCallback(async () => {
    if (requestInFlight.current) return;
    requestInFlight.current = true;
    setRefreshing(true);

    try {
      if (user?.public_id) {
        const cachedEntry = await userOfflineRepository.readHomeFeed(user.public_id);
        if (cachedEntry) setCachedFeedAt(cachedEntry.storedAt);
      }
      await loadActivity();
    } catch {
      // Keep the dashboard usable when the offline cache cannot be read.
    } finally {
      setRefreshing(false);
      requestInFlight.current = false;
    }
  }, [loadActivity, user?.public_id]);

  const openExplore = useCallback(() => {
    router.push("/(tabs)/explore" as never);
  }, [router]);

  const openActivity = useCallback(() => {
    router.push("/(tabs)/activity" as never);
  }, [router]);

  const firstName = user?.display_name?.trim() || user?.username || "";
  const nextRide = activityItems
    .filter((item) => {
      if (!item.pickup_time) return false;
      const pickupAt = Date.parse(item.pickup_time);
      const status = String(item.booking_status ?? item.status ?? "").toLowerCase();
      return Number.isFinite(pickupAt) &&
        pickupAt >= Date.now() &&
        !["completed", "cancelled", "no_show", "disputed"].includes(status);
    })
    .sort((left, right) =>
      Date.parse(left.pickup_time || "") - Date.parse(right.pickup_time || "")
    )[0] ?? null;

  const openRide = useCallback((item: ActivityItem) => {
    router.push({
      pathname: "/(service)/ride-status/[reference]",
      params: {
        reference: item.booking_reference || item.request_id,
        kind: item.kind || "request",
      },
    } as never);
  }, [router]);

  return (
    <ScrollView
      style={styles.scroll}
      contentContainerStyle={styles.content}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => void onRefresh()}
          tintColor={homeDesign.primaryGreen}
          colors={[homeDesign.primaryGreen]}
        />
      }
      showsVerticalScrollIndicator={false}
    >
      <Text style={[styles.greet, fontsLoaded ? styles.dmSans : undefined]}>
        {firstName ? `Welcome back, ${firstName}` : "Welcome back"}
      </Text>
      <Text style={[styles.sub, fontsLoaded ? styles.dmSans : undefined]}>Your journeys, plans and discoveries in one place.</Text>

      {(isOffline || offlineStorageError) ? (
        <View style={styles.offlineBanner}>
          <View style={styles.offlineHeading}>
            <Ionicons name="cloud-offline-outline" size={17} color={homeDesign.primaryGreen} />
            <Text style={[styles.offlineTitle, fontsLoaded ? styles.dmSans : undefined]}>
              {isOffline ? "Offline mode" : "Offline cache unavailable"}
            </Text>
          </View>
          <Text style={[styles.offlineText, fontsLoaded ? styles.dmSans : undefined]}>
            {cachedFeedAt
              ? "Saved highlights from " + new Date(cachedFeedAt).toLocaleString()
              : lastVerifiedAt
                ? "Account last verified " + new Date(lastVerifiedAt).toLocaleString()
                : (offlineStorageError || "Reconnect to refresh your Pamoja information.")}
          </Text>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Retry connection"
            onPress={() => void retryRestoreSession()}
            style={styles.retryButton}
          >
            <Text style={[styles.retryText, fontsLoaded ? styles.dmSans : undefined]}>Retry connection</Text>
          </Pressable>
        </View>
      ) : null}

      <View style={styles.scene}>
        <WorkspaceLandscapeIllustration />
        <LinearGradient
          colors={["rgba(4, 28, 18, 0.76)", "rgba(4, 28, 18, 0.12)"]}
          start={{ x: 0, y: 0.5 }}
          end={{ x: 1, y: 0.5 }}
          style={StyleSheet.absoluteFill}
        />
        <View style={styles.sceneBody}>
          <View style={styles.eyebrow}>
            <Text style={[styles.eyebrowText, fontsLoaded ? styles.dmSans : undefined]}>{nextRide ? "NEXT UP" : "YOUR PAMOJA JOURNEY"}</Text>
          </View>
          <Text style={[styles.sceneTitle, fontsLoaded ? styles.fraunces : undefined]}>
            {nextRide ? "Your next ride is scheduled." : "Make room for what’s next."}
          </Text>
          <Text style={[styles.sceneBodyText, fontsLoaded ? styles.dmSans : undefined]}>
            {nextRide
              ? [nextRide.pickup_location, nextRide.dropoff_location].filter(Boolean).join(" → ") ||
                "Your upcoming ride details are ready."
              : "Check your plans, explore new places and prepare for your next move."}
          </Text>
          <Pressable
            accessibilityRole="button"
            onPress={() => nextRide ? openRide(nextRide) : openExplore()}
            style={styles.goldButton}
          >
            <Text style={[styles.goldButtonText, fontsLoaded ? styles.dmSans : undefined]}>{nextRide ? "View ride" : "Plan a trip"}</Text>
            <Ionicons name="arrow-forward" size={15} color={INK} />
          </Pressable>
        </View>
      </View>

      <WalletCard fontFamily={fontsLoaded ? "DMSans" : undefined} />

      <View style={styles.sectionBlock}>
        <HomeSectionHeader
          title="Latest"
          actionLabel="View activity"
          onActionPress={openActivity}
          titleFontFamily={fontsLoaded ? "Fraunces" : undefined}
          actionFontFamily={fontsLoaded ? "DMSans" : undefined}
          style={styles.sectionHeader}
        />
        <View style={styles.timeline}>
          {activityLoading ? <ActivityIndicator color={homeDesign.primaryGreen} /> : null}
          {activityError ? (
            <Text style={[styles.activityMessage, fontsLoaded ? styles.dmSans : undefined]}>
              Recent activity is unavailable: {activityError}
            </Text>
          ) : null}
          {!activityLoading && !activityError && activityItems.length === 0 ? (
            <Text style={[styles.activityMessage, fontsLoaded ? styles.dmSans : undefined]}>
              Your recent ride requests and confirmed transport bookings will appear here.
            </Text>
          ) : null}
          {activityItems.slice(0, 4).map((item, index) => {
            const reference = item.booking_reference || item.request_id;
            const route = [item.pickup_location, item.dropoff_location]
              .filter((value): value is string => Boolean(value))
              .join(" → ");
            const title = item.kind === "booking" || item.converted
              ? "Ride booking"
              : "Ride request";
            const amount = item.fare_estimate?.amount;
            const amountLabel = amount != null
              ? `${formatTripAmount(amount)} ${item.fare_estimate?.currency ?? ""}`.trim()
              : "Fare pending";
            const occurredAt = item.pickup_time || item.created_at;
            const status = String(item.booking_status ?? item.status ?? "unknown")
              .replace(/_/g, " ")
              .replace(/\b\w/g, character => character.toUpperCase());

            return (
              <Pressable
                key={(item.kind || "request") + ":" + item.request_id}
                accessibilityRole="button"
                accessibilityLabel={`${title}, ${status}`}
                onPress={() => router.push({
                  pathname: "/(service)/ride-status/[reference]",
                  params: { reference, kind: item.kind || "request" },
                } as never)}
                style={[styles.event, index === 0 && styles.eventFirst]}
              >
                <View style={styles.node}>
                  <Ionicons
                    name={item.kind === "booking" || item.converted ? "checkmark-outline" : "car-outline"}
                    size={14}
                    color="#FFFFFF"
                  />
                </View>
                <View style={styles.eventText}>
                  <View style={styles.eventHeading}>
                    <Text style={[styles.eventTitle, fontsLoaded ? styles.dmSans : undefined]}>{title}</Text>
                    <Text style={[styles.eventStatus, fontsLoaded ? styles.dmSans : undefined]}>{status}</Text>
                  </View>
                  {route ? <Text style={[styles.eventDetail, fontsLoaded ? styles.dmSans : undefined]}>{route}</Text> : null}
                  <Text style={[styles.eventMeta, fontsLoaded ? styles.dmSans : undefined]}>
                    {formatTripDateTime(occurredAt)} · {amountLabel}
                    {item.rated ? " · Rated" : ""}
                  </Text>
                </View>
              </Pressable>
            );
          })}
        </View>
      </View>

      <View style={styles.sectionBlock}>
        <HomeSectionHeader
          title="Worth a look this month"
          actionLabel="Explore all"
          onActionPress={openExplore}
          titleFontFamily={fontsLoaded ? "Fraunces" : undefined}
          actionFontFamily={fontsLoaded ? "DMSans" : undefined}
          style={styles.sectionHeader}
        />
        <AdventureFeed fontFamily={fontsLoaded ? "DMSans" : undefined} />
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  scroll: { flex: 1, backgroundColor: BG },
  content: { paddingTop: 16, paddingBottom: 36 },
  greet: { color: INK, fontSize: 22, fontWeight: "700", marginHorizontal: 16 },
  sub: { color: MUTED, fontSize: 13, marginTop: 4, marginHorizontal: 16 },
  scene: {
    borderRadius: 24,
    overflow: "hidden",
    minHeight: 190,
    marginTop: 16,
    marginHorizontal: 14,
    backgroundColor: FOREST_DEEP,
  },
  sceneBody: { padding: 16, minHeight: 190, justifyContent: "flex-end", zIndex: 2 },
  dmSans: { fontFamily: "DMSans" },
  fraunces: { fontFamily: "Fraunces" },
  eyebrow: {
    alignSelf: "flex-start",
    backgroundColor: "rgba(255,255,255,0.18)",
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: 999,
    marginBottom: 10,
  },
  eyebrowText: { color: "#FFFFFF", fontSize: 9, fontWeight: "800", letterSpacing: 1 },
  sceneTitle: { color: "#FFFFFF", fontSize: 21, fontWeight: "700", lineHeight: 26 },
  sceneBodyText: { color: "rgba(255,255,255,0.93)", fontSize: 13, marginTop: 4, marginBottom: 12, lineHeight: 18 },
  goldButton: {
    alignSelf: "flex-start",
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    backgroundColor: GOLD,
    paddingHorizontal: 15,
    paddingVertical: 10,
    borderRadius: 12,
  },
  goldButtonText: { color: INK, fontSize: 13, fontWeight: "800" },
  offlineBanner: {
    backgroundColor: homeDesign.heroBg,
    borderRadius: radii.lg,
    padding: spacing.lg,
    marginHorizontal: spacing.lg,
    marginTop: spacing.md,
    gap: spacing.sm,
  },
  offlineHeading: { flexDirection: "row", alignItems: "center", gap: 8 },
  offlineTitle: { color: homeDesign.primaryGreen, fontSize: 13, fontWeight: "900" },
  offlineText: { color: homeDesign.textGray, fontSize: 11, lineHeight: 16 },
  retryButton: { alignSelf: "flex-start", paddingVertical: 4 },
  retryText: { color: homeDesign.primaryGreen, fontSize: 12, fontWeight: "900" },
  sectionBlock: { marginTop: 4 },
  sectionHeader: { marginTop: 14 },
  timeline: { paddingHorizontal: 16, gap: 10, marginBottom: 8 },
  event: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 12,
    padding: 12,
    borderRadius: 16,
    backgroundColor: "#FFFFFF",
    borderWidth: 1,
    borderColor: "#DCE5DD",
  },
  eventFirst: { borderColor: "#EBD58E", backgroundColor: "#FFFBEA" },
  node: {
    width: 30,
    height: 30,
    borderRadius: 15,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: FOREST_DEEP,
  },
  eventText: { flex: 1, minWidth: 0, gap: 4 },
  eventHeading: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 8 },
  eventTitle: { color: INK, fontSize: 13, fontWeight: "800", flexShrink: 1 },
  eventStatus: {
    color: FOREST_DEEP,
    backgroundColor: "#E8F4EC",
    paddingHorizontal: 8,
    paddingVertical: 3,
    overflow: "hidden",
    borderRadius: 999,
    fontSize: 10,
    fontWeight: "800",
    textTransform: "capitalize",
  },
  eventDetail: { color: MUTED, fontSize: 12, lineHeight: 17 },
  eventMeta: { color: MUTED, fontSize: 10, lineHeight: 15 },
  activityMessage: {
    backgroundColor: "#FFFFFF",
    borderRadius: 14,
    borderWidth: 1,
    borderColor: "#DCE5DD",
    color: MUTED,
    fontSize: 12,
    lineHeight: 18,
    padding: 14,
  },
});
