import fs from "node:fs";
import path from "node:path";

const root = path.resolve(process.cwd(), "..");
const shared = fs.readFileSync(path.join(root, ".github/workflows/shared-user-preview-ota.yml"), "utf8");
const orchestrator = fs.readFileSync(path.join(root, ".github/workflows/mobile-workspace.yml"), "utf8");
const releaseGuide = fs.readFileSync(path.join(root, "mobile/docs/update_apk.md"), "utf8");
const testingGuide = fs.readFileSync(path.join(root, "mobile/apps/user/TESTING.md"), "utf8");
const prePr = fs.readFileSync(path.join(root, "docs/engineering/PRE_PR_CHECKS.md"), "utf8");
const workflowValidator = fs.readFileSync(path.join(root, ".github/workflows/validate-mobile-workflow.yml"), "utf8");

const failures = [];
function check(label, condition) {
  console.log((condition ? "PASS " : "FAIL ") + label);
  if (!condition) failures.push(label);
}
function includes(source, fragment) {
  return source.includes(fragment);
}
const reusable = "./.github/workflows/shared-user-preview-ota.yml";
const gh = "$" + "{{";
const legacyAutomaticPath = path.join(root, ".github/workflows/user-preview-ota-update.yml");
const publisherStart = orchestrator.indexOf("  publish-preview-ota:");
const publisherEnd = orchestrator.indexOf("\n  user-prebuild-tests:", publisherStart);
const publisherJob = publisherStart >= 0 && publisherEnd > publisherStart
  ? orchestrator.slice(publisherStart, publisherEnd)
  : "";
const readinessStart = orchestrator.indexOf("  preview-ota-readiness:");
const readinessEnd = orchestrator.indexOf("\n  build-user-dev-apk:", readinessStart);
const readinessJob = readinessStart >= 0 && readinessEnd > readinessStart
  ? orchestrator.slice(readinessStart, readinessEnd)
  : "";

check("shared workflow is callable via workflow_call", includes(shared, "workflow_call:"));
check("Mobile workspace CI is the single automatic/manual release orchestrator", Boolean(publisherJob) && includes(publisherJob, "uses: " + reusable));
check("automatic publishing is limited to a canonical-branch push", includes(publisherJob, "github.event_name == 'push'") && includes(publisherJob, "github.ref_name == 'feat/native-user-app-integration-20261108'"));
check("manual publishing requires an explicit canonical-branch dispatch flag", includes(orchestrator, "publish_preview_ota:") && includes(publisherJob, "github.event_name == 'workflow_dispatch'") && includes(publisherJob, "inputs.publish_preview_ota == true"));
check("publisher waits for the Preview readiness gate", includes(publisherJob, "needs: [classify-user-changes, preview-ota-readiness]") && includes(publisherJob, "needs.preview-ota-readiness.result == 'success'"));
check("readiness gate depends on fast tests, backend, APK journey and Android matrix", includes(readinessJob, "classify-user-changes") && includes(readinessJob, "mobile-typecheck") && includes(readinessJob, "user-prebuild-tests") && includes(readinessJob, "user-authenticated-journey") && includes(readinessJob, "user-android-version-compatibility"));
check("readiness requires a staged checksum-verified APK", includes(readinessJob, "apk_ready") && includes(readinessJob, 'APK_READY" != "true"') && includes(readinessJob, "checksum-verified APK"));
check("readiness requires successful Jest/typecheck/bundle and backend integration", includes(readinessJob, "MOBILE_TYPECHECK_RESULT") && includes(readinessJob, "BACKEND_RESULT") && includes(readinessJob, "require_success"));
check("readiness requires the primary authenticated Android emulator journey", includes(readinessJob, "APK_JOURNEY_RESULT") && includes(readinessJob, "Authenticated Android emulator journey"));
check("wider Android matrix is required only for a newly built APK", includes(readinessJob, "APK_REBUILT") && includes(readinessJob, "ANDROID_MATRIX_RESULT") && includes(readinessJob, "newly built APK") && includes(orchestrator, "needs.user-authenticated-journey.outputs.apk_rebuilt == 'true' &&") && !includes(orchestrator.slice(orchestrator.indexOf("  user-android-version-compatibility:"), readinessStart), "outputs.ota == 'true'"));
check("automatic and manual routes pass the same EAS project variable", includes(publisherJob, "eas_project_id: " + gh + " vars.AFCON360_USER_EAS_PROJECT_ID }}"));
check("automatic and manual routes pass the same Expo publishing secret", includes(publisherJob, "EXPO_TOKEN: " + gh + " secrets.EXPO_TOKEN }}"));
check("publisher selects the exact workflow SHA and correct automatic/manual base", includes(publisherJob, "source_sha: " + gh + " github.sha }}") && includes(publisherJob, "github.event.before") && includes(publisherJob, "inputs.ota_base_sha"));
check("manual publisher retains an explicit duplicate-republish override", includes(orchestrator, "force_preview_ota_republish:") && includes(publisherJob, "inputs.force_preview_ota_republish == true"));
check("the standalone push publisher that bypassed Mobile workspace CI is removed", !fs.existsSync(legacyAutomaticPath));
check("shared classifier compares the selected base to the exact selected source", includes(shared, 'git diff --name-only "$BASE" "$SOURCE"') && includes(shared, 'git merge-base --is-ancestor "$BASE" "$SOURCE"'));
check("shared classifier blocks native-incompatible files", includes(shared, "native_exact") && includes(shared, "native_prefixes") && includes(shared, "native_extensions"));
check("shared classifier narrowly exempts only the reviewed PR-scoped E2E app.config change", includes(shared, "app_config_change_is_e2e_only") && includes(shared, "AFCON360_USER_E2E_UPDATE_CHANNEL") && includes(shared, "changed_lines") && includes(shared, "allowed_e2e_lines") && includes(shared, "e2e_app_config_exempted"));
check("shared classifier exempts metadata/scripts-only package.json edits but not dependency fields", includes(shared, "metadata_only_keys") && includes(shared, "manifest_change_is_metadata_only") && includes(shared, "changed_keys.issubset(metadata_only_keys)") && !includes(shared, '"dependencies"'));
check("Mobile workspace CI owns typecheck and Android/iOS bundle exports", includes(orchestrator, "pnpm user:typecheck") && includes(orchestrator, "--platform android") && includes(orchestrator, "--platform ios"));
const dependencyInstallCommands = [
  ...orchestrator.split(String.fromCharCode(10)),
  ...shared.split(String.fromCharCode(10))
].filter(line => line.includes("pnpm install"));
check(
  "all Native User CI dependency installs use a frozen lockfile and prefer the restored package cache",
  dependencyInstallCommands.length === 6 &&
    dependencyInstallCommands.every(command => command.includes("--frozen-lockfile") && command.includes("--prefer-offline")) &&
    !orchestrator.includes("--no-frozen-lockfile") &&
    !shared.includes("--no-frozen-lockfile")
);
check("shared release stage uses a frozen lockfile and does not repeat fast or bundle gates", includes(shared, "pnpm install --frozen-lockfile") && !includes(shared, "pnpm user:typecheck") && !includes(shared, "--platform android") && !includes(shared, "--platform ios"));
check("shared release gate verifies the pinned installed Preview runtime", includes(shared, 'EXPECTED_PREVIEW_RUNTIME_VERSION: "1.0.3"') && includes(shared, "runtimeMatchesInstalledPreview") && includes(shared, 'runtimePolicyUsesAppVersion: config.runtimeVersion?.policy === "appVersion"'));
check("shared release gate enforces Preview identity and live API", includes(shared, "AFCON360 Preview") && includes(shared, "https://www.pamoja.space") && includes(shared, 'requestHeaders?.["expo-channel-name"]'));
check("automatic and manual publication share one serialized Preview release lane", includes(shared, "group: afcon360-user-preview-ota"));
check("shared release checks the documented EAS currentPage history before publishing", includes(shared, "eas-cli@latest update:list") && includes(shared, "root.currentPage") && includes(shared, "duplicate=true") && includes(shared, "FORCE_REPUBLISH"));
const publishCommand = "npx --yes eas-cli@latest update " + String.fromCharCode(92) + "\n            --channel preview";
check("exactly one stable Preview publisher command exists in the shared procedure", shared.includes(publishCommand) && shared.indexOf(publishCommand) === shared.lastIndexOf(publishCommand));
const e2ePublishStart = orchestrator.indexOf("Publish current JavaScript bundle to isolated User E2E OTA channel");
const e2ePublishEnd = orchestrator.indexOf("Upload verified APK for independent Android compatibility matrix", e2ePublishStart);
const e2ePublishJob = e2ePublishStart >= 0 && e2ePublishEnd > e2ePublishStart
  ? orchestrator.slice(e2ePublishStart, e2ePublishEnd)
  : "";
check("only the shared release stage publishes to stable Preview; E2E OTA stays isolated", Boolean(e2ePublishJob) && includes(e2ePublishJob, 'CHANNEL="$AFCON360_USER_E2E_UPDATE_CHANNEL"') && includes(e2ePublishJob, '--branch "$BRANCH"') && !includes(orchestrator, "--channel preview") && includes(shared, "--channel preview"));
check("operational guide documents the full qualification sequence before Preview publish", includes(releaseGuide, "Backend integration") && includes(releaseGuide, "APK qualification") && includes(releaseGuide, "Device qualification") && includes(releaseGuide, "Readiness gate"));
check("testing guide documents fast-to-backend-to-device qualification and test-only skips", includes(testingGuide, "CI delivery qualification") && includes(testingGuide, "PR/ref-isolated") && includes(testingGuide, "Test-only changes intentionally stop"));
check("pre-PR checklist records the shared publishing contract", includes(prePr, "shared-user-preview-ota.yml") && includes(prePr, "force_preview_ota_republish"));
check("actionlint validates the orchestrator and shared reusable release workflow", includes(workflowValidator, ".github/workflows/mobile-workspace.yml") && includes(workflowValidator, ".github/workflows/shared-user-preview-ota.yml") && !includes(workflowValidator, ".github/workflows/user-preview-ota-update.yml"));

if (failures.length) {
  console.error("\nPreview OTA orchestrator contract failed " + failures.length + " check(s).");
  process.exit(1);
}
console.log("\nPASS: Native User qualification and stable Preview publishing use one gated release orchestrator.");
