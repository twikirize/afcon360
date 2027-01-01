import React, { useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import {
  Pressable,
  RefreshControl,
  ScrollView,
  StatusBar,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { LinearGradient } from "expo-linear-gradient";
import { Ionicons } from "@expo/vector-icons";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import Svg, {
  Circle,
  Defs,
  LinearGradient as SvgLinearGradient,
  Path,
  Rect,
  Stop,
} from "react-native-svg";
import { getEffectiveTopInset } from "@afcon360/mobile-ui";
import type {
  AccommodationBooking,
  NativeEventRegistration,
  WalletTransaction,
} from "@afcon360/mobile-core";
import { useAuth } from "../../auth/AuthProvider";
import { useNotifications } from "../../auth/NotificationProvider";
import {
  accommodationClient,
  authClient,
  eventClient,
  walletClient,
} from "../../services/api";
import { userOfflineRepository } from "../../offline/repositories";
import { dashboardClient } from "../../services/dashboard";
import type { DashboardFeedItem } from "../../types/dashboard";
import { homeDesign, radii, spacing } from "../../theme/tokens";
import { AdventureFeed, HomeSectionHeader, WalletCard } from "../home";
import { formatTripAmount, formatTripDateTime } from "../ride/utils";
import { WorkspaceDrawerContext } from "./UserWorkspaceShell";
import { WorkspaceLandscapeIllustration } from "./WorkspaceLandscapeIllustration";
import { useWorkspaceTypography } from "./WorkspaceTypography";

const INK = "#0F2A1D";
const MUTED = "#58695F";
const BG = "#F5F5EE";
const FOREST_DEEP = "#0B3A27";
const GOLD = "#F2B21A";

type ActivityFilter = "all" | "rides" | "events" | "stays" | "tourism";
type DomainKind = "rides" | "events" | "stays" | "tourism";
type HomeDomain = "rides" | "events" | "stays" | "wallet";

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

type ActivityLifecycle = "ongoing" | "upcoming" | "past";

type UnifiedPlan = {
  id: string;
  domain: "rides" | "stays" | "events" | "wallet";
  title: string;
  detail: string;
  meta: string;
  statusLabel: string;
  badgeLabel?: string;
  lifecycle: ActivityLifecycle;
  sortTs: number;
  upcoming: boolean;
  heroHeading: string;
  eyebrow: string;
  ctaLabel: string;
  iconName: React.ComponentProps<typeof Ionicons>["name"];
  pickupLabel?: string | null;
  dropoffLabel?: string | null;
  dateIso?: string | null;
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
  "no_match",
  "arrived",
  "refunded",
  "checked_out",
  "declined",
  "expired",
  "failed",
]);

const ONGOING_STATUSES = new Set([
  "in_progress",
  "ongoing",
  "active",
  "driver_assigned",
  "driver_en_route",
  "pickup_arrived",
  "picked_up",
  "en_route",
  "started",
  "matched",
  "assigned",
  "checked_in",
]);

const LIFECYCLE_ORDER: Record<ActivityLifecycle, number> = {
  ongoing: 0,
  upcoming: 1,
  past: 2,
};

const LIFECYCLE_META: Record<
  ActivityLifecycle,
  { label: string; bg: string; dot: string; text: string }
> = {
  ongoing: { label: "Ongoing", bg: "#E6F4EC", dot: "#16A34A", text: "#0E5B36" },
  upcoming: { label: "Upcoming", bg: "#FBF3DC", dot: "#D97706", text: "#8A5A00" },
  past: { label: "Past", bg: "#F0F1EC", dot: "#8A948C", text: "#58635B" },
};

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

const WALLET_ICON_BG = "#FBF3DC";
const WALLET_ICON_COLOR = "#8E6200";

function formatWalletTitle(rawType?: string): string {
  const value = String(rawType ?? "").toLowerCase();
  if (value.includes("deposit") || value.includes("top")) return "Wallet top-up";
  if (value.includes("transfer")) return "Wallet transfer";
  if (value.includes("withdraw")) return "Wallet withdrawal";
  if (value.includes("refund")) return "Wallet refund";
  if (value.includes("pay")) return "Wallet payment";
  return rawType ? `Wallet · ${formatStatus(rawType)}` : "Wallet activity";
}

function formatStatus(raw?: string): string {
  return String(raw ?? "unknown")
    .replace(/_/g, " ")
    .replace(/\b\w/g, (character) => character.toUpperCase());
}

function getGreetingSalutation(): string {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

function formatTimeLeft(iso?: string | null, now = Date.now()): string {
  if (!iso) return "";
  const target = Date.parse(iso);
  if (!Number.isFinite(target)) return "";
  const diffMs = target - now;
  if (diffMs <= 0) return "Now";
  const totalMinutes = Math.round(diffMs / 60000);
  if (totalMinutes < 60) return `in ${totalMinutes} min`;
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  if (hours < 24) {
    return minutes > 0 ? `in ${hours}h ${minutes}m` : `in ${hours}h`;
  }
  const days = Math.round(hours / 24);
  return days === 1 ? "in 1 day" : `in ${days} days`;
}

export function WorkspaceHomeView() {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const topInset = getEffectiveTopInset(insets.top);
  const fontsLoaded = useWorkspaceTypography();
  const { openDrawer, showMenu } = useContext(WorkspaceDrawerContext);
  const { unreadCount } = useNotifications();
  const {
    user,
    isOffline,
    lastVerifiedAt,
    offlineStorageError,
    retryRestoreSession,
  } = useAuth();
  const [refreshing, setRefreshing] = useState(false);
  const [adventureImagesReady, setAdventureImagesReady] = useState(false);
  const [headerQuery, setHeaderQuery] = useState("");
  const [activityFilter, setActivityFilter] = useState<ActivityFilter>("all");
  const [cachedFeedAt, setCachedFeedAt] = useState<number | null>(null);
  const [dashboardOwnerId, setDashboardOwnerId] = useState<string | null>(user?.public_id ?? null);
  const dashboardOwnerRef = useRef<string | null>(user?.public_id ?? null);
  const [domainErrors, setDomainErrors] = useState<Record<HomeDomain, string | null>>({
    rides: null, stays: null, events: null, wallet: null,
  });
  const [domainRetrying, setDomainRetrying] = useState<Record<HomeDomain, boolean>>({
    rides: false, stays: false, events: false, wallet: false,
  });
  const [dashboardNextUp, setDashboardNextUp] = useState<DashboardFeedItem | null>(null);
  const [nextUpOwnerId, setNextUpOwnerId] = useState<string | null>(user?.public_id ?? null);
  const [nextUpError, setNextUpError] = useState<string | null>(null);
  const [nextUpLoading, setNextUpLoading] = useState(true);
  const activeOwnerRef = useRef<string | null>(user?.public_id ?? null);
  activeOwnerRef.current = user?.public_id ?? null;
  const [activityItems, setActivityItems] = useState<ActivityItem[]>([]);
  const [stayItems, setStayItems] = useState<AccommodationBooking[]>([]);
  const [eventItems, setEventItems] = useState<NativeEventRegistration[]>([]);
  const [walletTransactions, setWalletTransactions] = useState<WalletTransaction[]>([]);
  const [activityLoading, setActivityLoading] = useState(true);
  const [hasLoadedActivity, setHasLoadedActivity] = useState(false);
  const requestInFlight = useRef(false);
  const [clockNow, setClockNow] = useState(() => Date.now());

  useEffect(() => {
    const interval = setInterval(() => setClockNow(Date.now()), 60_000);
    return () => clearInterval(interval);
  }, []);

  const refreshDomain = useCallback(async (domain: HomeDomain, ownerId: string) => {
    if (activeOwnerRef.current !== ownerId) return;
    setDomainRetrying(previous => ({ ...previous, [domain]: true }));
    setDomainErrors(previous => ({ ...previous, [domain]: null }));
    try {
      if (domain === "rides") {
        const response = await authClient.request<{
          success: boolean;
          data: { items: ActivityItem[] };
        }>("/api/mobile/v1/activity");
        if (activeOwnerRef.current !== ownerId) return;
        const items = response.data?.items ?? [];
        setActivityItems(items);
        await userOfflineRepository.saveHomeDomain(ownerId, "rides", items);
      } else if (domain === "stays") {
        const response = await accommodationClient.listBookings(10, 0);
        if (activeOwnerRef.current !== ownerId) return;
        setStayItems(response.items ?? []);
        await userOfflineRepository.saveHomeDomain(ownerId, "stays", response.items ?? []);
      } else if (domain === "events") {
        const response = await eventClient.listRegistrations(10, 0);
        if (activeOwnerRef.current !== ownerId) return;
        setEventItems(response.items ?? []);
        await userOfflineRepository.saveHomeDomain(ownerId, "events", response.items ?? []);
      } else {
        const response = await walletClient.getTransactions(6, 0);
        if (activeOwnerRef.current !== ownerId) return;
        setWalletTransactions(response.items ?? []);
        await userOfflineRepository.saveHomeDomain(ownerId, "wallet", response.items ?? []);
      }
    } catch (cause) {
      if (activeOwnerRef.current === ownerId) {
        setDomainErrors(previous => ({
          ...previous,
          [domain]: cause instanceof Error ? cause.message : "This section could not be refreshed.",
        }));
      }
    } finally {
      if (activeOwnerRef.current === ownerId) {
        setDomainRetrying(previous => ({ ...previous, [domain]: false }));
      }
    }
  }, []);

  const refreshNextUp = useCallback(async (ownerId: string) => {
    setNextUpError(null);
    try {
      const response = await dashboardClient.getNextUp();
      if (activeOwnerRef.current !== ownerId) return;
      setDashboardNextUp(response.item);
      setNextUpOwnerId(ownerId);
      await userOfflineRepository.saveDashboardNextUp(ownerId, response).catch(() => undefined);
    } catch (cause) {
      if (activeOwnerRef.current === ownerId) {
        setNextUpError(cause instanceof Error ? cause.message : "Next Up could not be refreshed.");
      }
    } finally {
      if (activeOwnerRef.current === ownerId) setNextUpLoading(false);
    }
  }, []);

  const loadDashboard = useCallback(async () => {
    const ownerId = user?.public_id ?? null;
    if (!ownerId) {
      dashboardOwnerRef.current = null;
      setDashboardOwnerId(null);
      setNextUpOwnerId(null);
      setDashboardNextUp(null);
      setActivityItems([]);
      setStayItems([]);
      setEventItems([]);
      setWalletTransactions([]);
      setDomainErrors({ rides: null, stays: null, events: null, wallet: null });
      setNextUpError(null);
      setActivityLoading(false);
      setNextUpLoading(false);
      setHasLoadedActivity(true);
      return;
    }

    activeOwnerRef.current = ownerId;
    if (dashboardOwnerRef.current !== ownerId) {
      dashboardOwnerRef.current = ownerId;
      // Never render a previous account's Dashboard data while the next
      // account's encrypted snapshot is being opened.
      setActivityItems([]);
      setStayItems([]);
      setEventItems([]);
      setWalletTransactions([]);
      setDashboardNextUp(null);
      setNextUpOwnerId(null);
      setDomainErrors({ rides: null, stays: null, events: null, wallet: null });
      setNextUpError(null);
      setHasLoadedActivity(false);
      setNextUpLoading(true);
      setDashboardOwnerId(ownerId);
    }

    setActivityLoading(true);
    const [ridesCache, staysCache, eventsCache, walletCache, nextUpCache] = await Promise.all([
      userOfflineRepository.readHomeDomain<ActivityItem[]>(ownerId, "rides").catch(() => null),
      userOfflineRepository.readHomeDomain<AccommodationBooking[]>(ownerId, "stays").catch(() => null),
      userOfflineRepository.readHomeDomain<NativeEventRegistration[]>(ownerId, "events").catch(() => null),
      userOfflineRepository.readHomeDomain<WalletTransaction[]>(ownerId, "wallet").catch(() => null),
      userOfflineRepository.readDashboardNextUp(ownerId).catch(() => null),
    ]);
    if (activeOwnerRef.current !== ownerId) return;

    setActivityItems(ridesCache?.value ?? []);
    setStayItems(staysCache?.value ?? []);
    setEventItems(eventsCache?.value ?? []);
    setWalletTransactions(walletCache?.value ?? []);
    setDashboardNextUp(nextUpCache?.value.item ?? null);
    setNextUpOwnerId(ownerId);
    setNextUpLoading(!nextUpCache);
    const cacheTimes = [
      ridesCache?.storedAt, staysCache?.storedAt, eventsCache?.storedAt,
      walletCache?.storedAt, nextUpCache?.storedAt,
    ].filter((value): value is number => typeof value === "number");
    if (cacheTimes.length) setCachedFeedAt(Math.max(...cacheTimes));
    setHasLoadedActivity(true);
    setActivityLoading(false);

    await Promise.all([
      refreshDomain("rides", ownerId),
      refreshDomain("stays", ownerId),
      refreshDomain("events", ownerId),
      refreshDomain("wallet", ownerId),
      refreshNextUp(ownerId),
    ]);
    if (activeOwnerRef.current === ownerId) setActivityLoading(false);
  }, [refreshDomain, refreshNextUp, user?.public_id]);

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
      await loadDashboard();
    } catch {
      // Keep the dashboard usable when the offline cache cannot be read.
    } finally {
      setRefreshing(false);
      requestInFlight.current = false;
    }
  }, [loadDashboard]);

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

  const rawDisplayName = (user?.display_name?.trim() || user?.username || "").trim();
  const firstName = rawDisplayName ? rawDisplayName.split(/\s+/)[0] : "";
  const avatarInitial = (rawDisplayName || "P").charAt(0).toUpperCase() || "P";
  const greetingText = firstName
    ? `${getGreetingSalutation()}, ${firstName}`
    : getGreetingSalutation();

  const submitHeaderSearch = useCallback(() => {
    const q = headerQuery.trim();
    if (q) {
      router.push({ pathname: "/(tabs)/explore", params: { q } } as never);
    } else {
      router.push("/(tabs)/explore" as never);
    }
  }, [headerQuery, router]);

  const dashboardOwnerIsCurrent = dashboardOwnerId === (user?.public_id ?? null);
  const visibleActivityItems = dashboardOwnerIsCurrent ? activityItems : [];
  const visibleStayItems = dashboardOwnerIsCurrent ? stayItems : [];
  const visibleEventItems = dashboardOwnerIsCurrent ? eventItems : [];
  const visibleWalletTransactions = dashboardOwnerIsCurrent ? walletTransactions : [];

  const unifiedPlans = useMemo<UnifiedPlan[]>(() => {
    const ridePlans: UnifiedPlan[] = visibleActivityItems.map((item) => {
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
      const now = Date.now();
      const lifecycle: ActivityLifecycle = CLOSED_STATUSES.has(rawStatus)
        ? "past"
        : ONGOING_STATUSES.has(rawStatus)
          ? "ongoing"
          : Number.isFinite(ts) && ts >= now
            ? "upcoming"
            : Number.isFinite(fallbackTs) && fallbackTs < now - 30 * 60 * 1000
              ? "past"
              : "upcoming";
      const upcoming = lifecycle !== "past";

      return {
        id: (item.kind || "request") + ":" + item.request_id,
        domain: "rides",
        title,
        detail: route || item.booking_reference || item.request_id,
        meta: `${formatTripDateTime(occurredAt)} · ${amountLabel}${item.rated ? " · Rated" : ""}`,
        statusLabel: formatStatus(rawStatus),
        lifecycle,
        sortTs: Number.isFinite(fallbackTs) ? fallbackTs : 0,
        upcoming,
        heroHeading: lifecycle === "ongoing" ? "Active ride" : "Upcoming ride",
        eyebrow: lifecycle === "ongoing" ? "ONGOING · RIDE" : "NEXT UP · RIDE",
        ctaLabel: "View details",
        iconName: item.kind === "booking" || item.converted ? "checkmark-outline" : "car-outline",
        pickupLabel: item.pickup_location ?? null,
        dropoffLabel: item.dropoff_location ?? null,
        dateIso: item.pickup_time ?? item.created_at ?? null,
        onOpen: () => openRide(item),
      };
    });

    const stayPlans: UnifiedPlan[] = visibleStayItems.map((item) => {
      const occurredAt = item.check_in || item.created_at;
      const ts = occurredAt ? Date.parse(occurredAt) : NaN;
      const checkOutTs = item.check_out ? Date.parse(item.check_out) : NaN;
      const rawStatus = String(item.status ?? "confirmed").toLowerCase();
      const now = Date.now();
      const lifecycle: ActivityLifecycle = CLOSED_STATUSES.has(rawStatus)
        ? "past"
        : rawStatus === "checked_in" ||
            (Number.isFinite(ts) && ts <= now && Number.isFinite(checkOutTs) && checkOutTs >= now)
          ? "ongoing"
          : Number.isFinite(ts) && ts > now
            ? "upcoming"
            : Number.isFinite(ts) && ts <= now
              ? "past"
              : "upcoming";
      const upcoming = lifecycle !== "past";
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
        lifecycle,
        sortTs: Number.isFinite(ts) ? ts : 0,
        upcoming,
        heroHeading: lifecycle === "ongoing" ? "Current stay" : "Upcoming stay",
        eyebrow: lifecycle === "ongoing" ? "ONGOING · STAY" : "NEXT UP · STAY",
        ctaLabel: "View details",
        iconName: "bed-outline",
        dateIso: occurredAt ?? null,
        onOpen: () => router.push({
          pathname: "/(workspace)/stays",
          params: { booking_reference: item.booking_reference },
        } as never),
      };
    });

    const eventPlans: UnifiedPlan[] = visibleEventItems.map((item) => {
      const occurredAt = item.event.start_date || item.created_at;
      const ts = occurredAt ? Date.parse(occurredAt) : NaN;
      const rawStatus = String(item.status ?? "registered").toLowerCase();
      const phase = item.event_phase;
      const now = Date.now();
      const lifecycle: ActivityLifecycle =
        phase === "in_progress" || ONGOING_STATUSES.has(rawStatus)
          ? "ongoing"
          : phase === "past" || phase === "cancelled" || CLOSED_STATUSES.has(rawStatus)
            ? "past"
            : phase === "upcoming"
              ? "upcoming"
              : Number.isFinite(ts) && ts <= now && ts >= now - 4 * 3600 * 1000
                ? "ongoing"
                : Number.isFinite(ts) && ts > now
                  ? "upcoming"
                  : "past";
      const upcoming = lifecycle !== "past";

      return {
        id: "event:" + item.registration_reference,
        domain: "events",
        title: item.event.name || "Event ticket",
        detail: [item.event.city, item.ticket_type].filter(Boolean).join(" · ") || item.ticket_number,
        meta: formatTripDateTime(occurredAt),
        statusLabel: formatStatus(rawStatus),
        lifecycle,
        sortTs: Number.isFinite(ts) ? ts : 0,
        upcoming,
        heroHeading: lifecycle === "ongoing" ? "Happening now" : "Upcoming event",
        eyebrow: lifecycle === "ongoing" ? "ONGOING · EVENT" : "NEXT UP · EVENT",
        ctaLabel: "View details",
        iconName: "ticket-outline",
        dateIso: occurredAt ?? null,
        onOpen: () => router.push({
          pathname: "/(workspace)/events",
          params: { registration_reference: item.registration_reference },
        } as never),
      };
    });

    const walletPlans: UnifiedPlan[] = visibleWalletTransactions.map((tx) => {
      const occurredAt = tx.created_at;
      const ts = occurredAt ? Date.parse(occurredAt) : NaN;
      const rawStatus = String(tx.status ?? "completed").toLowerCase();
      const sign = tx.direction === "received" ? "+" : "-";
      const amountText = `${sign}${tx.currency} ${tx.amount}`.trim();
      const isPending = rawStatus === "pending";
      const lifecycle: ActivityLifecycle = isPending ? "ongoing" : "past";

      return {
        id: "wallet:" + tx.reference,
        domain: "wallet",
        title: formatWalletTitle(tx.type),
        detail: amountText,
        meta: formatTripDateTime(occurredAt),
        statusLabel: formatStatus(rawStatus),
        badgeLabel: isPending ? "Pending" : "Wallet",
        lifecycle,
        sortTs: Number.isFinite(ts) ? ts : 0,
        upcoming: false,
        heroHeading: "Wallet activity",
        eyebrow: "WALLET",
        ctaLabel: "Open wallet",
        iconName: tx.direction === "received" ? "arrow-down-outline" : "wallet-outline",
        dateIso: occurredAt ?? null,
        onOpen: () => router.push("/(workspace)/wallet" as never),
      };
    });

    return [...ridePlans, ...stayPlans, ...eventPlans, ...walletPlans].sort((a, b) => {
      const orderDiff = LIFECYCLE_ORDER[a.lifecycle] - LIFECYCLE_ORDER[b.lifecycle];
      if (orderDiff !== 0) return orderDiff;
      if (a.lifecycle === "upcoming") return a.sortTs - b.sortTs;
      return b.sortTs - a.sortTs;
    });
  }, [visibleActivityItems, visibleStayItems, visibleEventItems, visibleWalletTransactions, openRide, router]);

  const nextUpPlan = useMemo<UnifiedPlan | null>(() => {
    const item = dashboardOwnerIsCurrent && nextUpOwnerId === user?.public_id
      ? dashboardNextUp
      : null;
    if (!item) return null;
    const domain: UnifiedPlan["domain"] =
      item.domain === "transport" ? "rides" :
      item.domain === "accommodation" ? "stays" :
      item.domain === "events" ? "events" : "wallet";
    const lifecycle: ActivityLifecycle = item.phase === "ongoing" ? "ongoing" : "upcoming";
    const dateIso = item.schedule_at ?? item.created_at ?? null;
    const onOpen = () => {
      if (item.domain === "transport") {
        router.push({
          pathname: "/(service)/ride-status/[reference]",
          params: {
            reference: item.reference,
            kind: item.detail_endpoint.includes("/bookings/") ? "booking" : "request",
          },
        } as never);
      } else if (item.domain === "accommodation") {
        router.push({
          pathname: "/(workspace)/stays",
          params: { booking_reference: item.reference },
        } as never);
      } else if (item.domain === "events") {
        router.push({
          pathname: "/(workspace)/events",
          params: { registration_reference: item.reference },
        } as never);
      } else {
        router.push("/(workspace)/wallet" as never);
      }
    };
    return {
      id: domain + ":" + item.reference,
      domain,
      title: item.title,
      detail: item.subtitle || item.title,
      meta: dateIso ? formatTripDateTime(dateIso) : "Schedule pending",
      statusLabel: formatStatus(item.status),
      lifecycle,
      sortTs: dateIso ? Date.parse(dateIso) || 0 : 0,
      upcoming: true,
      heroHeading: lifecycle === "ongoing" ? "Your current commitment" : "Your next commitment",
      eyebrow: lifecycle === "ongoing" ? "ONGOING" : "NEXT UP",
      ctaLabel: domain === "rides" ? "View ride" : "View details",
      iconName: domain === "rides" ? "car-outline" : domain === "stays" ? "bed-outline" :
        domain === "events" ? "ticket-outline" : "wallet-outline",
      pickupLabel: item.pickup_location ?? null,
      dropoffLabel: item.dropoff_location ?? null,
      dateIso,
      onOpen,
    };
  }, [dashboardNextUp, dashboardOwnerIsCurrent, nextUpOwnerId, router, user?.public_id]);

  const retryNextUp = useCallback(() => {
    if (user?.public_id) void refreshNextUp(user.public_id);
  }, [refreshNextUp, user?.public_id]);

  const retryDomain = useCallback((domain: HomeDomain) => {
    if (user?.public_id) void refreshDomain(domain, user.public_id);
  }, [refreshDomain, user?.public_id]);

  const initialLoading = activityLoading && !hasLoadedActivity;

  const quickActions: Array<{
    key: DomainKind;
    label: string;
    icon: React.ComponentProps<typeof Ionicons>["name"];
    bg: string;
    color: string;
  }> = [
    { key: "rides", label: "Book Ride", icon: "car-outline", bg: "#E7F0EA", color: "#254D3D" },
    { key: "events", label: "Events", icon: "ticket-outline", bg: "#FBF0DC", color: "#B4741B" },
    { key: "stays", label: "Stays", icon: "bed-outline", bg: "#EBF0F7", color: "#496587" },
    { key: "tourism", label: "Tourism", icon: "compass-outline", bg: "#EFF2E2", color: "#5C6F36" },
  ];

  const featuredCategories: Array<{
    key: string;
    domain: DomainKind;
    title: string;
    subtitle: string;
    icon: React.ComponentProps<typeof Ionicons>["name"];
    bg: string;
    color: string;
  }> = [
    {
      key: "safaris",
      domain: "tourism",
      title: "Safaris & Trails",
      subtitle: "Wildlife & guided trails",
      icon: "walk-outline",
      bg: "#EFEFE0",
      color: "#6B6D38",
    },
    {
      key: "expeditions",
      domain: "tourism",
      title: "Expeditions",
      subtitle: "Multi-day experiences",
      icon: "trail-sign-outline",
      bg: "#F8EBE2",
      color: "#9A5B36",
    },
  ];

  return (
    <ScrollView
      style={styles.scroll}
      contentContainerStyle={[
        styles.content,
        { paddingBottom: Math.max(insets.bottom + 24, 36) },
      ]}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => void onRefresh()}
          tintColor={homeDesign.primaryGreen}
          colors={[homeDesign.primaryGreen]}
        />
      }
      onScroll={(event) => {
        if (!adventureImagesReady && event.nativeEvent.contentOffset.y >= 420) {
          setAdventureImagesReady(true);
        }
      }}
      scrollEventThrottle={160}
      showsVerticalScrollIndicator={false}
    >
      <StatusBar barStyle="light-content" />

      {/* Single continuous dark green block (#0F2B20 -> #1B4332), rounded bottom only */}
      <LinearGradient
        colors={["#0F2B20", "#1B4332"]}
        start={{ x: 0, y: 0 }}
        end={{ x: 0, y: 1 }}
        style={[
          styles.heroBlock,
          { paddingTop: topInset + 10 },
        ]}
      >
        {/* Top bar row: hamburger, search pill, bell with unread dot, gold avatar */}
        <View style={styles.topBarRow}>
          {showMenu ? (
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="Open workspace navigation"
              onPress={openDrawer}
              hitSlop={10}
              style={styles.headerIconButton}
            >
              <Ionicons name="menu-outline" size={23} color="#FFFFFF" />
            </Pressable>
          ) : null}

          <View style={styles.searchPill}>
            <Ionicons
              name="search-outline"
              size={17}
              color="rgba(255, 255, 255, 0.72)"
            />
            <TextInput
              value={headerQuery}
              onChangeText={setHeaderQuery}
              onSubmitEditing={submitHeaderSearch}
              placeholder="Search stays, events, tours"
              placeholderTextColor="rgba(255, 255, 255, 0.62)"
              returnKeyType="search"
              autoCorrect={false}
              accessibilityLabel="Search stays, events, tours"
              style={[
                styles.searchPillInput,
                fontsLoaded ? styles.dmSans : undefined,
              ]}
            />
          </View>

          <Pressable
            accessibilityRole="button"
            accessibilityLabel={
              unreadCount > 0
                ? `Notifications, ${unreadCount} unread`
                : "Open notifications"
            }
            onPress={() => router.push("/(service)/notifications" as never)}
            style={styles.headerIconButton}
          >
            <Ionicons name="notifications-outline" size={22} color="#FFFFFF" />
            {unreadCount > 0 ? <View style={styles.unreadDot} /> : null}
          </Pressable>

          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Open your account"
            onPress={() => router.push("/(workspace)/account" as never)}
            style={styles.headerAvatar}
          >
            <Text
              style={[
                styles.headerAvatarText,
                fontsLoaded ? styles.dmSans : undefined,
              ]}
              maxFontSizeMultiplier={1.15}
            >
              {avatarInitial}
            </Text>
          </Pressable>
        </View>

        {/* Greeting block — directly inside same green background */}
        <View style={styles.heroGreeting}>
          <Text
            numberOfLines={1}
            adjustsFontSizeToFit
            minimumFontScale={0.8}
            maxFontSizeMultiplier={1.25}
            style={[
              styles.heroGreetingTitle,
              fontsLoaded ? styles.fraunces : undefined,
            ]}
          >
            {greetingText}
          </Text>
          <Text
            style={[
              styles.heroGreetingSub,
              fontsLoaded ? styles.dmSans : undefined,
            ]}
            maxFontSizeMultiplier={1.25}
          >
            Here’s what’s next.
          </Text>
        </View>

        {/* Scenic next-up card: retain the target's regional landscape artwork. */}
        <View style={styles.nextUpScene}>
          <WorkspaceLandscapeIllustration />
          <LinearGradient
            colors={["rgba(4, 28, 18, 0.22)", "rgba(4, 28, 18, 0.78)"]}
            start={{ x: 0, y: 0 }}
            end={{ x: 0, y: 1 }}
            style={StyleSheet.absoluteFill}
          />
          <View style={styles.nextUpCard}>
          {initialLoading || nextUpLoading ? (
            <View
              accessible
              accessibilityLabel="Loading your next trip"
              style={styles.nextUpSkeleton}
            >
              <View style={styles.sceneSkeletonEyebrow} />
              <View style={styles.sceneSkeletonTitle} />
              <View style={styles.sceneSkeletonCopy} />
              <View style={styles.sceneSkeletonButton} />
            </View>
          ) : nextUpPlan ? (
            <>
              <View style={styles.nextUpTopRow}>
                <Text
                  style={[
                    styles.nextUpEyebrow,
                    fontsLoaded ? styles.dmSans : undefined,
                  ]}
                  maxFontSizeMultiplier={1.2}
                >
                  {nextUpPlan.eyebrow}
                </Text>
                <View style={styles.statusChip}>
                  <View style={styles.statusChipDot} />
                  <Text
                    style={[
                      styles.statusChipText,
                      fontsLoaded ? styles.dmSans : undefined,
                    ]}
                    maxFontSizeMultiplier={1.15}
                  >
                    {nextUpPlan.statusLabel}
                  </Text>
                </View>
              </View>
              <Text
                numberOfLines={2}
                style={[
                  styles.nextUpTitle,
                  fontsLoaded ? styles.fraunces : undefined,
                ]}
                maxFontSizeMultiplier={1.25}
              >
                {nextUpPlan.domain === "rides"
                  ? nextUpPlan.lifecycle === "ongoing" ? "Your active ride" : "Your next ride"
                  : nextUpPlan.title}
              </Text>
              {nextUpPlan.pickupLabel || nextUpPlan.dropoffLabel ? (
                <View style={styles.routeRow}>
                  <View style={styles.routeStop}>
                    <Ionicons
                      name="location-outline"
                      size={13}
                      color="rgba(255, 255, 255, 0.72)"
                    />
                    <Text
                      numberOfLines={1}
                      style={[
                        styles.routeStopText,
                        fontsLoaded ? styles.dmSans : undefined,
                      ]}
                      maxFontSizeMultiplier={1.15}
                    >
                      {nextUpPlan.pickupLabel || "Pickup"}
                    </Text>
                  </View>
                  <View style={styles.routeConnector}>
                    <View style={styles.routeConnectorDot} />
                    <View style={styles.routeConnectorLine} />
                    <View style={styles.routeConnectorDot} />
                  </View>
                  <View style={styles.routeStop}>
                    <Ionicons
                      name="location-outline"
                      size={13}
                      color="rgba(255, 255, 255, 0.72)"
                    />
                    <Text
                      numberOfLines={1}
                      style={[
                        styles.routeStopText,
                        fontsLoaded ? styles.dmSans : undefined,
                      ]}
                      maxFontSizeMultiplier={1.15}
                    >
                      {nextUpPlan.dropoffLabel || "Destination"}
                    </Text>
                  </View>
                </View>
              ) : nextUpPlan.detail ? (
                <Text
                  numberOfLines={1}
                  style={[
                    styles.nextUpDetail,
                    fontsLoaded ? styles.dmSans : undefined,
                  ]}
                >
                  {nextUpPlan.detail}
                </Text>
              ) : null}
              <Text
                numberOfLines={1}
                style={[
                  styles.nextUpDeparture,
                  fontsLoaded ? styles.dmSans : undefined,
                ]}
                maxFontSizeMultiplier={1.2}
              >
                {nextUpPlan.domain === "rides"
                  ? [
                      nextUpPlan.dateIso
                        ? `Departure: ${formatTripDateTime(nextUpPlan.dateIso)}`
                        : "",
                      formatTimeLeft(nextUpPlan.dateIso, clockNow),
                    ]
                      .filter(Boolean)
                      .join(" · ") || "Departure time pending"
                  : [
                      nextUpPlan.meta.split(" · ")[0],
                      Number.isFinite(nextUpPlan.sortTs) &&
                      nextUpPlan.sortTs > 0
                        ? formatTimeLeft(
                            new Date(nextUpPlan.sortTs).toISOString(),
                            clockNow
                          )
                        : "",
                    ]
                      .filter(Boolean)
                      .join(" · ") || "Schedule pending"}
              </Text>
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={nextUpPlan.domain === "rides" ? "View ride" : "View details"}
                onPress={nextUpPlan.onOpen}
                style={[styles.goldButton, styles.nextUpCta]}
              >
                <Text
                  style={[
                    styles.goldButtonText,
                    fontsLoaded ? styles.dmSans : undefined,
                  ]}
                  maxFontSizeMultiplier={1.2}
                >
                  {nextUpPlan.domain === "rides" ? "View ride" : "View details"}
                </Text>
                <Ionicons name="arrow-forward" size={15} color="#0F2B20" />
              </Pressable>
            </>
          ) : (
            <>
              <View style={styles.nextUpTopRow}>
                <Text
                  style={[
                    styles.nextUpEyebrow,
                    fontsLoaded ? styles.dmSans : undefined,
                  ]}
                  maxFontSizeMultiplier={1.2}
                >
                  NEXT UP
                </Text>
              </View>
              <Text
                style={[
                  styles.nextUpTitle,
                  fontsLoaded ? styles.fraunces : undefined,
                ]}
                maxFontSizeMultiplier={1.25}
              >
                {nextUpError ? "Next Up unavailable" : "No plans yet"}
              </Text>
              <Text
                style={[
                  styles.nextUpDetail,
                  fontsLoaded ? styles.dmSans : undefined,
                ]}
                maxFontSizeMultiplier={1.25}
              >
                {nextUpError ?? "When you book a ride, stay, or event, it appears here."}
              </Text>
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={nextUpError ? "Retry Next Up" : "Plan a trip"}
                onPress={nextUpError ? retryNextUp : openExplore}
                style={[styles.goldButton, styles.emptyNextUpButton]}
              >
                <Text
                  style={[
                    styles.goldButtonText,
                    fontsLoaded ? styles.dmSans : undefined,
                  ]}
                  maxFontSizeMultiplier={1.2}
                >
                  {nextUpError ? "Retry" : "Plan a trip"}
                </Text>
                <Ionicons name="arrow-forward" size={15} color="#0F2B20" />
              </Pressable>
            </>
          )}
          </View>
        </View>
      </LinearGradient>

      {nextUpError && nextUpPlan ? (
        <View style={styles.nextUpErrorRow}>
          <Text style={[styles.nextUpErrorText, fontsLoaded ? styles.dmSans : undefined]}>
            Next Up could not be refreshed. Your saved commitment is shown.
          </Text>
          <Pressable accessibilityRole="button" onPress={retryNextUp}>
            <Text style={[styles.domainRetryText, fontsLoaded ? styles.dmSans : undefined]}>Retry</Text>
          </Pressable>
        </View>
      ) : null}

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
              <Ionicons name={action.icon} size={19} color={action.color} />
            </View>
            <Text
              numberOfLines={1}
              adjustsFontSizeToFit
              minimumFontScale={0.8}
              maxFontSizeMultiplier={1.2}
              style={[styles.quickLabel, fontsLoaded ? styles.dmSans : undefined]}
            >
              {action.label}
            </Text>
          </Pressable>
        ))}
      </View>

      {/* Featured Tourism category row */}
      <WalletCard loading={initialLoading} fontFamily={fontsLoaded ? "DMSans" : undefined} />

      <View style={styles.featuredRow}>
        {featuredCategories.map((cat) => (
          <Pressable
            key={cat.key}
            accessibilityRole="button"
            accessibilityLabel={`${cat.title}, ${cat.subtitle}`}
            onPress={() => openDomain(cat.domain)}
            style={({ pressed }) => [
              styles.featuredCard,
              pressed ? styles.quickCardPressed : null,
            ]}
          >
            <View style={[styles.featuredIconBox, { backgroundColor: cat.bg }]}>
              <Ionicons name={cat.icon} size={20} color={cat.color} />
            </View>
            <View style={styles.featuredTextWrap}>
              <Text
                numberOfLines={1}
                maxFontSizeMultiplier={1.2}
                style={[styles.featuredTitle, fontsLoaded ? styles.dmSans : undefined]}
              >
                {cat.title}
              </Text>
              <Text
                numberOfLines={1}
                maxFontSizeMultiplier={1.2}
                style={[styles.featuredSub, fontsLoaded ? styles.dmSans : undefined]}
              >
                {cat.subtitle}
              </Text>
            </View>
          </Pressable>
        ))}
      </View>

      {/* Multi-domain Your Activity snippets: rides, stays, events & wallet */}
      {!initialLoading ? (() => {
        const filteredPlans = activityFilter === "all"
          ? unifiedPlans
          : activityFilter === "tourism"
            ? []
            : unifiedPlans.filter((plan) => plan.domain === activityFilter);
        const snippets = filteredPlans.slice(0, 5);
        const lead = snippets[0] ?? null;
        const selectedMeta = activityFilter === "all" ? null : DOMAIN_META[activityFilter];
        return (
          <View style={styles.upcomingBlock}>
            <View style={styles.activityHeaderRow}>
              <Text style={[styles.sectionTitle, fontsLoaded ? styles.dmSans : undefined]}>
                Your Activity
              </Text>
              <Pressable
                accessibilityRole="button"
                accessibilityLabel="See all activity"
                onPress={() => router.push("/(workspace)/activity" as never)}
                hitSlop={{ top: 10, right: 10, bottom: 10, left: 10 }}
                style={styles.activitySeeAll}
              >
                <Text
                  style={[styles.activitySeeAllText, fontsLoaded ? styles.dmSans : undefined]}
                  maxFontSizeMultiplier={1.2}
                >
                  See all
                </Text>
                <Ionicons name="chevron-forward" size={14} color="#0E5B36" />
              </Pressable>
            </View>

            <View style={styles.activityFilterRow} accessibilityRole="tablist">
              {FILTER_TABS.map((tab) => {
                const active = activityFilter === tab.key;
                return (
                  <Pressable
                    key={tab.key}
                    accessibilityRole="tab"
                    accessibilityState={{ selected: active }}
                    onPress={() => setActivityFilter(tab.key)}
                    style={[styles.activityFilterTab, active ? styles.activityFilterTabActive : null]}
                  >
                    <Text
                      numberOfLines={1}
                      style={[
                        styles.activityFilterText,
                        active ? styles.activityFilterTextActive : null,
                        fontsLoaded ? styles.dmSans : undefined,
                      ]}
                    >
                      {tab.label}
                    </Text>
                  </Pressable>
                );
              })}
            </View>

            {lead ? (
              <View style={styles.activityCardList}>
                {snippets.map((item, idx) => {
                  const iconBg =
                    item.domain === "wallet" ? WALLET_ICON_BG : DOMAIN_META[item.domain].iconBg;
                  const iconColor =
                    item.domain === "wallet"
                      ? WALLET_ICON_COLOR
                      : DOMAIN_META[item.domain].iconColor;
                  const lc = LIFECYCLE_META[item.lifecycle];
                  const badgeText = item.badgeLabel ?? lc.label;
                  const datePart = item.meta.split(" · ")[0] || "";
                  const timeLeft = item.lifecycle === "upcoming" ? formatTimeLeft(item.dateIso, clockNow) : "";
                  const prefix =
                    item.domain === "rides"
                      ? item.lifecycle === "ongoing"
                        ? "Active ride"
                        : item.lifecycle === "upcoming"
                          ? "Next ride"
                          : "Ride"
                      : item.domain === "events"
                        ? item.lifecycle === "ongoing"
                          ? "Happening now"
                          : item.lifecycle === "upcoming"
                            ? "Starts"
                            : "Event"
                        : item.domain === "stays"
                          ? item.lifecycle === "ongoing"
                            ? "Current stay"
                            : item.lifecycle === "upcoming"
                              ? "Check-in"
                              : "Stay"
                          : item.statusLabel;
                  const subtitleText = [
                    prefix && datePart ? `${prefix}: ${datePart}` : datePart || prefix,
                    timeLeft && timeLeft !== "Now" ? timeLeft : "",
                  ]
                    .filter(Boolean)
                    .join(" · ");
                  const footerIcon: React.ComponentProps<typeof Ionicons>["name"] =
                    item.domain === "rides"
                      ? "location-outline"
                      : item.domain === "events"
                        ? "location-outline"
                        : item.domain === "stays"
                          ? "bed-outline"
                          : "receipt-outline";
                  const gradId = `actArtFade_${item.domain}_${idx}`;
                  return (
                    <Pressable
                      key={item.id}
                      accessibilityRole="button"
                      accessibilityLabel={`${item.title}, ${badgeText}, ${item.detail}`}
                      onPress={item.onOpen}
                      style={({ pressed }) => [
                        styles.upcomingTripCard,
                        pressed ? styles.quickCardPressed : null,
                      ]}
                    >
                      <View style={styles.upcomingTripTop}>
                        <View style={styles.upcomingMapWrap} pointerEvents="none">
                          <Svg width="100%" height="100%" viewBox="0 0 180 86" preserveAspectRatio="xMaxYMid slice">
                            <Defs>
                              <SvgLinearGradient id={gradId} x1="0" y1="0" x2="1" y2="0">
                                <Stop offset="0" stopColor="#FFFFFF" stopOpacity="1" />
                                <Stop offset="0.34" stopColor="#FFFFFF" stopOpacity="0.22" />
                                <Stop offset="1" stopColor="#FFFFFF" stopOpacity="0" />
                              </SvgLinearGradient>
                            </Defs>
                            {item.domain === "rides" ? (
                              <>
                                <Rect x="0" y="0" width="180" height="86" fill="#F2F4EE" />
                                <Path d="M104 0 H180 V38 Q148 34 128 18 Z" fill="#DDEBD8" />
                                <Path d="M0 68 Q45 58 90 66 T180 54" stroke="#FFFFFF" strokeWidth="7" fill="none" />
                                <Path d="M40 0 L76 86" stroke="#FFFFFF" strokeWidth="5" fill="none" />
                                <Path d="M126 0 L102 86" stroke="#F4DFA4" strokeWidth="4" fill="none" />
                                <Path
                                  d="M52 56 C70 56, 74 34, 92 34 C112 34, 120 50, 146 42"
                                  stroke="#1B4332"
                                  strokeWidth="2.8"
                                  strokeLinecap="round"
                                  fill="none"
                                />
                                <Circle cx="52" cy="56" r="7" fill="#FFFFFF" />
                                <Circle cx="52" cy="56" r="4.5" fill="#3B82F6" />
                                <Path
                                  d="M146 21 C139.5 21 135 25.5 135 31.4 C135 39 146 46 146 46 C146 46 157 39 157 31.4 C157 25.5 152.5 21 146 21 Z"
                                  fill="#EA580C"
                                />
                                <Circle cx="146" cy="31.2" r="4" fill="#FFFFFF" />
                              </>
                            ) : item.domain === "events" ? (
                              <>
                                <Rect x="0" y="0" width="180" height="86" fill="#FBF5E6" />
                                <Circle cx="148" cy="20" r="46" fill="#F6E5BA" opacity="0.55" />
                                <Path d="M74 28 L166 10 L176 58 L84 76 Z" fill="#FFFFFF" stroke="#E8C97E" strokeWidth="1.6" />
                                <Path d="M98 23 L107 71" stroke="#E8C97E" strokeWidth="1.4" strokeDasharray="3 3" />
                                <Circle cx="136" cy="40" r="10" fill="#FBF0DC" />
                                <Path d="M136 33 L138.2 38 L143.5 38.4 L139.4 41.8 L140.7 47 L136 44.2 L131.3 47 L132.6 41.8 L128.5 38.4 L133.8 38 Z" fill="#D97706" />
                                <Circle cx="164" cy="18" r="2.6" fill="#E5A21A" />
                                <Circle cx="66" cy="62" r="2.2" fill="#E5A21A" opacity="0.7" />
                              </>
                            ) : item.domain === "stays" ? (
                              <>
                                <Rect x="0" y="0" width="180" height="86" fill="#EEF3F9" />
                                <Circle cx="150" cy="22" r="11" fill="#DCE6F3" />
                                <Circle cx="155" cy="19" r="9.5" fill="#EEF3F9" />
                                <Rect x="78" y="42" width="42" height="44" rx="5" fill="#FFFFFF" stroke="#C8D7EA" strokeWidth="1.4" />
                                <Rect x="114" y="28" width="54" height="58" rx="6" fill="#FFFFFF" stroke="#B7CAE3" strokeWidth="1.4" />
                                <Path d="M126 42 H134 M144 42 H152 M126 54 H134 M144 54 H152" stroke="#6E8EB8" strokeWidth="3" strokeLinecap="round" />
                                <Path d="M135 86 V70 C135 66.5 147 66.5 147 70 V86 Z" fill="#DCE6F3" />
                                <Path d="M90 54 H96 M102 54 H108 M90 66 H96 M102 66 H108" stroke="#9BB4D4" strokeWidth="2.8" strokeLinecap="round" />
                                <Path d="M60 80 Q118 68 180 76 V86 H60 Z" fill="#DDE6F2" />
                              </>
                            ) : (
                              <>
                                <Rect x="0" y="0" width="180" height="86" fill="#FAF6EA" />
                                <Circle cx="152" cy="44" r="44" fill="none" stroke="#ECDCAC" strokeWidth="1.5" />
                                <Circle cx="152" cy="44" r="28" fill="none" stroke="#E4CE8C" strokeWidth="1.5" />
                                <Rect x="90" y="22" width="70" height="44" rx="8" fill="#FFFFFF" stroke="#DFC478" strokeWidth="1.6" />
                                <Rect x="90" y="31" width="70" height="8" fill="#F2E2B4" />
                                <Circle cx="146" cy="52" r="6" fill="#E8B93A" />
                                <Circle cx="137" cy="52" r="6" fill="#1B4332" opacity="0.22" />
                              </>
                            )}
                            <Rect x="0" y="0" width="180" height="86" fill={`url(#${gradId})`} />
                          </Svg>
                        </View>
                        <View style={[styles.upcomingIconBox, { backgroundColor: iconBg }]}>
                          <Ionicons name={item.iconName} size={20} color={iconColor} />
                        </View>
                        <View style={styles.upcomingTextCol}>
                          <Text
                            numberOfLines={1}
                            style={[styles.upcomingCardTitle, fontsLoaded ? styles.dmSans : undefined]}
                            maxFontSizeMultiplier={1.2}
                          >
                            {item.title}
                          </Text>
                          <Text
                            numberOfLines={1}
                            style={[styles.upcomingCardMeta, fontsLoaded ? styles.dmSans : undefined]}
                            maxFontSizeMultiplier={1.2}
                          >
                            {subtitleText}
                          </Text>
                        </View>
                      </View>
                      <View style={styles.upcomingTripBottom}>
                        <View style={styles.upcomingPill}>
                          <Ionicons name={footerIcon} size={13} color={iconColor} />
                          <Text
                            numberOfLines={1}
                            style={[styles.upcomingPillText, fontsLoaded ? styles.dmSans : undefined]}
                            maxFontSizeMultiplier={1.15}
                          >
                            {item.detail || item.statusLabel}
                          </Text>
                        </View>
                        <View style={styles.activitySnippetRight}>
                          <View style={[styles.lifecyclePill, { backgroundColor: lc.bg }]}>
                            <View style={[styles.lifecycleDot, { backgroundColor: lc.dot }]} />
                            <Text
                              style={[
                                styles.lifecycleText,
                                { color: lc.text },
                                fontsLoaded ? styles.dmSans : undefined,
                              ]}
                              maxFontSizeMultiplier={1.15}
                            >
                              {badgeText}
                            </Text>
                          </View>
                          <Ionicons name="chevron-forward" size={14} color="#8E9B92" />
                        </View>
                      </View>
                    </Pressable>
                  );
                })}
              </View>
            ) : selectedMeta ? (
              <View style={styles.upcomingTripCard}>
                <Pressable
                  accessibilityRole="button"
                  accessibilityLabel={`${selectedMeta.emptyTitle}. ${selectedMeta.ctaLabel}`}
                  onPress={() => openDomain(activityFilter as DomainKind)}
                  style={({ pressed }) => [
                    styles.activitySnippetRow,
                    pressed ? styles.quickCardPressed : null,
                  ]}
                >
                  <View style={[styles.upcomingIconBox, { backgroundColor: selectedMeta.iconBg }]}>
                    <Ionicons name={selectedMeta.icon} size={19} color={selectedMeta.iconColor} />
                  </View>
                  <View style={styles.activitySnippetText}>
                    <Text
                      numberOfLines={1}
                      style={[styles.upcomingCardTitle, fontsLoaded ? styles.dmSans : undefined]}
                      maxFontSizeMultiplier={1.2}
                    >
                      {selectedMeta.emptyTitle}
                    </Text>
                    <Text
                      numberOfLines={2}
                      style={[styles.upcomingCardMeta, fontsLoaded ? styles.dmSans : undefined]}
                      maxFontSizeMultiplier={1.2}
                    >
                      {selectedMeta.emptyCopy}
                    </Text>
                  </View>
                  <Ionicons name="chevron-forward" size={15} color="#8E9B92" />
                </Pressable>
              </View>
            ) : (
              <View style={styles.upcomingTripCard}>
                <Pressable
                  accessibilityRole="button"
                  accessibilityLabel="No activity yet. Explore services"
                  onPress={openExplore}
                  style={({ pressed }) => [
                    styles.activitySnippetRow,
                    pressed ? styles.quickCardPressed : null,
                  ]}
                >
                  <View style={[styles.upcomingIconBox, { backgroundColor: "#EFF2E2" }]}>
                    <Ionicons name="sparkles-outline" size={19} color="#5C6F36" />
                  </View>
                  <View style={styles.activitySnippetText}>
                    <Text
                      numberOfLines={1}
                      style={[styles.upcomingCardTitle, fontsLoaded ? styles.dmSans : undefined]}
                      maxFontSizeMultiplier={1.2}
                    >
                      No activity yet
                    </Text>
                    <Text
                      numberOfLines={2}
                      style={[styles.upcomingCardMeta, fontsLoaded ? styles.dmSans : undefined]}
                      maxFontSizeMultiplier={1.2}
                    >
                      Recent wallet top-ups, rides, stays, events, and tours appear here.
                    </Text>
                  </View>
                  <Ionicons name="chevron-forward" size={15} color="#8E9B92" />
                </Pressable>
              </View>
            )}
            {(["rides", "stays", "events", "wallet"] as HomeDomain[]).map(domain =>
              domainErrors[domain] ? (
                <View key={domain} style={styles.domainRetryRow}>
                  <Text style={[styles.errorNote, styles.domainRetryCopy, fontsLoaded ? styles.dmSans : undefined]}>
                    {domainErrors[domain]}
                  </Text>
                  <Pressable
                    accessibilityRole="button"
                    accessibilityLabel={`Retry ${domain} activity`}
                    disabled={domainRetrying[domain]}
                    onPress={() => retryDomain(domain)}
                    style={styles.domainRetryButton}
                  >
                    <Text style={[styles.domainRetryText, fontsLoaded ? styles.dmSans : undefined]}>
                      {domainRetrying[domain] ? "Retrying…" : "Retry"}
                    </Text>
                  </Pressable>
                </View>
              ) : null
            )}
          </View>
        );
      })() : null}

      <View style={styles.sectionBlock}>
        <HomeSectionHeader
          title="Explore & Discover"
          actionLabel="Explore all"
          onActionPress={openExplore}
          titleFontFamily={fontsLoaded ? "DMSans" : undefined}
          actionFontFamily={fontsLoaded ? "DMSans" : undefined}
          style={styles.sectionHeader}
        />
        <AdventureFeed
          fontFamily={fontsLoaded ? "DMSans" : undefined}
          loadImages={adventureImagesReady}
        />
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  scroll: { flex: 1, backgroundColor: BG },
  content: { paddingTop: 0 },
  heroBlock: {
    paddingHorizontal: 16,
    paddingBottom: 22,
    borderBottomLeftRadius: 28,
    borderBottomRightRadius: 28,
    overflow: "hidden",
  },
  topBarRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    minHeight: 44,
  },
  headerIconButton: {
    width: 44,
    height: 44,
    borderRadius: 22,
    alignItems: "center",
    justifyContent: "center",
    position: "relative",
    flexShrink: 0,
  },
  unreadDot: {
    position: "absolute",
    top: 10,
    right: 11,
    width: 8,
    height: 8,
    borderRadius: 4,
    backgroundColor: "#F97316",
    borderWidth: 1.5,
    borderColor: "#143527",
  },
  searchPill: {
    flex: 1,
    minWidth: 0,
    minHeight: 44,
    borderRadius: 22,
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    paddingHorizontal: 13,
    backgroundColor: "rgba(255, 255, 255, 0.11)",
    borderWidth: 1,
    borderColor: "rgba(255, 255, 255, 0.12)",
  },
  searchPillInput: {
    flex: 1,
    minWidth: 0,
    color: "#FFFFFF",
    fontSize: 13,
    paddingVertical: 0,
  },
  headerAvatar: {
    width: 44,
    height: 44,
    borderRadius: 22,
    backgroundColor: GOLD,
    alignItems: "center",
    justifyContent: "center",
    flexShrink: 0,
  },
  headerAvatarText: {
    color: "#0F2B20",
    fontSize: 15,
    fontWeight: "800",
  },
  heroGreeting: {
    marginTop: 20,
    marginBottom: 16,
  },
  heroGreetingTitle: {
    color: "#EDD79C",
    fontSize: 27,
    lineHeight: 33,
    fontWeight: "600",
    letterSpacing: -0.4,
  },
  heroGreetingSub: {
    color: "rgba(255, 255, 255, 0.68)",
    fontSize: 14,
    lineHeight: 20,
    marginTop: 4,
  },
  nextUpScene: {
    minHeight: 220,
    borderRadius: 20,
    overflow: "hidden",
    backgroundColor: "#174C55",
  },
  nextUpCard: {
    borderRadius: 20,
    padding: 16,
    backgroundColor: "rgba(4, 28, 18, 0.42)",
    borderWidth: 1,
    borderColor: "rgba(255, 255, 255, 0.16)",
  },
  nextUpSkeleton: {
    paddingVertical: 4,
  },
  nextUpTopRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 10,
    marginBottom: 10,
  },
  nextUpEyebrow: {
    color: "rgba(255, 255, 255, 0.70)",
    fontSize: 11,
    fontWeight: "700",
    letterSpacing: 1.2,
  },
  statusChip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 999,
    backgroundColor: "rgba(255, 255, 255, 0.11)",
    borderWidth: 1,
    borderColor: "rgba(255, 255, 255, 0.18)",
  },
  statusChipDot: {
    width: 6,
    height: 6,
    borderRadius: 3,
    backgroundColor: "#4ADE80",
  },
  statusChipText: {
    color: "#E8F5EE",
    fontSize: 11.5,
    fontWeight: "600",
  },
  nextUpTitle: {
    color: "#FFFFFF",
    fontSize: 21,
    lineHeight: 26,
    fontWeight: "600",
  },
  nextUpDetail: {
    color: "rgba(255, 255, 255, 0.76)",
    fontSize: 13,
    lineHeight: 19,
    marginTop: 6,
  },
  routeRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    marginTop: 10,
  },
  routeStop: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    flexShrink: 1,
    maxWidth: "42%",
  },
  routeStopText: {
    color: "rgba(255, 255, 255, 0.84)",
    fontSize: 12.5,
    lineHeight: 17,
    fontWeight: "500",
    flexShrink: 1,
  },
  routeConnector: {
    flex: 1,
    minWidth: 20,
    flexDirection: "row",
    alignItems: "center",
    gap: 3,
  },
  routeConnectorDot: {
    width: 4,
    height: 4,
    borderRadius: 2,
    backgroundColor: "rgba(255, 255, 255, 0.50)",
  },
  routeConnectorLine: {
    flex: 1,
    borderTopWidth: 1.5,
    borderStyle: "dotted",
    borderColor: "rgba(255, 255, 255, 0.38)",
  },
  nextUpDeparture: {
    color: "rgba(255, 255, 255, 0.70)",
    fontSize: 12.5,
    lineHeight: 18,
    fontWeight: "500",
    marginTop: 6,
  },
  nextUpCta: {
    marginTop: 14,
  },
  nextUpErrorRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 10,
    paddingHorizontal: 20,
    paddingVertical: 7,
  },
  nextUpErrorText: { color: "#7A6B4D", fontSize: 10.5, flex: 1 },
  emptyNextUpButton: {
    marginTop: 14,
  },
  dmSans: { fontFamily: "DMSans" },
  fraunces: { fontFamily: "Fraunces" },
  sceneSkeletonEyebrow: {
    width: 84,
    height: 12,
    borderRadius: 6,
    marginBottom: 10,
    backgroundColor: "rgba(255,255,255,0.22)",
  },
  sceneSkeletonTitle: {
    width: "72%",
    height: 22,
    borderRadius: 7,
    marginBottom: 9,
    backgroundColor: "rgba(255,255,255,0.30)",
  },
  sceneSkeletonCopy: {
    width: "88%",
    height: 12,
    borderRadius: 6,
    marginBottom: 16,
    backgroundColor: "rgba(255,255,255,0.18)",
  },
  sceneSkeletonButton: {
    width: 118,
    height: 44,
    borderRadius: 12,
    backgroundColor: "rgba(242,178,26,0.52)",
  },
  goldButton: {
    alignSelf: "flex-start",
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    minHeight: 44,
    gap: 8,
    backgroundColor: GOLD,
    paddingHorizontal: 16,
    paddingVertical: 10,
    borderRadius: 12,
    flexShrink: 0,
  },
  goldButtonText: { color: "#0F2B20", fontSize: 13.5, fontWeight: "800" },
  quickGrid: {
    flexDirection: "row",
    gap: 10,
    marginHorizontal: 16,
    marginTop: 14,
  },
  quickCard: {
    flex: 1,
    minHeight: 84,
    borderRadius: 16,
    backgroundColor: "#FFFFFF",
    borderWidth: 1,
    borderColor: "#E6EBE6",
    paddingVertical: 11,
    paddingHorizontal: 6,
    alignItems: "center",
    justifyContent: "center",
    gap: 8,
    shadowColor: "#0B3A27",
    shadowOffset: { width: 0, height: 3 },
    shadowOpacity: 0.05,
    shadowRadius: 8,
    elevation: 2,
  },
  quickCardPressed: { opacity: 0.85 },
  quickIconBox: {
    width: 44,
    height: 44,
    borderRadius: 12,
    alignItems: "center",
    justifyContent: "center",
  },
  quickLabel: { color: "#122419", fontSize: 11.5, fontWeight: "700" },
  featuredRow: {
    flexDirection: "row",
    gap: 10,
    marginHorizontal: 16,
    marginTop: 10,
  },
  featuredCard: {
    flex: 1,
    minWidth: 0,
    minHeight: 68,
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    paddingHorizontal: 11,
    paddingVertical: 11,
    borderRadius: 16,
    backgroundColor: "#FFFFFF",
    borderWidth: 1,
    borderColor: "#E6EBE6",
    shadowColor: "#0B3A27",
    shadowOffset: { width: 0, height: 3 },
    shadowOpacity: 0.05,
    shadowRadius: 8,
    elevation: 2,
  },
  featuredIconBox: {
    width: 40,
    height: 40,
    borderRadius: 11,
    alignItems: "center",
    justifyContent: "center",
    flexShrink: 0,
  },
  featuredTextWrap: {
    flex: 1,
    minWidth: 0,
    gap: 2,
  },
  featuredTitle: {
    color: "#122419",
    fontSize: 13,
    fontWeight: "700",
  },
  featuredSub: {
    color: "#6B766E",
    fontSize: 11,
    fontWeight: "500",
  },
  upcomingBlock: {
    marginTop: 20,
    marginHorizontal: 16,
    gap: 10,
  },
  sectionTitle: {
    color: INK,
    fontSize: 18,
    fontWeight: "700",
  },
  activityFilterRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    backgroundColor: "#E9EEE8",
    borderRadius: 14,
    padding: 4,
    marginBottom: 10,
  },
  activityFilterTab: {
    flex: 1,
    minWidth: 0,
    alignItems: "center",
    justifyContent: "center",
    borderRadius: 10,
    paddingHorizontal: 3,
    paddingVertical: 8,
  },
  activityFilterTabActive: {
    backgroundColor: "#FFFFFF",
    shadowColor: "#0B3A27",
    shadowOffset: { width: 0, height: 1 },
    shadowOpacity: 0.08,
    shadowRadius: 3,
    elevation: 1,
  },
  activityFilterText: {
    color: "#66736A",
    fontSize: 11,
    fontWeight: "600",
  },
  activityFilterTextActive: {
    color: "#0B3A27",
    fontWeight: "800",
  },
  activityCardList: {
    gap: 10,
  },
  upcomingTripCard: {
    borderRadius: 18,
    backgroundColor: "#FFFFFF",
    borderWidth: 1,
    borderColor: "#E5EBE6",
    overflow: "hidden",
    shadowColor: "#0B3A27",
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.06,
    shadowRadius: 10,
    elevation: 2,
  },
  upcomingTripTop: {
    position: "relative",
    minHeight: 74,
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 12,
    paddingVertical: 12,
    gap: 12,
    overflow: "hidden",
  },
  upcomingMapWrap: {
    position: "absolute",
    top: 0,
    right: 0,
    bottom: 0,
    width: "52%",
  },
  upcomingIconBox: {
    width: 42,
    height: 42,
    borderRadius: 12,
    alignItems: "center",
    justifyContent: "center",
    flexShrink: 0,
    zIndex: 1,
  },
  upcomingTextCol: {
    flex: 1,
    minWidth: 0,
    maxWidth: "62%",
    gap: 3,
    zIndex: 1,
  },
  upcomingCardTitle: {
    color: "#122419",
    fontSize: 14,
    fontWeight: "700",
  },
  upcomingCardMeta: {
    color: "#58695F",
    fontSize: 12,
    fontWeight: "500",
  },
  activityHeaderRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 10,
  },
  activitySeeAll: {
    flexDirection: "row",
    alignItems: "center",
    gap: 2,
    minHeight: 32,
  },
  activitySeeAllText: {
    color: "#0E5B36",
    fontSize: 12.5,
    fontWeight: "700",
  },
  domainRetryRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 10,
    paddingHorizontal: 4,
  },
  domainRetryCopy: { flex: 1 },
  domainRetryButton: {
    borderRadius: 12,
    backgroundColor: "#E8F0E9",
    paddingHorizontal: 11,
    paddingVertical: 6,
  },
  domainRetryText: { color: "#0E5B36", fontSize: 11, fontWeight: "800" },
  activitySnippetRow: {
    position: "relative",
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 12,
    paddingVertical: 12,
    gap: 11,
    minHeight: 68,
    overflow: "hidden",
  },
  activitySnippetDivider: {
    borderTopWidth: 1,
    borderTopColor: "#EFF2EF",
  },
  activitySnippetText: {
    flex: 1,
    minWidth: 0,
    gap: 2,
    zIndex: 1,
  },
  activitySnippetTextLead: {
    paddingRight: 4,
  },
  activitySnippetRight: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    flexShrink: 0,
    zIndex: 1,
  },
  lifecyclePill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderRadius: 999,
  },
  lifecycleDot: {
    width: 6,
    height: 6,
    borderRadius: 3,
  },
  lifecycleText: {
    fontSize: 11,
    fontWeight: "700",
  },
  upcomingTripBottom: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 10,
    paddingHorizontal: 12,
    paddingVertical: 9,
    borderTopWidth: 1,
    borderTopColor: "#EFF2EF",
  },
  upcomingPill: {
    flexShrink: 1,
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    backgroundColor: "#F6F5EF",
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: 10,
  },
  upcomingPillDot: {
    width: 7,
    height: 7,
    borderRadius: 3.5,
    backgroundColor: "#16A34A",
  },
  upcomingPillDotMuted: {
    backgroundColor: "#9CA3AF",
  },
  upcomingPillText: {
    color: "#3F4A42",
    fontSize: 11.5,
    fontWeight: "600",
    flexShrink: 1,
  },
  upcomingMoreHint: {
    flexDirection: "row",
    alignItems: "center",
    gap: 2,
    flexShrink: 0,
  },
  upcomingMoreText: {
    color: "#6B766E",
    fontSize: 11.5,
    fontWeight: "600",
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
  sectionHeader: { marginTop: 18 },
  underlineTabScroll: {
    marginHorizontal: 16,
    marginBottom: 12,
    borderBottomWidth: 1,
    borderBottomColor: "#DCE5DD",
  },
  underlineTabBarContent: {
    flexDirection: "row",
    alignItems: "flex-end",
    gap: 18,
    paddingRight: 8,
  },
  underlineTab: {
    minHeight: 44,
    justifyContent: "flex-end",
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
