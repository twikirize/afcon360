import fs from "node:fs";
import path from "node:path";

const root = path.resolve(process.cwd(), "..");
const shared = fs.readFileSync(path.join(root, ".github/workflows/shared-user-preview-ota.yml"), "utf8");
const automatic = fs.readFileSync(path.join(root, ".github/workflows/user-preview-ota-update.yml"), "utf8");
const manual = fs.readFileSync(path.join(root, ".github/workflows/mobile-workspace.yml"), "utf8");
const releaseGuide = fs.readFileSync(path.join(root, "mobile/docs/update_apk.md"), "utf8");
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

check("shared workflow is callable via workflow_call", includes(shared, "workflow_call:"));
check("automatic publisher calls the shared workflow", includes(automatic, "uses: " + reusable));
check("manual publisher calls the same shared workflow", includes(manual, "uses: " + reusable));
check("automatic route is push-only on canonical User branch", includes(automatic, "branches:\n      - feat/native-user-app-integration-20261108") && !includes(automatic, "workflow_dispatch:"));
check("manual route requires workflow_dispatch and explicit publish flag", includes(manual, "publish_preview_ota:") && includes(manual, "inputs.publish_preview_ota == true"));
check("manual publisher waits for classifier, typecheck and pre-build tests", includes(manual, "needs: [classify-user-changes, mobile-typecheck, user-prebuild-tests]"));
check("both routes pass the same public EAS project variable", includes(automatic, "eas_project_id: " + gh + " vars.AFCON360_USER_EAS_PROJECT_ID }}") && includes(manual, "eas_project_id: " + gh + " vars.AFCON360_USER_EAS_PROJECT_ID }}"));
check("both routes pass the same Expo publishing secret", includes(automatic, "EXPO_TOKEN: " + gh + " secrets.EXPO_TOKEN }}") && includes(manual, "EXPO_TOKEN: " + gh + " secrets.EXPO_TOKEN }}"));
check("automatic route uses the push before-SHA for full change classification", includes(automatic, "base_sha: " + gh + " github.event.before }}"));
check("manual route exposes a base-SHA override for multi-commit dispatches", includes(manual, "ota_base_sha:") && includes(manual, "base_sha: " + gh + " inputs.ota_base_sha }}"));
check("manual route exposes an explicit republish override", includes(manual, "force_preview_ota_republish:") && includes(manual, "force_republish: " + gh + " inputs.force_preview_ota_republish }}"));
check("shared classifier compares the selected base to the exact selected source", includes(shared, 'git diff --name-only "$BASE" "$SOURCE"') && includes(shared, 'git merge-base --is-ancestor "$BASE" "$SOURCE"'));
check("shared classifier blocks native-incompatible files", includes(shared, "native_exact") && includes(shared, "native_prefixes") && includes(shared, "native_extensions"));
check("shared classifier narrowly exempts only the reviewed PR-scoped E2E app.config change", includes(shared, "app_config_change_is_e2e_only") && includes(shared, "AFCON360_USER_E2E_UPDATE_CHANNEL") && includes(shared, "changed_lines") && includes(shared, "allowed_e2e_lines") && includes(shared, "e2e_app_config_exempted"));
check("shared classifier exempts metadata/scripts-only package.json edits but not dependency fields", includes(shared, "metadata_only_keys") && includes(shared, "manifest_change_is_metadata_only") && includes(shared, "changed_keys.issubset(metadata_only_keys)") && !includes(shared, '"dependencies"'));
check("shared release gates typecheck and export both platforms", includes(shared, "pnpm user:typecheck") && includes(shared, "--platform android") && includes(shared, "--platform ios"));
check("shared release gates verify the pinned installed Preview runtime", includes(shared, 'EXPECTED_PREVIEW_RUNTIME_VERSION: "1.0.3"') && includes(shared, "runtimeMatchesInstalledPreview") && includes(shared, 'runtimePolicyUsesAppVersion: config.runtimeVersion?.policy === "appVersion"'));
check("shared release procedure treats Expo dependency drift as advisory, not blocking", includes(shared, "if pnpm --filter @afcon360/user-app exec expo install --check; then") && includes(shared, "::warning::Expo reports newer recommended patch versions") && includes(shared, '>> "$GITHUB_STEP_SUMMARY"'));
check("pre-PR contract records why Expo dependency drift is advisory", includes(prePr, "reported and does not block") && includes(prePr, "the committed lockfile still pins"));
check("shared release gates enforce Preview identity and live API", includes(shared, "AFCON360 Preview") && includes(shared, "https://www.pamoja.space") && includes(shared, 'requestHeaders?.["expo-channel-name"]'));
check("both entry paths serialize on one Preview release lane", includes(shared, "group: afcon360-user-preview-ota"));
check("shared release checks the documented EAS currentPage history before publishing", includes(shared, "eas-cli@latest update:list") && includes(shared, "root.currentPage") && includes(shared, "duplicate=true") && includes(shared, "FORCE_REPUBLISH"));
const publishCommand = "npx --yes eas-cli@latest update " + String.fromCharCode(92) + "\n            --channel preview";
check("exactly one publisher command exists in shared procedure", shared.includes(publishCommand) && shared.indexOf(publishCommand) === shared.lastIndexOf(publishCommand));
const manualPublisherStart = manual.indexOf("  publish-preview-ota:");
const manualPublisherEnd = manual.indexOf("  user-prebuild-tests:", manualPublisherStart);
const manualPublisherJob = manualPublisherStart >= 0 && manualPublisherEnd > manualPublisherStart
  ? manual.slice(manualPublisherStart, manualPublisherEnd)
  : "";
check("Preview publisher wrappers delegate instead of publishing directly",
  !includes(automatic, "eas-cli@latest update") &&
  Boolean(manualPublisherJob) &&
  !includes(manualPublisherJob, "eas-cli@latest update"));
check("update guide explains both publishers and duplicate protection", includes(releaseGuide, "Automatic publishing") && includes(releaseGuide, "Manual publishing") && includes(releaseGuide, "force_preview_ota_republish"));
check("update guide distinguishes OTA from Metro and disposable APK tests", releaseGuide.toLowerCase().includes("no metro") && includes(releaseGuide, "disposable APK"));
check("update guide states backend assets are not delivered by OTA", includes(releaseGuide, "Flask") && releaseGuide.toLowerCase().includes("backend changes are separate"));
check("pre-PR checklist describes the shared dual-publisher contract", includes(prePr, "shared-user-preview-ota.yml") && includes(prePr, "force_preview_ota_republish"));
check("actionlint parses both callers and the shared reusable workflow", includes(workflowValidator, ".github/workflows/user-preview-ota-update.yml") && includes(workflowValidator, ".github/workflows/shared-user-preview-ota.yml"));

if (failures.length) {
  console.error("\nPreview OTA publisher contract failed " + failures.length + " check(s).");
  process.exit(1);
}
console.log("\nPASS: automatic and manual Preview OTA publishers follow one shared release contract.");
