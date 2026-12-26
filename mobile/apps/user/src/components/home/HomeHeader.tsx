import React from "react";
import { View, Text, TouchableOpacity, StyleSheet } from "react-native";
import { MaterialIcons } from "@expo/vector-icons";
import { useRouter } from "expo-router";
import { useAuth } from "../../auth/AuthProvider";
import { useNotifications } from "../../auth/NotificationProvider";
import { homeDesign } from "../../theme/tokens";

const styles = StyleSheet.create({
  container: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    paddingHorizontal: 20,
    paddingVertical: 12,
  },
  logoContainer: { flexDirection: "row", alignItems: "center", gap: 8 },
  logoIcon: {
    width: 28, height: 28, backgroundColor: homeDesign.primaryGreen,
    borderRadius: 14, justifyContent: "center", alignItems: "center",
  },
  logoText: {
    fontSize: 22, fontWeight: "700", color: homeDesign.textDark, letterSpacing: -0.5,
  },
  headerActions: { flexDirection: "row", alignItems: "center", gap: 10 },
  iconButton: {
    width: 40, height: 40, borderRadius: 20, borderWidth: 1,
    borderColor: homeDesign.borderColor, justifyContent: "center",
    alignItems: "center", backgroundColor: "#FFFFFF",
  },
  notificationBadge: {
    position: "absolute", top: -2, right: -3, minWidth: 17, height: 17,
    borderRadius: 9, paddingHorizontal: 3, borderWidth: 1.5,
    borderColor: "#FFFFFF", backgroundColor: "#D92D20",
    alignItems: "center", justifyContent: "center",
  },
  notificationBadgeText: { color: "#FFFFFF", fontSize: 8, lineHeight: 10, fontWeight: "900" },
});

export const HomeHeader = () => {
  const router = useRouter();
  const { user } = useAuth();
  const { unreadCount } = useNotifications();

  return (
    <View style={styles.container}>
      <View style={styles.logoContainer}>
        <View style={styles.logoIcon}>
          <MaterialIcons name="park" size={18} color="#FFFFFF" />
        </View>
        <Text style={styles.logoText}>Pamoja</Text>
      </View>
      <View style={styles.headerActions}>
        {user ? (
          <TouchableOpacity
            style={styles.iconButton}
            onPress={() => router.push("/(service)/notifications" as never)}
            accessibilityRole="button"
            accessibilityLabel={unreadCount > 0 ? "Notifications, " + unreadCount + " unread" : "Notifications"}
            accessibilityHint="Opens your Pamoja notification inbox"
            hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
            activeOpacity={0.75}
          >
            <MaterialIcons name="notifications-none" size={22} color={homeDesign.textDark} />
            {unreadCount > 0 ? (
              <View style={styles.notificationBadge}>
                <Text style={styles.notificationBadgeText}>{unreadCount > 99 ? "99+" : String(unreadCount)}</Text>
              </View>
            ) : null}
          </TouchableOpacity>
        ) : null}
        <TouchableOpacity
          style={styles.iconButton}
          onPress={() => router.push((user ? "/(workspace)/account" : "/login") as never)}
          accessibilityRole="button"
          accessibilityLabel={user ? "Open Account" : "Sign in"}
          accessibilityHint={user ? "Opens your Account workspace" : "Opens the Pamoja sign-in page"}
          hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
          activeOpacity={0.75}
        >
          <MaterialIcons name="person-outline" size={22} color={homeDesign.textDark} />
        </TouchableOpacity>
      </View>
    </View>
  );
};

export default HomeHeader;
