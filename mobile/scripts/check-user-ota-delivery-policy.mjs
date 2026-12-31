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
    "The APK cache key must use the PR-scoped E2E channel, native fingerprint and recipe only; JS bundle changes must not force a native APK rebuild."
  ],
  [
    workflow.includes("e2e_update_channel=$USER_E2E_UPDATE_CHANNEL"),
    "Cached APK metadata must record the E2E channel embedded in its manifest."
  ],
  [
    workflow.includes('LANE="pr-$PR_NUMBER"') &&
      workflow.includes('CHANNEL="afcon360-user-e2e-$LANE"') &&
      workflow.includes('BRANCH="$CHANNEL"') &&
      workflow.includes('[[ ! "$CHANNEL" =~ ^afcon360-user-e2e-(pr-[0-9]+|ref-[0-9a-f]{10})$ ]]') &&
      workflow.includes('[[ "$BRANCH" != "$CHANNEL" ]]') &&
      workflow.includes("group: afcon360-user-mobile-${{ github.event.pull_request.number || github.ref }}") &&
      !workflow.includes("group: afcon360-user-e2e-shared-channel"),
    "Each PR owns an isolated EAS E2E channel; same-PR runs remain serialized."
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
    "The E2E APK must embed the PR-scoped EAS channel supplied by the workflow."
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
      workflow.includes("needs.classify-user-changes.outputs.e2e_harness == 'true'") &&
      workflow.includes("needs.user-authenticated-journey.outputs.apk_rebuilt == 'true'"),
    "OTA-compatible and verifier/harness changes trigger the compatibility matrix."
  ],
  [
    workflow.includes("if: steps.validate-user-apk.outputs.reusable != 'true'") &&
      workflow.includes("./gradlew --no-daemon --build-cache --stacktrace assembleRelease"),
    "The disposable APK build must be conditional on the compatible APK cache being unavailable."
  ],
  [
    workflow.includes("group: afcon360-user-mobile-${{ github.event.pull_request.number || github.ref }}") &&
      workflow.includes("cancel-in-progress: true") &&
      workflow.includes('LANE="pr-$PR_NUMBER"') &&
      workflow.includes('CHANNEL="afcon360-user-e2e-$LANE"') &&
      workflow.includes('BRANCH="$CHANNEL"'),
    "Newer same-PR commits supersede old runs; different PRs retain independent EAS channels."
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
  [
    workflow.includes("afcon360-user-static-qualification-v1-") &&
      workflow.includes("afcon360-user-prebuild-qualification-v1-") &&
      workflow.includes("static_qualification_reuse") &&
      workflow.includes("prebuild_qualification_reuse") &&
      workflow.includes("backend_main_sha"),
    "Static and backend pre-build test results are reusable only through exact validated manifests and pinned backend revision."
  ],
  [
    workflow.includes("afcon360-user-android-matrix-qualification-v1-") &&
      workflow.includes("user-android-matrix-cache-check") &&
      workflow.includes("all_lanes_passed") &&
      workflow.includes("protected_api_checks_verified") &&
      workflow.includes("server_side_logout_verified"),
    "The complete matrix is reusable only when every lane, protected API check and logout assertion previously passed."
  ],
  [
    workflow.includes("afcon360-user-android-lane-qualification-v1-") &&
      workflow.includes("steps.lane-qualification-reuse.outputs.reuse") &&
      workflow.includes("afcon360-user-emulator-v2-") &&
      workflow.includes("matrix.system-image-api-level"),
    "Individual Android lanes and system images are cached by exact lane inputs."
  ],
  [
    workflow.includes("outputs.runner_image") &&
      workflow.includes("ImageVersion") &&
      workflow.includes("Verify static runner matches qualification fingerprint") &&
      workflow.includes("Verify pre-build runner matches qualification fingerprint") &&
      workflow.includes("Android lane runner image differs from the qualification fingerprint."),
    "Static, backend and Android test-result caches are bound to the exact runner image that executed the tests."
  ],
  [
    workflow.includes("outputs.runner_image") &&
      workflow.includes("ImageVersion") &&
      workflow.includes("Verify static runner matches qualification fingerprint") &&
      workflow.includes("Verify pre-build runner matches qualification fingerprint"),
    "Static and backend result reuse is tied to the exact hosted-runner image on which the suites execute."
  ],
  [
    (() => {
      const a=workflow.indexOf("\n  user-authenticated-journey:\n");
      const b=workflow.indexOf("\n  user-android-matrix-cache-check:\n",a+1);
      const c=workflow.indexOf("\n  user-android-version-compatibility:\n",b+1);
      const d=workflow.indexOf("\n  record-user-android-matrix-qualification:\n",c+1);
      const primary=a>=0&&b>a?workflow.slice(a,b):"";
      const matrix=c>=0&&d>c?workflow.slice(c,d):"";
      return primary.includes("api-level: 36") &&
        !matrix.includes("android-label: android-16") &&
        !matrix.includes("api-level: '36'");
    })(),
    "The primary API36 journey remains mandatory and the matrix no longer repeats API36."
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
