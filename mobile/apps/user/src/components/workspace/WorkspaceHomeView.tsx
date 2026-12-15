import React, { useCallback, useRef, useState } from "react";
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
import { useRouter } from "expo-router";
import { useAuth } from "../../auth/AuthProvider";
import { userOfflineRepository } from "../../offline/repositories";
import { homeDesign, radii, spacing } from "../../theme/tokens";
import { WalletCard, AdventureFeed, HomeSectionHeader } from "../home";
import { BookingsCard } from "../home/BookingsCard";

const INK = "#0F2A1D";
const MUTED = "#58695F";
const BG = "#F1F5F1";
const FOREST = "#0F4D32";
const FOREST_DEEP = "#0B3A27";
const GOLD = "#F2B21A";

export function WorkspaceHomeView() {
  const router = useRouter();
  const {
    user,
    isOffline,
    lastVerifiedAt,
    offlineStorageError,
    retryRestoreSession,
  } = useAuth();
  const [refreshing, setRefreshing] = useState(false);
  const [cachedFeedAt, setCachedFeedAt] = useState<number | null>(null);
  const requestInFlight = useRef(false);

  const onRefresh = useCallback(async () => {
    if (requestInFlight.current) return;
    requestInFlight.current = true;
    setRefreshing(true);

    try {
      if (user?.public_id) {
        const cachedEntry = await userOfflineRepository.readHomeFeed(user.public_id);
        if (cachedEntry) setCachedFeedAt(cachedEntry.storedAt);
      }
    } catch {
      // Keep the dashboard usable when the offline cache cannot be read.
    } finally {
      setRefreshing(false);
      requestInFlight.current = false;
    }
  }, [user?.public_id]);

  const openExplore = useCallback(() => {
    router.push("/(tabs)/explore" as never);
  }, [router]);

  const openActivity = useCallback(() => {
    router.push("/(tabs)/activity" as never);
  }, [router]);

  const firstName = user?.display_name?.trim() || user?.username || "";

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
      <Text style={styles.greet}>
        {firstName ? `Welcome back, ${firstName}` : "Welcome back"}
      </Text>
      <Text style={styles.sub}>Your journeys, plans and discoveries in one place.</Text>

      {(isOffline || offlineStorageError) ? (
        <View style={styles.offlineBanner}>
          <View style={styles.offlineHeading}>
            <Ionicons name="cloud-offline-outline" size={17} color={homeDesign.primaryGreen} />
            <Text style={styles.offlineTitle}>
              {isOffline ? "Offline mode" : "Offline cache unavailable"}
            </Text>
          </View>
          <Text style={styles.offlineText}>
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
            <Text style={styles.retryText}>Retry connection</Text>
          </Pressable>
        </View>
      ) : null}

      <View style={styles.scene}>
        <LinearGradient
          colors={[FOREST_DEEP, "#2F6F8F", "#F0B96A", "#F6D9A8"]}
          locations={[0, 0.55, 0.86, 1]}
          style={StyleSheet.absoluteFill}
        />
        <View style={styles.sun} />
        <View style={styles.hillBack} />
        <View style={styles.hillFront} />
        <View style={styles.sceneBody}>
          <View style={styles.eyebrow}>
            <Text style={styles.eyebrowText}>YOUR PAMOJA JOURNEY</Text>
          </View>
          <Text style={styles.sceneTitle}>Make room for what’s next.</Text>
          <Text style={styles.sceneBodyText}>
            Check your bookings, explore new places and plan your next move.
          </Text>
          <Pressable
            accessibilityRole="button"
            onPress={openExplore}
            style={styles.goldButton}
          >
            <Text style={styles.goldButtonText}>Explore Pamoja</Text>
            <Ionicons name="arrow-forward" size={15} color={INK} />
          </Pressable>
        </View>
      </View>

      <WalletCard />

      <View style={styles.sectionBlock}>
        <HomeSectionHeader
          title="Latest"
          actionLabel="View activity"
          onActionPress={openActivity}
          style={styles.sectionHeader}
        />
        <BookingsCard />
      </View>

      <View style={styles.sectionBlock}>
        <HomeSectionHeader
          title="Worth a look this month"
          actionLabel="Explore all"
          onActionPress={openExplore}
          style={styles.sectionHeader}
        />
        <AdventureFeed />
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
  sun: {
    position: "absolute",
    right: 40,
    top: 36,
    width: 34,
    height: 34,
    borderRadius: 17,
    backgroundColor: "#FFE3A0",
  },
  hillBack: {
    position: "absolute",
    left: -40,
    right: -40,
    bottom: 38,
    height: 74,
    borderRadius: 120,
    backgroundColor: "rgba(30,90,59,0.85)",
  },
  hillFront: {
    position: "absolute",
    left: -60,
    right: -60,
    bottom: -42,
    height: 82,
    borderRadius: 120,
    backgroundColor: FOREST_DEEP,
  },
  sceneBody: { padding: 16, minHeight: 190, justifyContent: "flex-end" },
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
});
