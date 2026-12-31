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

const checks = [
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
      const prebuildStart = workflow.indexOf("  user-prebuild-tests:");
      const prebuildEnd = workflow.indexOf("  record-user-qualification-caches:", prebuildStart);
      const prebuildJob = prebuildStart >= 0 && prebuildEnd > prebuildStart
        ? workflow.slice(prebuildStart, prebuildEnd)
        : "";
      const usesCapturedBackendSnapshot = (job, snapshotPath) =>
        job.includes("uses: actions/download-artifact@v8") &&
        job.includes("name: afcon360-user-backend-main-${{ github.run_id }}-${{ github.run_attempt }}") &&
        job.includes("path: " + snapshotPath) &&
        job.includes("EXPECTED_BACKEND_MAIN_SHA: ${{ needs.classify-user-changes.outputs.backend_main_sha }}") &&
        job.includes('ACTUAL_BACKEND_SHA="$(cat canonical-backend-sha.txt)"') &&
        job.includes('[[ "$ACTUAL_BACKEND_SHA" == "$EXPECTED_BACKEND_MAIN_SHA" ]]');
      const capturesBackendSnapshot =
        workflow.includes('git archive --format=tar "$BACKEND_MAIN_SHA"') &&
        workflow.includes("uses: actions/upload-artifact@v7") &&
        workflow.includes("name: afcon360-user-backend-main-${{ github.run_id }}-${{ github.run_attempt }}");
      return workflow.includes('BACKEND_MAIN_SHA="$(git rev-parse origin/main)"') &&
        workflow.includes("backend_main_sha: ${{ steps.qualification-keys.outputs.backend_main_sha }}") &&
        capturesBackendSnapshot &&
        usesCapturedBackendSnapshot(prebuildJob, "backend-main") &&
        usesCapturedBackendSnapshot(primaryJob, "backend-under-test") &&
        usesCapturedBackendSnapshot(matrixJob, "backend-under-test");
    })(),
    "Pre-build, primary and Android compatibility jobs download and verify the immutable backend-main snapshot created once from the captured SHA; no computed untrusted ref reaches actions/checkout."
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
    (journey.match(/wait_for_text_scrolling\(\s*"Your Activity"/g) || []).length >= 2 &&
      journey.includes("def open_workspace_navigation(timeout: int = 25) -> str:") &&
      journey.includes('if "Close navigation" in current:') &&
      journey.includes("wait_for_text_scrolling_to_top(") &&
      journey.includes("anchor_label=value") &&
      journey.includes("clickable_descendants >= 2"),
    "Dashboard checks assert the top scene and lower Activity section across their real scroll positions; drawer navigation waits for the open state and scrolls only a verified menu container."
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
