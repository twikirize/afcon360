#!/usr/bin/env node
"use strict";

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const mobileRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const repoRoot = path.resolve(mobileRoot, "..");
const workflow = fs.readFileSync(
  path.join(repoRoot, ".github/workflows/mobile-workspace.yml"),
  "utf8"
);
const appConfig = fs.readFileSync(
  path.join(mobileRoot, "apps/user/app.config.ts"),
  "utf8"
);
const journeySource = fs.readFileSync(
  path.join(mobileRoot, "scripts/verify-user-authenticated-journey.py"),
  "utf8"
);

const channelEnvLine = "AFCON360_USER_E2E_UPDATE_CHANNEL: " + "$" + "{{ steps.user-e2e-channel.outputs.channel }}";

function stepContains(stepName, expected) {
  const start = workflow.indexOf("- name: " + stepName);
  if (start < 0) return false;
  const next = workflow.indexOf("\n      - name:", start + 1);
  const block = workflow.slice(start, next < 0 ? workflow.length : next);
  return block.includes(expected);
}

const checks = [
  [
    workflow.includes("FORCE_USER_APK_REBUILD: " + "$" + "{{ inputs.force_apk_rebuild == true }}") &&
      !workflow.includes("github.event_name == 'pull_request' || inputs.force_apk_rebuild"),
    "Pull requests must use the native-fingerprint cache decision instead of forcing an APK build."
  ],
  [
    workflow.includes('KEY="afcon360-user-e2e-apk-recipe-${AFCON360_USER_E2E_APK_RECIPE_VERSION}-channel-${AFCON360_USER_E2E_UPDATE_CHANNEL}-native-$FINGERPRINT"') &&
      !workflow.includes("JS_FINGERPRINT") &&
      !workflow.includes("js_bundle_fingerprint="),
    "The APK cache must remain keyed by E2E lane, native fingerprint and build recipe only; OTA-compatible JS changes must not force a native APK rebuild."
  ],
  [
    workflow.includes("e2e_update_channel=$USER_E2E_UPDATE_CHANNEL"),
    "Cached APK metadata must record the E2E channel embedded in its manifest."
  ],
  [
    workflow.includes('LANE="pr-$PR_NUMBER"') &&
      workflow.includes('CHANNEL="afcon360-user-e2e-$LANE"'),
    "Each PR must use a stable, isolated E2E channel."
  ],
  [
    workflow.includes("if: needs.classify-user-changes.outputs.ota == 'true'") &&
      workflow.includes('--branch "$CHANNEL"') &&
      workflow.includes("AFCON360_USER_E2E_UPDATE_CHANNEL: " + "$" + "{{ steps.user-e2e-channel.outputs.channel }}"),
    "OTA-compatible source changes must publish the current bundle only to the isolated E2E channel."
  ],
  [
    appConfig.includes("process.env.AFCON360_USER_E2E_UPDATE_CHANNEL?.trim()") &&
      appConfig.includes("? e2eUpdateChannel"),
    "The E2E APK must embed the lane-specific EAS update channel."
  ],
  [
    stepContains("Generate a fresh User APK pointing only to the disposable local API", channelEnvLine) &&
      stepContains("Build isolated User release APK", channelEnvLine),
    "Both Expo prebuild and Gradle bundling must embed the same PR-scoped E2E update channel."
  ],
  [
    workflow.includes("android-label: android-10") &&
      workflow.includes("android-label: android-15") &&
      workflow.includes("needs.classify-user-changes.outputs.ota == 'true'") &&
      workflow.includes("needs.user-authenticated-journey.outputs.apk_rebuilt == 'true'"),
    "OTA-only updates must still run the Android 10 and Android 15 compatibility journeys."
  ],
  [
    workflow.includes("if: steps.validate-user-apk.outputs.reusable != 'true'") &&
      workflow.includes("./gradlew --no-daemon --build-cache --stacktrace assembleRelease"),
    "The disposable APK build must be conditional on the compatible APK cache being unavailable."
  ],
  [
    journeySource.includes("wait_for_android_hostname_resolution(\"u.expo.dev\")") &&
      journeySource.includes("ANDROID_OTA_DNS_READY") &&
      journeySource.includes("ANDROID_TEST_INFRA_FAILURE"),
    "The Android journey must prove Expo Updates DNS is available before its first OTA check and report a bounded infrastructure failure when it is not."
  ],
  [
    journeySource.includes("require_current_dashboard_tab(initial_home_text)") &&
      journeySource.includes("refusing positional fallback because it could tap the legacy Activity tab"),
    "The authenticated journey must reject a stale embedded Activity bundle before any Dashboard coordinate fallback."
  ],
  [
    workflow.includes("group: afcon360-user-mobile-" + "$" + "{{ github.event.pull_request.number || github.ref }}") &&
      workflow.includes("cancel-in-progress: true"),
    "A newer User PR commit must supersede stale test matrices; the native-fingerprint APK cache, not an obsolete run, preserves reusable binaries."
  ]
];

let failed = false;
for (const [passed, message] of checks) {
  console.log((passed ? "PASS: " : "FAIL: ") + message);
  if (!passed) failed = true;
}

if (failed) {
  process.exitCode = 1;
} else {
  console.log("User OTA delivery policy contract passed.");
}
