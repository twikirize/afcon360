#!/usr/bin/env node
"use strict";

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const mobileRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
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
      feed.includes("backgroundColor: item.imageFallbackColor"),
    "Every discovery tile has a visible colour fallback behind its remote photo."
  ],
  [
    home.includes("activityLoading && !hasLoadedActivity") &&
      home.includes("sceneSkeletonButton") &&
      home.includes("skeletonEventHeading") &&
      home.includes("WalletCard loading={initialLoading}") &&
      wallet.includes("if (loading)") &&
      wallet.includes("styles.loadingBanner"),
    "The scene, wallet tile, and Latest list reserve their layout while initial Home data loads."
  ],
  [
    home.includes("nextRideRoute") &&
      home.includes('formatTripDateTime(nextRide.pickup_time)') &&
      home.includes('nextRide ? "View ride" : "Plan a trip"') &&
      home.includes("onPress={() => nextRide ? openRide(nextRide) : openExplore()}"),
    "The next-up scene shows the real upcoming ride and opens its ride details, while preserving the no-ride state."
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
      journey.includes('wait_for_text(\n            "Your next ride"') &&
      journey.includes('run_workspace_fixture_command("cleanup-workspace-next-ride")'),
    "The Android emulator journey must capture both genuine no-ride and scheduled next-ride workspace states."
  ],
  [
    backendFixture.includes('database_name != "afcon360_mobile_e2e_test"') &&
      backendFixture.includes('pickup_mode="scheduled"') &&
      backendFixture.includes('status=BookingStatus.CONFIRMED.value') &&
      backendFixture.includes('booking_reference=_WORKSPACE_NEXT_RIDE_REFERENCE'),
    "The next-ride visual fixture must be a confirmed scheduled booking restricted to disposable E2E PostgreSQL."
  ]
];

let failed = false;
for (const [passed, message] of checks) {
  console.log((passed ? "PASS: " : "FAIL: ") + message);
  if (!passed) failed = true;
}
if (failed) process.exitCode = 1;
else console.log("User workspace presentation contract passed.");
