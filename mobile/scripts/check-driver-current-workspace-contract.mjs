import assert from "node:assert/strict";
import fs from "node:fs";

const read = path => fs.readFileSync(path, "utf8");
const map = read("apps/driver/src/map/DriverMapPanel.tsx");
const api = read("apps/driver/src/services/api.ts");
const connection = read("apps/driver/app/server-settings.tsx");
const config = read("apps/driver/app.config.ts");
const gradlePortalPlugin = read("apps/driver/plugins/withReactNativeGradlePluginPortal.js");
const eas = read("apps/driver/eas.json");
const account = read("apps/driver/app/(tabs)/account.tsx");
const notifications = read("apps/driver/app/notifications.tsx");
const publisher = read("apps/driver/src/location/DriverLocationPublisher.tsx");
const locationContext = read("apps/driver/src/location/DriverLocationStatusContext.tsx");
const tabs = read("apps/driver/app/(tabs)/_layout.tsx");
const home = read("apps/driver/app/(tabs)/index.tsx");
const e2e = read("scripts/verify-driver-authenticated-journey.py");
const apkWorkflow = read("../.github/workflows/mobile-driver-preview-apk.yml");

function has(source, pattern, message) {
  assert.match(source, pattern, message);
}

// Demand intensity must match the PWA's server-provided aggregate contract.
// The native filter is display-only; it does not request or fabricate demand.
has(map, /\/api\/mobile\/v1\/driver\/demand\/cells/, "Driver map must use the authenticated aggregate demand endpoint");
has(map, /value: "high"[\s\S]*?10\+ requests/, "High demand filter must be 10+ requests");
has(map, /value: "medium"[\s\S]*?6–9 requests/, "Medium demand filter must be 6–9 requests");
has(map, /value: "low"[\s\S]*?3–5 requests/, "Low demand filter must be 3–5 requests");
has(map, /count >= 10/, "High demand threshold must match the PWA");
has(map, /count >= 6 && count <= 9/, "Medium demand threshold must match the PWA");
has(map, /count >= 3 && count <= 5/, "Low demand threshold must match the PWA");
has(map, /L\.circle\(\[point\.latitude, point\.longitude\][\s\S]*?radius:420/, "Native demand cells must use the PWA 420-metre geographic radius");
has(map, /Booking requests in last 24 hours:/, "Native demand-zone tooltip must match the PWA request-count meaning");
has(map, /accessibilityState=\{\{ selected \}\}/, "Demand filter choices must expose selected state accessibly");

// Local API switching is preview-only, origin-only and checked before credentials change.
has(api, /SERVER_SELECTION_ENABLED[\s\S]*?allowPrivateHttp: SERVER_SELECTION_ENABLED/, "Private HTTP must remain gated by preview server selection");
has(api, /isUsbLoopback[\s\S]*?parsed\.port === "5000"/, "USB loopback must be restricted to port 5000");
has(api, /isPrivateIpv4\(parsed\.hostname\)/, "Non-loopback HTTP must remain limited to private IPv4 hosts");
has(connection, /\/api\/health\/ready/, "A selected API server must pass the readiness endpoint before saving");
has(connection, /readiness\?\.status !== "ready"/, "Readiness response must be checked before changing server");
has(connection, /runtimeApiBaseUrl/, "Runtime-provided laptop API origin must be available");
has(connection, /127\.0\.0\.1:5000/, "Connection page must explain the USB ADB reverse API address");
has(connection, /Linking\.openURL\(deepLink\)/, "Development client Metro handoff must open its deep link");
has(connection, /driver-preview-dev/, "Metro connection must be restricted to the dedicated Driver development-client identity");
has(connection, /SecureStore\.setItemAsync\(METRO_URL_KEY/, "Metro URL must be stored with SecureStore");
has(config, /AFCON360_DEVELOPMENT_CLIENT/, "Expo config must support a separate Driver development client");
has(config, /afcon360-driver-preview-dev/, "Driver development client must have its own URL scheme");
has(config, /driver-development/, "Driver development client must use an isolated EAS update channel");
has(config, /\.\/plugins\/withReactNativeGradlePluginPortal/, "Driver Expo config must register the guarded React Native Gradle plugin portal compatibility mod");
has(gradlePortalPlugin, /findInstalledPackageRoot\([\s\S]*?@react-native\/gradle-plugin/, "Gradle compatibility mod must locate the exact installed React Native Gradle plugin");
has(gradlePortalPlugin, /gradlePluginPortal\(\)/, "Gradle compatibility mod must restore Gradle Plugin Portal when it is missing");
has(config, /http:\/\/127\.0\.0\.1:5000/, "Driver development client must default to the local API origin");
has(eas, /"driver-development"/, "EAS development profile must use the isolated Driver development channel");
has(eas, /"environment": "development"/, "Driver local development client must use the development EAS environment");
has(eas, /"credentialsSource": "remote"/, "Driver local development client must use EAS-managed credentials");
has(eas, /"buildType": "apk"/, "Driver local development client must produce an installable APK");
has(eas, /"autoIncrement": true/, "Driver local development client must use remote auto-incremented build versions");

// Connection settings remain reachable from an authenticated Driver account.
has(account, /SERVER_SELECTION_ENABLED/, "Account must gate connection settings to internal preview builds");
has(account, /Connection settings \(preview\)/, "Driver account must link to connection settings");
assert.ok(!account.includes("DRIVER OTA CHECK: NOV-14-2026-A"), "Stale dated OTA marker must be removed");
has(account, /label="Privacy notice \(working draft\)"[\s\S]*?Legal approval pending[\s\S]*?working draft/, "Privacy notice must retain the required draft label and legal-review warning");

// Location remains foreground-only, while failures become visible and retry with bounded backoff.
has(publisher, /Location\.watchPositionAsync/, "Driver must use a foreground location watcher");
assert.ok(!publisher.includes("requestBackgroundPermissionsAsync"), "Driver must not request background location");
has(publisher, /retryDelayMs = Math\.min\(5 \* 60_000/, "Location retries must use bounded backoff");
has(publisher, /status\("retrying"/, "Location failures must report a truthful retry state");
has(locationContext, /DriverLocationStatusProvider/, "Location status must be shared with the workspace");
has(tabs, /DriverLocationStatusProvider/, "Authenticated Driver tabs must provide location status context");
has(home, /Location sharing/, "Driver Home must display location publishing state");

// The trusted artifact workflow must run when JavaScript/screens change, not just native config.
has(apkWorkflow, /mobile\/apps\/driver\/app\/\*\*/, "Driver screen changes must trigger a fresh trusted APK build");
has(apkWorkflow, /mobile\/apps\/driver\/src\/\*\*/, "Driver service/component changes must trigger a fresh trusted APK build");
const driverCi = read("../.github/workflows/mobile-driver-ci.yml");
has(driverCi, /upload-artifact@v7[\s\S]*?mobile\/pnpm-lock\.yaml/, "CI must preserve the resolved workspace lockfile for a reproducible release install");
has(driverCi, /Verify isolated Driver local development-client identity[\s\S]*?afcon360-driver-preview-dev[\s\S]*?driver-development/, "CI must validate the isolated Driver Metro development-client identity and channel");
has(driverCi, /http:\/\/127\.0\.0\.1:5000/, "CI must validate the Driver development client USB loopback API origin");

has(notifications, /new Map\(\(response\.data\.items \?\? \[\]\)\.map\(item => \[item\.notification_ref, item\]\)\)/, "Notification retries must not render the same stable notification reference twice");

// The authenticated journey uses a simple synthetic identifier and remains strict.
has(e2e, /native-driver-e2e/, "Android journey must use the keyboard-safe synthetic Driver identifier");
has(e2e, /assert_edit_text_value\("Username or email", USERNAME\)/, "Android journey must still prove the identifier reached the actual input");
has(e2e, /Connection settings \(preview\)/, "Android journey must open authenticated Driver connection settings");

console.log("PASS: current Driver workspace, PWA demand, local-server, location, E2E and trusted-APK contracts.");
