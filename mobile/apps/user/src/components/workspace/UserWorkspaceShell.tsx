import React, { useMemo, useState } from "react";
import {
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
  useWindowDimensions,
} from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { Slot, usePathname, useRouter } from "expo-router";
import { SafeAreaView, useSafeAreaInsets } from "react-native-safe-area-context";
import { useAuth } from "../../auth/AuthProvider";
import { WorkspaceHeaderBand } from "./WorkspaceHeaderBand";

type WorkspaceItem = {
  label: string;
  href: string;
  icon: React.ComponentProps<typeof Ionicons>["name"];
};

const SERVICE_ITEMS: WorkspaceItem[] = [
  { label: "Home", href: "/(workspace)", icon: "home-outline" },
  { label: "Events", href: "/(workspace)/events", icon: "ticket-outline" },
  { label: "Wallet", href: "/(workspace)/wallet", icon: "wallet-outline" },
  { label: "Rides", href: "/(workspace)/rides", icon: "car-outline" },
  { label: "Stays", href: "/(workspace)/stays", icon: "bed-outline" },
  { label: "Tourism", href: "/(workspace)/tourism", icon: "compass-outline" },
];

const PARTNER_ITEM: WorkspaceItem = {
  label: "Become a Partner",
  href: "/(workspace)/partner",
  icon: "briefcase-outline",
};

const ACCOUNT_ITEMS: WorkspaceItem[] = [
  { label: "Public Profile", href: "/(workspace)/public-profile", icon: "id-card-outline" },
  { label: "Account", href: "/(workspace)/account", icon: "person-circle-outline" },
  { label: "Edit Profile", href: "/(workspace)/edit-profile", icon: "create-outline" },
  { label: "Settings", href: "/(workspace)/settings", icon: "settings-outline" },
];

function routeMatches(pathname: string, href: string): boolean {
  const route = href.replace("/(workspace)", "") || "/";
  if (route === "/") return pathname === "/" || pathname.endsWith("/(workspace)");
  return pathname === route || pathname.startsWith(route + "/");
}

function MenuRow({
  item,
  active,
  onPress,
}: {
  item: WorkspaceItem;
  active: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={item.label}
      accessibilityState={{ selected: active }}
      onPress={onPress}
      style={({ pressed }) => [
        styles.menuRow,
        active ? styles.menuRowActive : null,
        pressed ? styles.menuRowPressed : null,
      ]}
    >
      <Ionicons
        name={item.icon}
        size={19}
        color={active ? "#FFFFFF" : "#647168"}
      />
      <Text style={[styles.menuLabel, active ? styles.menuLabelActive : null]}>
        {item.label}
      </Text>
      {active ? <View style={styles.activeMark} /> : null}
    </Pressable>
  );
}

function NavigationPanel({
  pathname,
  onSelect,
  onBack,
  onClose,
}: {
  pathname: string;
  onSelect: (href: string) => void;
  onBack: () => void;
  onClose?: () => void;
}) {
  const renderItems = (items: WorkspaceItem[]) =>
    items.map((item) => (
      <MenuRow
        key={item.href}
        item={item}
        active={routeMatches(pathname, item.href)}
        onPress={() => onSelect(item.href)}
      />
    ));

  return (
    <View style={styles.navigationPanel}>
      <View style={styles.brandRow}>
        <View style={styles.brandMark}>
          <Text style={styles.brandMarkText}>P</Text>
        </View>
        <View style={styles.brandCopy}>
          <Text style={styles.brandName}>Pamoja</Text>
          <Text style={styles.brandCaption}>Your account workspace</Text>
        </View>
        {onClose ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Close navigation"
            onPress={onClose}
            hitSlop={10}
            style={styles.closeButton}
          >
            <Ionicons name="close" size={21} color="#536157" />
          </Pressable>
        ) : null}
      </View>

      <ScrollView
        style={styles.navScroll}
        contentContainerStyle={styles.navScrollContent}
        showsVerticalScrollIndicator={false}
      >
        <Text style={styles.groupLabel}>YOUR PAMOJA</Text>
        {renderItems(SERVICE_ITEMS)}
        {renderItems([PARTNER_ITEM])}

        <View style={styles.groupDivider} />
        <Text style={styles.groupLabel}>ACCOUNT</Text>
        {renderItems(ACCOUNT_ITEMS)}
      </ScrollView>

      <Pressable
        accessibilityRole="button"
        accessibilityLabel="Return to the regular app home"
        onPress={onBack}
        style={styles.backToApp}
      >
        <Ionicons name="arrow-back-outline" size={17} color="#496254" />
        <Text style={styles.backToAppText}>Return to app Home</Text>
      </Pressable>
      <Text style={styles.previewCaption}>Pamoja account workspace</Text>
    </View>
  );
}

export function UserWorkspaceShell() {
  const router = useRouter();
  const pathname = usePathname();
  const { width } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const { user } = useAuth();
  const avatarInitial = (user?.display_name || user?.username || "P").trim().charAt(0).toUpperCase() || "P";
  const isHomeRoute = routeMatches(pathname, "/(workspace)");
  const wideLayout = width >= 820;

  const activeLabel = useMemo(() => {
    const allItems = [...SERVICE_ITEMS, PARTNER_ITEM, ...ACCOUNT_ITEMS];
    return allItems.find((item) => routeMatches(pathname, item.href))?.label ?? "Home";
  }, [pathname]);

  const navigate = (href: string) => {
    setDrawerOpen(false);
    router.replace(href as never);
  };

  const returnToApp = () => {
    setDrawerOpen(false);
    router.replace("/(tabs)" as never);
  };

  return (
    <View style={[styles.shell, !wideLayout ? styles.mobileShell : null]}>
      {wideLayout ? (
        <SafeAreaView style={styles.desktopSidebar} edges={["top", "left", "bottom"]}>
          <NavigationPanel
            pathname={pathname}
            onSelect={navigate}
            onBack={returnToApp}
          />
        </SafeAreaView>
      ) : isHomeRoute ? (
        <WorkspaceHeaderBand
          topInset={insets.top}
          title={activeLabel}
          tabLabel="Trips"
          avatarInitial={avatarInitial}
          onOpenMenu={() => setDrawerOpen(true)}
          onOpenAccount={() => navigate("/(workspace)/account")}
        />
      ) : (
        <View style={[styles.mobileToolbar, { paddingTop: insets.top + 10 }]}>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Open workspace navigation"
            accessibilityHint="Opens Home, Events, Wallet, Rides, Stays, Tourism, Partner and account links"
            onPress={() => setDrawerOpen(true)}
            style={styles.mobileMenuButton}
          >
            <Ionicons name="menu-outline" size={24} color="#123D27" />
          </Pressable>
          <View style={styles.mobileToolbarCopy}>
            <Text style={styles.mobileBrand}>Pamoja</Text>
            <Text style={styles.mobileActive}>{activeLabel}</Text>
          </View>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Return to regular app Home"
            onPress={returnToApp}
            style={styles.mobileBackButton}
          >
            <Ionicons name="home-outline" size={19} color="#496254" />
          </Pressable>
        </View>
      )}

      <View style={styles.contentPane}>
        <Slot />
      </View>

      {!wideLayout && drawerOpen ? (
        <View style={styles.drawerLayer}>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Close navigation menu"
            onPress={() => setDrawerOpen(false)}
            style={styles.drawerScrim}
          />
          <SafeAreaView
            style={styles.drawerSidebar}
            edges={["top", "left", "bottom"]}
          >
            <NavigationPanel
              pathname={pathname}
              onSelect={navigate}
              onBack={returnToApp}
              onClose={() => setDrawerOpen(false)}
            />
          </SafeAreaView>
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  shell: {
    flex: 1,
    flexDirection: "row",
    backgroundColor: "#F5F6F2",
  },
  mobileShell: { flexDirection: "column" },
  desktopSidebar: {
    width: 252,
    flexShrink: 0,
    backgroundColor: "#FFFFFF",
    borderRightWidth: 1,
    borderRightColor: "#E5EAE5",
  },
  navigationPanel: {
    flex: 1,
    paddingHorizontal: 14,
    paddingTop: 16,
    paddingBottom: 10,
    backgroundColor: "#FFFFFF",
  },
  brandRow: {
    minHeight: 62,
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    paddingHorizontal: 5,
    marginBottom: 20,
  },
  brandMark: {
    width: 38,
    height: 38,
    borderRadius: 12,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "#0B4A2A",
  },
  brandMarkText: {
    color: "#F6C947",
    fontSize: 22,
    fontWeight: "900",
  },
  brandCopy: { flex: 1, gap: 1 },
  brandName: { color: "#173D28", fontSize: 18, fontWeight: "900" },
  brandCaption: { color: "#7A857D", fontSize: 10, fontWeight: "600" },
  closeButton: {
    width: 36,
    height: 36,
    borderRadius: 18,
    alignItems: "center",
    justifyContent: "center",
  },
  navScroll: { flex: 1 },
  navScrollContent: { paddingBottom: 16, gap: 4 },
  groupLabel: {
    color: "#8A948D",
    fontSize: 9,
    fontWeight: "900",
    letterSpacing: 1.1,
    marginTop: 8,
    marginBottom: 8,
    paddingHorizontal: 10,
  },
  menuRow: {
    minHeight: 47,
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    paddingHorizontal: 12,
    borderRadius: 11,
    backgroundColor: "transparent",
  },
  menuRowActive: { backgroundColor: "#0E5B36" },
  menuRowPressed: { opacity: 0.78 },
  menuLabel: {
    color: "#4E5B52",
    fontSize: 13,
    fontWeight: "600",
    flex: 1,
  },
  menuLabelActive: { color: "#FFFFFF", fontWeight: "900" },
  activeMark: {
    width: 6,
    height: 6,
    borderRadius: 3,
    backgroundColor: "#F6C947",
  },
  groupDivider: {
    height: 1,
    backgroundColor: "#E8ECE8",
    marginHorizontal: 8,
    marginVertical: 13,
  },
  backToApp: {
    minHeight: 44,
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    paddingHorizontal: 10,
    borderTopWidth: 1,
    borderTopColor: "#E8ECE8",
    marginTop: 8,
  },
  backToAppText: { color: "#496254", fontSize: 11, fontWeight: "800" },
  previewCaption: {
    color: "#9AA39C",
    fontSize: 9,
    paddingHorizontal: 10,
    paddingTop: 2,
  },
  contentPane: {
    flex: 1,
    minWidth: 0,
    minHeight: 0,
    backgroundColor: "#F5F6F2",
  },
  mobileToolbar: {
    zIndex: 2,
    minHeight: 62,
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    paddingHorizontal: 14,
    backgroundColor: "#FFFFFF",
    borderBottomWidth: 1,
    borderBottomColor: "#E5EAE5",
  },
  mobileMenuButton: {
    width: 42,
    height: 42,
    borderRadius: 12,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "#EEF5EF",
  },
  mobileToolbarCopy: { flex: 1, gap: 1 },
  mobileBrand: { color: "#6E7C72", fontSize: 10, fontWeight: "700" },
  mobileActive: { color: "#173D28", fontSize: 14, fontWeight: "900" },
  mobileBackButton: {
    width: 38,
    height: 38,
    borderRadius: 19,
    alignItems: "center",
    justifyContent: "center",
  },
  drawerLayer: {
    ...StyleSheet.absoluteFill,
    zIndex: 20,
    flexDirection: "row",
  },
  drawerScrim: {
    ...StyleSheet.absoluteFill,
    backgroundColor: "rgba(12, 28, 18, 0.42)",
  },
  drawerSidebar: {
    width: 286,
    maxWidth: "86%",
    height: "100%",
    backgroundColor: "#FFFFFF",
    borderRightWidth: 1,
    borderRightColor: "#DFE7E0",
    elevation: 20,
    shadowColor: "#102C1B",
    shadowOffset: { width: 5, height: 0 },
    shadowOpacity: 0.2,
    shadowRadius: 18,
  },
});
