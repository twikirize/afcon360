#!/usr/bin/env node
"use strict";

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const userRoot = path.resolve(scriptDir, "../apps/user");
const read = (relative) => fs.readFileSync(path.join(userRoot, relative), "utf8");

const home = read("app/(tabs)/index.tsx");
const hero = read("src/components/home/HomeHeroBanner.tsx");
const services = read("src/components/home/HomeServiceGrid.tsx");
const adventures = read("src/components/home/AdventureFeed.tsx");

const checks = {
  homeUsesNativeScrollView: home.includes("ScrollView") && home.includes("<ScrollView"),
  noUnusedReanimatedScrollWorklet: !home.includes("react-native-reanimated") && !home.includes("useSharedValue"),
  serviceImagesDeferredAfterInitialRender: /setTimeout\(\(\) => setServiceImagesReady\(true\), 500\)/.test(home) &&
    !home.includes("InteractionManager") && home.includes("loadImages={serviceImagesReady}"),
  adventureImagesWaitUntilScrolled: home.includes("contentOffset.y >= 420") &&
    home.includes("loadImages={adventureImagesReady}"),
  serviceGridUsesExplicitImageGate: services.includes("loadImages = true") &&
    services.includes("loadImages ? { uri: service.image } : undefined"),
  adventureFeedRetainsFallbackBehindImageGate: adventures.includes("loadImages = true") &&
    adventures.includes("loadImages && item.image") &&
    adventures.includes("imageFallbackColor") &&
    adventures.includes("styles.imageFallback") &&
    adventures.includes("refreshDiscoverEvents") &&
    adventures.includes("refreshDiscoverStays"),
  androidAvoidsExpensiveBlurView: hero.includes("Platform.OS === 'ios' ? <BlurView") &&
    hero.includes("styles.searchTint"),
};

let failed = false;
for (const [name, passed] of Object.entries(checks)) {
  console.log(`${passed ? "PASS" : "FAIL"} User Home startup: ${name}`);
  failed ||= !passed;
}
if (failed) process.exit(1);
