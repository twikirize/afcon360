import fs from "node:fs";
import path from "node:path";

const root = process.cwd();
const read = relative => fs.readFileSync(path.join(root, relative), "utf8");
const pkg = JSON.parse(read("apps/user/package.json"));
const workflow = read("../.github/workflows/mobile-workspace.yml");
const jestConfig = read("apps/user/jest.config.js");
const lockfile = read("pnpm-lock.yaml");
const typecheckJobStart = workflow.indexOf("  mobile-typecheck:");
const typecheckJobEnd = workflow.indexOf("\n  publish-preview-ota:", typecheckJobStart);
const mobileTypecheckWorkflow = workflow.slice(typecheckJobStart, typecheckJobEnd);

const testFiles = [
  "apps/user/tests/unit/feedUtils.test.ts",
  "apps/user/tests/unit/ride-utils.test.ts",
  "apps/user/tests/components/PamojaScreen.test.tsx",
  "apps/user/tests/integration/router.test.tsx",
  "apps/user/tests/integration/mobile-auth-client.test.ts",
  "apps/user/tests/integration/offline-repositories.test.ts"
];

const checks = [
  ["User package exposes a deterministic CI Jest command", pkg.scripts?.test === "jest --ci --maxWorkers=2"],
  ["User typecheck job installs from the committed lockfile in frozen mode", mobileTypecheckWorkflow.includes("pnpm install --frozen-lockfile") && !mobileTypecheckWorkflow.includes("pnpm install --no-frozen-lockfile") && !workflow.includes("user-test-foundation-lockfile-bootstrap") && !workflow.includes("commit-user-test-lockfile")],
  ["pnpm lockfile pins SDK-compatible Jest, RNTL and React 19 test renderer", lockfile.includes("'@testing-library/react-native@14.2.0':") && lockfile.includes("jest-expo@58.0.18:") && lockfile.includes("jest@30.5.2:") && lockfile.includes("test-renderer@1.3.4(")],
  ["jest-expo is declared for the installed Expo SDK", typeof pkg.devDependencies?.["jest-expo"] === "string" && /^~58\./.test(pkg.devDependencies["jest-expo"])],
  ["Jest 30 and React Native Testing Library 14 are declared", /^\^30\./.test(pkg.devDependencies?.jest ?? "") && /^\^14\./.test(pkg.devDependencies?.["@testing-library/react-native"] ?? "")],
  ["RNTL uses the React 19-compatible test-renderer package", /^~1\./.test(pkg.devDependencies?.["test-renderer"] ?? "") && !("react-test-renderer" in (pkg.devDependencies ?? {}))],
  ["Jest preset is jest-expo and tests live outside the Expo Router app tree", /preset:\s*"jest-expo"/.test(jestConfig) && /<rootDir>\/tests\//.test(jestConfig) && !/app\//.test(jestConfig)],
  ["Jest CI command is wired into mobile workspace CI before bundle export", workflow.indexOf("Run User unit, component and Router tests") >= 0 && workflow.indexOf("Run User unit, component and Router tests") < workflow.indexOf("Bundle User app for Android and iOS")],
  ["Test-only code and app devDependencies are not classified as native or OTA payloads", workflow.includes("testOnlyPath") && workflow.includes("mobile/apps/user/tests/") && workflow.includes("isUserPackageRuntimeChange") && workflow.includes('path.endswith("/package.json") and path != "mobile/apps/user/package.json"') && workflow.includes("runtime_lock_change")],
  ["Runtime lock comparison ignores pnpm peer hashes but preserves resolved package versions", workflow.includes('resolved_version = value.strip().split("(", 1)[0]') && workflow.includes('line = prefix + "version: " + resolved_version')],
  ["Unit test and contract scripts do not trigger emulator qualification", workflow.includes("e2e_harness_paths") && workflow.includes('"mobile/scripts/verify-user-authenticated-" + "journey.py"') && !workflow.includes('path.startswith("mobile/scripts/")')],
  ...testFiles.map(file => [`Test file exists: ${file}`, fs.existsSync(path.join(root, file))])
];

let failed = false;
for (const [label, passed] of checks) {
  console.log(`${passed ? "PASS" : "FAIL"} ${label}`);
  if (!passed) failed = true;
}
if (failed) process.exit(1);
console.log(`PASS ${checks.length} User testing-foundation contracts`);
