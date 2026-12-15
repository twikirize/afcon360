import React from "react";
import { ImageBackground, Pressable, StyleSheet, StatusBar, Text, View } from "react-native";
import { LinearGradient } from "expo-linear-gradient";
import { Ionicons } from "@expo/vector-icons";

/**
 * Optional remote image behind the workspace Home header.
 * Leave empty to use the forest-green fallback.
 */
export const WORKSPACE_HERO_IMAGE_URI = "";

const FOREST_DEEP = "#0B3A27";
const FOREST = "#14633F";
const GOLD = "#F2B21A";

type Props = {
  topInset: number;
  title: string;
  tabLabel: string;
  avatarInitial: string;
  onOpenMenu: () => void;
  onOpenAccount: () => void;
};

export function WorkspaceHeaderBand({
  topInset,
  title,
  tabLabel,
  avatarInitial,
  onOpenMenu,
  onOpenAccount,
}: Props) {
  const content = (
    <LinearGradient
      colors={["rgba(11,58,39,0.82)", "rgba(20,99,63,0.90)"]}
      style={[styles.overlay, { paddingTop: topInset + 6 }]}
    >
      <View style={styles.topRow}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Open workspace navigation"
          onPress={onOpenMenu}
          style={styles.iconButton}
        >
          <Ionicons name="menu-outline" size={22} color="#FFFFFF" />
        </Pressable>
        <Text style={styles.title} numberOfLines={1}>{title}</Text>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Open your account"
          onPress={onOpenAccount}
          style={styles.avatar}
        >
          <Text style={styles.avatarText}>{avatarInitial}</Text>
        </Pressable>
      </View>

      <View style={styles.tabRow}>
        <View style={styles.tab} accessibilityRole="tab" accessibilityState={{ selected: true }}>
          <Text style={styles.tabText}>{tabLabel}</Text>
        </View>
      </View>
    </LinearGradient>
  );

  return (
    <>
      <StatusBar barStyle="light-content" />
      {WORKSPACE_HERO_IMAGE_URI ? (
    <ImageBackground
      source={{ uri: WORKSPACE_HERO_IMAGE_URI }}
      style={[styles.band, { backgroundColor: FOREST_DEEP }]}
      imageStyle={styles.image}
    >
      {content}
    </ImageBackground>
  ) : (
    <View style={[styles.band, { backgroundColor: FOREST_DEEP }]}>{content}</View>
      )}
    </>
  );
}

const styles = StyleSheet.create({
  band: { overflow: "hidden" },
  image: { resizeMode: "cover" },
  overlay: { paddingHorizontal: 14, paddingBottom: 0 },
  topRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    minHeight: 44,
  },
  iconButton: {
    width: 40,
    height: 40,
    borderRadius: 13,
    backgroundColor: "rgba(255,255,255,0.16)",
    alignItems: "center",
    justifyContent: "center",
  },
  title: {
    flex: 1,
    textAlign: "center",
    color: "#FFFFFF",
    fontSize: 15,
    fontWeight: "800",
    marginHorizontal: 10,
  },
  avatar: {
    width: 40,
    height: 40,
    borderRadius: 20,
    backgroundColor: GOLD,
    alignItems: "center",
    justifyContent: "center",
  },
  avatarText: { color: FOREST_DEEP, fontSize: 14, fontWeight: "800" },
  tabRow: { alignItems: "center", paddingTop: 14 },
  tab: {
    backgroundColor: GOLD,
    paddingHorizontal: 18,
    paddingVertical: 9,
    borderTopLeftRadius: 12,
    borderTopRightRadius: 12,
    minWidth: 150,
    alignItems: "center",
  },
  tabText: { color: FOREST_DEEP, fontSize: 13, fontWeight: "700" },
});
