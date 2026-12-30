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
