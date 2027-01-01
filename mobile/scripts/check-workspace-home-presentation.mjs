#!/usr/bin/env node
"use strict";

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const mobileRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const repoRoot = path.resolve(mobileRoot, "..");
const appRoot = path.join(mobileRoot, "apps/user");
const componentRoot = path.join(appRoot, "src/components");
const read = (relativePath) => fs.readFileSync(path.join(appRoot, relativePath), "utf8");
const header = read("src/components/workspace/WorkspaceHeaderBand.tsx");
const shell = read("src/components/workspace/UserWorkspaceShell.tsx");
const home = read("src/components/workspace/WorkspaceHomeView.tsx");
const wallet = read("src/components/home/WalletCard.tsx");
const feed = read("src/components/home/AdventureFeed.tsx");
const notificationScreen = read("app/(service)/notifications.tsx");
const appHome = read("app/(tabs)/index.tsx");
const pamojaScreen = read("src/components/PamojaScreen.tsx");
const rideScreen = read("src/components/ride/RideScreen.tsx");
const mobileUi = fs.readFileSync(
  path.join(mobileRoot, "packages/ui/src/index.tsx"),
  "utf8"
);
const appConfig = read("app.config.ts");
const headerConfig = read("src/components/workspace/workspaceHeaderConfig.ts");
const journey = fs.readFileSync(
  path.join(mobileRoot, "scripts/verify-user-authenticated-journey.py"),
  "utf8"
);
const backendFixture = fs.readFileSync(
  path.join(mobileRoot, "scripts/mobile-user-e2e-backend.py"),
  "utf8"
);

const workflow = fs.readFileSync(
  path.join(repoRoot, ".github/workflows/mobile-workspace.yml"),
  "utf8"
);

function extractTopLevelPythonFunction(source, name) {
  const declarations = /^def ([A-Za-z_]\w*)\s*\(/gm;
  let target = null;

  for (let match; (match = declarations.exec(source));) {
    if (target === null) {
      if (match[1] === name) target = match;
      continue;
    }

    // Require the next top-level function boundary. If it is missing, fail
    // closed rather than letting this contract scan the rest of the file.
    return source.slice(target.index, match.index);
  }

  return "";
}

const pythonFunctionScopeRegression = (() => {
  const fixture = [
    "def wait_for_workspace_drawer_state(timeout):",
    '    wait_for_text_scrolling("Your Activity")',
    "    wait_for_text_scrolling(",
    '        "Your Activity"',
    "    )",
    '    return "observer-only"',
    "def open_workspace_navigation(timeout):",
    '    return "drawer-only"',
    "def later_helper():",
    '    return "later-only"',
  ].join("\n");
  const observer = extractTopLevelPythonFunction(
    fixture,
    "wait_for_workspace_drawer_state"
  );
  const drawer = extractTopLevelPythonFunction(
    fixture,
    "open_workspace_navigation"
  );
  const activityPattern = /wait_for_text_scrolling\(\s*"Your Activity"/g;
  const activityMatches = fixture.match(activityPattern) || [];

  return (
    observer.includes('return "observer-only"') &&
    !observer.includes("drawer-only") &&
    drawer.includes('return "drawer-only"') &&
    !drawer.includes("later-only") &&
    activityMatches.length === 2 &&
    extractTopLevelPythonFunction(fixture, "missing_helper") === "" &&
    extractTopLevelPythonFunction("def final_helper():\n    pass", "final_helper") === ""
  );
})();

const checks = [
  [
    pythonFunctionScopeRegression,
    "The activity matcher handles single-line and multiline calls, and Python helper scans stop at the next top-level function or fail closed."
  ],
  [
    header.includes("rgba(4, 32, 21, 0.90)") &&
      header.includes("rgba(11, 75, 47, 0.82)") &&
      header.includes("start={{ x: 0, y: 0 }}") &&
      header.includes("end={{ x: 0, y: 1 }}"),
    "The shared hero header uses a dark vertical overlay for white-text contrast."
  ],
  [
    !header.includes("onReturnToApp") &&
      !header.includes("Return to regular app Home") &&
      shell.includes("onBack={returnToApp}"),
    "Return-to-app is kept in the drawer and removed from the crowded header."
  ],
  [
    header.includes('maxWidth: "92%"') &&
      header.includes("numberOfLines={2}") &&
      header.includes("minimumFontScale={0.82}"),
    "Workspace tab labels can wrap or shrink within a bounded width."
  ],
  [
    (shell.match(/<WorkspaceHeaderBand/g) || []).length >= 2 &&
      shell.includes("showMenu={false}"),
    "Mobile and wide workspace layouts share the same header band."
  ],
  [
    header.includes("WORKSPACE_HEADER_IMAGE_URI") &&
      headerConfig.includes("w=1600&q=80"),
    "The higher-resolution hero image URL is centralized in one configuration file."
  ],
  [
    (feed.match(/imageFallbackColor:/g) || []).length >= 3 &&
      feed.includes("styles.imageFrame") &&
      feed.includes("backgroundColor: item.imageFallbackColor") &&
      feed.includes("loadImages && item.image"),
    "Live discovery cards retain a visible fallback colour while remote event/stay photos are deferred until scroll."
  ],
  [
    home.includes("activityLoading && !hasLoadedActivity") &&
      home.includes("sceneSkeletonButton") &&
      home.includes("skeletonEventHeading") &&
      home.includes("WalletCard loading={initialLoading}") &&
      home.includes("contentOffset.y >= 420") &&
      home.includes("loadImages={adventureImagesReady}") &&
      wallet.includes("if (loading)") &&
      wallet.includes("styles.loadingBanner"),
    "The scene, wallet tile, and Latest list reserve their layout while initial Home data loads."
  ],
  [
    home.includes("dashboardClient.getNextUp()") &&
      home.includes("dashboardNextUp") &&
      home.includes('nextUpPlan.domain === "rides"') &&
      home.includes('"Your next ride"') &&
      home.includes('formatTripDateTime(nextUpPlan.dateIso)') &&
      home.includes("onPress={nextUpPlan.onOpen}") &&
      home.includes("No plans yet") &&
      home.includes("onPress={nextUpError ? retryNextUp : openExplore}") &&
      home.includes("const snippets = filteredPlans.slice(0, 5);") &&
      home.includes('router.push("/(workspace)/activity" as never)') &&
      !home.includes("showAllActivity") &&
      !home.includes('unifiedPlans.find((plan) => plan.upcoming && plan.domain !== "wallet")'),
    "The Home Next Up scene uses the backend's commitment selector; the Activity preview links to a separate cursor-paginated history screen and preserves the no-plan/retry state."
  ],
  [
    shell.includes('{ label: "Public Profile"') &&
      shell.includes('{ label: "Edit Profile"') &&
      header.includes("numberOfLines={1}") &&
      header.includes("adjustsFontSizeToFit"),
    "Long profile module titles are bounded in the top row as well as the active tab."
  ],
  [
    journey.includes('save_screen("02-workspace-home-no-ride")') &&
      journey.includes('save_screen("02c-workspace-home-next-ride")') &&
      journey.includes('"NEXT UP"') &&
      journey.includes('"No plans yet"') &&
      journey.includes('"Plan a trip"') &&
      journey.includes('"Your Activity"') &&
      /wait_for_text\(\s*"Your next ride"/.test(journey) &&
      journey.includes('"Pamoja Workspace"') &&
      journey.includes('"Become a Partner"') &&
      journey.includes('tap_text_scrolling(\n        "Rides"') &&
      !journey.includes('"View all trips"') &&
      !journey.includes('            "Trips",') &&
      journey.includes('run_workspace_fixture_command("cleanup-workspace-next-ride")') &&
      journey.includes('save_screen("02d-workspace-wide-next-ride")') &&
      journey.includes('run_adb("shell", "wm", "size", "reset")') &&
      journey.includes('("Public Profile", "public-profile")') &&
      journey.includes('("Edit Profile", "edit-profile")') &&
      journey.includes('("Become a Partner", "become-a-partner")'),
    "The Android emulator journey must verify current Next Up and Activity states, navigate to Rides through the workspace drawer, capture both ride states, exercise every module tab including long labels, and verify wide-layout composition."
  ],
  [
    (() => {
      const start = workflow.indexOf("  user-authenticated-journey:");
      const end = workflow.indexOf("  user-android-version-compatibility:", start);
      const primaryJob = start >= 0 && end > start ? workflow.slice(start, end) : "";
      const matrixStart = end;
      const matrixEnd = workflow.indexOf("  user-dev-client-delivery-qualification:", matrixStart);
      const matrixJob = matrixStart >= 0 && matrixEnd > matrixStart
        ? workflow.slice(matrixStart, matrixEnd)
        : "";
      return primaryJob.includes('AFCON360_E2E_WORKSPACE_VISUAL_AUDIT: "true"')
        && !matrixJob.includes("AFCON360_E2E_WORKSPACE_VISUAL_AUDIT");
    })(),
    "The full workspace visual audit runs once on the primary API 36 emulator, not on every Android compatibility emulator."
  ],
  [
    (() => {
      const primaryStart = workflow.indexOf("  user-authenticated-journey:");
      const matrixStart = workflow.indexOf("  user-android-version-compatibility:", primaryStart);
      const matrixEnd = workflow.indexOf("  build-user-dev-apk:", matrixStart);
      const primaryJob = primaryStart >= 0 && matrixStart > primaryStart
        ? workflow.slice(primaryStart, matrixStart)
        : "";
      const matrixJob = matrixStart >= 0 && matrixEnd > matrixStart
        ? workflow.slice(matrixStart, matrixEnd)
        : "";
      const usesCanonicalBackend = (job) =>
        job.includes("ref: main") &&
        job.includes("path: backend-under-test") &&
        !job.includes("ref: ${{ github.sha }}");
      return usesCanonicalBackend(primaryJob) && usesCanonicalBackend(matrixJob);
    })(),
    "The primary and Android compatibility journeys both check out canonical backend main rather than the older Native User PR merge snapshot."
  ],
  [
    backendFixture.includes("Native E2E Transport update") &&
      backendFixture.includes("Native E2E Events update") &&
      backendFixture.includes("/api/mobile/v1/notifications?limit=30&offset=0") &&
      backendFixture.includes("module=transport&unread_only=true") &&
      backendFixture.includes("/api/mobile/v1/notifications/read-all") &&
      backendFixture.includes("User notification mark-one-read") &&
      backendFixture.includes("User notification mark-all-read") &&
      backendFixture.includes("User notification unread inbox is empty after mark-all-read"),
    "The disposable backend fixture seeds cross-module inbox records and pre-build tests verify list, module/unread filters, single read, mark-all-read, and the empty unread result."
  ],
  [
    (() => {
      const observer = extractTopLevelPythonFunction(
        journey,
        "wait_for_workspace_drawer_state"
      );
      const drawer = extractTopLevelPythonFunction(
        journey,
        "open_workspace_navigation"
      );
      return (journey.match(/wait_for_text_scrolling\(\s*"Your Activity"/g) || []).length >= 2 &&
        observer.includes("root = dump_tree(retries=1, command_timeout=command_timeout)") &&
        observer.includes("deadline = time.monotonic() + timeout") &&
        observer.includes('if "Close navigation" in current:') &&
        observer.includes("return current, root") &&
        observer.includes("command_timeout = min(8, max(2, int(remaining)))") &&
        drawer.includes("observe_budget = min(10, int(remaining - retry_reserve))") &&
        drawer.includes("attempts = 2") &&
        drawer.includes("opened_text, observed_root = wait_for_workspace_drawer_state(observe_budget)") &&
        drawer.includes('if opened_text and "Close navigation" in opened_text:') &&
        drawer.includes("trigger_still_available = enabled_trigger(observed_root) is not None") &&
        drawer.includes("if not trigger_still_available:") &&
        drawer.includes("raise AssertionError(") &&
        journey.includes("anchor_label=value") &&
        journey.includes("clickable_descendants >= 2");
    })(),
    "Dashboard checks verify both real scroll positions; drawer opening is confirmed from fresh UI snapshots, snapshot retries have a bounded observation budget, physical retries require a fresh enabled trigger, and failure stays closed unless Close navigation appears."
  ],
  [
    appConfig.includes("androidStatusBar: {") &&
      appConfig.includes("translucent: true") &&
      mobileUi.includes("StatusBar.currentHeight") &&
      mobileUi.includes("Math.max(0, safeAreaTop, statusBarHeight)") &&
      mobileUi.includes("export function SafeAreaFrame") &&
      mobileUi.includes("const nonTopEdges = edges.filter((edge) => edge !== \"top\")") &&
      shell.includes("getEffectiveTopInset(insets.top)") &&
      shell.includes("topInset={topInset}") &&
      home.includes("getEffectiveTopInset(insets.top)") &&
      appHome.includes("<SafeAreaFrame") &&
      pamojaScreen.includes("<SafeAreaFrame") &&
      notificationScreen.includes("<SafeAreaFrame") &&
      rideScreen.includes("<SafeAreaFrame"),
    "All User top-level screens share one safe-area frame; Android status-bar height is a lower-bound fallback when native safe-area metrics are missing, while iOS and the measured inset retain their normal behavior."
  ],
  [
    journey.includes('bell_match = re.search(r"Notifications,\\s+(\\d+)\\s+unread"') &&
      journey.includes("int(bell_match.group(1)) < 2") &&
      journey.includes("tap_text(bell_match.group(0), timeout=20)") &&
      journey.includes('label="authenticated shared notification inbox"') &&
      journey.includes('label="Transport-only notification filter"') &&
      journey.includes('tap_text("Close notification")') &&
      journey.includes('tap_text("Unread notifications")') &&
      notificationScreen.includes('accessibilityLabel="Unread notifications"') &&
      journey.includes('label="single notification marked read"') &&
      journey.includes('tap_text("Mark all read")') &&
      journey.includes('label="all notifications marked read"') &&
      journey.includes('label="read notifications remain available in All"'),
    "The primary authenticated Android journey opens the notification bell, verifies module filtering and single-read state, marks all read, and confirms read history remains visible."
  ],
  [
    backendFixture.includes('database_name != "afcon360_mobile_e2e_test"') &&
      backendFixture.includes('pickup_mode="scheduled"') &&
      backendFixture.includes('status=BookingStatus.CONFIRMED.value') &&
      backendFixture.includes('booking_reference=_WORKSPACE_NEXT_RIDE_REFERENCE') &&
      backendFixture.indexOf('            pickup_time=pickup_time,') <
        backendFixture.indexOf('            pickup_mode="scheduled",'),
    "The next-ride visual fixture must be a confirmed scheduled booking restricted to disposable E2E PostgreSQL, with pickup_time assigned before pickup_mode validation."
  ]
];

let failed = false;
for (const [passed, message] of checks) {
  console.log((passed ? "PASS: " : "FAIL: ") + message);
  if (!passed) failed = true;
}
if (failed) process.exitCode = 1;
else console.log("User workspace presentation contract passed.");
