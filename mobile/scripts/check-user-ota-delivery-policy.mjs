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
const journeyTests = fs.readFileSync(
  path.join(mobileRoot, "scripts/test-user-authenticated-journey.py"),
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

const staysParityPrBranch = "feat/native-user-accommodation-parity-20261218";
const activityPaginationPrBranch = "work/native-user-activity-pagination-20261230";
const noOtaPrBranches = [staysParityPrBranch, activityPaginationPrBranch];
const noOtaBranchExpression = noOtaPrBranches
  .map(branch => "github.event.pull_request.head.ref == '" + branch + "'")
  .join(" || ");
const noOtaOtaGuard =
  "if: " + "$" + "{{ github.event_name != 'pull_request' || (" +
  noOtaPrBranches
    .map(branch => "github.event.pull_request.head.ref != '" + branch + "'")
    .join(" && ") + ") }}";
const noOtaForcedBuild =
  "FORCE_USER_APK_REBUILD: " + "$" +
  "{{ inputs.force_apk_rebuild == true || (github.event_name == 'pull_request' && (" +
  noOtaBranchExpression + ")) }}";
const noOtaE2eStep =
  "Publish current JavaScript bundle to isolated User E2E OTA channel";

const checks = [
  [
    workflow.includes(noOtaForcedBuild) &&
      stepContains(noOtaE2eStep, noOtaOtaGuard) &&
      workflow.includes("A fresh disposable User APK build was explicitly requested.") &&
      noOtaPrBranches.every(branch => workflow.includes(branch)),
    "Standard PRs must retain native-fingerprint APK reuse and the isolated E2E OTA lane; explicitly designated no-OTA PRs must build a disposable APK from their source and skip EAS publication."
  ],
  [
    workflow.includes("afcon360-user-e2e-apk-recipe-") &&
      workflow.includes("channel-" + "$" + "{AFCON360_USER_E2E_UPDATE_CHANNEL}-native-$FINGERPRINT") &&
      !workflow.includes("JS_FINGERPRINT") &&
      !workflow.includes("js_bundle_fingerprint="),
    "The APK cache key must use the stable E2E channel, native fingerprint and recipe only; JS bundle changes must not force a native APK rebuild."
  ],
  [
    workflow.includes("e2e_update_channel=$USER_E2E_UPDATE_CHANNEL"),
    "Cached APK metadata must record the E2E channel embedded in its manifest."
  ],
  [
    workflow.includes('LANE="pr-$PR_NUMBER"') &&
      workflow.includes('CHANNEL="afcon360-user-e2e"') &&
      workflow.includes('BRANCH="afcon360-user-e2e-$LANE"') &&
      workflow.includes("group: afcon360-user-e2e-shared-channel"),
    "Each PR must use an isolated EAS branch behind one serialized, stable APK channel."
  ],
  [
    workflow.includes('--branch "$BRANCH"') &&
      workflow.includes('channel:edit "$CHANNEL" --branch "$BRANCH"') &&
      workflow.includes("AFCON360_USER_E2E_UPDATE_CHANNEL: " + "$" + "{{ steps.user-e2e-channel.outputs.channel }}"),
    "The isolated E2E channel and branch must remain available for standard PRs; no-OTA exceptions are checked separately and use a source-current disposable APK."
  ],
  [
    appConfig.includes("process.env.AFCON360_USER_E2E_UPDATE_CHANNEL?.trim()") &&
      appConfig.includes("? e2eUpdateChannel"),
    "The E2E APK must embed the stable shared EAS channel used by all reusable test binaries."
  ],
  [
    stepContains("Generate a fresh User APK pointing only to the disposable local API", channelEnvLine) &&
      stepContains("Build isolated User release APK", channelEnvLine),
    "Both Expo prebuild and Gradle bundling must embed the same stable E2E update channel."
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
    workflow.includes("group: afcon360-user-e2e-shared-channel") &&
      workflow.includes("cancel-in-progress: false"),
    "The stable E2E channel must be serialized while a PR branch is mapped and tested."
  ],
  [
    journeySource.includes('wait_for_android_hostname_resolution("u.expo.dev")') &&
      journeySource.includes("ANDROID_OTA_DNS_READY") &&
      journeySource.includes("ANDROID_TEST_INFRA_FAILURE"),
    "The Android journey must prove OTA DNS readiness before app launch and fail as infrastructure when DNS never resolves."
  ],
  [
    journeySource.includes("require_current_dashboard_tab(initial_home_text)") &&
      journeySource.includes("refusing positional fallback because it could tap the legacy Activity tab"),
    "The journey must reject a stale embedded Activity bundle before any Dashboard coordinate fallback."
  ],
  [
    journeyTests.includes("test_waits_for_two_dns_resolutions_before_app_launch") &&
      journeyTests.includes("test_transient_dns_failure_retries_until_hostname_resolves") &&
      journeyTests.includes("test_dns_never_ready_fails_as_infrastructure_not_app_success"),
    "The OTA DNS readiness helper must have success, retry and bounded-failure unit tests."
  ],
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
