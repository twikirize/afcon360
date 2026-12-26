import React, { useCallback, useMemo, useRef, useState } from "react";
import {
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
import type {
  AccommodationBooking,
  NativeEventRegistration,
} from "@afcon360/mobile-core";
import { useAuth } from "../../auth/AuthProvider";
import {
  accommodationClient,
  authClient,
  eventClient,
} from "../../services/api";
import { userOfflineRepository } from "../../offline/repositories";
import { homeDesign, radii, spacing } from "../../theme/tokens";
import { AdventureFeed, HomeSectionHeader, WalletCard } from "../home";
import { formatTripAmount, formatTripDateTime } from "../ride/utils";
import { WorkspaceLandscapeIllustration } from "./WorkspaceLandscapeIllustration";
import { useWorkspaceTypography } from "./WorkspaceTypography";

const INK = "#0F2A1D";
const MUTED = "#58695F";
const BG = "#F1F5F1";
const FOREST_DEEP = "#0B3A27";
const GOLD = "#F2B21A";

type ActivityFilter = "all" | "rides" | "events" | "stays" | "tourism";
type DomainKind = "rides" | "events" | "stays" | "tourism";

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

type UnifiedPlan = {
  id: string;
  domain: "rides" | "stays" | "events";
  title: string;
  detail: string;
  meta: string;
  statusLabel: string;
  sortTs: number;
  upcoming: boolean;
  heroHeading: string;
  eyebrow: string;
  ctaLabel: string;
  iconName: React.ComponentProps<typeof Ionicons>["name"];
  onOpen: () => void;
};

type DomainMeta = {
  label: string;
  icon: React.ComponentProps<typeof Ionicons>["name"];
  iconBg: string;
  iconColor: string;
  readyCopy: string;
  ctaLabel: string;
  emptyTitle: string;
  emptyCopy: string;
};

const CLOSED_STATUSES = new Set([
  "completed",
  "cancelled",
  "no_show",
  "disputed",
  "refunded",
  "checked_out",
]);

const FILTER_TABS: Array<{ key: ActivityFilter; label: string }> = [
  { key: "all", label: "All" },
  { key: "rides", label: "Rides" },
  { key: "events", label: "Events" },
  { key: "stays", label: "Stays" },
  { key: "tourism", label: "Tourism" },
];

const DOMAIN_META: Record<DomainKind, DomainMeta> = {
  rides: {
    label: "Rides",
    icon: "car-outline",
    iconBg: "#E7F1E9",
    iconColor: "#0E5B36",
    readyCopy: "Ready to book a pickup",
    ctaLabel: "Book ride",
    emptyTitle: "No upcoming rides",
    emptyCopy: "Request a pickup anytime and track your driver right from here.",
  },
  events: {
    label: "Events",
    icon: "ticket-outline",
    iconBg: "#FBF3DC",
    iconColor: "#8E6200",
    readyCopy: "Discover upcoming tickets",
    ctaLabel: "Browse events",
    emptyTitle: "No event tickets yet",
    emptyCopy: "When you register for an event, your ticket appears here automatically.",
  },
  stays: {
    label: "Stays",
    icon: "bed-outline",
    iconBg: "#E8F0F0",
    iconColor: "#1B5E63",
    readyCopy: "Find a room or apartment",
    ctaLabel: "Find stay",
    emptyTitle: "No stay bookings yet",
    emptyCopy: "Your confirmed check-ins and stay details appear here automatically.",
  },
  tourism: {
    label: "Tourism",
    icon: "compass-outline",
    iconBg: "#EEF2E6",
    iconColor: "#3E6623",
    readyCopy: "Tours & safaris on website",
    ctaLabel: "Explore tours",
    emptyTitle: "Tourism runs on the web",
    emptyCopy: "Browse East African tours and safaris on Pamoja while native tour sync is being built.",
  },
};

function formatStatus(raw?: string): string {
  return String(raw ?? "unknown")
    .replace(/_/g, " ")
    .replace(/\b\w/g, (character) => character.toUpperCase());
}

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
  const [stayItems, setStayItems] = useState<AccommodationBooking[]>([]);
  const [eventItems, setEventItems] = useState<NativeEventRegistration[]>([]);
  const [activityLoading, setActivityLoading] = useState(true);
  const [hasLoadedActivity, setHasLoadedActivity] = useState(false);
  const [activityError, setActivityError] = useState<string | null>(null);
  const [activityFilter, setActivityFilter] = useState<ActivityFilter>("all");
  const requestInFlight = useRef(false);

  const loadDashboard = useCallback(async () => {
    if (!user) {
      setActivityItems([]);
      setStayItems([]);
      setEventItems([]);
      setActivityError(null);
      setActivityLoading(false);
      setHasLoadedActivity(true);
      return;
    }

    setActivityLoading(true);
    const [ridesResult, staysResult, eventsResult] =
      await Promise.allSettled([
        authClient.request<{
          success: boolean;
          data: { items: ActivityItem[] };
        }>("/api/mobile/v1/activity"),
        accommodationClient.listBookings(10, 0),
        eventClient.listRegistrations(10, 0),
      ]);

    const errors: string[] = [];

    if (ridesResult.status === "fulfilled") {
      setActivityItems(ridesResult.value.data?.items ?? []);
    } else {
      errors.push("Rides could not be refreshed.");
    }

    if (staysResult.status === "fulfilled") {
      setStayItems(staysResult.value.items ?? []);
    } else {
      errors.push("Stays could not be refreshed.");
    }

    if (eventsResult.status === "fulfilled") {
      setEventItems(eventsResult.value.items ?? []);
    } else {
      errors.push("Events could not be refreshed.");
    }

    setActivityError(errors.length > 0 ? errors.join(" ") : null);
    setActivityLoading(false);
    setHasLoadedActivity(true);
  }, [user]);

  useFocusEffect(
    useCallback(() => {
      void loadDashboard();
      return undefined;
    }, [loadDashboard])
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
      await loadDashboard();
    } catch {
      // Keep the dashboard usable when the offline cache cannot be read.
    } finally {
      setRefreshing(false);
      requestInFlight.current = false;
    }
  }, [loadDashboard, user?.public_id]);

  const openExplore = useCallback(() => {
    router.push("/(tabs)/explore" as never);
  }, [router]);

  const openRides = useCallback(() => {
    router.push("/(workspace)/rides" as never);
  }, [router]);

  const openDomain = useCallback(
    (domain: DomainKind) => {
      if (domain === "rides") router.push("/(service)/ride" as never);
      else if (domain === "events") router.push("/(workspace)/events" as never);
      else if (domain === "stays") router.push("/(workspace)/stays" as never);
      else router.push("/(workspace)/tourism" as never);
    },
    [router]
  );

  const openRide = useCallback(
    (item: ActivityItem) => {
      router.push({
        pathname: "/(service)/ride-status/[reference]",
        params: {
          reference: item.booking_reference || item.request_id,
          kind: item.kind || "request",
        },
      } as never);
    },
    [router]
  );

  const firstName = user?.display_name?.trim() || user?.username || "";

  const nextRide = useMemo(
    () =>
      activityItems
        .filter((item) => {
          if (!item.pickup_time) return false;
          const pickupAt = Date.parse(item.pickup_time);
          const status = String(item.booking_status ?? item.status ?? "").toLowerCase();
          return (
            Number.isFinite(pickupAt) &&
            pickupAt >= Date.now() &&
            !["completed", "cancelled", "no_show", "disputed"].includes(status)
          );
        })
        .sort(
          (left, right) =>
            Date.parse(left.pickup_time || "") - Date.parse(right.pickup_time || "")
        )[0] ?? null,
    [activityItems]
  );

  const nextRideRoute = nextRide
    ? [nextRide.pickup_location, nextRide.dropoff_location].filter(Boolean).join(" → ")
    : "";

  const unifiedPlans = useMemo<UnifiedPlan[]>(() => {
    const ridePlans: UnifiedPlan[] = activityItems.map((item) => {
      const route = [item.pickup_location, item.dropoff_location]
        .filter((value): value is string => Boolean(value))
        .join(" → ");
      const title =
        item.kind === "booking" || item.converted ? "Ride booking" : "Ride request";
      const amount = item.fare_estimate?.amount;
      const amountLabel =
        amount != null
          ? `${formatTripAmount(amount)} ${item.fare_estimate?.currency ?? ""}`.trim()
          : "Fare pending";
      const occurredAt = item.pickup_time || item.created_at;
      const rawStatus = String(item.booking_status ?? item.status ?? "unknown").toLowerCase();
      const ts = item.pickup_time ? Date.parse(item.pickup_time) : NaN;
      const fallbackTs = occurredAt ? Date.parse(occurredAt) : NaN;
      const upcoming =
        Number.isFinite(ts) && ts >= Date.now() && !CLOSED_STATUSES.has(rawStatus);

      return {
        id: (item.kind || "request") + ":" + item.request_id,
        domain: "rides",
        title,
        detail: route || item.booking_reference || item.request_id,
        meta: `${formatTripDateTime(occurredAt)} · ${amountLabel}${item.rated ? " · Rated" : ""}`,
        statusLabel: formatStatus(rawStatus),
        sortTs: Number.isFinite(fallbackTs) ? fallbackTs : 0,
        upcoming,
        heroHeading: "Your next ride",
        eyebrow: "NEXT UP",
        ctaLabel: "View ride",
        iconName: item.kind === "booking" || item.converted ? "checkmark-outline" : "car-outline",
        onOpen: () => openRide(item),
      };
    });

    const stayPlans: UnifiedPlan[] = stayItems.map((item) => {
      const occurredAt = item.check_in || item.created_at;
      const ts = occurredAt ? Date.parse(occurredAt) : NaN;
      const rawStatus = String(item.status ?? "confirmed").toLowerCase();
      const upcoming =
        Number.isFinite(ts) &&
        ts >= Date.now() - 12 * 3600 * 1000 &&
        !CLOSED_STATUSES.has(rawStatus);
      const location = [item.property.city, item.property.country].filter(Boolean).join(", ");
      const nightsLabel = item.nights
        ? `${item.nights} ${item.nights === 1 ? "night" : "nights"}`
        : "";

      return {
        id: "stay:" + item.booking_reference,
        domain: "stays",
        title: item.property.title || "Stay booking",
        detail: [location, nightsLabel].filter(Boolean).join(" · ") || item.booking_reference,
        meta: [formatTripDateTime(occurredAt), `${item.currency} ${item.amount}`]
          .filter(Boolean)
          .join(" · "),
        statusLabel: formatStatus(rawStatus),
        sortTs: Number.isFinite(ts) ? ts : 0,
        upcoming,
        heroHeading: "Upcoming stay",
        eyebrow: "NEXT UP · STAY",
        ctaLabel: "View stay",
        iconName: "bed-outline",
        onOpen: () => router.push("/(workspace)/stays" as never),
      };
    });

    const eventPlans: UnifiedPlan[] = eventItems.map((item) => {
      const occurredAt = item.event.start_date || item.created_at;
      const ts = occurredAt ? Date.parse(occurredAt) : NaN;
      const rawStatus = String(item.status ?? "registered").toLowerCase();
      const phase = item.event_phase;
      const upcoming =
        phase === "upcoming" ||
        phase === "in_progress" ||
        (phase !== "past" &&
          phase !== "cancelled" &&
          Number.isFinite(ts) &&
          ts >= Date.now() - 4 * 3600 * 1000 &&
          !CLOSED_STATUSES.has(rawStatus));

      return {
        id: "event:" + item.registration_reference,
        domain: "events",
        title: item.event.name || "Event ticket",
        detail: [item.event.city, item.ticket_type].filter(Boolean).join(" · ") || item.ticket_number,
        meta: formatTripDateTime(occurredAt),
        statusLabel: formatStatus(rawStatus),
        sortTs: Number.isFinite(ts) ? ts : 0,
        upcoming,
        heroHeading: "Upcoming event",
        eyebrow: "NEXT UP · EVENT",
        ctaLabel: "View ticket",
        iconName: "ticket-outline",
        onOpen: () => router.push("/(workspace)/events" as never),
      };
    });

    return [...ridePlans, ...stayPlans, ...eventPlans].sort((a, b) => {
      if (a.upcoming !== b.upcoming) return a.upcoming ? -1 : 1;
      if (a.upcoming && b.upcoming) return a.sortTs - b.sortTs;
      return b.sortTs - a.sortTs;
    });
  }, [activityItems, stayItems, eventItems, openRide, router]);

  const nextOtherPlan = useMemo(
    () =>
      unifiedPlans.find((plan) => plan.upcoming && plan.domain !== "rides") ?? null,
    [unifiedPlans]
  );

  const showOtherHero = Boolean(
    nextOtherPlan &&
      (!nextRide ||
        nextOtherPlan.sortTs < Date.parse(nextRide.pickup_time || ""))
  );

  const hasAnyUpcoming = Boolean(nextRide || nextOtherPlan);

  const activeDomains = useMemo(() => {
    const set = new Set<DomainKind>();
    for (const plan of unifiedPlans) set.add(plan.domain);
    return set;
  }, [unifiedPlans]);

  const filteredPlans = useMemo(() => {
    if (activityFilter === "all") return unifiedPlans;
    if (activityFilter === "tourism") return [];
    return unifiedPlans.filter((plan) => plan.domain === activityFilter);
  }, [activityFilter, unifiedPlans]);

  const initialLoading = activityLoading && !hasLoadedActivity;
  const selectedMeta = activityFilter !== "all" ? DOMAIN_META[activityFilter] : null;

  const quickActions: Array<{
    key: DomainKind;
    label: string;
    icon: React.ComponentProps<typeof Ionicons>["name"];
    bg: string;
    color: string;
  }> = [
    { key: "rides", label: "Book ride", icon: "car-outline", bg: "#E7F1E9", color: "#0E5B36" },
    { key: "events", label: "Events", icon: "ticket-outline", bg: "#FBF3DC", color: "#8E6200" },
    { key: "stays", label: "Stays", icon: "bed-outline", bg: "#E8F0F0", color: "#1B5E63" },
    { key: "tourism", label: "Tourism", icon: "compass-outline", bg: "#EEF2E6", color: "#3E6623" },
  ];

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
      {isOffline || offlineStorageError ? (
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
                : offlineStorageError || "Reconnect to refresh your Pamoja information."}
          </Text>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Retry connection"
            onPress={() => void retryRestoreSession()}
            style={styles.retryButton}
          >
            <Text style={[styles.retryText, fontsLoaded ? styles.dmSans : undefined]}>
              Retry connection
            </Text>
          </Pressable>
        </View>
      ) : null}

      {/* Seamless deep-green hero band with curved bottom edge & nested Next Up card */}
      <View style={styles.heroBand}>
        <View style={styles.heroCurve} pointerEvents="none" />
        <View style={styles.heroGreeting}>
          <Text
            numberOfLines={1}
            style={[styles.heroGreetingTitle, fontsLoaded ? styles.fraunces : undefined]}
          >
            {firstName ? `Welcome back, ${firstName}` : "Welcome back"}
          </Text>
          <Text style={[styles.heroGreetingSub, fontsLoaded ? styles.dmSans : undefined]}>
            Your rides, stays, and events in one place.
          </Text>
        </View>

        <View style={styles.scene}>
          <WorkspaceLandscapeIllustration />
          <LinearGradient
            colors={["rgba(4, 28, 18, 0.20)", "rgba(4, 28, 18, 0.88)"]}
            start={{ x: 0, y: 0 }}
            end={{ x: 0, y: 1 }}
            style={StyleSheet.absoluteFill}
          />
          {initialLoading ? (
            <View style={styles.sceneBody} accessible accessibilityLabel="Loading your next-up scene">
              <View style={styles.sceneSkeletonEyebrow} />
              <View style={styles.sceneSkeletonTitle} />
              <View style={styles.sceneSkeletonCopy} />
              <View style={styles.sceneSkeletonButton} />
            </View>
          ) : showOtherHero && nextOtherPlan ? (
            <View style={styles.sceneBody}>
              <Text style={[styles.sceneTitle, fontsLoaded ? styles.fraunces : undefined]}>
                {nextOtherPlan.heroHeading}
              </Text>
              <Text style={[styles.sceneBodyText, fontsLoaded ? styles.dmSans : undefined]}>
                {[nextOtherPlan.title, nextOtherPlan.detail, nextOtherPlan.meta]
                  .filter(Boolean)
                  .join("\n")}
              </Text>
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={nextOtherPlan.ctaLabel}
                onPress={nextOtherPlan.onOpen}
                style={styles.goldButton}
              >
                <Text style={[styles.goldButtonText, fontsLoaded ? styles.dmSans : undefined]}>
                  {nextOtherPlan.ctaLabel}
                </Text>
                <Ionicons name="arrow-forward" size={15} color={INK} />
              </Pressable>
            </View>
          ) : (
            <View style={styles.sceneBody}>
              <Text style={[styles.sceneTitle, fontsLoaded ? styles.fraunces : undefined]}>
                {nextRide ? "Your next ride" : "Make room for what’s next."}
              </Text>
              <Text style={[styles.sceneBodyText, fontsLoaded ? styles.dmSans : undefined]}>
                {nextRide
                  ? [
                      nextRideRoute || "Your upcoming transport booking",
                      "Pickup " + formatTripDateTime(nextRide.pickup_time),
                    ].join("\n")
                  : "Your next ride, stay or event ticket will appear here automatically."}
              </Text>
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={nextRide ? "View your next ride" : "Plan a trip"}
                onPress={() => nextRide ? openRide(nextRide) : openExplore()}
                style={styles.goldButton}
              >
                <Text style={[styles.goldButtonText, fontsLoaded ? styles.dmSans : undefined]}>
                  {nextRide ? "View ride" : "Plan a trip"}
                </Text>
                <Ionicons name="arrow-forward" size={15} color={INK} />
              </Pressable>
            </View>
          )}
        </View>
      </View>

      {/* Fast one-tap thumb-zone actions */}
      <View style={styles.quickGrid}>
        {quickActions.map((action) => (
          <Pressable
            key={action.key}
            accessibilityRole="button"
            accessibilityLabel={action.label}
            onPress={() => openDomain(action.key)}
            style={({ pressed }) => [
              styles.quickCard,
              pressed ? styles.quickCardPressed : null,
            ]}
          >
            <View style={[styles.quickIconBox, { backgroundColor: action.bg }]}>
              <Ionicons name={action.icon} size={15} color={action.color} />
            </View>
            <Text
              numberOfLines={1}
              style={[styles.quickLabel, fontsLoaded ? styles.dmSans : undefined]}
            >
              {action.label}
            </Text>
          </Pressable>
        ))}
      </View>

      <WalletCard loading={initialLoading} fontFamily={fontsLoaded ? "DMSans" : undefined} />

      {/* Real dynamic Upcoming card — shown only when user has an actual upcoming plan */}
      {!initialLoading && hasAnyUpcoming ? (() => {
        const soonest = unifiedPlans.find((plan) => plan.upcoming);
        if (!soonest) return null;
        const meta = DOMAIN_META[soonest.domain];
        return (
          <View style={styles.upcomingBlock}>
            <View style={styles.upcomingHeader}>
              <Text style={[styles.sectionTitle, fontsLoaded ? styles.fraunces : undefined]}>
                Coming up
              </Text>
              <Text style={[styles.upcomingHint, fontsLoaded ? styles.dmSans : undefined]}>
                Next up
              </Text>
            </View>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={`${soonest.title}, ${soonest.statusLabel}`}
              onPress={soonest.onOpen}
              style={({ pressed }) => [
                styles.serviceCard,
                pressed ? styles.quickCardPressed : null,
              ]}
            >
              <View style={[styles.domainIconBox, { backgroundColor: meta.iconBg }]}>
                <Ionicons name={soonest.iconName} size={18} color={meta.iconColor} />
              </View>
              <View style={styles.listRowText}>
                <Text
                  numberOfLines={1}
                  style={[styles.listRowTitle, fontsLoaded ? styles.dmSans : undefined]}
                >
                  {soonest.title}
                </Text>
                <Text
                  numberOfLines={1}
                  style={[styles.listRowDetail, fontsLoaded ? styles.dmSans : undefined]}
                >
                  {[soonest.detail, soonest.meta].filter(Boolean).join(" · ")}
                </Text>
              </View>
              <Ionicons name="chevron-forward" size={16} color="#8E9B92" />
            </Pressable>
          </View>
        );
      })() : null}

      <View style={styles.sectionBlock}>
        <HomeSectionHeader
          title="Latest rides"
          actionLabel="View all trips"
          onActionPress={openRides}
          titleFontFamily={fontsLoaded ? "Fraunces" : undefined}
          actionFontFamily={fontsLoaded ? "DMSans" : undefined}
          style={styles.sectionHeader}
        />

        {/* Sleek editorial underline tabs */}
        <View style={styles.underlineTabBar} accessibilityRole="tablist">
          {FILTER_TABS.map((tab) => {
            const active = activityFilter === tab.key;
            return (
              <Pressable
                key={tab.key}
                accessibilityRole="tab"
                accessibilityState={{ selected: active }}
                onPress={() => setActivityFilter(tab.key)}
                style={[styles.underlineTab, active ? styles.underlineTabActive : null]}
              >
                <Text
                  numberOfLines={1}
                  style={[
                    styles.underlineTabText,
                    active ? styles.underlineTabTextActive : null,
                    fontsLoaded ? styles.dmSans : undefined,
                  ]}
                >
                  {tab.label}
                </Text>
              </Pressable>
            );
          })}
        </View>

        <View style={styles.timeline}>
          {initialLoading ? (
            [0, 1, 2].map((index) => (
              <View
                key={"activity-skeleton-" + index}
                style={[styles.event, styles.skeletonEvent]}
                accessible
                accessibilityLabel="Loading recent activity"
              >
                <View style={styles.skeletonNode} />
                <View style={styles.skeletonEventText}>
                  <View style={styles.skeletonEventHeading} />
                  <View style={styles.skeletonEventDetail} />
                  <View style={styles.skeletonEventMeta} />
                </View>
              </View>
            ))
          ) : activityFilter === "all" ? (
            <>
              {unifiedPlans.slice(0, 6).map((plan) => {
                const meta = DOMAIN_META[plan.domain];
                return (
                  <Pressable
                    key={plan.id}
                    accessibilityRole="button"
                    accessibilityLabel={`${plan.title}, ${plan.statusLabel}`}
                    onPress={plan.onOpen}
                    style={({ pressed }) => [
                      styles.serviceCard,
                      pressed ? styles.quickCardPressed : null,
                    ]}
                  >
                    <View style={[styles.domainIconBox, { backgroundColor: meta.iconBg }]}>
                      <Ionicons name={plan.iconName} size={18} color={meta.iconColor} />
                    </View>
                    <View style={styles.listRowText}>
                      <Text
                        numberOfLines={1}
                        style={[styles.listRowTitle, fontsLoaded ? styles.dmSans : undefined]}
                      >
                        {plan.title}
                      </Text>
                      <Text
                        numberOfLines={1}
                        style={[styles.listRowDetail, fontsLoaded ? styles.dmSans : undefined]}
                      >
                        {[plan.detail, plan.meta, plan.statusLabel].filter(Boolean).join(" · ")}
                      </Text>
                    </View>
                    <Ionicons name="chevron-forward" size={16} color="#8E9B92" />
                  </Pressable>
                );
              })}
              {(["rides", "events", "stays", "tourism"] as DomainKind[])
                .filter((domain) => !activeDomains.has(domain))
                .map((domain) => {
                  const meta = DOMAIN_META[domain];
                  return (
                    <Pressable
                      key={"ready:" + domain}
                      accessibilityRole="button"
                      accessibilityLabel={`${meta.label}, ${meta.readyCopy}`}
                      onPress={() => openDomain(domain)}
                      style={({ pressed }) => [
                        styles.serviceCard,
                        pressed ? styles.quickCardPressed : null,
                      ]}
                    >
                      <View style={[styles.domainIconBox, { backgroundColor: meta.iconBg }]}>
                        <Ionicons name={meta.icon} size={18} color={meta.iconColor} />
                      </View>
                      <View style={styles.listRowText}>
                        <Text
                          numberOfLines={1}
                          style={[styles.listRowTitle, fontsLoaded ? styles.dmSans : undefined]}
                        >
                          {meta.label}
                        </Text>
                        <Text
                          numberOfLines={1}
                          style={[styles.listRowDetail, fontsLoaded ? styles.dmSans : undefined]}
                        >
                          {meta.readyCopy}
                        </Text>
                      </View>
                      <Ionicons name="chevron-forward" size={16} color="#8E9B92" />
                    </Pressable>
                  );
                })}
            </>
          ) : filteredPlans.length > 0 ? (
            <>
              {filteredPlans.slice(0, 6).map((plan) => {
                const meta = DOMAIN_META[plan.domain];
                return (
                  <Pressable
                    key={plan.id}
                    accessibilityRole="button"
                    accessibilityLabel={`${plan.title}, ${plan.statusLabel}`}
                    onPress={plan.onOpen}
                    style={({ pressed }) => [
                      styles.serviceCard,
                      pressed ? styles.quickCardPressed : null,
                    ]}
                  >
                    <View style={[styles.domainIconBox, { backgroundColor: meta.iconBg }]}>
                      <Ionicons name={plan.iconName} size={18} color={meta.iconColor} />
                    </View>
                    <View style={styles.listRowText}>
                      <Text
                        numberOfLines={1}
                        style={[styles.listRowTitle, fontsLoaded ? styles.dmSans : undefined]}
                      >
                        {plan.title}
                      </Text>
                      <Text
                        numberOfLines={1}
                        style={[styles.listRowDetail, fontsLoaded ? styles.dmSans : undefined]}
                      >
                        {[plan.detail, plan.meta, plan.statusLabel].filter(Boolean).join(" · ")}
                      </Text>
                    </View>
                    <Ionicons name="chevron-forward" size={16} color="#8E9B92" />
                  </Pressable>
                );
              })}
            </>
          ) : selectedMeta ? (
            <View style={styles.emptyCard}>
              <View style={[styles.emptyIconBox, { backgroundColor: selectedMeta.iconBg }]}>
                <Ionicons name={selectedMeta.icon} size={20} color={selectedMeta.iconColor} />
              </View>
              <Text style={[styles.emptyTitle, fontsLoaded ? styles.dmSans : undefined]}>
                {selectedMeta.emptyTitle}
              </Text>
              <Text style={[styles.emptyCopy, fontsLoaded ? styles.dmSans : undefined]}>
                {selectedMeta.emptyCopy}
              </Text>
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={selectedMeta.ctaLabel}
                onPress={() => openDomain(activityFilter as DomainKind)}
                style={styles.emptyButton}
              >
                <Text style={[styles.emptyButtonText, fontsLoaded ? styles.dmSans : undefined]}>
                  {selectedMeta.ctaLabel}
                </Text>
                <Ionicons name="arrow-forward" size={14} color="#FFFFFF" />
              </Pressable>
            </View>
          ) : null}

          {activityError && !initialLoading ? (
            <Text style={[styles.errorNote, fontsLoaded ? styles.dmSans : undefined]}>
              {activityError}
            </Text>
          ) : null}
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
  content: { paddingTop: 0, paddingBottom: 36 },
  heroBand: {
    backgroundColor: FOREST_DEEP,
    paddingTop: 8,
    paddingBottom: 6,
    position: "relative",
    overflow: "visible",
  },
  heroCurve: {
    position: "absolute",
    left: 0,
    right: 0,
    bottom: 0,
    height: 62,
    backgroundColor: BG,
    borderTopLeftRadius: 28,
    borderTopRightRadius: 28,
  },
  heroGreeting: {
    paddingHorizontal: 18,
    paddingBottom: 10,
  },
  heroGreetingTitle: {
    color: "#F3DCA0",
    fontSize: 23,
    fontWeight: "600",
    letterSpacing: -0.3,
  },
  heroGreetingSub: {
    color: "rgba(255, 255, 255, 0.78)",
    fontSize: 13,
    marginTop: 3,
  },
  scene: {
    borderRadius: 20,
    overflow: "hidden",
    minHeight: 170,
    marginHorizontal: 16,
    backgroundColor: FOREST_DEEP,
    shadowColor: "#04160D",
    shadowOffset: { width: 0, height: 10 },
    shadowOpacity: 0.18,
    shadowRadius: 18,
    elevation: 6,
  },
  sceneBody: { padding: 18, minHeight: 170, justifyContent: "flex-end", zIndex: 2 },
  dmSans: { fontFamily: "DMSans" },
  fraunces: { fontFamily: "Fraunces" },
  sceneSkeletonEyebrow: {
    width: 84,
    height: 12,
    borderRadius: 6,
    marginBottom: 10,
    backgroundColor: "rgba(255,255,255,0.34)",
  },
  sceneSkeletonTitle: {
    width: "78%",
    height: 22,
    borderRadius: 7,
    marginBottom: 9,
    backgroundColor: "rgba(255,255,255,0.54)",
  },
  sceneSkeletonCopy: {
    width: "90%",
    height: 12,
    borderRadius: 6,
    marginBottom: 16,
    backgroundColor: "rgba(255,255,255,0.32)",
  },
  sceneSkeletonButton: {
    width: 112,
    height: 38,
    borderRadius: 12,
    backgroundColor: "rgba(242,178,26,0.66)",
  },
  sceneTitle: { color: "#FFFFFF", fontSize: 22, fontWeight: "700", lineHeight: 27 },
  sceneBodyText: {
    color: "rgba(255,255,255,0.90)",
    fontSize: 12.5,
    marginTop: 5,
    marginBottom: 14,
    lineHeight: 18,
  },
  goldButton: {
    alignSelf: "flex-start",
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    backgroundColor: GOLD,
    paddingHorizontal: 16,
    paddingVertical: 10,
    borderRadius: 12,
  },
  goldButtonText: { color: INK, fontSize: 13, fontWeight: "800" },
  quickGrid: {
    flexDirection: "row",
    gap: 8,
    marginHorizontal: 16,
    marginTop: 10,
  },
  quickCard: {
    flex: 1,
    flexDirection: "row",
    borderRadius: 14,
    backgroundColor: "#FFFFFF",
    borderWidth: 1,
    borderColor: "#E3EBE4",
    paddingVertical: 9,
    paddingHorizontal: 3,
    alignItems: "center",
    justifyContent: "center",
    gap: 4,
    shadowColor: "#0B3A27",
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.04,
    shadowRadius: 6,
    elevation: 1,
  },
  quickCardPressed: { opacity: 0.82 },
  quickIconBox: {
    width: 24,
    height: 24,
    borderRadius: 8,
    alignItems: "center",
    justifyContent: "center",
  },
  quickLabel: { color: "#122419", fontSize: 10.5, fontWeight: "600" },
  upcomingBlock: {
    marginTop: 18,
    marginHorizontal: 16,
    gap: 8,
  },
  upcomingHeader: {
    flexDirection: "row",
    alignItems: "baseline",
    justifyContent: "space-between",
  },
  sectionTitle: {
    color: INK,
    fontSize: 18,
    fontWeight: "600",
  },
  upcomingHint: {
    color: MUTED,
    fontSize: 12,
    fontWeight: "500",
  },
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
  underlineTabBar: {
    flexDirection: "row",
    marginHorizontal: 16,
    marginBottom: 12,
    borderBottomWidth: 1,
    borderBottomColor: "#DCE5DD",
    gap: 18,
  },
  underlineTab: {
    paddingBottom: 9,
    borderBottomWidth: 2,
    borderBottomColor: "transparent",
  },
  underlineTabActive: {
    borderBottomColor: FOREST_DEEP,
  },
  underlineTabText: {
    color: "#5C6C62",
    fontSize: 13,
    fontWeight: "500",
  },
  underlineTabTextActive: {
    color: FOREST_DEEP,
    fontWeight: "700",
  },
  timeline: { paddingHorizontal: 16, gap: 9, marginBottom: 8 },
  serviceCard: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    minHeight: 62,
    paddingHorizontal: 14,
    paddingVertical: 11,
    borderRadius: 15,
    backgroundColor: "#FFFFFF",
    borderWidth: 1,
    borderColor: "#E3EBE4",
    shadowColor: "#0B3A27",
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.03,
    shadowRadius: 5,
    elevation: 1,
  },
  domainIconBox: {
    width: 38,
    height: 38,
    borderRadius: 11,
    alignItems: "center",
    justifyContent: "center",
  },
  listRowText: { flex: 1, minWidth: 0, gap: 2 },
  listRowTitle: { color: "#122419", fontSize: 13.5, fontWeight: "600" },
  listRowDetail: { color: MUTED, fontSize: 12 },
  emptyCard: {
    backgroundColor: "#FFFFFF",
    borderRadius: 18,
    borderWidth: 1,
    borderColor: "#DFE7E0",
    padding: 20,
    alignItems: "center",
    gap: 8,
  },
  emptyIconBox: {
    width: 44,
    height: 44,
    borderRadius: 13,
    alignItems: "center",
    justifyContent: "center",
  },
  emptyTitle: { color: "#122419", fontSize: 15, fontWeight: "600" },
  emptyCopy: { color: MUTED, fontSize: 12.5, lineHeight: 18, textAlign: "center" },
  emptyButton: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    marginTop: 4,
    backgroundColor: "#0E5B36",
    borderRadius: 12,
    paddingHorizontal: 16,
    paddingVertical: 10,
  },
  emptyButtonText: { color: "#FFFFFF", fontSize: 13, fontWeight: "600" },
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
  skeletonEvent: {
    minHeight: 70,
    alignItems: "center",
    backgroundColor: "#FFFFFF",
  },
  skeletonNode: {
    width: 36,
    height: 36,
    borderRadius: 11,
    backgroundColor: "#E2EBE4",
  },
  skeletonEventText: { flex: 1, gap: 8 },
  skeletonEventHeading: {
    width: "46%",
    height: 11,
    borderRadius: 6,
    backgroundColor: "#E3EBE5",
  },
  skeletonEventDetail: {
    width: "82%",
    height: 9,
    borderRadius: 5,
    backgroundColor: "#EDF1ED",
  },
  skeletonEventMeta: {
    width: "58%",
    height: 8,
    borderRadius: 5,
    backgroundColor: "#EDF1ED",
  },
  errorNote: {
    color: "#6C766E",
    fontSize: 11.5,
    lineHeight: 16,
    paddingHorizontal: 4,
  },
});
