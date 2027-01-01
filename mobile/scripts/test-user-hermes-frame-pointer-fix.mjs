#!/usr/bin/env node
"use strict";

import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const mobileRoot = path.resolve(scriptDir, "..");
const appRoot = path.join(mobileRoot, "apps/user");
const repoRoot = path.resolve(mobileRoot, "..");
const require = createRequire(import.meta.url);
const pluginPath = path.join(appRoot, "plugins/withHermesGwpAsanFramePointers.js");
const plugin = require(pluginPath);
const helpers = plugin.__test;

assert.ok(helpers, "Hermes GWP-ASan plugin must expose deterministic test helpers.");

const initialSettings = [
  "pluginManagement {",
  "  repositories {",
  "    google()",
  "    mavenCentral()",
  "  }",
  "}",
  "",
  "dependencyResolutionManagement {",
  "  repositories {",
  "    google()",
  "    mavenCentral()",
  "  }",
  "}",
  ""
].join("\n");

const patchedSettings = helpers.upsertSettingsBlock(initialSettings);
assert.ok(
  patchedSettings.includes('substitute(module("com.facebook.react:hermes-android")).using(project(":packages:react-native:ReactAndroid:hermes-engine"))'),
  "Source build must substitute the Hermes V1 Android artifact with RN 0.88.1's source project."
);
assert.ok(
  patchedSettings.includes('substitute(module("com.facebook.react:react-android")).using(project(":packages:react-native:ReactAndroid"))'),
  "Source build must use the same React Native source composite build as Hermes."
);
assert.equal(
  helpers.upsertSettingsBlock(patchedSettings),
  patchedSettings,
  "Gradle settings modification must be idempotent."
);
assert.equal(
  (patchedSettings.match(/@generated begin AFCON360 Hermes source build/g) || []).length,
  1,
  "Gradle settings must contain exactly one owned source-build block."
);

const properties = [
  { type: "comment", value: "# existing project properties" },
  { type: "property", key: "org.gradle.jvmargs", value: "-Xmx4g" }
];
const patchedProperties = helpers.upsertHermesNightlyGradleProperty(properties);
assert.equal(
  patchedProperties.find(item => item.key === "react.internal.useHermesNightly").value,
  "false",
  "Hermes must use the pinned stable source tag, not a floating nightly."
);
assert.equal(
  helpers.upsertHermesNightlyGradleProperty(patchedProperties).length,
  patchedProperties.length,
  "Hermes Gradle property insertion must be idempotent."
);
assert.throws(
  () => helpers.upsertHermesNightlyGradleProperty([
    { type: "property", key: "react.internal.useHermesNightly", value: "true" },
    { type: "property", key: "react.internal.useHermesNightly", value: "false" }
  ]),
  /duplicate react\.internal\.useHermesNightly/,
  "Duplicate source-selection properties must fail closed."
);

const rnHermesGradleFixture = [
  "val unzipHermes by",
  "    tasks.registering(Copy::class) {",
  "      from(tarTree(downloadHermesDest)) {",
  "        eachFile {",
  '          if (this.path.startsWith("facebook-hermes-")) {',
  '            this.path = this.path.substringAfter("/")',
  "          }",
  "        }",
  "      }",
  "      into(hermesDir)",
  "    }",
  "",
  "val installCMake by tasks.registering(CustomExecTask::class) { }",
  "val configureBuildForHermes by tasks.registering(CustomExecTask::class) { }",
  "val configureBuildForHermesWithDebugger by tasks.registering(CustomExecTask::class) { }",
  "",
  "afterEvaluate {",
  "  if (!overrideHermesDir) {",
  "    tasks.getByName(\"configureBuildForHermes\").dependsOn(unzipHermes)",
  "    tasks.getByName(\"configureBuildForHermesWithDebugger\").dependsOn(unzipHermes)",
  "  }",
  "  tasks.getByName(\"preBuild\").dependsOn(buildHermesC)",
  "}"
].join("\n");

const patchedHermesGradle = helpers.patchHermesGradleScript(rnHermesGradleFixture);
assert.ok(
  patchedHermesGradle.includes("this.path.indexOf('/')"),
  "The RN 0.88.1 archive extraction patch must accept the meta/hermes tarball's top-level folder."
);
assert.ok(
  patchedHermesGradle.includes("val applyHermesX8664FramePointerPatch by"),
  "A deterministic Gradle task must patch Hermes before native CMake configuration."
);
assert.ok(
  patchedHermesGradle.includes('CMAKE_ANDROID_ARCH_ABI STREQUAL "x86_64"'),
  "Frame pointers must be enabled only for Android x86_64."
);
assert.ok(
  patchedHermesGradle.includes('append("-fno-omit-frame-pointer" CMAKE_CXX_FLAGS CMAKE_C_FLAGS)'),
  "Both Hermes C and C++ compilation must retain frame pointers."
);
assert.ok(
  patchedHermesGradle.includes('tasks.matching { it.name.startsWith("configureCMake") }.configureEach'),
  "All Hermes Android CMake configuration tasks must wait for the patch."
);
assert.equal(
  helpers.patchHermesGradleScript(patchedHermesGradle),
  patchedHermesGradle,
  "Hermes Gradle patching must be idempotent."
);

assert.throws(
  () => helpers.patchHermesGradleScript("plugins { id(\"com.android.library\") }\n"),
  /cannot safely patch the React Native Hermes source archive extraction block/,
  "An unknown RN Gradle structure must fail before attempting a blind source patch."
);


const appRequire = createRequire(path.join(appRoot, "package.json"));
const reactNativeEntry = appRequire.resolve("react-native");
const reactNativeRoot = path.dirname(reactNativeEntry);
const installedHermesGradleFile = path.join(
  reactNativeRoot,
  "ReactAndroid/hermes-engine/build.gradle.kts"
);
assert.ok(
  fs.existsSync(installedHermesGradleFile),
  "The app-resolved pinned React Native package must expose its actual Hermes Gradle build script."
);
const installedHermesGradle = fs.readFileSync(installedHermesGradleFile, "utf8");
const patchedInstalledHermesGradle = helpers.patchHermesGradleScript(installedHermesGradle);
assert.ok(
  patchedInstalledHermesGradle.includes(
    'tasks.getByName("configureBuildForHermesWithDebugger").dependsOn(applyHermesX8664FramePointerPatch)'
  ),
  "The actual RN 0.88.1 Hermes module must attach the patch to both host compiler variants."
);
const generatedTaskStart = patchedInstalledHermesGradle.indexOf(
  "val applyHermesX8664FramePointerPatch by"
);
const generatedTaskEnd = patchedInstalledHermesGradle.indexOf("val installCMake by");
assert.ok(generatedTaskStart >= 0 && generatedTaskEnd > generatedTaskStart);
const generatedTask = patchedInstalledHermesGradle.slice(generatedTaskStart, generatedTaskEnd);
assert.ok(generatedTask.includes('val framePointerBlock = """'));
assert.ok(generatedTask.includes('CMAKE_ANDROID_ARCH_ABI STREQUAL "x86_64"'));
assert.ok(generatedTask.includes('append("-fno-omit-frame-pointer" CMAKE_CXX_FLAGS CMAKE_C_FLAGS)'));
assert.ok(
  !generatedTask.includes(String.fromCharCode(92) + '"x86_64'),
  "The generated Kotlin triple-quoted CMake block must not contain escaped quote characters."
);
assert.equal(
  helpers.patchHermesGradleScript(patchedInstalledHermesGradle),
  patchedInstalledHermesGradle,
  "The patch must also be idempotent against the actual installed RN 0.88.1 Gradle script."
);

const appConfig = fs.readFileSync(path.join(appRoot, "app.config.ts"), "utf8");
const userPackage = JSON.parse(
  fs.readFileSync(path.join(appRoot, "package.json"), "utf8")
);
assert.equal(userPackage.dependencies["react-native"], "0.88.1");
assert.ok(
  appConfig.includes('"./plugins/withHermesGwpAsanFramePointers"'),
  "The runtime fix must be installed in the Native User Expo config."
);
assert.ok(
  !appConfig.includes("gwpAsanMode") &&
  !appConfig.includes("GWP_ASAN_MODE=never"),
  "The runtime fix must not disable Android GWP-ASan."
);

const workflow = fs.readFileSync(
  path.join(repoRoot, ".github/workflows/mobile-workspace.yml"),
  "utf8"
);
assert.ok(
  workflow.includes("test-user-hermes-frame-pointer-fix.mjs"),
  "The Hermes source-patch contract test must be part of blocking static CI."
);

console.log("PASS: Hermes source build remains pinned to RN 0.88.1 / Hermes V1.");
console.log("PASS: RN 0.88.1 Hermes source archive extraction handles meta/hermes.");
console.log("PASS: Android x86_64 Hermes C and C++ builds retain frame pointers.");
console.log("PASS: Hermes Gradle and Expo config patches are idempotent and fail closed.");
console.log("PASS: Android GWP-ASan remains enabled.");
