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
import { useWorkspaceTypography } from "./WorkspaceTypography";

const WORKSPACE_HERO_IMAGE_URI =
  "https://images.unsplash.com/photo-1516426122078-c23e76319801?q=80&w=400&auto=format&fit=crop";

const FOREST_DEEP = "#0B3A27";
const GOLD = "#F2B21A";

type Props = {
  topInset: number;
  title: string;
  tabLabel: string;
  avatarInitial: string;
  onOpenMenu: () => void;
  onReturnToApp: () => void;
  onOpenAccount: () => void;
};

export function WorkspaceHeaderBand({
  topInset,
  title,
  tabLabel,
  avatarInitial,
  onOpenMenu,
  onReturnToApp,
  onOpenAccount,
}: Props) {
  const fontsLoaded = useWorkspaceTypography();

  return (
    <>
      <StatusBar barStyle="light-content" />
      <ImageBackground
        source={{ uri: WORKSPACE_HERO_IMAGE_URI }}
        style={[styles.band, { backgroundColor: FOREST_DEEP }]}
        imageStyle={styles.image}
        resizeMode="cover"
      >
        <LinearGradient
          colors={["rgba(4, 32, 21, 0.78)", "rgba(11, 75, 47, 0.53)"]}
          start={{ x: 0, y: 0.5 }}
          end={{ x: 1, y: 0.5 }}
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

            <Text
              style={[styles.title, fontsLoaded ? styles.fraunces : undefined]}
              numberOfLines={1}
            >
              {title}
            </Text>

            <View style={styles.actions}>
              <Pressable
                accessibilityRole="button"
                accessibilityLabel="Return to regular app Home"
                onPress={onReturnToApp}
                style={styles.backButton}
              >
                <Ionicons name="home-outline" size={17} color="#FFFFFF" />
              </Pressable>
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
            <View style={styles.tab} accessibilityRole="tab" accessibilityState={{ selected: true }}>
              <Text
                style={[styles.tabText, fontsLoaded ? styles.dmSans : undefined]}
                numberOfLines={1}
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
  image: { opacity: 0.86 },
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
    fontSize: 18,
    fontWeight: "600",
    marginHorizontal: 8,
  },
  actions: { flexDirection: "row", alignItems: "center", gap: 7 },
  backButton: {
    width: 34,
    height: 34,
    borderRadius: 12,
    backgroundColor: "rgba(255,255,255,0.14)",
    alignItems: "center",
    justifyContent: "center",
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
    minWidth: 120,
    maxWidth: "92%",
    alignItems: "center",
  },
  tabText: { color: FOREST_DEEP, fontSize: 13, fontWeight: "700" },
  fraunces: { fontFamily: "Fraunces" },
  dmSans: { fontFamily: "DMSans" },
});
