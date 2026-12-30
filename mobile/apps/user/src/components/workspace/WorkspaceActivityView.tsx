import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { useFocusEffect, useRouter } from "expo-router";
import { SafeAreaView } from "react-native-safe-area-context";
import { useAuth } from "../../auth/AuthProvider";
import { dashboardClient } from "../../services/dashboard";
import { userOfflineRepository } from "../../offline/repositories";
import type {
  DashboardFeedItem,
  DashboardFeedPage,
  DashboardScope,
} from "../../types/dashboard";

const FILTERS: Array<{ key: DashboardScope; label: string }> = [
  { key: "all", label: "All" },
  { key: "ongoing", label: "Ongoing" },
  { key: "upcoming", label: "Upcoming" },
  { key: "past", label: "Past" },
];

function itemKey(item: DashboardFeedItem): string {
  return item.domain + ":" + item.reference;
}

function domainLabel(domain: DashboardFeedItem["domain"]): string {
  switch (domain) {
    case "transport": return "RIDE";
    case "accommodation": return "STAY";
    case "events": return "EVENT";
    case "wallet": return "WALLET";
  }
}

function domainIcon(domain: DashboardFeedItem["domain"]): React.ComponentProps<typeof Ionicons>["name"] {
  switch (domain) {
    case "transport": return "car-outline";
    case "accommodation": return "bed-outline";
    case "events": return "ticket-outline";
    case "wallet": return "wallet-outline";
  }
}

function phaseLabel(phase: DashboardFeedItem["phase"]): string {
  switch (phase) {
    case "ongoing": return "Ongoing";
    case "upcoming": return "Upcoming";
    case "past": return "Past";
    default: return "Status unavailable";
  }
}

function dateLabel(value: string | null): string {
  if (!value) return "Date pending";
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return "Date pending";
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: value.includes("T") ? "short" : undefined,
  }).format(date);
}

export function WorkspaceActivityView() {
  const router = useRouter();
  const { user, isOffline } = useAuth();
  const [scope, setScope] = useState<DashboardScope>("all");
  const [items, setItems] = useState<DashboardFeedItem[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [storedAt, setStoredAt] = useState<number | null>(null);
  const [dataOwner, setDataOwner] = useState<string | null>(null);
  const activeOwnerRef = useRef<string | null>(user?.public_id ?? null);
  activeOwnerRef.current = user?.public_id ?? null;

  const openItem = useCallback((item: DashboardFeedItem) => {
    if (item.domain === "transport") {
      router.push({
        pathname: "/(service)/ride-status/[reference]",
        params: {
          reference: item.reference,
          kind: item.detail_endpoint.includes("/bookings/") ? "booking" : "request",
        },
      } as never);
      return;
    }
    if (item.domain === "accommodation") {
      router.push({
        pathname: "/(workspace)/stays",
        params: { booking_reference: item.reference },
      } as never);
      return;
    }
    if (item.domain === "events") {
      router.push({
        pathname: "/(workspace)/events",
        params: { registration_reference: item.reference },
      } as never);
      return;
    }
    router.push("/(workspace)/wallet" as never);
  }, [router]);

  const loadFirstPage = useCallback(async (showRefresh = false) => {
    const ownerId = user?.public_id ?? null;
    if (!ownerId) {
      setItems([]);
      setNextCursor(null);
      setHasMore(false);
      setDataOwner(null);
      setStoredAt(null);
      setError(null);
      setLoading(false);
      setRefreshing(false);
      return;
    }

    if (showRefresh) setRefreshing(true);
    else setLoading(true);
    setError(null);

    // Keep this screen account-bound even during the render before the
    // account-change effect runs.
    setDataOwner(ownerId);
    setItems([]);
    setNextCursor(null);
    setHasMore(false);

    try {
      const cached = await userOfflineRepository.readDashboardFeed(ownerId, scope);
      if (activeOwnerRef.current !== ownerId) return;
      if (cached) {
        setItems(cached.value.items ?? []);
        setNextCursor(cached.value.pagination?.next_cursor ?? null);
        setHasMore(Boolean(cached.value.pagination?.has_more));
        setStoredAt(cached.storedAt);
      } else {
        setStoredAt(null);
      }
    } catch {
      if (activeOwnerRef.current === ownerId) setStoredAt(null);
    }

    try {
      const page = await dashboardClient.getFeed({ scope, limit: 30 });
      if (activeOwnerRef.current !== ownerId) return;
      setItems(page.items ?? []);
      setNextCursor(page.pagination?.next_cursor ?? null);
      setHasMore(Boolean(page.pagination?.has_more && page.pagination?.next_cursor));
      setStoredAt(Date.now());
      await userOfflineRepository.saveDashboardFeed(ownerId, page).catch(() => undefined);
    } catch (cause) {
      if (activeOwnerRef.current !== ownerId) return;
      setError(
        cause instanceof Error
          ? cause.message
          : "Your activity could not be refreshed. Your saved activity remains available."
      );
    } finally {
      if (activeOwnerRef.current === ownerId) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, [scope, user?.public_id]);

  useFocusEffect(
    useCallback(() => {
      void loadFirstPage();
      return undefined;
    }, [loadFirstPage])
  );

  useEffect(() => {
    const ownerId = user?.public_id ?? null;
    setDataOwner(ownerId);
    setItems([]);
    setNextCursor(null);
    setHasMore(false);
    setStoredAt(null);
    setError(null);
    setLoading(true);
    setRefreshing(false);
    setLoadingMore(false);
  }, [user?.public_id]);

  const loadMore = useCallback(async () => {
    const ownerId = user?.public_id ?? null;
    const cursor = nextCursor;
    if (!ownerId || !cursor || loadingMore) return;
    setLoadingMore(true);
    setError(null);
    try {
      const page = await dashboardClient.getFeed({ scope, limit: 30, cursor });
      if (activeOwnerRef.current !== ownerId) return;
      setItems(previous => {
        const seen = new Set(previous.map(itemKey));
        return [
          ...previous,
          ...(page.items ?? []).filter(item => {
            const key = itemKey(item);
            if (seen.has(key)) return false;
            seen.add(key);
            return true;
          }),
        ];
      });
      setNextCursor(page.pagination?.next_cursor ?? null);
      setHasMore(Boolean(page.pagination?.has_more && page.pagination?.next_cursor));
      setStoredAt(Date.now());
      await userOfflineRepository.saveDashboardFeed(ownerId, {
        ...page,
        items: (() => {
          const seen = new Set<string>();
          return [...items, ...(page.items ?? [])].filter(item => {
            const key = itemKey(item);
            if (seen.has(key)) return false;
            seen.add(key);
            return true;
          });
        })(),
      }).catch(() => undefined);
    } catch (cause) {
      if (activeOwnerRef.current === ownerId) {
        setError(
          cause instanceof Error
            ? cause.message
            : "More activity could not be loaded. Try again."
        );
      }
    } finally {
      if (activeOwnerRef.current === ownerId) setLoadingMore(false);
    }
  }, [items, loadingMore, nextCursor, scope, user?.public_id]);

  const visibleItems = dataOwner === (user?.public_id ?? null) ? items : [];

  return (
    <SafeAreaView style={styles.screen} edges={["top", "left", "right"]}>
      <View style={styles.header}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Go back"
          onPress={() => router.back()}
          style={styles.backButton}
        >
          <Ionicons name="arrow-back" size={21} color="#153B2A" />
        </Pressable>
        <View style={styles.headerCopy}>
          <Text style={styles.eyebrow}>YOUR PAMOJA</Text>
          <Text style={styles.title}>Your Activity</Text>
        </View>
        <View style={styles.headerIcon}>
          <Ionicons name="time-outline" size={20} color="#17623C" />
        </View>
      </View>

      <View style={styles.filterRow} accessibilityRole="tablist">
        {FILTERS.map(filter => {
          const active = scope === filter.key;
          return (
            <Pressable
              key={filter.key}
              accessibilityRole="tab"
              accessibilityState={{ selected: active }}
              onPress={() => setScope(filter.key)}
              style={[styles.filterTab, active ? styles.filterTabActive : null]}
            >
              <Text style={[styles.filterText, active ? styles.filterTextActive : null]}>
                {filter.label}
              </Text>
            </Pressable>
          );
        })}
      </View>

      {isOffline ? (
        <View style={styles.offlineBanner}>
          <Ionicons name="cloud-offline-outline" size={15} color="#815A16" />
          <Text style={styles.offlineText}>Offline view · saved activity may be out of date</Text>
        </View>
      ) : null}

      <ScrollView
        contentContainerStyle={styles.content}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={() => void loadFirstPage(true)}
            tintColor="#17623C"
            colors={["#17623C"]}
          />
        }
      >
        {loading && visibleItems.length === 0 ? (
          <View style={styles.stateCard}>
            <ActivityIndicator color="#17623C" />
            <Text style={styles.stateTitle}>Loading your activity</Text>
          </View>
        ) : null}

        {!loading && visibleItems.length === 0 && !error ? (
          <View style={styles.stateCard}>
            <Ionicons name="calendar-outline" size={28} color="#7B8C80" />
            <Text style={styles.stateTitle}>Nothing here yet</Text>
            <Text style={styles.stateCopy}>
              Rides, stays, events and Wallet activity for this filter will appear here.
            </Text>
          </View>
        ) : null}

        {visibleItems.map(item => {
          const amount = item.amount != null
            ? `${item.currency ?? ""} ${item.amount}`.trim()
            : null;
          return (
            <Pressable
              key={itemKey(item)}
              accessibilityRole="button"
              accessibilityLabel={`${item.title}, ${phaseLabel(item.phase)}`}
              onPress={() => openItem(item)}
              style={({ pressed }) => [styles.activityCard, pressed ? styles.pressed : null]}
            >
              <View style={styles.itemIcon}>
                <Ionicons name={domainIcon(item.domain)} size={20} color="#17623C" />
              </View>
              <View style={styles.itemBody}>
                <View style={styles.itemTopRow}>
                  <Text style={styles.itemDomain}>{domainLabel(item.domain)}</Text>
                  <Text style={[
                    styles.phasePill,
                    item.phase === "ongoing" ? styles.phaseOngoing :
                    item.phase === "upcoming" ? styles.phaseUpcoming : styles.phasePast,
                  ]}>
                    {phaseLabel(item.phase)}
                  </Text>
                </View>
                <Text style={styles.itemTitle} numberOfLines={2}>{item.title}</Text>
                {item.subtitle ? (
                  <Text style={styles.itemSubtitle} numberOfLines={2}>{item.subtitle}</Text>
                ) : null}
                <View style={styles.itemMetaRow}>
                  <Text style={styles.itemMeta}>{dateLabel(item.schedule_at || item.created_at)}</Text>
                  {amount ? <Text style={styles.itemAmount}>{amount}</Text> : null}
                </View>
              </View>
              <Ionicons name="chevron-forward" size={16} color="#96A39A" />
            </Pressable>
          );
        })}

        {storedAt ? (
          <Text style={styles.cacheNote}>
            Saved {new Intl.DateTimeFormat(undefined, { dateStyle: "short", timeStyle: "short" }).format(storedAt)}
          </Text>
        ) : null}

        {error ? (
          <View style={styles.errorCard}>
            <Text style={styles.errorText}>{error}</Text>
            <Pressable
              accessibilityRole="button"
              onPress={() => void loadFirstPage(true)}
              style={styles.retryButton}
            >
              <Text style={styles.retryText}>Retry</Text>
            </Pressable>
          </View>
        ) : null}

        {hasMore ? (
          <Pressable
            accessibilityRole="button"
            disabled={loadingMore}
            onPress={() => void loadMore()}
            style={[styles.loadMoreButton, loadingMore ? styles.disabled : null]}
          >
            {loadingMore
              ? <ActivityIndicator color="#FFFFFF" />
              : <Text style={styles.loadMoreText}>Load more activity</Text>}
          </Pressable>
        ) : null}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: "#F5F6F0" },
  header: {
    minHeight: 76, paddingHorizontal: 18, paddingVertical: 12,
    flexDirection: "row", alignItems: "center", gap: 12,
  },
  backButton: {
    width: 42, height: 42, borderRadius: 21, alignItems: "center",
    justifyContent: "center", backgroundColor: "#E7EFE8",
  },
  headerCopy: { flex: 1 },
  eyebrow: { color: "#78877D", fontSize: 10, fontWeight: "800", letterSpacing: 1.5 },
  title: { color: "#153B2A", fontSize: 23, fontWeight: "800", marginTop: 2 },
  headerIcon: {
    width: 42, height: 42, borderRadius: 21, alignItems: "center",
    justifyContent: "center", backgroundColor: "#E7EFE8",
  },
  filterRow: {
    flexDirection: "row", gap: 8, paddingHorizontal: 18,
    paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: "#E7EBE4",
  },
  filterTab: {
    flex: 1, alignItems: "center", paddingVertical: 9,
    borderRadius: 18, backgroundColor: "#EAEDE6",
  },
  filterTabActive: { backgroundColor: "#174B32" },
  filterText: { color: "#5E6E63", fontSize: 12, fontWeight: "700" },
  filterTextActive: { color: "#FFFFFF" },
  offlineBanner: {
    marginHorizontal: 18, marginTop: 12, padding: 10, borderRadius: 12,
    backgroundColor: "#FBF2DA", flexDirection: "row", alignItems: "center", gap: 8,
  },
  offlineText: { color: "#795B1C", fontSize: 11, flex: 1 },
  content: { padding: 18, paddingBottom: 36, gap: 10 },
  stateCard: {
    minHeight: 170, borderRadius: 18, backgroundColor: "#FFFFFF",
    alignItems: "center", justifyContent: "center", padding: 22, gap: 9,
  },
  stateTitle: { color: "#173C2B", fontSize: 16, fontWeight: "800" },
  stateCopy: { color: "#6E7B72", fontSize: 12, lineHeight: 18, textAlign: "center" },
  activityCard: {
    flexDirection: "row", alignItems: "center", gap: 12, padding: 13,
    borderRadius: 17, backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: "#E9EDE7",
  },
  pressed: { opacity: 0.84 },
  itemIcon: {
    width: 42, height: 42, borderRadius: 14, backgroundColor: "#EAF2EB",
    alignItems: "center", justifyContent: "center",
  },
  itemBody: { flex: 1, minWidth: 0 },
  itemTopRow: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: 8 },
  itemDomain: { color: "#7D8B80", fontSize: 9, fontWeight: "800", letterSpacing: 1 },
  phasePill: { overflow: "hidden", borderRadius: 10, paddingHorizontal: 8, paddingVertical: 3, fontSize: 10, fontWeight: "700" },
  phaseOngoing: { color: "#0E6038", backgroundColor: "#E1F2E7" },
  phaseUpcoming: { color: "#8A5D12", backgroundColor: "#F9F0D8" },
  phasePast: { color: "#6B766E", backgroundColor: "#EEF0EB" },
  itemTitle: { color: "#183B2B", fontSize: 14, fontWeight: "800", marginTop: 5 },
  itemSubtitle: { color: "#66766B", fontSize: 11, marginTop: 3 },
  itemMetaRow: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: 8, marginTop: 7 },
  itemMeta: { color: "#77847B", fontSize: 10, flexShrink: 1 },
  itemAmount: { color: "#24563A", fontSize: 11, fontWeight: "800" },
  cacheNote: { textAlign: "center", color: "#89958C", fontSize: 10, marginTop: 5 },
  errorCard: { borderRadius: 14, padding: 13, backgroundColor: "#FFF0EB", gap: 10 },
  errorText: { color: "#9A3D2F", fontSize: 12, lineHeight: 18 },
  retryButton: { alignSelf: "flex-start", paddingHorizontal: 15, paddingVertical: 8, borderRadius: 16, backgroundColor: "#FCE1D9" },
  retryText: { color: "#8F382D", fontSize: 12, fontWeight: "800" },
  loadMoreButton: {
    minHeight: 46, marginTop: 8, borderRadius: 23, backgroundColor: "#174B32",
    alignItems: "center", justifyContent: "center", paddingHorizontal: 20,
  },
  loadMoreText: { color: "#FFFFFF", fontSize: 13, fontWeight: "800" },
  disabled: { opacity: 0.55 },
});
