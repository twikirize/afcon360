import React, { useCallback, useMemo, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { useFocusEffect, useRouter } from "expo-router";
import * as WebBrowser from "expo-web-browser";
import { SafeAreaView } from "react-native-safe-area-context";
import {
  PamojaEmptyState,
  PamojaPageHeader,
  PamojaPanel,
  PamojaActionButton,
} from "../../src/components/PamojaScreen";
import { getSelectedApiBaseUrl } from "../../src/services/api";
import {
  fetchUserNotifications,
  markAllUserNotificationsRead,
  markUserNotificationRead,
  UserNotification,
} from "../../src/services/notifications";
import { useNotifications } from "../../src/notifications/NotificationsProvider";

const MODULE_LABELS: Record<string, string> = {
  accommodation: "Stays",
  events: "Events",
  tourism: "Tourism",
  transport: "Transport",
  wallet: "Wallet",
  system: "Pamoja",
  tournament: "Tournament",
};

const MODULE_ICONS: Record<string, React.ComponentProps<typeof Ionicons>["name"]> = {
  accommodation: "bed-outline",
  events: "ticket-outline",
  tourism: "compass-outline",
  transport: "car-outline",
  wallet: "wallet-outline",
  system: "notifications-outline",
  tournament: "trophy-outline",
};

type Destination =
  | { kind: "native"; path: string; reference?: string }
  | { kind: "website"; url: string };

function resolveNotificationDestination(
  notification: UserNotification,
  apiOrigin: string
): Destination | null {
  const rawLink = (notification.link || "").trim();
  if (!rawLink) return null;

  let target: URL;
  try {
    target = new URL(rawLink, apiOrigin + "/");
  } catch {
    return null;
  }

  if (target.protocol !== "https:" && target.origin !== apiOrigin) return null;
  if (target.origin !== apiOrigin) {
    return target.protocol === "https:" ? { kind: "website", url: target.toString() } : null;
  }

  const path = target.pathname.replace(/\/+$/, "") || "/";
  if (path === "/" || path === "/home" || path === "/user/dashboard" || path === "/dashboard") {
    return { kind: "native", path: "/(workspace)" };
  }
  if (path === "/account" || path.startsWith("/account/") || path.startsWith("/profile/")) {
    return { kind: "native", path: "/(tabs)/account" };
  }
  if (path === "/wallet" || path.startsWith("/wallet/")) {
    return { kind: "native", path: "/(tabs)/wallet" };
  }
  if (path === "/events" || path.startsWith("/events/")) {
    return { kind: "native", path: "/(workspace)/events" };
  }
  if (path === "/transport" || path.startsWith("/transport/") || path === "/rides" || path.startsWith("/rides/")) {
    const match = path.match(/^\/(?:transport|rides)\/(?:booking|bookings|ride-status)\/([A-Za-z0-9_-]+)$/);
    if (match) {
      return {
        kind: "native",
        path: "/(service)/ride-status/[reference]",
        reference: decodeURIComponent(match[1]),
      };
    }
    return { kind: "native", path: "/(workspace)/rides" };
  }
  if (path === "/accommodation" || path.startsWith("/accommodation/") || path === "/stays" || path.startsWith("/stays/")) {
    return { kind: "native", path: "/(workspace)/stays" };
  }
  if (path === "/tourism" || path.startsWith("/tourism/") || path === "/adventure" || path.startsWith("/adventure/")) {
    return { kind: "native", path: "/(workspace)/tourism" };
  }
  if (path === "/notifications" || path.startsWith("/notifications/")) {
    return { kind: "native", path: "/notifications" };
  }
  return { kind: "website", url: target.toString() };
}

function formatTimestamp(value: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString(undefined, {
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  });
}

function formatDay(value: string | null): string {
  if (!value) return "Earlier";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Earlier";
  const today = new Date();
  const yesterday = new Date();
  yesterday.setDate(today.getDate() - 1);
  const dayKey = (day: Date) => (
    day.getFullYear() + "-" + day.getMonth() + "-" + day.getDate()
  );
  if (dayKey(date) === dayKey(today)) return "Today";
  if (dayKey(date) === dayKey(yesterday)) return "Yesterday";
  return date.toLocaleDateString(undefined, {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

function moduleLabel(module: string): string {
  return MODULE_LABELS[module] ||
    module.replace(/_/g, " ").replace(/\b\w/g, letter => letter.toUpperCase());
}

export default function NotificationsScreen() {
  const router = useRouter();
  const { unreadCount, unreadByModule, refreshUnreadCounts } = useNotifications();
  const [items, setItems] = useState<UserNotification[]>([]);
  const [total, setTotal] = useState(0);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [selectedModule, setSelectedModule] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [markingAll, setMarkingAll] = useState(false);
  const [openingRef, setOpeningRef] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (pullToRefresh = false) => {
    if (pullToRefresh) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      const page = await fetchUserNotifications({
        limit: 30,
        offset: 0,
        unreadOnly,
        module: selectedModule,
      });
      setItems(page.items);
      setTotal(page.total);
      await refreshUnreadCounts();
    } catch (loadError) {
      setError(
        loadError instanceof Error
          ? loadError.message
          : "Notifications are temporarily unavailable."
      );
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [unreadOnly, selectedModule, refreshUnreadCounts]);

  useFocusEffect(useCallback(() => {
    void load();
  }, [load]));

  const groups = useMemo(() => {
    const result: { label: string; items: UserNotification[] }[] = [];
    for (const item of items) {
      const label = formatDay(item.created_at);
      const last = result[result.length - 1];
      if (last?.label === label) last.items.push(item);
      else result.push({ label, items: [item] });
    }
    return result;
  }, [items]);

  const loadMore = useCallback(async () => {
    if (loadingMore || items.length >= total) return;
    setLoadingMore(true);
    try {
      const page = await fetchUserNotifications({
        limit: 30,
        offset: items.length,
        unreadOnly,
        module: selectedModule,
      });
      setItems(current => {
        const known = new Set(current.map(item => item.notification_ref));
        return current.concat(
          page.items.filter(item => !known.has(item.notification_ref))
        );
      });
      setTotal(page.total);
    } catch (loadError) {
      Alert.alert(
        "Could not load older notifications",
        loadError instanceof Error
          ? loadError.message
          : "Try again when your connection is available."
      );
    } finally {
      setLoadingMore(false);
    }
  }, [items, loadingMore, total, unreadOnly, selectedModule]);

  const openNotification = useCallback(async (item: UserNotification) => {
    if (openingRef) return;
    setOpeningRef(item.notification_ref);
    try {
      if (!item.is_read) {
        await markUserNotificationRead(item.notification_ref);
        if (unreadOnly) {
          setItems(current => current.filter(
            entry => entry.notification_ref !== item.notification_ref
          ));
          setTotal(current => Math.max(0, current - 1));
        } else {
          setItems(current => current.map(entry =>
            entry.notification_ref === item.notification_ref
              ? { ...entry, is_read: true }
              : entry
          ));
        }
        await refreshUnreadCounts();
      }

      const baseUrl = await getSelectedApiBaseUrl();
      const apiOrigin = new URL(baseUrl).origin;
      const destination = resolveNotificationDestination(item, apiOrigin);
      if (!destination) {
        // Match the PWA bell fallback: a linkless notification stays in the
        // inbox and narrows the list to its originating module.
        setUnreadOnly(false);
        setSelectedModule(item.module || null);
        return;
      }
      if (destination.kind === "native") {
        if (destination.reference) {
          router.push({
            pathname: destination.path as any,
            params: { reference: destination.reference },
          } as any);
        } else {
          router.push(destination.path as any);
        }
      } else {
        await WebBrowser.openBrowserAsync(destination.url);
      }
    } catch (navigationError) {
      Alert.alert(
        "Notification not opened",
        navigationError instanceof Error
          ? navigationError.message
          : "This notification could not be marked as read or opened."
      );
    } finally {
      setOpeningRef(null);
    }
  }, [openingRef, refreshUnreadCounts, router, unreadOnly]);

  const markAllRead = useCallback(async () => {
    if (markingAll || unreadCount === 0) return;
    setMarkingAll(true);
    try {
      await markAllUserNotificationsRead();
      if (unreadOnly) {
        setItems([]);
        setTotal(0);
      } else {
        setItems(current => current.map(item => ({ ...item, is_read: true })));
      }
      await refreshUnreadCounts();
    } catch (markError) {
      Alert.alert(
        "Could not mark notifications as read",
        markError instanceof Error
          ? markError.message
          : "Try again when your connection is available."
      );
    } finally {
      setMarkingAll(false);
    }
  }, [markingAll, unreadCount, refreshUnreadCounts]);

  const activeModules = useMemo(
    () => Object.entries(unreadByModule).filter((entry) => entry[1] > 0),
    [unreadByModule]
  );

  const switchFilters = useCallback((nextUnread: boolean, nextModule: string | null) => {
    setUnreadOnly(nextUnread);
    setSelectedModule(nextModule);
  }, []);

  return (
    <SafeAreaView style={styles.safe} edges={["top", "left", "right"]}>
      <ScrollView
        contentContainerStyle={styles.content}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={() => void load(true)}
            tintColor={palette.green}
          />
        }
        showsVerticalScrollIndicator={false}
      >
        <View style={styles.topBar}>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Back"
            onPress={() => router.back()}
            hitSlop={10}
            style={styles.backButton}
          >
            <Ionicons name="arrow-back" size={20} color={palette.ink} />
          </Pressable>
          <Text style={styles.topBarTitle}>Pamoja</Text>
          <View style={styles.topBarSpacer} />
        </View>

        <PamojaPageHeader
          eyebrow="Communication centre"
          title="Notifications."
          description="Updates from your rides, stays, events, wallet and the wider Pamoja community."
        />
        <Text style={styles.websiteHint}>
          External notification links open in the secure browser.
        </Text>

        <PamojaPanel style={styles.summaryPanel}>
          <View style={styles.summaryCopy}>
            <Text style={styles.summaryEyebrow}>YOUR INBOX</Text>
            <Text style={styles.summaryTitle}>
              {unreadCount === 0
                ? "You're all caught up"
                : String(unreadCount) + " unread update" + (unreadCount === 1 ? "" : "s")}
            </Text>
            <Text style={styles.summaryHint}>
              Your latest account and service activity appears here.
            </Text>
          </View>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Mark all notifications as read"
            accessibilityState={{ disabled: unreadCount === 0 || markingAll }}
            disabled={unreadCount === 0 || markingAll}
            onPress={() => void markAllRead()}
            style={({ pressed }) => [
              styles.markAllButton,
              (unreadCount === 0 || markingAll) && styles.markAllDisabled,
              pressed && styles.pressed,
            ]}
          >
            {markingAll ? (
              <ActivityIndicator size="small" color={palette.green} />
            ) : (
              <Text style={styles.markAllText}>Mark all read</Text>
            )}
          </Pressable>
        </PamojaPanel>

        <View style={styles.filterRow}>
          <Pressable
            accessibilityRole="button"
            accessibilityState={{ selected: !unreadOnly && !selectedModule }}
            onPress={() => switchFilters(false, null)}
            style={[
              styles.filterChip,
              !unreadOnly && !selectedModule && styles.filterChipActive,
            ]}
          >
            <Text
              style={[
                styles.filterText,
                !unreadOnly && !selectedModule && styles.filterTextActive,
              ]}
            >
              All
            </Text>
          </Pressable>
          <Pressable
            accessibilityRole="button"
            accessibilityState={{ selected: unreadOnly }}
            onPress={() => switchFilters(true, selectedModule)}
            style={[styles.filterChip, unreadOnly && styles.filterChipActive]}
          >
            <Text style={[styles.filterText, unreadOnly && styles.filterTextActive]}>
              Unread{unreadCount > 0 ? " · " + unreadCount : ""}
            </Text>
          </Pressable>
        </View>

        {activeModules.length > 0 ? (
          <ScrollView
            horizontal
            showsHorizontalScrollIndicator={false}
            contentContainerStyle={styles.moduleFilters}
          >
            {activeModules.map(([module, count]) => {
              const active = selectedModule === module;
              return (
                <Pressable
                  key={module}
                  accessibilityRole="button"
                  accessibilityState={{ selected: active }}
                  onPress={() => switchFilters(unreadOnly, active ? null : module)}
                  style={[styles.moduleChip, active && styles.moduleChipActive]}
                >
                  <Text style={[styles.moduleChipText, active && styles.moduleChipTextActive]}>
                    {moduleLabel(module) + " · " + count}
                  </Text>
                </Pressable>
              );
            })}
          </ScrollView>
        ) : null}

        {error ? (
          <PamojaPanel style={styles.errorPanel}>
            <Text style={styles.errorTitle}>Notifications couldn't load</Text>
            <Text style={styles.errorCopy}>{error}</Text>
            <PamojaActionButton label="Try again" onPress={() => void load()} />
          </PamojaPanel>
        ) : loading ? (
          <View style={styles.loadingState}>
            <ActivityIndicator size="large" color={palette.green} />
            <Text style={styles.loadingText}>Loading your notifications…</Text>
          </View>
        ) : items.length === 0 ? (
          <PamojaEmptyState
            title={unreadOnly ? "No unread notifications" : "Nothing here yet"}
            description={
              unreadOnly
                ? "You've reviewed every update in this view."
                : "When Pamoja has an update for you, it will appear in this inbox."
            }
          />
        ) : (
          <View style={styles.notificationList}>
            {groups.map(group => (
              <View key={group.label} style={styles.dayGroup}>
                <Text style={styles.dayLabel}>{group.label}</Text>
                {group.items.map(item => {
                  const module = item.module || "system";
                  const color = item.module_color || palette.green;
                  const icon = MODULE_ICONS[module] || "notifications-outline";
                  return (
                    <Pressable
                      key={item.notification_ref}
                      accessibilityRole="button"
                      accessibilityLabel={
                        (item.is_read ? "" : "Unread. ") +
                        (item.subject || item.type) + ". " +
                        moduleLabel(module) + ". " + item.body
                      }
                      accessibilityState={{ disabled: openingRef === item.notification_ref }}
                      disabled={openingRef !== null}
                      onPress={() => void openNotification(item)}
                      style={({ pressed }) => [
                        styles.notificationCard,
                        !item.is_read && styles.notificationUnread,
                        pressed && styles.pressed,
                      ]}
                    >
                      <View
                        style={[
                          styles.moduleIcon,
                          {
                            backgroundColor: color + "18",
                            borderColor: color + "45",
                          },
                        ]}
                      >
                        <Ionicons name={icon} size={18} color={color} />
                      </View>
                      <View style={styles.notificationCopy}>
                        <View style={styles.notificationTitleRow}>
                          <Text style={styles.notificationTitle} numberOfLines={2}>
                            {item.subject || item.type.replace(/_/g, " ")}
                          </Text>
                          {!item.is_read ? <View style={styles.unreadDot} /> : null}
                        </View>
                        <Text style={styles.notificationModule}>
                          {item.module_label || moduleLabel(module)}
                        </Text>
                        {item.body ? (
                          <Text style={styles.notificationBody} numberOfLines={3}>
                            {item.body}
                          </Text>
                        ) : null}
                        <Text style={styles.notificationTime}>
                          {formatTimestamp(item.created_at)}
                        </Text>
                      </View>
                      {openingRef === item.notification_ref ? (
                        <ActivityIndicator size="small" color={palette.green} />
                      ) : (
                        <Ionicons name="chevron-forward" size={17} color={palette.muted} />
                      )}
                    </Pressable>
                  );
                })}
              </View>
            ))}
            {items.length < total ? (
              <Pressable
                accessibilityRole="button"
                disabled={loadingMore}
                onPress={() => void loadMore()}
                style={styles.loadMoreButton}
              >
                {loadingMore ? (
                  <ActivityIndicator size="small" color={palette.green} />
                ) : (
                  <Text style={styles.loadMoreText}>Load older notifications</Text>
                )}
              </Pressable>
            ) : null}
          </View>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

const palette = {
  canvas: "#F5F6F2",
  white: "#FFFFFF",
  ink: "#122419",
  muted: "#6C766E",
  green: "#0E5B36",
  greenDark: "#093E24",
  greenSoft: "#E8F4EC",
  border: "#E6EAE4",
  gold: "#F5B700",
  red: "#D92D20",
  redSoft: "#FFF0EE",
};

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: palette.canvas },
  content: { paddingHorizontal: 18, paddingTop: 7, paddingBottom: 40, gap: 14 },
  topBar: { minHeight: 42, flexDirection: "row", alignItems: "center", gap: 10 },
  backButton: {
    width: 36, height: 36, borderRadius: 18, alignItems: "center",
    justifyContent: "center", backgroundColor: palette.white,
    borderWidth: 1, borderColor: palette.border,
  },
  topBarTitle: { color: palette.ink, fontSize: 13, fontWeight: "900" },
  topBarSpacer: { flex: 1 },
  websiteHint: {
    color: palette.muted,
    fontSize: 10,
    lineHeight: 15,
    marginTop: -8,
    marginBottom: 2,
  },
  summaryPanel: {
    flexDirection: "row", alignItems: "center",
    justifyContent: "space-between", gap: 10,
  },
  summaryCopy: { flex: 1, gap: 4 },
  summaryEyebrow: {
    color: palette.green, fontSize: 9, fontWeight: "900", letterSpacing: 1.1,
  },
  summaryTitle: { color: palette.ink, fontSize: 15, fontWeight: "900" },
  summaryHint: { color: palette.muted, fontSize: 11, lineHeight: 16 },
  markAllButton: {
    minHeight: 36, paddingHorizontal: 12, borderRadius: 11,
    justifyContent: "center", alignItems: "center", backgroundColor: palette.greenSoft,
  },
  markAllDisabled: { opacity: 0.5 },
  markAllText: { color: palette.green, fontSize: 10, fontWeight: "900" },
  filterRow: { flexDirection: "row", gap: 8 },
  filterChip: {
    paddingHorizontal: 14, paddingVertical: 9, borderRadius: 999,
    borderWidth: 1, borderColor: palette.border, backgroundColor: palette.white,
  },
  filterChipActive: { borderColor: palette.green, backgroundColor: palette.green },
  filterText: { color: palette.muted, fontSize: 11, fontWeight: "800" },
  filterTextActive: { color: palette.white },
  moduleFilters: { gap: 7, paddingRight: 4 },
  moduleChip: {
    paddingHorizontal: 12, paddingVertical: 8, borderRadius: 999,
    backgroundColor: palette.white, borderWidth: 1, borderColor: palette.border,
  },
  moduleChipActive: { backgroundColor: palette.gold, borderColor: palette.gold },
  moduleChipText: { color: palette.muted, fontSize: 10, fontWeight: "800" },
  moduleChipTextActive: { color: palette.greenDark },
  loadingState: { minHeight: 190, alignItems: "center", justifyContent: "center", gap: 10 },
  loadingText: { color: palette.muted, fontSize: 12, fontWeight: "700" },
  notificationList: { gap: 15 },
  dayGroup: { gap: 8 },
  dayLabel: { color: palette.muted, fontSize: 10, fontWeight: "900", letterSpacing: 0.7, marginTop: 2 },
  notificationCard: {
    flexDirection: "row", alignItems: "flex-start", gap: 11,
    backgroundColor: palette.white, borderWidth: 1, borderColor: palette.border,
    borderRadius: 15, padding: 13,
  },
  notificationUnread: { backgroundColor: "#FFFDF5", borderColor: "#E9DCA9" },
  moduleIcon: {
    width: 37, height: 37, borderRadius: 12, borderWidth: 1,
    alignItems: "center", justifyContent: "center", marginTop: 1,
  },
  notificationCopy: { flex: 1, minWidth: 0, gap: 3 },
  notificationTitleRow: { flexDirection: "row", alignItems: "center", gap: 7 },
  notificationTitle: {
    color: palette.ink, fontSize: 12, lineHeight: 17,
    fontWeight: "900", flex: 1,
  },
  unreadDot: { width: 7, height: 7, borderRadius: 4, backgroundColor: palette.red },
  notificationModule: {
    color: palette.green, fontSize: 9, fontWeight: "900", letterSpacing: 0.3,
  },
  notificationBody: { color: "#59665D", fontSize: 11, lineHeight: 16, marginTop: 3 },
  notificationTime: { color: "#8A948D", fontSize: 9, fontWeight: "700", marginTop: 4 },
  loadMoreButton: {
    minHeight: 43, borderRadius: 12, backgroundColor: palette.white,
    borderColor: palette.border, borderWidth: 1, alignItems: "center", justifyContent: "center",
  },
  loadMoreText: { color: palette.green, fontSize: 11, fontWeight: "900" },
  errorPanel: { backgroundColor: palette.redSoft, borderColor: "#F3C4BF" },
  errorTitle: { color: "#872D26", fontSize: 13, fontWeight: "900" },
  errorCopy: { color: "#8E4941", fontSize: 11, lineHeight: 16 },
  pressed: { opacity: 0.76 },
});
