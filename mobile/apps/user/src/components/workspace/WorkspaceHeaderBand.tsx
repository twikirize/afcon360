import React from "react";
import {
  ImageBackground,
  Pressable,
  StyleSheet,
  StatusBar,
  Text,
  View,
} from "react-native";
import { LinearGradient } from "expo-linear-gradient";
import { Ionicons } from "@expo/vector-icons";
import { WORKSPACE_HEADER_IMAGE_URI } from "./workspaceHeaderConfig";
import { useWorkspaceTypography } from "./WorkspaceTypography";

const FOREST_DEEP = "#0B3A27";
const GOLD = "#F2B21A";

type Props = {
  topInset: number;
  title: string;
  tabLabel: string;
  avatarInitial: string;
  onOpenMenu?: () => void;
  onOpenAccount: () => void;
  onOpenNotifications?: () => void;
  showMenu?: boolean;
  seamless?: boolean;
};

export function WorkspaceHeaderBand({
  topInset,
  title,
  tabLabel,
  avatarInitial,
  onOpenMenu,
  onOpenAccount,
  onOpenNotifications,
  showMenu = true,
  seamless = false,
}: Props) {
  const fontsLoaded = useWorkspaceTypography();

  return (
    <>
      <StatusBar barStyle="light-content" />
      <ImageBackground
        source={{ uri: WORKSPACE_HEADER_IMAGE_URI }}
        style={[styles.band, { backgroundColor: FOREST_DEEP }]}
        imageStyle={styles.image}
        resizeMode="cover"
      >
        <LinearGradient
          colors={[
            "rgba(4, 32, 21, 0.90)",
            "rgba(4, 45, 29, 0.86)",
            seamless ? "#0B3A27" : "rgba(11, 75, 47, 0.82)",
          ]}
          locations={[0, 0.55, 1]}
          start={{ x: 0, y: 0 }}
          end={{ x: 0, y: 1 }}
          style={[
            styles.overlay,
            { paddingTop: topInset + 8 },
            seamless ? styles.overlaySeamless : styles.overlayBordered,
          ]}
        >
          <View style={styles.topRow}>
            <View style={styles.leftSlot}>
              {showMenu ? (
                <Pressable
                  accessibilityRole="button"
                  accessibilityLabel="Open workspace navigation"
                  onPress={onOpenMenu}
                  hitSlop={10}
                  style={styles.iconButton}
                >
                  <Ionicons name="menu-outline" size={22} color="#FFFFFF" />
                </Pressable>
              ) : (
                <View style={styles.iconButtonPlaceholder} />
              )}
            </View>

            <Text
              style={[styles.title, fontsLoaded ? styles.fraunces : undefined]}
              numberOfLines={1}
              adjustsFontSizeToFit
              minimumFontScale={0.72}
            >
              {title}
            </Text>

            <View style={styles.rightSlot}>
              {onOpenNotifications ? (
                <Pressable
                  accessibilityRole="button"
                  accessibilityLabel="Open notifications"
                  onPress={onOpenNotifications}
                  style={styles.bellButton}
                  hitSlop={6}
                >
                  <Ionicons name="notifications-outline" size={21} color="#FFFFFF" />
                </Pressable>
              ) : null}
              <Pressable
                accessibilityRole="button"
                accessibilityLabel="Open your account"
                onPress={onOpenAccount}
                style={styles.avatar}
              >
                <Text style={[styles.avatarText, fontsLoaded ? styles.dmSans : undefined]}>
                  {avatarInitial}
                </Text>
              </Pressable>
            </View>
          </View>

          <View style={styles.tabRow}>
            <View
              style={styles.tab}
              accessibilityRole="tab"
              accessibilityState={{ selected: true }}
            >
              <Text
                style={[styles.tabText, fontsLoaded ? styles.dmSans : undefined]}
                numberOfLines={2}
                adjustsFontSizeToFit
                minimumFontScale={0.82}
              >
                {tabLabel}
              </Text>
            </View>
          </View>
        </LinearGradient>
      </ImageBackground>
    </>
  );
}

const styles = StyleSheet.create({
  band: { overflow: "hidden" },
  image: { opacity: 0.78 },
  overlay: { paddingHorizontal: 16 },
  overlaySeamless: { paddingBottom: 0 },
  overlayBordered: {
    paddingBottom: 0,
    borderBottomWidth: 1,
    borderBottomColor: "rgba(242, 178, 26, 0.28)",
  },
  topRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    minHeight: 44,
  },
  leftSlot: {
    minWidth: 74,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "flex-start",
  },
  rightSlot: {
    minWidth: 74,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "flex-end",
    gap: 8,
  },
  iconButton: {
    width: 38,
    height: 38,
    borderRadius: 12,
    backgroundColor: "rgba(255,255,255,0.14)",
    alignItems: "center",
    justifyContent: "center",
  },
  iconButtonPlaceholder: { width: 38, height: 38 },
  bellButton: {
    width: 34,
    height: 34,
    borderRadius: 17,
    alignItems: "center",
    justifyContent: "center",
  },
  title: {
    flex: 1,
    minWidth: 0,
    textAlign: "center",
    color: "#FFFFFF",
    fontSize: 19,
    fontWeight: "600",
    marginHorizontal: 8,
  },
  avatar: {
    width: 36,
    height: 36,
    borderRadius: 18,
    backgroundColor: GOLD,
    alignItems: "center",
    justifyContent: "center",
  },
  avatarText: { color: FOREST_DEEP, fontSize: 14, fontWeight: "800" },
  tabRow: { alignItems: "center", paddingTop: 12 },
  tab: {
    backgroundColor: GOLD,
    paddingHorizontal: 18,
    paddingVertical: 9,
    borderTopLeftRadius: 12,
    borderTopRightRadius: 12,
    minWidth: 120,
    maxWidth: "92%",
    alignItems: "center",
  },
  tabText: {
    maxWidth: 300,
    flexShrink: 1,
    textAlign: "center",
    color: FOREST_DEEP,
    fontSize: 13,
    lineHeight: 17,
    fontWeight: "700",
  },
  fraunces: { fontFamily: "Fraunces" },
  dmSans: { fontFamily: "DMSans" },
});
