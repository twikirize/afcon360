import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ActivityIndicator,
  FlatList,
  Modal,
  Pressable,
  RefreshControl,
  ScrollView,
  StatusBar,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { MaterialIcons } from "@expo/vector-icons";
import { SafeAreaView } from "react-native-safe-area-context";
import { useRouter } from "expo-router";
import { useAuth } from "../../src/auth/AuthProvider";
import { useNotifications } from "../../src/auth/NotificationProvider";
import { NativeNotification, notificationClient } from "../../src/services/notifications";
import { colors, radii, shadows, spacing } from "../../src/theme/tokens";

const PAGE_SIZE = 30;
type Filter = "all" | "unread";

function moduleIcon(module: string): keyof typeof MaterialIcons.glyphMap {
  switch (module) {
    case "transport": return "directions-car";
    case "accommodation": return "hotel";
    case "events":
    case "tournament": return "event";
    case "wallet": return "account-balance-wallet";
    case "tourism": return "explore";
    case "identity":
    case "kyc":
    case "account": return "person";
    case "messaging": return "forum";
    case "compliance": return "verified-user";
    default: return "notifications";
  }
}

function moduleTint(module: string, fallback?: string): string {
  const known: Record<string, string> = {
    transport: "#4A7FB5",
    accommodation: "#4A9D7F",
    events: "#C9772E",
    wallet: "#B08B10",
    tourism: "#8A63B8",
    tournament: "#B5504A",
    identity: "#5A8FA8",
    kyc: "#5A8FA8",
    account: "#7A8290",
    messaging: "#6B8FB5",
    compliance: "#B5504A",
    system: "#7A8290",
  };
  return known[module] ?? fallback ?? "#7A8290";
}

function moduleTitle(module: string): string {
  const labels: Record<string, string> = {
    accommodation: "Accommodation",
    transport: "Transport",
    events: "Events",
    wallet: "Wallet",
    tourism: "Tourism",
    tournament: "Tournament",
    identity: "Identity",
    kyc: "KYC",
    account: "Account",
    messaging: "Messages",
    compliance: "Compliance",
    system: "System",
  };
  return labels[module] ?? module.replace(/[_-]/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function timeLabel(value: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toDateString() === new Date().toDateString()
    ? date.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })
    : date.toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

function formatDate(value: string | null): string {
  if (!value) return "Date unavailable";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Date unavailable"
    : date.toLocaleString(undefined, {
        day: "numeric",
        month: "long",
        year: "numeric",
        hour: "numeric",
        minute: "2-digit",
      });
}

// Convert only known website destinations to native User screens. No server
// supplied string is passed directly to Linking or used as an arbitrary URL.
function nativeDestination(item: NativeNotification): string | null {
  const path = (item.link ?? "").split("?")[0].replace(/\/+$/, "").toLowerCase();
  if (path === "/user/dashboard" || path === "/dashboard") return "/(tabs)";
  if (path === "/notifications") return null;
  if (path.startsWith("/wallet")) return "/(tabs)/wallet";
  if (path.startsWith("/transport/rides") || path.startsWith("/transport/bookings")) return "/(tabs)/activity";
  if (path.startsWith("/events") || path.startsWith("/tournament")) return "/(service)/events";
  if (path.startsWith("/accommodation") || path.startsWith("/stays")) return "/(workspace)/stays";
  if (path.startsWith("/tourism")) return "/(workspace)/tourism";
  if (path.startsWith("/profile") || path.startsWith("/account") || path.startsWith("/user/profile")) {
    return "/(tabs)/account";
  }

  switch (item.module) {
    case "wallet": return "/(tabs)/wallet";
    case "transport": return "/(tabs)/activity";
    case "events":
    case "tournament": return "/(service)/events";
    case "accommodation": return "/(workspace)/stays";
    case "tourism": return "/(workspace)/tourism";
    case "account":
    case "identity":
    case "kyc": return "/(tabs)/account";
    default: return null;
  }
}

export default function NotificationsScreen() {
  const router = useRouter();
  const { user, isOffline } = useAuth();
  const {
    unreadCount,
    unreadByModule,
    refreshUnreadCount,
    markNotificationRead,
    markAllNotificationsRead,
    pushStatus,
    pushBusy,
    enablePushNotifications,
  } = useNotifications();

  const [items, setItems] = useState<NativeNotification[]>([]);
  const [total, setTotal] = useState(0);
  const [filter, setFilter] = useState<Filter>("all");
  const [selectedModule, setSelectedModule] = useState<string | null>(null);
  const [selected, setSelected] = useState<NativeNotification | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [markingAll, setMarkingAll] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const activeRequest = useRef(false);
  const requestGeneration = useRef(0);
  const rowBusy = useRef<string | null>(null);

  const loadPage = useCallback(async (offset: number, replace: boolean) => {
    if (!user?.public_id || isOffline) {
      setItems([]);
      setTotal(0);
      setLoading(false);
      setRefreshing(false);
      setLoadingMore(false);
      return;
    }
    if (activeRequest.current) return;

    activeRequest.current = true;
    const generation = ++requestGeneration.current;
    if (offset === 0) {
      if (replace) setRefreshing(true);
      else setLoading(true);
      setError(null);
    } else {
      setLoadingMore(true);
    }

    try {
      const result = await notificationClient.list({
        limit: PAGE_SIZE,
        offset,
        module: selectedModule ?? undefined,
        unreadOnly: filter === "unread",
      });
      if (generation !== requestGeneration.current) return;
      setItems((current) => {
        if (replace || offset === 0) return result.items;
        const seen = new Set(current.map((item) => item.notification_ref));
        return current.concat(result.items.filter((item) => !seen.has(item.notification_ref)));
      });
      setTotal(result.total);
      setError(null);
      void refreshUnreadCount();
    } catch (cause) {
      if (generation !== requestGeneration.current) return;
      setError(cause instanceof Error ? cause.message : "Notifications could not be loaded.");
      if (replace || offset === 0) setItems([]);
    } finally {
      if (generation === requestGeneration.current) {
        setLoading(false);
        setRefreshing(false);
        setLoadingMore(false);
        activeRequest.current = false;
      }
    }
  }, [user?.public_id, isOffline, selectedModule, filter, refreshUnreadCount]);

  useEffect(() => {
    void loadPage(0, false);
    return () => {
      requestGeneration.current += 1;
      activeRequest.current = false;
    };
  }, [loadPage]);

  const refresh = useCallback(() => {
    void loadPage(0, true);
  }, [loadPage]);

  const loadMore = useCallback(() => {
    if (!loading && !loadingMore && items.length < total) {
      void loadPage(items.length, false);
    }
  }, [loading, loadingMore, items.length, total, loadPage]);

  const openNotification = useCallback(async (item: NativeNotification) => {
    setSelected(item);
    setActionError(null);
    if (item.is_read || rowBusy.current === item.notification_ref) return;

    rowBusy.current = item.notification_ref;
    try {
      await markNotificationRead(item.notification_ref);
      const readAt = new Date().toISOString();
      setItems((current) => current.map((row) =>
        row.notification_ref === item.notification_ref
          ? { ...row, is_read: true, read_at: readAt }
          : row
      ));
      setSelected((current) => current?.notification_ref === item.notification_ref
        ? { ...current, is_read: true, read_at: readAt }
        : current
      );
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : "This notification could not be marked as read.");
    } finally {
      rowBusy.current = null;
    }
  }, [markNotificationRead]);

  const markAllRead = useCallback(async () => {
    if (markingAll || unreadCount === 0) return;
    setMarkingAll(true);
    setActionError(null);
    try {
      await markAllNotificationsRead();
      setItems((current) => current.map((item) => ({ ...item, is_read: true })));
      setSelected((current) => current ? { ...current, is_read: true } : current);
      if (filter === "unread") {
        setItems([]);
        setTotal(0);
      }
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : "Notifications could not be marked as read.");
    } finally {
      setMarkingAll(false);
    }
  }, [markingAll, unreadCount, markAllNotificationsRead, filter]);

  const modules = useMemo(() => {
    const all = new Set<string>([
      ...Object.keys(unreadByModule).filter((key) => (unreadByModule[key] ?? 0) > 0),
      ...items.map((item) => item.module),
    ]);
    return Array.from(all).sort((a, b) => moduleTitle(a).localeCompare(moduleTitle(b)));
  }, [unreadByModule, items]);

  const activeDestination = selected ? nativeDestination(selected) : null;

  const renderItem = useCallback(({ item }: { item: NativeNotification }) => {
    const tint = moduleTint(item.module, item.module_color);
    return (
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={(item.is_read ? "" : "Unread. ") + item.subject + ". " + moduleTitle(item.module) + ". " + item.body}
        onPress={() => void openNotification(item)}
        style={({ pressed }) => [
          styles.notificationCard,
          !item.is_read && styles.unreadCard,
          pressed && styles.pressedCard,
        ]}
      >
        <View style={[styles.moduleIcon, { backgroundColor: tint + "18", borderColor: tint + "45" }]}>
          <MaterialIcons name={moduleIcon(item.module)} size={20} color={tint} />
        </View>
        <View style={styles.notificationCopy}>
          <View style={styles.itemTopline}>
            <Text numberOfLines={1} style={styles.subject}>{item.subject || "Notification"}</Text>
            {!item.is_read ? <View style={styles.unreadDot} /> : null}
          </View>
          <Text numberOfLines={2} style={styles.preview}>{item.body || "Open to view this notification."}</Text>
          <View style={styles.itemMeta}>
            <Text style={[styles.moduleLabel, { color: tint }]}>{item.module_label || moduleTitle(item.module)}</Text>
            <Text style={styles.timeLabel}>{timeLabel(item.created_at)}</Text>
          </View>
        </View>
        <MaterialIcons name="chevron-right" size={21} color="#98A39B" />
      </Pressable>
    );
  }, [openNotification]);

  if (!user) {
    return (
      <SafeAreaView style={styles.safe} edges={["top", "left", "right"]}>
        <StatusBar barStyle="dark-content" />
        <View style={styles.screenHeader}>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Back"
            onPress={() => router.back()}
            style={styles.backButton}
          >
            <MaterialIcons name="arrow-back" size={21} color={colors.brand.dark} />
          </Pressable>
          <Text style={styles.title}>Notifications</Text>
        </View>
        <View style={styles.messagePanel}>
          <MaterialIcons name="person-outline" size={30} color={colors.text.muted} />
          <Text style={styles.messageTitle}>Sign in to see your updates</Text>
          <Text style={styles.messageBody}>Your Pamoja notifications are linked to your account.</Text>
          <Pressable onPress={() => router.push("/login" as never)} style={styles.primaryButton}>
            <Text style={styles.primaryButtonText}>Sign in</Text>
          </Pressable>
        </View>
      </SafeAreaView>
    );
  }

  return (
    <SafeAreaView style={styles.safe} edges={["top", "left", "right"]}>
      <StatusBar barStyle="dark-content" />
      <View style={styles.screenHeader}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Back"
          onPress={() => router.canGoBack() ? router.back() : router.replace("/(tabs)" as never)}
          style={styles.backButton}
        >
          <MaterialIcons name="arrow-back" size={21} color={colors.brand.dark} />
        </Pressable>
        <View style={styles.headingCopy}>
          <Text style={styles.eyebrow}>PAMOJA UPDATES</Text>
          <Text style={styles.title}>Notifications</Text>
        </View>
        <View style={styles.countPill}>
          <Text style={styles.countNumber}>{unreadCount > 99 ? "99+" : String(unreadCount)}</Text>
          <Text style={styles.countCaption}>NEW</Text>
        </View>
      </View>

      {pushStatus === "permission-needed" || pushStatus === "denied" || pushStatus === "error" ? (
        <View style={styles.pushPanel}>
          <View style={styles.pushPanelIcon}>
            <MaterialIcons name="notifications-active" size={22} color={colors.brand.green} />
          </View>
          <View style={styles.pushPanelCopy}>
            <Text style={styles.pushPanelTitle}>Phone notifications</Text>
            <Text style={styles.pushPanelBody}>
              Get ride, booking and wallet alerts even when Pamoja is closed.
            </Text>
          </View>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={pushStatus === "denied" ? "Open phone notification settings" : "Enable phone notifications"}
            disabled={pushBusy}
            onPress={() => void enablePushNotifications()}
            style={[styles.pushPanelButton, pushBusy && styles.disabledButton]}
          >
            <Text style={styles.pushPanelButtonText}>
              {pushBusy ? "Setting up…" : pushStatus === "denied" ? "Settings" : pushStatus === "error" ? "Retry" : "Enable"}
            </Text>
          </Pressable>
        </View>
      ) : pushStatus === "enabled" ? (
        <View style={styles.pushEnabled}>
          <MaterialIcons name="notifications-active" size={17} color={colors.brand.green} />
          <Text style={styles.pushEnabledText}>Phone notifications are enabled on this device.</Text>
        </View>
      ) : null}

      <View style={styles.toolbar}>
        <View style={styles.filterGroup}>
          <Pressable
            accessibilityRole="button"
            accessibilityState={{ selected: filter === "all" }}
            onPress={() => setFilter("all")}
            style={[styles.filterButton, filter === "all" && styles.filterButtonActive]}
          >
            <Text style={[styles.filterText, filter === "all" && styles.filterTextActive]}>All</Text>
          </Pressable>
          <Pressable
            accessibilityRole="button"
            accessibilityState={{ selected: filter === "unread" }}
            onPress={() => setFilter("unread")}
            style={[styles.filterButton, filter === "unread" && styles.filterButtonActive]}
          >
            <Text style={[styles.filterText, filter === "unread" && styles.filterTextActive]}>
              Unread{unreadCount > 0 ? " · " + unreadCount : ""}
            </Text>
          </Pressable>
        </View>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Mark all notifications as read"
          disabled={markingAll || unreadCount === 0 || isOffline}
          onPress={() => void markAllRead()}
          style={({ pressed }) => [
            styles.readAllButton,
            (markingAll || unreadCount === 0 || isOffline) && styles.disabledButton,
            pressed && styles.pressed,
          ]}
        >
          {markingAll
            ? <ActivityIndicator size="small" color={colors.brand.green} />
            : <Text style={styles.readAllText}>Mark all read</Text>}
        </Pressable>
      </View>

      {modules.length > 0 ? (
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.moduleFilters}>
          <Pressable
            onPress={() => setSelectedModule(null)}
            accessibilityRole="button"
            accessibilityState={{ selected: selectedModule === null }}
            style={[styles.moduleChip, selectedModule === null && styles.moduleChipActive]}
          >
            <Text style={[styles.moduleChipText, selectedModule === null && styles.moduleChipTextActive]}>Everywhere</Text>
          </Pressable>
          {modules.map((module) => {
            const selectedChip = selectedModule === module;
            const count = unreadByModule[module] ?? 0;
            return (
              <Pressable
                key={module}
                onPress={() => setSelectedModule(module)}
                accessibilityRole="button"
                accessibilityState={{ selected: selectedChip }}
                style={[styles.moduleChip, selectedChip && styles.moduleChipActive]}
              >
                <MaterialIcons
                  name={moduleIcon(module)}
                  size={14}
                  color={selectedChip ? "#FFFFFF" : moduleTint(module)}
                />
                <Text style={[styles.moduleChipText, selectedChip && styles.moduleChipTextActive]}>{moduleTitle(module)}</Text>
                {count > 0 ? <Text style={[styles.chipCount, selectedChip && styles.chipCountActive]}>{count}</Text> : null}
              </Pressable>
            );
          })}
        </ScrollView>
      ) : null}

      {isOffline ? (
        <View style={styles.messagePanel}>
          <MaterialIcons name="cloud-off" size={28} color={colors.text.muted} />
          <Text style={styles.messageTitle}>You’re offline</Text>
          <Text style={styles.messageBody}>Reconnect to load and manage your notifications.</Text>
        </View>
      ) : error && items.length === 0 && !loading ? (
        <View style={styles.messagePanel}>
          <MaterialIcons name="wifi-off" size={28} color={colors.status.error} />
          <Text style={styles.messageTitle}>Notifications unavailable</Text>
          <Text style={styles.messageBody}>{error}</Text>
          <Pressable onPress={refresh} style={styles.retryButton}>
            <Text style={styles.retryText}>Try again</Text>
          </Pressable>
        </View>
      ) : loading && items.length === 0 ? (
        <View style={styles.loadingPanel}>
          <ActivityIndicator size="large" color={colors.brand.green} />
          <Text style={styles.loadingText}>Loading your updates…</Text>
        </View>
      ) : (
        <FlatList
          data={items}
          keyExtractor={(item) => item.notification_ref}
          renderItem={renderItem}
          contentContainerStyle={items.length ? styles.listContent : styles.emptyListContent}
          refreshControl={
            <RefreshControl
              refreshing={refreshing}
              onRefresh={refresh}
              tintColor={colors.brand.green}
              colors={[colors.brand.green]}
            />
          }
          onEndReached={loadMore}
          onEndReachedThreshold={0.35}
          ListEmptyComponent={
            <View style={styles.messagePanel}>
              <View style={styles.emptyIcon}>
                <MaterialIcons name="notifications-none" size={30} color={colors.brand.green} />
              </View>
              <Text style={styles.messageTitle}>{filter === "unread" ? "You’re all caught up" : "No notifications yet"}</Text>
              <Text style={styles.messageBody}>
                {filter === "unread"
                  ? "There are no unread updates across your Pamoja services."
                  : "Your ride, wallet, bookings and service updates will appear here."}
              </Text>
              {filter === "unread" ? (
                <Pressable onPress={() => setFilter("all")} style={styles.retryButton}>
                  <Text style={styles.retryText}>View all notifications</Text>
                </Pressable>
              ) : null}
            </View>
          }
          ListFooterComponent={loadingMore ? <ActivityIndicator style={styles.footerLoader} color={colors.brand.green} /> : undefined}
        />
      )}

      {actionError ? (
        <View style={styles.actionError}>
          <Text style={styles.actionErrorText}>{actionError}</Text>
          <Pressable onPress={() => setActionError(null)} accessibilityLabel="Dismiss message">
            <MaterialIcons name="close" size={17} color={colors.status.error} />
          </Pressable>
        </View>
      ) : null}

      <Modal visible={Boolean(selected)} transparent animationType="slide" onRequestClose={() => setSelected(null)}>
        <Pressable style={styles.modalBackdrop} onPress={() => setSelected(null)}>
          {selected ? (
            <Pressable style={styles.detailSheet} onPress={() => undefined}>
              <View style={styles.sheetHandle} />
              <View style={styles.detailHeading}>
                <View style={[styles.detailIcon, { backgroundColor: moduleTint(selected.module, selected.module_color) + "18" }]}>
                  <MaterialIcons
                    name={moduleIcon(selected.module)}
                    size={23}
                    color={moduleTint(selected.module, selected.module_color)}
                  />
                </View>
                <View style={styles.detailHeadingCopy}>
                  <Text style={styles.detailModule}>{selected.module_label || moduleTitle(selected.module)}</Text>
                  <Text style={styles.detailDate}>{formatDate(selected.created_at)}</Text>
                </View>
                <Pressable
                  onPress={() => setSelected(null)}
                  accessibilityRole="button"
                  accessibilityLabel="Close notification"
                >
                  <MaterialIcons name="close" size={22} color={colors.text.muted} />
                </Pressable>
              </View>
              <Text style={styles.detailTitle}>{selected.subject || "Notification"}</Text>
              <Text style={styles.detailBody}>{selected.body || "There is no additional message for this notification."}</Text>
              {selected.priority === "high" || selected.priority === "urgent" ? (
                <View style={styles.priorityPill}>
                  <MaterialIcons name="priority-high" size={15} color="#9A342D" />
                  <Text style={styles.priorityText}>Important update</Text>
                </View>
              ) : null}
              {activeDestination ? (
                <Pressable
                  accessibilityRole="button"
                  onPress={() => {
                    const destination = activeDestination;
                    setSelected(null);
                    router.push(destination as never);
                  }}
                  style={styles.openSectionButton}
                >
                  <Text style={styles.openSectionText}>Open related section</Text>
                  <MaterialIcons name="arrow-forward" size={18} color="#FFFFFF" />
                </Pressable>
              ) : null}
              <Pressable onPress={() => setSelected(null)} style={styles.closeButton}>
                <Text style={styles.closeButtonText}>Close</Text>
              </Pressable>
            </Pressable>
          ) : null}
        </Pressable>
      </Modal>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: "#FFF8E9" },
  screenHeader: { flexDirection: "row", alignItems: "center", paddingHorizontal: spacing.lg, paddingTop: spacing.md, paddingBottom: spacing.md, gap: spacing.md },
  backButton: { width: 42, height: 42, borderRadius: 21, backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: colors.border, alignItems: "center", justifyContent: "center" },
  headingCopy: { flex: 1, gap: 2 },
  eyebrow: { color: colors.brand.green, fontSize: 9, fontWeight: "900", letterSpacing: 1.2 },
  title: { color: colors.brand.dark, fontSize: 23, fontWeight: "900", letterSpacing: -0.7 },
  countPill: { minWidth: 48, alignItems: "center", justifyContent: "center", backgroundColor: "#EAF3EC", borderRadius: 13, paddingHorizontal: 9, paddingVertical: 6 },
  countNumber: { color: colors.brand.green, fontSize: 15, fontWeight: "900", fontVariant: ["tabular-nums"] },
  countCaption: { color: colors.text.muted, fontSize: 8, fontWeight: "900", letterSpacing: 1 },
  pushPanel: { flexDirection: "row", alignItems: "center", marginHorizontal: spacing.lg, marginBottom: spacing.md, padding: 12, gap: 10, backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: colors.border, borderRadius: 16, ...shadows.card },
  pushPanelIcon: { width: 38, height: 38, borderRadius: 12, backgroundColor: "#EAF3EC", alignItems: "center", justifyContent: "center" },
  pushPanelCopy: { flex: 1, minWidth: 0, gap: 3 },
  pushPanelTitle: { color: colors.brand.dark, fontSize: 11, fontWeight: "900" },
  pushPanelBody: { color: colors.text.muted, fontSize: 10, lineHeight: 14 },
  pushPanelButton: { borderRadius: 10, paddingHorizontal: 11, paddingVertical: 9, backgroundColor: colors.brand.green },
  pushPanelButtonText: { color: "#FFFFFF", fontSize: 10, fontWeight: "900" },
  pushEnabled: { flexDirection: "row", alignItems: "center", marginHorizontal: spacing.lg, marginBottom: spacing.md, paddingHorizontal: 12, paddingVertical: 9, gap: 8, backgroundColor: "#EAF3EC", borderRadius: 12 },
  pushEnabledText: { flex: 1, color: colors.brand.green, fontSize: 10, fontWeight: "800" },
  toolbar: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", paddingHorizontal: spacing.lg, paddingBottom: spacing.md },
  filterGroup: { flexDirection: "row", backgroundColor: "#E9EEE9", padding: 3, borderRadius: 12, gap: 2 },
  filterButton: { paddingHorizontal: 13, paddingVertical: 8, borderRadius: 9 },
  filterButtonActive: { backgroundColor: "#FFFFFF", ...shadows.card },
  filterText: { color: colors.text.muted, fontSize: 12, fontWeight: "800" },
  filterTextActive: { color: colors.brand.dark },
  readAllButton: { paddingVertical: 8, paddingHorizontal: 5 },
  readAllText: { color: colors.brand.green, fontSize: 11, fontWeight: "900" },
  disabledButton: { opacity: 0.38 },
  moduleFilters: { paddingHorizontal: spacing.lg, paddingBottom: spacing.md, gap: 8 },
  moduleChip: { flexDirection: "row", alignItems: "center", gap: 5, borderRadius: radii.pill, borderWidth: 1, borderColor: colors.border, backgroundColor: "#FFFFFF", paddingHorizontal: 11, paddingVertical: 7 },
  moduleChipActive: { backgroundColor: colors.brand.dark, borderColor: colors.brand.dark },
  moduleChipText: { color: colors.text.muted, fontSize: 10, fontWeight: "800" },
  moduleChipTextActive: { color: "#FFFFFF" },
  chipCount: { minWidth: 16, textAlign: "center", color: colors.brand.green, fontSize: 9, fontWeight: "900", backgroundColor: "#EAF3EC", overflow: "hidden", borderRadius: 8, paddingHorizontal: 3, paddingVertical: 1 },
  chipCountActive: { color: colors.brand.dark, backgroundColor: "#FFFFFF" },
  listContent: { paddingHorizontal: spacing.lg, paddingBottom: 40, gap: 9 },
  emptyListContent: { flexGrow: 1, paddingHorizontal: spacing.lg, paddingBottom: 40, justifyContent: "center" },
  notificationCard: { flexDirection: "row", alignItems: "center", backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: colors.border, borderRadius: 16, padding: 12, gap: 11, ...shadows.card },
  unreadCard: { borderColor: "#BFD7C5", backgroundColor: "#FCFFFC" },
  pressedCard: { opacity: 0.78, transform: [{ scale: 0.995 }] },
  pressed: { opacity: 0.7 },
  moduleIcon: { width: 42, height: 42, borderRadius: 14, borderWidth: 1, alignItems: "center", justifyContent: "center" },
  notificationCopy: { flex: 1, gap: 4, minWidth: 0 },
  itemTopline: { flexDirection: "row", alignItems: "center", gap: 7 },
  subject: { flex: 1, color: colors.brand.dark, fontSize: 13, fontWeight: "900" },
  unreadDot: { width: 8, height: 8, borderRadius: 4, backgroundColor: "#15945A" },
  preview: { color: colors.text.muted, fontSize: 11, lineHeight: 16 },
  itemMeta: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 8, marginTop: 1 },
  moduleLabel: { fontSize: 9, fontWeight: "900", letterSpacing: 0.3 },
  timeLabel: { color: "#89958D", fontSize: 9, fontWeight: "700" },
  loadingPanel: { flex: 1, alignItems: "center", justifyContent: "center", gap: 12 },
  loadingText: { color: colors.text.muted, fontSize: 12, fontWeight: "700" },
  messagePanel: { flex: 1, alignItems: "center", justifyContent: "center", paddingHorizontal: 32, gap: 10 },
  emptyIcon: { width: 64, height: 64, borderRadius: 32, alignItems: "center", justifyContent: "center", backgroundColor: "#EAF3EC", marginBottom: 4 },
  messageTitle: { color: colors.brand.dark, fontSize: 17, fontWeight: "900", textAlign: "center" },
  messageBody: { color: colors.text.muted, fontSize: 12, lineHeight: 18, textAlign: "center" },
  retryButton: { backgroundColor: "#EAF3EC", borderRadius: 12, paddingHorizontal: 15, paddingVertical: 10, marginTop: 6 },
  retryText: { color: colors.brand.green, fontSize: 12, fontWeight: "900" },
  primaryButton: { backgroundColor: colors.brand.green, borderRadius: 12, paddingHorizontal: 18, paddingVertical: 11, marginTop: 6 },
  primaryButtonText: { color: "#FFFFFF", fontSize: 12, fontWeight: "900" },
  footerLoader: { paddingVertical: 16 },
  actionError: { position: "absolute", left: 16, right: 16, bottom: 16, flexDirection: "row", alignItems: "center", justifyContent: "space-between", backgroundColor: colors.status.errorBg, borderRadius: 12, padding: 12, gap: 8 },
  actionErrorText: { flex: 1, color: colors.status.error, fontSize: 11, fontWeight: "700" },
  modalBackdrop: { flex: 1, justifyContent: "flex-end", backgroundColor: "rgba(8,26,16,0.44)" },
  detailSheet: { backgroundColor: "#FFFFFF", borderTopLeftRadius: 25, borderTopRightRadius: 25, paddingHorizontal: 21, paddingTop: 12, paddingBottom: 30, gap: 14 },
  sheetHandle: { alignSelf: "center", width: 38, height: 4, borderRadius: 2, backgroundColor: "#D8E0D9", marginBottom: 5 },
  detailHeading: { flexDirection: "row", alignItems: "center", gap: 10 },
  detailIcon: { width: 44, height: 44, borderRadius: 14, alignItems: "center", justifyContent: "center" },
  detailHeadingCopy: { flex: 1, gap: 3 },
  detailModule: { color: colors.brand.green, fontSize: 11, fontWeight: "900" },
  detailDate: { color: colors.text.muted, fontSize: 10, fontWeight: "600" },
  detailTitle: { color: colors.brand.dark, fontSize: 18, lineHeight: 24, fontWeight: "900" },
  detailBody: { color: "#46554B", fontSize: 13, lineHeight: 21 },
  priorityPill: { alignSelf: "flex-start", flexDirection: "row", alignItems: "center", gap: 4, borderRadius: 8, backgroundColor: "#FFF0EE", paddingHorizontal: 9, paddingVertical: 6 },
  priorityText: { color: "#9A342D", fontSize: 10, fontWeight: "900" },
  openSectionButton: { flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 8, backgroundColor: colors.brand.green, borderRadius: 13, paddingVertical: 13, marginTop: 3 },
  openSectionText: { color: "#FFFFFF", fontSize: 12, fontWeight: "900" },
  closeButton: { alignItems: "center", paddingVertical: 8 },
  closeButtonText: { color: colors.text.muted, fontSize: 12, fontWeight: "800" },
});
