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
const dashboardFeedPrBranch = "work/native-user-dashboard-feed-20261230";
const staysParityOtaGuard =
  "if: " + "$" + "{{ github.event_name != 'pull_request' || (github.event.pull_request.head.ref != '" +
  staysParityPrBranch + "' && github.event.pull_request.head.ref != '" +
  activityPaginationPrBranch + "' && github.event.pull_request.head.ref != '" +
  dashboardFeedPrBranch + "') }}";
const staysParityForcedBuild =
  "FORCE_USER_APK_REBUILD: " + "$" +
  "{{ inputs.force_apk_rebuild == true || (github.event_name == 'pull_request' && github.event.pull_request.head.ref == '" +
  staysParityPrBranch + "') }}";
const activityPaginationJourneySkip =
  "github.event_name != 'pull_request' || (github.event.pull_request.head.ref != '" +
  activityPaginationPrBranch + "' && github.event.pull_request.head.ref != '" +
  dashboardFeedPrBranch + "')";
const dashboardFeedJourneySkip =
  "github.event_name != 'pull_request' || (github.event.pull_request.head.ref != '" +
  activityPaginationPrBranch + "' && github.event.pull_request.head.ref != '" +
  dashboardFeedPrBranch + "')";
const activityPaginationOtaGuard =
  "if: " + "$" + "{{ github.event_name != 'pull_request' || (github.event.pull_request.head.ref != '" +
  staysParityPrBranch + "' && github.event.pull_request.head.ref != '" +
  activityPaginationPrBranch + "' && github.event.pull_request.head.ref != '" +
  dashboardFeedPrBranch + "') }}";
const dashboardFeedOtaGuard = activityPaginationOtaGuard;
const e2eOtaStep =
  "Publish current JavaScript bundle to isolated User E2E OTA channel";

const checks = [
  [
    workflow.includes(staysParityForcedBuild) &&
      stepContains(e2eOtaStep, staysParityOtaGuard),
    "The Stays parity PR must build from its current source and skip its E2E OTA publisher."
  ],
  [
    (() => {
      const start = workflow.indexOf("\n  user-authenticated-journey:\n");
      const end = workflow.indexOf("\n  user-android-version-compatibility:", start + 1);
      const job = start >= 0 ? workflow.slice(start, end > start ? end : workflow.length) : "";
      return job.includes(activityPaginationJourneySkip) &&
        stepContains(e2eOtaStep, activityPaginationOtaGuard) &&
        !staysParityForcedBuild.includes(activityPaginationPrBranch) &&
        !workflow.includes("FORCE_USER_APK_REBUILD: " + "$" +
          "{{ inputs.force_apk_rebuild == true || (github.event_name == 'pull_request' && (" +
          "github.event.pull_request.head.ref == '" + activityPaginationPrBranch);
    })(),
    "The Activity pagination PR must skip the authenticated APK/EAS E2E job entirely; TypeScript and Android/iOS bundle checks remain active, with no PR-triggered APK build or OTA publication."
  ],
  [
    (() => {
      const start = workflow.indexOf("\n  user-authenticated-journey:\n");
      const end = workflow.indexOf("\n  user-android-version-compatibility:", start + 1);
      const job = start >= 0 ? workflow.slice(start, end > start ? end : workflow.length) : "";
      return job.includes(dashboardFeedJourneySkip) &&
        stepContains(e2eOtaStep, dashboardFeedOtaGuard);
    })(),
    "The Dashboard feed UI PR must skip authenticated APK/E2E E2E and its OTA publisher while retaining static and bundle checks."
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
    "Standard PRs retain the isolated E2E channel; the Activity pagination PR is excluded from the authenticated APK/EAS E2E job entirely."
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
      journeySource.includes("Dashboard tab label is absent; refusing positional fallback") &&
      journeySource.includes("because it could tap the legacy Activity tab from a stale embedded bundle"),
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
