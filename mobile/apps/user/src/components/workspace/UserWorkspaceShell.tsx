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
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { getEffectiveTopInset, SafeAreaFrame } from "@afcon360/mobile-ui";
import { useAuth } from "../../auth/AuthProvider";
import { WorkspaceHeaderBand } from "./WorkspaceHeaderBand";
import { WorkspaceTypographyProvider } from "./WorkspaceTypography";
import { PamojaTabBar } from "../home/PamojaTabBar";

export const WorkspaceDrawerContext = React.createContext<{
  openDrawer: () => void;
  showMenu: boolean;
}>({
  openDrawer: () => {},
  showMenu: false,
});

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

const WORKSPACE_PRIMARY_NAV_STATE = {
  index: 1,
  routes: [
    { key: "workspace-home", name: "index" },
    { key: "workspace-dashboard", name: "dashboard" },
    { key: "workspace-explore", name: "explore" },
    { key: "workspace-wallet", name: "wallet" },
    { key: "workspace-account", name: "account" },
  ],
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
        color={active ? "#FFFFFF" : "rgba(255, 255, 255, 0.76)"}
      />
      <Text style={[styles.menuLabel, active ? styles.menuLabelActive : null]}>
        {item.label}
      </Text>
    </Pressable>
  );
}

function NavigationPanel({
  pathname,
  displayName,
  avatarInitial,
  signingOut,
  onSelect,
  onBack,
  onSignOut,
  onClose,
}: {
  pathname: string;
  displayName: string;
  avatarInitial: string;
  signingOut: boolean;
  onSelect: (href: string) => void;
  onBack: () => void;
  onSignOut: () => void;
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
          <Text style={styles.brandMarkText}>{avatarInitial}</Text>
        </View>
        <View style={styles.brandCopy}>
          <Text numberOfLines={1} style={styles.brandName}>
            {displayName ? `Hello, ${displayName}` : "Hello"}
          </Text>
          <Text style={styles.brandCaption}>Pamoja Workspace</Text>
        </View>
        {onClose ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Close navigation"
            onPress={onClose}
            hitSlop={10}
            style={styles.closeButton}
          >
            <Ionicons name="close" size={20} color="rgba(255, 255, 255, 0.78)" />
          </Pressable>
        ) : null}
      </View>

      <ScrollView
        style={styles.navScroll}
        contentContainerStyle={styles.navScrollContent}
        showsVerticalScrollIndicator={false}
      >
        {renderItems(SERVICE_ITEMS)}
        {renderItems([PARTNER_ITEM])}

        <View style={styles.groupDivider} />
        <Text style={styles.groupLabel}>Account</Text>
        {renderItems(ACCOUNT_ITEMS)}

        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Sign out"
          onPress={onSignOut}
          disabled={signingOut}
          style={({ pressed }) => [
            styles.signOutRow,
            pressed ? styles.menuRowPressed : null,
            signingOut ? styles.signOutDisabled : null,
          ]}
        >
          <Ionicons name="log-out-outline" size={19} color="#E07A5F" />
          <Text style={styles.signOutLabel}>
            {signingOut ? "Signing out…" : "Sign out"}
          </Text>
        </Pressable>
      </ScrollView>

      <Pressable
        accessibilityRole="button"
        accessibilityLabel="Return to the regular app home"
        onPress={onBack}
        style={styles.backToApp}
      >
        <Ionicons name="arrow-back-outline" size={16} color="rgba(255, 255, 255, 0.62)" />
        <Text style={styles.backToAppText}>Return to app Home</Text>
      </Pressable>
    </View>
  );
}

export function UserWorkspaceShell() {
  const router = useRouter();
  const pathname = usePathname();
  const { width } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const topInset = getEffectiveTopInset(insets.top);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const { user, logout } = useAuth();
  const displayName = (user?.display_name?.trim() || user?.username || "").trim();
  const avatarInitial = (displayName || "P").charAt(0).toUpperCase() || "P";
  const wideLayout = width >= 820;
  const drawerContextValue = useMemo(
    () => ({
      openDrawer: () => setDrawerOpen(true),
      showMenu: !wideLayout,
    }),
    [wideLayout]
  );

  const activeLabel = useMemo(() => {
    const allItems = [...SERVICE_ITEMS, PARTNER_ITEM, ...ACCOUNT_ITEMS];
    return allItems.find((item) => routeMatches(pathname, item.href))?.label ?? "Home";
  }, [pathname]);
  const isWorkspaceHome = activeLabel === "Home";

  const navigate = (href: string) => {
    setDrawerOpen(false);
    router.replace(href as never);
  };

  const returnToApp = () => {
    setDrawerOpen(false);
    router.replace("/(tabs)" as never);
  };

  const handleSignOut = async () => {
    if (signingOut) return;
    setSigningOut(true);
    try {
      await logout();
    } finally {
      setSigningOut(false);
      setDrawerOpen(false);
    }
  };

  return (
    <WorkspaceTypographyProvider>
      <WorkspaceDrawerContext.Provider value={drawerContextValue}>
      <View style={[styles.shell, !wideLayout ? styles.mobileShell : null]}>
      {wideLayout ? (
        <SafeAreaFrame style={styles.desktopSidebar} edges={["top", "left", "bottom"]}>
          <NavigationPanel
            pathname={pathname}
            displayName={displayName}
            avatarInitial={avatarInitial}
            signingOut={signingOut}
            onSelect={navigate}
            onBack={returnToApp}
            onSignOut={() => void handleSignOut()}
          />
        </SafeAreaFrame>
      ) : !isWorkspaceHome ? (
        <WorkspaceHeaderBand
          topInset={topInset}
          title={activeLabel === "Home" ? "Pamoja" : activeLabel}
          tabLabel={activeLabel === "Home" ? "Trips" : activeLabel}
          avatarInitial={avatarInitial}
          seamless={activeLabel === "Home"}
          onOpenMenu={() => setDrawerOpen(true)}
          onOpenNotifications={() => router.push("/(service)/notifications" as never)}
          onOpenAccount={() => navigate("/(workspace)/account")}
        />
      ) : null}

      <View style={styles.contentPane}>
        {wideLayout && !isWorkspaceHome ? (
          <WorkspaceHeaderBand
            topInset={insets.top}
            title={activeLabel === "Home" ? "Pamoja" : activeLabel}
            tabLabel={activeLabel === "Home" ? "Trips" : activeLabel}
            avatarInitial={avatarInitial}
            showMenu={false}
            seamless={activeLabel === "Home"}
            onOpenNotifications={() => router.push("/(service)/notifications" as never)}
            onOpenAccount={() => navigate("/(workspace)/account")}
          />
        ) : null}
        <Slot />
      </View>

      {!wideLayout ? (
        <PamojaTabBar state={WORKSPACE_PRIMARY_NAV_STATE} navigateOnReselect />
      ) : null}

      {!wideLayout && drawerOpen ? (
        <View style={styles.drawerLayer}>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Close navigation menu"
            onPress={() => setDrawerOpen(false)}
            style={styles.drawerScrim}
          />
          <SafeAreaFrame
            style={styles.drawerSidebar}
            edges={["top", "left", "bottom"]}
          >
            <NavigationPanel
              pathname={pathname}
              displayName={displayName}
              avatarInitial={avatarInitial}
              signingOut={signingOut}
              onSelect={navigate}
              onBack={returnToApp}
              onSignOut={() => void handleSignOut()}
              onClose={() => setDrawerOpen(false)}
            />
          </SafeAreaView>
        </View>
      ) : null}
      </View>
      </WorkspaceDrawerContext.Provider>
    </WorkspaceTypographyProvider>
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
    width: 268,
    flexShrink: 0,
    backgroundColor: "#103221",
    borderRightWidth: 1,
    borderRightColor: "rgba(255, 255, 255, 0.08)",
  },
  navigationPanel: {
    flex: 1,
    paddingHorizontal: 14,
    paddingTop: 18,
    paddingBottom: 12,
    backgroundColor: "#103221",
  },
  brandRow: {
    minHeight: 58,
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    paddingHorizontal: 6,
    paddingBottom: 16,
    marginBottom: 12,
    borderBottomWidth: 1,
    borderBottomColor: "rgba(255, 255, 255, 0.10)",
  },
  brandMark: {
    width: 42,
    height: 42,
    borderRadius: 21,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "#F2B21A",
  },
  brandMarkText: {
    color: "#0B3A27",
    fontSize: 16,
    fontWeight: "800",
  },
  brandCopy: { flex: 1, minWidth: 0, gap: 2 },
  brandName: { color: "#FFFFFF", fontSize: 16, fontWeight: "700" },
  brandCaption: { color: "rgba(255, 255, 255, 0.60)", fontSize: 12, fontWeight: "400" },
  closeButton: {
    width: 36,
    height: 36,
    borderRadius: 18,
    alignItems: "center",
    justifyContent: "center",
  },
  navScroll: { flex: 1 },
  navScrollContent: { paddingBottom: 16, gap: 2 },
  groupLabel: {
    color: "rgba(255, 255, 255, 0.50)",
    fontSize: 12,
    fontWeight: "500",
    marginBottom: 6,
    paddingHorizontal: 14,
  },
  menuRow: {
    minHeight: 44,
    flexDirection: "row",
    alignItems: "center",
    gap: 14,
    paddingHorizontal: 14,
    borderRadius: 12,
    backgroundColor: "transparent",
  },
  menuRowActive: { backgroundColor: "rgba(255, 255, 255, 0.13)" },
  menuRowPressed: { backgroundColor: "rgba(255, 255, 255, 0.08)" },
  menuLabel: {
    color: "rgba(255, 255, 255, 0.84)",
    fontSize: 14,
    fontWeight: "400",
    flex: 1,
  },
  menuLabelActive: { color: "#FFFFFF", fontWeight: "600" },
  signOutRow: {
    minHeight: 44,
    flexDirection: "row",
    alignItems: "center",
    gap: 14,
    paddingHorizontal: 14,
    marginTop: 4,
    borderRadius: 12,
  },
  signOutDisabled: { opacity: 0.6 },
  signOutLabel: {
    color: "#E07A5F",
    fontSize: 14,
    fontWeight: "500",
    flex: 1,
  },
  groupDivider: {
    height: 1,
    backgroundColor: "rgba(255, 255, 255, 0.10)",
    marginHorizontal: 8,
    marginVertical: 14,
  },
  backToApp: {
    minHeight: 40,
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    paddingHorizontal: 14,
    borderTopWidth: 1,
    borderTopColor: "rgba(255, 255, 255, 0.10)",
    paddingTop: 10,
    marginTop: 6,
  },
  backToAppText: { color: "rgba(255, 255, 255, 0.62)", fontSize: 12.5, fontWeight: "500" },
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
    backgroundColor: "rgba(6, 20, 13, 0.55)",
  },
  drawerSidebar: {
    width: 290,
    maxWidth: "84%",
    height: "100%",
    backgroundColor: "#103221",
    elevation: 20,
    shadowColor: "#04100A",
    shadowOffset: { width: 8, height: 0 },
    shadowOpacity: 0.42,
    shadowRadius: 24,
  },
});
