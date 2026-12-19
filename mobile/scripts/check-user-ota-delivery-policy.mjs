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

const channelEnvLine = "AFCON360_USER_E2E_UPDATE_CHANNEL: " + "$" + "{{ steps.user-e2e-channel.outputs.channel }}";

function stepContains(stepName, expected) {
  const start = workflow.indexOf("- name: " + stepName);
  if (start < 0) return false;
  const next = workflow.indexOf("\n      - name:", start + 1);
  const block = workflow.slice(start, next < 0 ? workflow.length : next);
  return block.includes(expected);
}

const staysParityPrBranch = "feat/native-user-accommodation-parity-20261218";
const staysParityOtaGuard =
  "if: " + "$" + "{{ github.event_name != 'pull_request' || github.event.pull_request.head.ref != '" +
  staysParityPrBranch + "' }}";
const staysParityForcedBuild =
  "FORCE_USER_APK_REBUILD: " + "$" +
  "{{ inputs.force_apk_rebuild == true || (github.event_name == 'pull_request' && github.event.pull_request.head.ref == '" +
  staysParityPrBranch + "') }}";
const staysParityOtaStep =
  "Publish current JavaScript bundle to isolated User E2E OTA channel";

const checks = [
  [
    (
      workflow.includes("FORCE_USER_APK_REBUILD: " + "$" + "{{ inputs.force_apk_rebuild == true }}") ||
      (
        workflow.includes(staysParityForcedBuild) &&
        stepContains(staysParityOtaStep, staysParityOtaGuard) &&
        workflow.includes("A fresh disposable User APK build was explicitly requested.")
      )
    ) &&
      !workflow.includes("FORCE_USER_APK_REBUILD: " + "$" + "{{ github.event_name == 'pull_request' || inputs.force_apk_rebuild"),
    "PRs must keep native-fingerprint APK reuse by default; the Stays parity PR may build a disposable source-current APK only because its E2E OTA publisher is explicitly disabled."
  ],
  [
    workflow.includes("channel-" + "$" + "{AFCON360_USER_E2E_UPDATE_CHANNEL}-native-$FINGERPRINT"),
    "The APK cache key must include the stable embedded E2E channel and native fingerprint."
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
    "Every authenticated journey must publish its exact JS bundle to the PR-isolated branch behind the shared E2E channel."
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
