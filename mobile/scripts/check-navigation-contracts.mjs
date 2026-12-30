import fs from "node:fs";
import path from "node:path";

const root = path.resolve(import.meta.dirname, "..");

// Every external website handoff and intentional native deep link must be reviewed and visibly labelled.
const approved = [
  ["apps/user/app/(tabs)/account.tsx", "WebBrowser.openBrowserAsync(PRIVACY_URL)", "Privacy notice"],
  ["apps/user/app/(tabs)/account.tsx", "WebBrowser.openBrowserAsync(DOWNLOAD_URL)", "OPENS ON PAMOJA WEBSITE"],
  ["apps/user/src/components/workspace/AccountManagementScreen.tsx", "WebBrowser.openBrowserAsync(handoffUrl)", "Opens on Pamoja website"],
  ["apps/user/app/(service)/verification.tsx", "WebBrowser.openBrowserAsync(handoffUrl)", "Open secure verification centre"],
  ["apps/driver/app/login.tsx", 'WebBrowser.openBrowserAsync(SITE + "/transport/become-driver")', "Continue driver registration on website"],
  ["apps/user/src/auth/SignInScreen.tsx", "WebBrowser.openBrowserAsync(SITE)", "Back to AFCON360 website home"],
  ["apps/driver/app/login.tsx", "WebBrowser.openBrowserAsync(SITE)", "Back to AFCON360 website home"],
  ["apps/driver/app/(tabs)/account.tsx", 'WebBrowser.openBrowserAsync("https://www.pamoja.space/apps/privacy")', "Privacy notice"],
  ["apps/user/src/components/wallet/WalletScreen.tsx", "Linking.openURL(checkout.toString())", "Starting secure checkout…"],
  ["apps/user/src/components/wallet/WalletScreen.tsx", "Linking.openURL(checkout.toString())", "Open Flutterwave checkout"],
  ["apps/user/src/components/wallet/WalletBalance.tsx", "WebBrowser.openBrowserAsync(handoffUrl)", "Create your wallet on the Pamoja website"],
  ["apps/user/app/(service)/settings.tsx", "Linking.openURL(officialDownloadsUrl)", "Open official downloads"],
  ["apps/user/app/(service)/settings.tsx", "WebBrowser.openBrowserAsync(officialDownloadsUrl)", "Open official downloads"],
  ["apps/user/app/(tabs)/explore.tsx", 'WebBrowser.openBrowserAsync(SITE + "/tourism")', "Explore tourism on website"],
  // Not a website handoff: the dialler. The rider's trip record exposes the
  // assigned driver's number exactly as /transport/rides/<reference> does, and
  // handing it to the platform dialler keeps the call off the app's network.
  ["apps/user/app/(service)/ride-status/[reference].tsx", 'Linking.openURL("tel:" + trip.driverPhone)', "Call your driver"],
  ["apps/user/src/components/workspace/AccountWebsiteHandoff.tsx", "WebBrowser.openBrowserAsync(handoffUrl)", "Open on Pamoja website"],
  ["apps/user/app/server-settings.tsx", "Linking.openURL(deepLink)", "Save & Connect to Metro"],
  ["apps/user/app/connection.tsx", "Linking.openURL(deepLink)", "Save & Connect to Metro"],
];

// Check navigation where it is actually implemented.
// HomeServiceGrid owns the service destinations and their common router handler.
// WalletCard owns wallet navigation.
// Explore owns its native service links.
const nativeInternalRoutes = [
  // Explore screen native routes
  ["apps/user/app/(tabs)/explore.tsx", 'router.push("/(service)/events" as never)'],
  ["apps/user/app/(tabs)/explore.tsx", 'router.push("/(service)/stays" as never)'],
  ["apps/user/app/(tabs)/explore.tsx", 'router.push("/(service)/ride" as never)'],

  // Home service grid destinations
  ["apps/user/src/components/home/HomeServiceGrid.tsx", "destination: '/(service)/ride'"],
  ["apps/user/src/components/home/HomeServiceGrid.tsx", "destination: '/(service)/stays'"],
  ["apps/user/src/components/home/HomeServiceGrid.tsx", "destination: '/(service)/events'"],
  ["apps/user/src/components/home/HomeServiceGrid.tsx", "destination: '/(service)/adventure'"],
  ["apps/user/src/components/home/HomeServiceGrid.tsx", "router.push(service.destination as any)"],

  // Home wallet navigation
  ["apps/user/src/components/home/WalletCard.tsx", "router.push('/(tabs)/wallet' as any)"],

  // Account-only service routes stay behind a session — per route, never for
  // the whole group.
  ["apps/user/app/(tabs)/dashboard.tsx", 'return <Redirect href="/(workspace)" />;'],
  ["apps/user/app/(tabs)/activity.tsx", 'return <Redirect href="/(workspace)/rides" />;'],
  ["apps/user/src/components/workspace/AccountManagementScreen.tsx", 'router.push("/(service)/delete-account" as never)'],
  ["apps/user/src/auth/SignInScreen.tsx", 'router.push("/server-settings" as never)'],
  ["apps/user/app/server-settings.tsx", "export default function ServerSettingsScreen()"],
  ["apps/user/app/(service)/_layout.tsx", "<Stack screenOptions={{ headerShown: false }}>"],
  ["apps/user/app/(service)/_layout.tsx", '<Stack.Protected guard={Boolean(user)} redirectTo="/login">'],
  ["apps/user/app/(service)/_layout.tsx", '<Stack.Screen name="settings" />'],
  ["apps/user/app/(service)/_layout.tsx", '<Stack.Screen name="notifications" />'],
  ["apps/user/app/(service)/_layout.tsx", '<Stack.Screen name="delete-account" />'],
  ["apps/user/app/(service)/_layout.tsx", '<Stack.Screen name="ride-status/[reference]" />'],
  ["apps/user/app/(service)/notifications.tsx", "export default function NotificationsScreen()"],
  ["apps/user/src/components/home/HomeHeader.tsx", 'router.push("/(service)/notifications" as never)'],
  ["apps/user/app/(service)/events.tsx", 'export default function Events({ dashboardMode = false }'],
  ["apps/user/app/(service)/events.tsx", '{dashboardMode ? ticketHistoryPanel : null}'],
  ["apps/user/app/(service)/stays.tsx", 'export default function Stays({ dashboardMode = false }'],
  ["apps/user/src/components/ride/RideScreen.tsx", "export function RideScreen()"],
  ["apps/user/app/(service)/ride-status/[reference].tsx", "export default function RideStatusScreen()"],
  ["apps/user/app/(service)/delete-account.tsx", "export default function DeleteAccountScreen()"],
  ["apps/user/app/(service)/adventure.tsx", "export default function Adventure()"],

  // Account workspace mirrors the website's left navigation while reusing
  // the existing native service screens in the right content pane.
  ["apps/user/src/components/workspace/AccountManagementScreen.tsx", 'router.push("/(service)/verification" as never)'],
  ["apps/user/app/(service)/_layout.tsx", '<Stack.Screen name="verification" />'],
  ["apps/user/app/(service)/verification.tsx", 'createWebsiteHandoffUrl("/kyc/")'],
  ["apps/user/src/components/workspace/UserWorkspaceShell.tsx", '<Slot />'],
  ["apps/user/src/components/workspace/UserWorkspaceShell.tsx", '<PamojaTabBar state={WORKSPACE_PRIMARY_NAV_STATE} navigateOnReselect />'],
  ["apps/user/src/components/workspace/UserWorkspaceShell.tsx", 'href: "/(workspace)"'],
  ["apps/user/src/components/workspace/UserWorkspaceShell.tsx", 'href: "/(workspace)/events"'],
  ["apps/user/src/components/workspace/UserWorkspaceShell.tsx", 'href: "/(workspace)/wallet"'],
  ["apps/user/src/components/workspace/UserWorkspaceShell.tsx", 'href: "/(workspace)/rides"'],
  ["apps/user/src/components/workspace/UserWorkspaceShell.tsx", 'href: "/(workspace)/stays"'],
  ["apps/user/src/components/workspace/UserWorkspaceShell.tsx", 'href: "/(workspace)/tourism"'],
  ["apps/user/src/components/workspace/UserWorkspaceShell.tsx", 'href: "/(workspace)/partner"'],
  ["apps/user/src/components/workspace/UserWorkspaceShell.tsx", 'href: "/(workspace)/public-profile"'],
  ["apps/user/src/components/workspace/UserWorkspaceShell.tsx", 'href: "/(workspace)/account"'],
  ["apps/user/src/components/workspace/UserWorkspaceShell.tsx", 'href: "/(workspace)/edit-profile"'],
  ["apps/user/src/components/workspace/UserWorkspaceShell.tsx", 'href: "/(workspace)/settings"'],
  ["apps/user/app/(workspace)/_layout.tsx", 'if (!user) return <Redirect href="/(tabs)" />;'],
  ["apps/user/app/(workspace)/index.tsx", 'import { WorkspaceHomeView } from "../../src/components/workspace/WorkspaceHomeView";'],
  ["apps/user/app/(workspace)/index.tsx", "return <WorkspaceHomeView />;"],
  ["apps/user/src/components/workspace/WorkspaceHomeView.tsx", "userOfflineRepository.readHomeDomain<"], 
  ["apps/user/src/components/workspace/WorkspaceHomeView.tsx", "dashboardClient.getNextUp()"],
  ["apps/user/src/components/workspace/WorkspaceHomeView.tsx", 'router.push("/(workspace)/activity" as never)'],
  ["apps/user/src/components/workspace/WorkspaceHomeView.tsx", "loadImages={adventureImagesReady}"],
  ["apps/user/app/(workspace)/activity.tsx", "<WorkspaceActivityView />"],
  ["apps/user/src/components/workspace/WorkspaceActivityView.tsx", "dashboardClient.getFeed("],
  ["apps/user/src/components/workspace/WorkspaceActivityView.tsx", "readDashboardFeed"],
  ["apps/user/src/components/workspace/WorkspaceActivityView.tsx", "setHasMore"],
  ["apps/user/src/components/workspace/WorkspaceHomeView.tsx", '<WalletCard loading={initialLoading} fontFamily={fontsLoaded ? "DMSans" : undefined} />'],
  ["apps/user/src/components/workspace/WorkspaceHomeView.tsx", '"/api/mobile/v1/activity"'],
  ["apps/user/src/components/workspace/WorkspaceHomeView.tsx", "formatTripDateTime(occurredAt)"],
  ["apps/user/src/components/workspace/WorkspaceHomeView.tsx", "<AdventureFeed"],
  ["apps/user/src/components/home/AdventureFeed.tsx", "refreshDiscoverEvents"],
  ["apps/user/src/components/home/AdventureFeed.tsx", "refreshDiscoverStays"],
  ["apps/user/src/components/workspace/UserWorkspaceShell.tsx", 'tabLabel={activeLabel === "Home" ? "Trips" : activeLabel}'],
  ["apps/user/src/components/workspace/UserWorkspaceShell.tsx", "<WorkspaceTypographyProvider>"],
  ["apps/user/src/components/workspace/workspaceHeaderConfig.ts", "WORKSPACE_HEADER_IMAGE_URI"],
  ["apps/user/src/components/workspace/WorkspaceTypography.tsx", "useFonts({"],
  ["apps/user/src/components/workspace/WorkspaceLandscapeIllustration.tsx", 'from "react-native-svg"'],
  ["apps/user/src/components/workspace/WorkspaceHomeView.tsx", "<WorkspaceLandscapeIllustration />"],
  ["apps/user/app/(workspace)/events.tsx", 'return <EventsScreen dashboardMode />;'],
  ["apps/user/app/(workspace)/wallet.tsx", 'export { default } from "../(tabs)/wallet";'],
  ["apps/user/app/(workspace)/rides.tsx", 'import { RidesScreen } from "../../src/components/ride/RidesScreen";'],
  ["apps/user/app/(workspace)/rides.tsx", "export default RidesScreen;"],
  ["apps/user/app/(workspace)/stays.tsx", 'return <StaysScreen dashboardMode />;'],
  ["apps/user/app/(workspace)/account.tsx", "import { AccountManagementScreen } from \"../../src/components/workspace/AccountManagementScreen\";"],
  ["apps/user/app/(workspace)/account.tsx", "return <AccountManagementScreen />;"],
  ["apps/user/app/(workspace)/settings.tsx", 'websitePath="/settings-pane"'],
  ["apps/user/app/(workspace)/tourism.tsx", 'websitePath="/tourism"'],
  ["apps/user/app/(workspace)/partner.tsx", 'websitePath="/onboarding/choose"'],
  ["apps/user/app/(workspace)/public-profile.tsx", 'websitePath="/profile/me"'],
  ["apps/user/app/(workspace)/settings.tsx", 'websitePath="/settings-pane"'],
  ["apps/user/app/(workspace)/edit-profile.tsx", 'websitePath="/profile/edit"'],

  // Discovery/commitment boundary. The web serves these pages to anonymous
  // visitors and fences only the reader's own records, so each screen must
  // check for a session before requesting that reader's data, and must gate
  // the commit action rather than the page.
  ["apps/user/app/(service)/events.tsx", `if (!user?.public_id) {\n      setRegistrations([]);\n      setRegistrationsError(null);\n      setRegistrationsLoading(false);\n      setRegistrationsLive(false);\n      setRegistrationsOffline(false);\n      setRegistrationsHasMore(false);\n      setRegistrationsOwner(null);\n      setAccessPass(null);\n      setAccessPassLoading(false);\n      setVisibleTicket(null);\n      return;\n    }`],
  ["apps/user/app/(service)/events.tsx", `if (!user?.public_id) {
      router.push("/login" as never);
      return;
    }`],
  ["apps/user/src/components/ride/RideScreen.tsx", 'if (!user) { router.push("/login" as never); return; }'],
];

const nativeResetRoutes = [
  // Sign-in remains on the dedicated /login route; More is not an account surface.
  // follows the screen both must mount; recovery stays native inside the form.
  ["apps/user/app/login.tsx", "<SignInScreen />"],
  ["apps/user/src/auth/SignInForm.tsx", 'router.push("/forgot-password")'],
  ["apps/driver/app/login.tsx", 'router.push("/forgot-password")'],
  ["apps/user/app/forgot-password.tsx", "<PasswordResetFlow"],
  ["apps/driver/app/forgot-password.tsx", "<PasswordResetFlow"],
  ["packages/core/src/auth/mobile-auth-client.ts", "/api/mobile/v1/auth/password-reset/request"],
  ["packages/ui/src/auth.tsx", "export function PasswordResetFlow"],
];

const forbiddenUnprotectedRoutes = [
  "apps/user/app/ride.tsx",
  "apps/user/app/ride-status/[reference].tsx",
  "apps/user/app/delete-account.tsx",
];

for (const relative of forbiddenUnprotectedRoutes) {
  if (fs.existsSync(path.join(root, relative))) {
    throw new Error(
      `Authenticated User route must remain inside the guarded service stack: ${relative}`
    );
  }
}

// Transport, Stays, Events and Adventure are public pages on the web
// (transport.routes.home, accommodation.routes.guest_search,
// events.routes.list and tourism.routes.home carry no login_required). A
// group-wide redirect to /login reproduces none of that, so it must never
// return: the guard belongs on the account-only routes above.
const serviceLayoutSource = fs.readFileSync(
  path.join(root, "apps/user/app/(service)/_layout.tsx"),
  "utf8"
);

if (serviceLayoutSource.includes('if (!user) return <Redirect href="/login" />;')) {
  throw new Error(
    "The (service) group must not redirect every route to /login. " +
      "Guard the account-only routes with Stack.Protected and leave " +
      "Transport, Stays, Events and Adventure open, as the website does."
  );
}

const appSettingsIndex = serviceLayoutSource.indexOf('<Stack.Screen name="settings" />');
const protectedRoutesIndex = serviceLayoutSource.indexOf("<Stack.Protected");
const verificationIndex = serviceLayoutSource.indexOf('<Stack.Screen name="verification" />');
const notificationIndex = serviceLayoutSource.indexOf('<Stack.Screen name="notifications" />');
const deletionIndex = serviceLayoutSource.indexOf('<Stack.Screen name="delete-account" />');
if (
  appSettingsIndex < 0 ||
  protectedRoutesIndex < 0 ||
  appSettingsIndex > protectedRoutesIndex ||
  verificationIndex < protectedRoutesIndex ||
  notificationIndex < protectedRoutesIndex ||
  deletionIndex < protectedRoutesIndex
) {
  throw new Error(
    "App/device settings must remain available before sign-in, while verification, notifications and account deletion stay protected."
  );
}


// Root-level User routes are public entry points only. New authenticated pages
// must be placed in the guarded service Stack or the guarded tabs group.
const publicRootRouteFiles = new Set([
  "_layout.tsx",
  "index.tsx",
  "login.tsx",
  "register.tsx",
  "forgot-password.tsx",
  // Public preview-only route: users must be able to select the laptop API
  // before login when the installed preview APK initially targets loopback.
  "server-settings.tsx",
  // Hidden developer-only preview route, launched from More → Developer tools.
  "connection.tsx",
]);

const userRootRoutes = path.join(root, "apps/user/app");

for (const entry of fs.readdirSync(userRootRoutes, { withFileTypes: true })) {
  if (
    entry.isFile() &&
    [".tsx", ".ts", ".jsx", ".js"].some((extension) =>
      entry.name.endsWith(extension)
    ) &&
    !publicRootRouteFiles.has(entry.name)
  ) {
    throw new Error(
      `Unclassified User root route ${entry.name}; private routes belong in a guarded route group.`
    );
  }
}

// Verify that required native routes and password-recovery flows still exist.
for (const [relative, snippet] of [
  ...nativeInternalRoutes,
  ...nativeResetRoutes,
]) {
  const sourcePath = path.join(root, relative);

  if (!fs.existsSync(sourcePath)) {
    throw new Error(`Required navigation source file is missing: ${relative}`);
  }

  const source = fs.readFileSync(sourcePath, "utf8");

  if (!source.includes(snippet)) {
    throw new Error(
      `Required native route or password-recovery flow is missing or changed: ${relative}\nExpected: ${snippet}`
    );
  }
}

function walk(directory) {
  return fs.readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    if (
      entry.name === "node_modules" ||
      entry.name === ".expo" ||
      entry.name === "dist" ||
      entry.name === ".dist-check"
    ) {
      return [];
    }

    const full = path.join(directory, entry.name);

    if (entry.isDirectory()) {
      return walk(full);
    }

    return /\.tsx?$/.test(entry.name) ? [full] : [];
  });
}

// Build the approved count per source file.
// A file may deliberately contain more than one approved handoff.
const expected = new Map();

for (const [relative, snippet, visibleLabel] of approved) {
  const key = path.join(root, relative);

  expected.set(key, (expected.get(key) ?? 0) + 1);

  if (!fs.existsSync(key)) {
    throw new Error(`Approved external navigation source is missing: ${relative}`);
  }

  const source = fs.readFileSync(key, "utf8");

  if (!source.includes(snippet)) {
    throw new Error(
      `Approved external navigation changed or disappeared: ${relative}\nExpected: ${snippet}`
    );
  }

  if (visibleLabel && !source.includes(visibleLabel)) {
    throw new Error(
      `External browser handoff must be visibly labelled as a website action: ${relative}\nExpected: ${visibleLabel}`
    );
  }
}

// Reject any unapproved browser or external URL-opening calls.
const violations = [];
let actualTotal = 0;

for (const file of walk(path.join(root, "apps"))) {
  const source = fs.readFileSync(file, "utf8");

  const calls =
    source.match(/(?:WebBrowser\.openBrowserAsync|Linking\.openURL)\s*\(/g) ?? [];

  actualTotal += calls.length;

  const allowedCount = expected.get(file) ?? 0;

  if (calls.length !== allowedCount) {
    violations.push(
      `${path.relative(root, file)}: found ${calls.length} browser/URL-opening call(s), approved ${allowedCount}`
    );
  }

  if (source.includes("/apps/delete-account")) {
    violations.push(
      `${path.relative(root, file)}: account deletion must stay in the native app`
    );
  }
}

if (actualTotal !== approved.length) {
  violations.push(
    `Total browser/URL-opening calls: ${actualTotal}; approved ${approved.length}`
  );
}

if (violations.length) {
  console.error("Native navigation contract FAILED:");

  for (const violation of violations) {
    console.error(" - " + violation);
  }

  process.exit(1);
}


const homeSearchSource = fs.readFileSync(
  path.join(root, "apps/user/app/(tabs)/index.tsx"),
  "utf8"
);
const exploreSearchSource = fs.readFileSync(
  path.join(root, "apps/user/app/(tabs)/explore.tsx"),
  "utf8"
);

// Home's non-empty query must arrive on Explore as q, and Explore must
// consume it into the visible input and filter the real service directory.
if (!homeSearchSource.includes("params: { q: trimmed }")) {
  throw new Error(
    "Home search must send a non-empty trimmed query to Explore using the q parameter."
  );
}
if (
  !exploreSearchSource.includes("useLocalSearchParams") ||
  !exploreSearchSource.includes("params.q") ||
  !exploreSearchSource.includes("setSearchQuery(routeQuery)") ||
  !exploreSearchSource.includes("getMatchingServices(activeQuery)")
) {
  throw new Error(
    "Explore must read the q route parameter, show it in the search field, and filter the service directory."
  );
}
for (const service of [
  'id: "rides"',
  'id: "stays"',
  'id: "experiences"',
  'id: "events"',
]) {
  if (!exploreSearchSource.includes(service)) {
    throw new Error(
      "Explore search catalogue is missing an expected service: " + service
    );
  }
}

console.log(
  `Native navigation contract passed: ${approved.length} explicitly labelled website handoffs; password recovery and account deletion remain native.`
);

// Keep the mobile Activity and ride-rating UI aligned with the authenticated
// backend contracts. These checks are intentionally static: they prevent a
// client-only change from silently drifting away from the server payload/API.
const activityAliasSource = fs.readFileSync(
  path.join(root, "apps/user/app/(tabs)/activity.tsx"),
  "utf8"
);
const dashboardTabSource = fs.readFileSync(
  path.join(root, "apps/user/app/(tabs)/dashboard.tsx"),
  "utf8"
);
const tabsLayoutSource = fs.readFileSync(
  path.join(root, "apps/user/app/(tabs)/_layout.tsx"),
  "utf8"
);
const tabBarSource = fs.readFileSync(
  path.join(root, "apps/user/src/components/home/PamojaTabBar.tsx"),
  "utf8"
);
const ridesSource = fs.readFileSync(
  path.join(root, "apps/user/src/components/ride/RidesScreen.tsx"),
  "utf8"
);
const screenShellSource = fs.readFileSync(
  path.join(root, "apps/user/src/components/PamojaScreen.tsx"),
  "utf8"
);
const ratingSource = fs.readFileSync(
  path.join(root, "apps/user/src/components/ride/RideRating.tsx"),
  "utf8"
);
const primaryTabOrder = ["index", "dashboard", "explore", "wallet", "account"];
const declaredPrimaryTabs = [...tabsLayoutSource.matchAll(/<Tabs\.Screen name="([^"]+)" options={{ title: /g)].map((match) => match[1]);
if (JSON.stringify(declaredPrimaryTabs) !== JSON.stringify(primaryTabOrder)) {
  throw new Error("Visible User bottom tabs must be exactly Home, Dashboard, Explore, Wallet and Account, in that order.");
}
if (!tabsLayoutSource.includes('<Tabs.Screen name="activity" options={{ href: null }} />')) {
  throw new Error("Activity must not remain a visible standalone bottom tab.");
}
if (!tabBarSource.includes("navigateOnReselect")) {
  throw new Error("Dashboard must return to workspace Home when reselected from a workspace child page.");
}

const riderTransportContracts = [
  [ridesSource, "/api/mobile/v1/activity?limit=", "Dashboard Rides must request the authenticated rider feed with a bounded page size."],
  [ridesSource, "response.data.pagination?.next_cursor", "Dashboard Rides must consume the signed server pagination cursor."],
  [ridesSource, "response.data.pagination?.has_more", "Dashboard Rides must honor the server continuation flag."],
  [ridesSource, "encodeURIComponent(nextCursor)", "Dashboard Rides must URL-encode the opaque server cursor."],
  [ridesSource, "appendUniqueTrips", "Dashboard Rides must de-duplicate records when appending a server page."],
  [ridesSource, "Could not load more trips. Your existing trip history is still available.", "A failed next-page request must not be mislabeled as a failed refresh."],
  [ridesSource, 'label={failedRequest === "next-page" ? "Retry loading more" : "Try again"}', "A failed next-page request must offer a retry for that page."],
  [ridesSource, "<RefreshControl", "Dashboard Rides must support swipe-to-refresh."],
  [screenShellSource, "refreshControl={refreshControl ?? undefined}", "The shared Pamoja screen must forward an optional refresh control without changing other screens."],
  [ridesSource, 'tripCount === 0', "Dashboard Rides must use plain-language empty-state copy instead of displaying a zero count."],
  [ridesSource, 'activeSearch ? "No trips match your search" : "No trips yet"', "Dashboard Rides must distinguish an empty feed from an empty search in plain language."],
  [ridesSource, 'title="My Trips"', "Dashboard Rides must use the PWA My Trips destination title."],
  [ridesSource, '<SectionTitle>Upcoming</SectionTitle>', "Dashboard Rides must separate upcoming trips."],
  [ridesSource, '<SectionTitle>Past</SectionTitle>', "Dashboard Rides must separate past trips."],
  [ridesSource, 'placeholder="Search route, destination or booking reference"', "Dashboard Rides must support searching trip references and routes."],
  [ridesSource, 'label="Book a Ride"', "Dashboard Rides must link to the existing native booking flow."],
  [ridesSource, 'pathname: "/(service)/ride-status/[reference]"', "Dashboard Rides must open the existing ride detail/status route."],
  [ridesSource, 'kind: item.kind || "request"', "Dashboard Rides must preserve request-first versus booking-first resource routing."],
  [ridesSource, "NATIVE_ACTIVITY_FEED_LIMIT = 30", "Dashboard Rides must request a bounded Activity page and use server pagination for older history."],
  [ridesSource, "item.booking_reference || item.request_id", "Dashboard Rides must preserve the public reference when a request converts."],
  [ridesSource, "item.pickup_location", "Dashboard Rides must render the server-owned pickup."],
  [ridesSource, "item.dropoff_location", "Dashboard Rides must render the server-owned destination."],
  [ridesSource, "item.pickup_time", "Dashboard Rides must render the server-owned pickup time."],
  [ridesSource, "item.fare_estimate", "Dashboard Rides must render the server-owned fare estimate without calculating it client-side."],
  [ridesSource, "item.rated", "Dashboard Rides must preserve the persisted rated state from Activity."],
  [ridesSource, "StatusPill tone={statusTone(status)}", "Dashboard Rides must display the authoritative request or booking status."],
  [activityAliasSource, '<Redirect href="/(workspace)/rides" />', "Legacy Activity links must resolve to the canonical Dashboard Rides history."],
  [dashboardTabSource, '<Redirect href="/(workspace)" />', "The primary Dashboard tab must open the workspace."],
  [tabsLayoutSource, "<Tabs.Screen name=\"dashboard\" options={{ title: 'Dashboard' }} />", "Dashboard must be a visible primary tab."],
  [tabsLayoutSource, '<Tabs.Screen name="activity" options={{ href: null }} />', "Activity must remain hidden as a standalone tab."],
  [tabBarSource, "const LEFT_TABS = ['index', 'dashboard'];", "The left side of the Pamoja bar must be Home then Dashboard."],
  [tabBarSource, "dashboard: 'Dashboard'", "The primary nav must label the second item Dashboard."],
  [ratingSource, '"/api/mobile/v1/transport/rides/"', "Ride rating must call the authenticated mobile rating endpoint."],
  [ratingSource, "encodeURIComponent(bookingReference)", "Ride rating must encode the public booking reference."],
  [ratingSource, "felt_safe: feltSafe", "Ride rating must submit the required safety answer."],
  [ratingSource, "safety_concern_reported: concern", "Ride rating must submit the safety-concern choice."],
  [ratingSource, '"rating_already_submitted"', "Ride rating must handle the one-rating-per-trip conflict."]
];
for (const [source, expectedText, message] of riderTransportContracts) {
  if (!source.includes(expectedText)) throw new Error(message + " Missing: " + expectedText);
}
if (ridesSource.includes("the native API needs matching pagination before this can represent your complete trip history")) {
  throw new Error("Dashboard Rides must not describe server pagination as unavailable after it has been implemented.");
}
console.log(
  "Native rider transport contract passed: Dashboard → Rides owns trip/activity history and owner-authenticated ride-rating submission remains aligned."
);

const dashboardHomeSource = fs.readFileSync(
  path.join(root, "apps/user/src/components/workspace/WorkspaceHomeView.tsx"),
  "utf8"
);
const dashboardActivitySource = fs.readFileSync(
  path.join(root, "apps/user/src/components/workspace/WorkspaceActivityView.tsx"),
  "utf8"
);
const dashboardActivityRouteSource = fs.readFileSync(
  path.join(root, "apps/user/app/(workspace)/activity.tsx"),
  "utf8"
);
const dashboardDiscoverySource = fs.readFileSync(
  path.join(root, "apps/user/src/components/home/AdventureFeed.tsx"),
  "utf8"
);
const dashboardClientSource = fs.readFileSync(
  path.join(root, "apps/user/src/services/dashboard.ts"),
  "utf8"
);
const dashboardStaysSource = fs.readFileSync(
  path.join(root, "apps/user/app/(service)/stays.tsx"),
  "utf8"
);
const dashboardEventsSource = fs.readFileSync(
  path.join(root, "apps/user/app/(service)/events.tsx"),
  "utf8"
);
const dashboardOfflineSource = fs.readFileSync(
  path.join(root, "apps/user/src/offline/repositories.ts"),
  "utf8"
);

const dashboardContracts = [
  [dashboardHomeSource.includes("dashboardClient.getNextUp()"), "Home Next Up must use the backend commitment selector."],
  [dashboardHomeSource.includes('params: { booking_reference: item.booking_reference }') && dashboardHomeSource.includes('params: { registration_reference: item.registration_reference }'), "Home Activity preview must open selected Stay and Event details, not only domain overviews."],
  [dashboardHomeSource.includes('router.push("/(workspace)/activity" as never)'), "Home See all must open the full cursor-paginated Activity screen."],
  [dashboardHomeSource.includes("readHomeDomain<") && dashboardHomeSource.includes("saveHomeDomain("), "Dashboard must hydrate and refresh each domain from its account-scoped snapshot."],
  [dashboardHomeSource.includes('refreshDomain("rides", ownerId)') && dashboardHomeSource.includes('refreshDomain("stays", ownerId)') && dashboardHomeSource.includes('refreshDomain("events", ownerId)') && dashboardHomeSource.includes('refreshDomain("wallet", ownerId)'), "Rides, Stays, Events and Wallet must refresh independently."],
  [dashboardHomeSource.includes("domainErrors[domain]") && dashboardHomeSource.includes("retryDomain(domain)"), "Each failed Dashboard domain must expose its own retry action."],
  [dashboardActivityRouteSource.includes("<WorkspaceActivityView />"), "The Activity history route must render the dedicated paginated view."],
  [dashboardActivitySource.includes('"/api/mobile/v1/feed') === false && dashboardActivitySource.includes("dashboardClient.getFeed("), "Activity must use the typed backend Dashboard feed client, not hand-build API requests."],
  [dashboardActivitySource.includes('["all", "ongoing", "upcoming", "past"]') || ["all", "ongoing", "upcoming", "past"].every(value => dashboardActivitySource.includes('key: "' + value + '"')), "Activity must expose the backend lifecycle scopes."],
  [dashboardActivitySource.includes("nextCursor") && dashboardActivitySource.includes("setHasMore"), "Activity must follow the opaque keyset cursor and server has_more flag."],
  [dashboardActivitySource.includes("readDashboardFeed") && dashboardActivitySource.includes("saveDashboardFeed"), "Activity must show and persist its account-scoped cached first page."],
  [dashboardActivitySource.includes("activeOwnerRef.current !== ownerId"), "Activity must discard responses that belong to a previous account."],
  [dashboardActivitySource.includes('params: { booking_reference: item.reference }') && dashboardStaysSource.includes("accommodationClient.getBooking(reference)"), "Activity and Next Up Stay links must open their owner-scoped Accommodation booking detail."],
  [dashboardActivitySource.includes('params: { registration_reference: item.reference }') && dashboardEventsSource.includes("eventClient.getRegistration(reference)"), "Activity and Next Up Event links must open their owner-scoped Event registration detail."],
  [dashboardActivitySource.includes('router.push("/(workspace)/wallet" as never)') && dashboardHomeSource.includes('router.push("/(workspace)/wallet" as never)'), "Wallet Activity links must remain inside the canonical User workspace."],
  [!dashboardActivitySource.includes("qr_code") && !dashboardActivitySource.includes("access_pass") && dashboardActivitySource.includes("registration_reference: item.reference"), "Activity summaries do not cache entry QR/access-pass credentials; Event details load separately on selection."],
  [dashboardClientSource.includes('"/api/mobile/v1/dashboard/next-up"') && dashboardClientSource.includes("/api/mobile/v1/feed?"), "The typed Dashboard client must target the backend Next Up and unified feed endpoints."],
  [dashboardOfflineSource.includes("getOfflineAccountScope") && dashboardOfflineSource.includes("DASHBOARD_FEED_KEY") && dashboardOfflineSource.includes("DASHBOARD_NEXT_UP_KEY"), "Dashboard cache entries must reuse the existing environment-and-owner scoped offline store."],
  [dashboardDiscoverySource.includes("refreshDiscoverEvents") && dashboardDiscoverySource.includes("refreshDiscoverStays"), "Explore & Discover must use live Events and Accommodation catalogue data."],
  [!dashboardDiscoverySource.includes("Zanzibar Beach Getaway") && !dashboardDiscoverySource.includes("Nairobi Jazz Fest") && !dashboardDiscoverySource.includes("Maasai Mara Safari"), "Explore & Discover must not ship fabricated sample destinations or event listings."]
];
for (const [passed, message] of dashboardContracts) {
  if (!passed) throw new Error("Native Dashboard contract failed: " + message);
}
console.log("Native Dashboard contract passed: backend Next Up, owner-scoped cached-first Activity, cursor paging and live discovery catalogues.");

const workspaceVisualSources = {
  shell: fs.readFileSync(path.join(root, "apps/user/src/components/workspace/UserWorkspaceShell.tsx"), "utf8"),
  header: fs.readFileSync(path.join(root, "apps/user/src/components/workspace/WorkspaceHeaderBand.tsx"), "utf8"),
  headerConfig: fs.readFileSync(path.join(root, "apps/user/src/components/workspace/workspaceHeaderConfig.ts"), "utf8"),
  typography: fs.readFileSync(path.join(root, "apps/user/src/components/workspace/WorkspaceTypography.tsx"), "utf8"),
  illustration: fs.readFileSync(path.join(root, "apps/user/src/components/workspace/WorkspaceLandscapeIllustration.tsx"), "utf8"),
};
const workspaceVisualChecks = [
  [workspaceVisualSources.shell.includes('<PamojaTabBar state={WORKSPACE_PRIMARY_NAV_STATE} navigateOnReselect />'), "The mobile workspace must keep the five-item primary Pamoja navigation visible."],
  [workspaceVisualSources.shell.includes('tabLabel={activeLabel === "Home" ? "Trips" : activeLabel}'), "Every mobile workspace route must derive its yellow tab from the active drawer item."],
  [!workspaceVisualSources.shell.includes("isHomeRoute"), "The forest workspace header must not be restricted to Home."],
  [workspaceVisualSources.header.includes("WORKSPACE_HEADER_IMAGE_URI") && workspaceVisualSources.headerConfig.includes("https://images.unsplash.com/") && workspaceVisualSources.headerConfig.includes("w=1600"), "The workspace header must use the centralized high-resolution HTTPS hero image URL."],
  [workspaceVisualSources.typography.includes("Fraunces") && workspaceVisualSources.typography.includes("DMSans"), "Fraunces and DM Sans must be bundled and loaded."],
  [workspaceVisualSources.illustration.includes('from "react-native-svg"'), "The Home landscape must use native SVG artwork."],
];
for (const [passed, message] of workspaceVisualChecks) {
  if (!passed) throw new Error("Workspace visual contract failed: " + message);
}
console.log("Workspace visual contract passed: dynamic tabs, hero image, Fraunces/DM Sans and SVG landscape.");


const moreScreenSource = fs.readFileSync(
  path.join(root, "apps/user/app/(tabs)/account.tsx"),
  "utf8"
);
const accountManagementSource = fs.readFileSync(
  path.join(root, "apps/user/src/components/workspace/AccountManagementScreen.tsx"),
  "utf8"
);
const workspaceAccountRouteSource = fs.readFileSync(
  path.join(root, "apps/user/app/(workspace)/account.tsx"),
  "utf8"
);
const userTabsLayoutSource = fs.readFileSync(
  path.join(root, "apps/user/app/(tabs)/_layout.tsx"),
  "utf8"
);
const userTabBarSource = fs.readFileSync(
  path.join(root, "apps/user/src/components/home/PamojaTabBar.tsx"),
  "utf8"
);
const workspaceLayoutSource = fs.readFileSync(
  path.join(root, "apps/user/app/(workspace)/_layout.tsx"),
  "utf8"
);
const moreContracts = [
  [userTabsLayoutSource.includes('<Tabs.Screen name="account" options={{ title: \'More\' }} />') && userTabBarSource.includes("account: 'More'"), "The fifth tab must be visibly labelled More in both tab navigation surfaces."],
  [userTabBarSource.includes("account: 'settings-outline'"), "The More tab must use an application/settings-oriented icon."],
  [moreScreenSource.includes('const APP_PREFERENCES_KEY = "pamoja.user.display-preferences.v1"') && moreScreenSource.includes("SecureStore.getItemAsync(APP_PREFERENCES_KEY)") && moreScreenSource.includes("SecureStore.setItemAsync(APP_PREFERENCES_KEY"), "More preferences must use the dedicated versioned SecureStore key."],
  [moreScreenSource.includes("normalizePreferences") && moreScreenSource.includes("isLanguageCode") && moreScreenSource.includes("isRegionCode"), "Stored preferences must be validated before use."],
  [moreScreenSource.includes('router.push("/(service)/settings" as never)') && moreScreenSource.includes("SERVER_SELECTION_ENABLED ?") && moreScreenSource.includes("{__DEV__ ? ("), "More must reuse update/connection routes and keep Metro developer-only."],
  [moreScreenSource.includes("WebBrowser.openBrowserAsync(PRIVACY_URL)") && moreScreenSource.includes("WebBrowser.openBrowserAsync(DOWNLOAD_URL)") && moreScreenSource.includes("Share.share("), "More must use verified privacy/download destinations and platform sharing."],
  [!moreScreenSource.includes("SignInScreen") && !moreScreenSource.includes("Manage account") && !moreScreenSource.includes("Delete account") && !moreScreenSource.includes("Wallet"), "More must not expose user-account, sign-in, deletion, or Wallet actions."],
  [workspaceAccountRouteSource.includes("AccountManagementScreen") && workspaceAccountRouteSource.includes("return <AccountManagementScreen />;"), "Dashboard Account route must render the preserved Account management screen."],
  [workspaceLayoutSource.includes('if (!user) return <Redirect href="/(tabs)" />;'), "Dashboard Account and workspace routes must remain protected and return signed-out users to the public tabs."],
  [accountManagementSource.includes('router.push("/(service)/verification" as never)') && accountManagementSource.includes('router.push("/(service)/delete-account" as never)') && accountManagementSource.includes("await logout()"), "Dashboard Account must preserve verification, deletion, and sign-out actions."],
  [!accountManagementSource.includes('title="App settings"') && !accountManagementSource.includes('title="Privacy"'), "App/system controls must be separated from Dashboard Account."],
];
for (const [passed, message] of moreContracts) {
  if (!passed) throw new Error("Native More/Account contract failed: " + message);
}
console.log("Native More/Account contract passed: More is app-only; user account actions remain in Dashboard.");

const verificationScreenSource = fs.readFileSync(
  path.join(root, "apps/user/app/(service)/verification.tsx"),
  "utf8"
);
const verificationContracts = [
  [verificationScreenSource.includes("user?.email_verified === true"), "Native Verification must show the email-verification state returned by /auth/me."],
  [verificationScreenSource.includes("user?.mfa_enabled === true"), "Native Verification must show the MFA state returned by /auth/me."],
  [verificationScreenSource.includes('createWebsiteHandoffUrl("/kyc/")'), "KYC document management must use the authenticated one-time website handoff."],
  [verificationScreenSource.includes("WebBrowser.openBrowserAsync(handoffUrl)"), "The KYC handoff must open through the system browser."],
  [!verificationScreenSource.includes("document_url") && !verificationScreenSource.includes("AsyncStorage"), "Native Verification must not expose raw KYC file URLs or cache identity documents in AsyncStorage."],
  [serviceLayoutSource.includes('<Stack.Screen name="verification" />'), "The Verification route must remain inside the authenticated service stack."]
];
for (const [passed, message] of verificationContracts) {
  if (!passed) throw new Error("Native User verification contract failed: " + message);
}
console.log("Native User verification contract passed: verified account checks and secure KYC website handoff without local document copies.");
