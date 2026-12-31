"use strict";

const fs = require("node:fs");
const path = require("node:path");
const {
  withDangerousMod,
  withGradleProperties,
  withSettingsGradle
} = require("expo/config-plugins");

const SETTINGS_BEGIN = "// @generated begin AFCON360 Hermes source build";
const SETTINGS_END = "// @generated end AFCON360 Hermes source build";

const SOURCE_BUILD_BLOCK = [
  SETTINGS_BEGIN,
  'includeBuild(expoAutolinking.reactNative) {',
  '  dependencySubstitution {',
  '    substitute(module("com.facebook.react:react-android")).using(project(":packages:react-native:ReactAndroid"))',
  '    substitute(module("com.facebook.react:react-native")).using(project(":packages:react-native:ReactAndroid"))',
  '    substitute(module("com.facebook.react:hermes-android")).using(project(":packages:react-native:ReactAndroid:hermes-engine"))',
  '    substitute(module("com.facebook.react:hermes-engine")).using(project(":packages:react-native:ReactAndroid:hermes-engine"))',
  '  }',
  '}',
  SETTINGS_END
].join("\n");

const FRAME_POINTER_CMAKE_BLOCK = [
  'if(ANDROID AND CMAKE_ANDROID_ARCH_ABI STREQUAL "x86_64")',
  '  append("-fno-omit-frame-pointer" CMAKE_CXX_FLAGS CMAKE_C_FLAGS)',
  "endif()"
].join("\n");

function upsertSettingsBlock(contents) {
  const begin = contents.indexOf(SETTINGS_BEGIN);
  const end = contents.indexOf(SETTINGS_END);
  if ((begin >= 0) !== (end >= 0) || (begin >= 0 && end < begin)) {
    throw new Error("AFCON360 found an incomplete Hermes source-build marker in settings.gradle.");
  }
  let base = contents;
  if (begin >= 0) {
    const afterEnd = end + SETTINGS_END.length;
    base = contents.slice(0, begin) + contents.slice(afterEnd);
  }
  return base.trimEnd() + "\n\n" + SOURCE_BUILD_BLOCK + "\n";
}

function upsertHermesNightlyGradleProperty(properties) {
  const matching = properties.filter(
    item => item.type === "property" && item.key === "react.internal.useHermesNightly"
  );
  if (matching.length > 1) {
    throw new Error("AFCON360 found duplicate react.internal.useHermesNightly Gradle properties.");
  }
  if (matching.length === 1) {
    matching[0].value = "false";
  } else {
    properties.push({
      type: "property",
      key: "react.internal.useHermesNightly",
      value: "false"
    });
  }
  return properties;
}

function patchHermesGradleScript(contents) {
  const oldArchiveRule = [
    'if (this.path.startsWith("facebook-hermes-")) {',
    '            this.path = this.path.substringAfter("/")',
    "          }"
  ].join("\n");
  const newArchiveRule = [
    "val topLevelFolderSeparator = this.path.indexOf('/')",
    "          if (topLevelFolderSeparator >= 0) {",
    "            this.path = this.path.substring(topLevelFolderSeparator + 1)",
    "          }"
  ].join("\n");

  let updated = contents;
  if (updated.includes(oldArchiveRule)) {
    updated = updated.replace(oldArchiveRule, newArchiveRule);
  } else if (!updated.includes("val topLevelFolderSeparator = this.path.indexOf('/')")) {
    throw new Error(
      "AFCON360 cannot safely patch the React Native Hermes source archive extraction block."
    );
  }

  const taskName = "val applyHermesX8664FramePointerPatch by";
  if (!updated.includes(taskName)) {
    const installCMakeAnchor = "val installCMake by";
    if (!updated.includes(installCMakeAnchor)) {
      throw new Error("AFCON360 cannot locate the Hermes installCMake task anchor.");
    }

    const patchTask = [
      taskName,
      "    tasks.registering {",
      "      dependsOn(unzipHermes)",
      "      doLast {",
      '        val cmakeLists = File(hermesDir, "CMakeLists.txt")',
      '        if (!cmakeLists.isFile) {',
      '          throw GradleException("AFCON360 expected Hermes CMakeLists.txt after source extraction.")',
      "        }",
      "        val source = cmakeLists.readText()",
      '        val marker = "if(HERMES_CHECK_NATIVE_STACK)"',
      "        val framePointerBlock = listOf(",
      '            "if(ANDROID AND CMAKE_ANDROID_ARCH_ABI STREQUAL \\"x86_64\\")",',
      '            "  append(\\"-fno-omit-frame-pointer\\" CMAKE_CXX_FLAGS CMAKE_C_FLAGS)",',
      '            "endif()"',
      '        ).joinToString("\\n")',
      "        if (!source.contains(framePointerBlock)) {",
      "          if (!source.contains(marker)) {",
      '            throw GradleException("AFCON360 cannot find the reviewed Hermes CMake insertion point.")',
      "          }",
      '          cmakeLists.writeText(source.replace(marker, framePointerBlock + "\\n\\n" + marker))',
      "        }",
      '        println("AFCON360_HERMES_X86_64_FRAME_POINTERS: enabled")',
      "      }",
      "    }",
      ""
    ].join("\n") + "\n";

    updated = updated.replace(installCMakeAnchor, patchTask + installCMakeAnchor);
  }

  const afterEvaluateAnchor = "afterEvaluate {\n";
  if (!updated.includes(afterEvaluateAnchor)) {
    throw new Error("AFCON360 cannot locate the Hermes afterEvaluate task-registration block.");
  }
  if (!updated.includes('tasks.matching { it.name.startsWith("configureCMake") }')) {
    const dependencies = [
      "afterEvaluate {",
      "  tasks.getByName(\"configureBuildForHermes\").dependsOn(applyHermesX8664FramePointerPatch)",
      "  tasks.getByName(\"configureBuildForHermesWithDebugger\").dependsOn(applyHermesX8664FramePointerPatch)",
      '  tasks.matching { it.name.startsWith("configureCMake") }.configureEach {',
      "    dependsOn(applyHermesX8664FramePointerPatch)",
      "  }"
    ].join("\n") + "\n";
    updated = updated.replace(afterEvaluateAnchor, dependencies);
  }

  return updated;
}

function findInstalledPackageRoot(packageName, expectedVersion, startDirectory) {
  const packageSegments = packageName.split("/");
  const virtualStorePrefix = packageName.startsWith("@")
    ? packageName.replace("/", "+")
    : packageName;
  const candidates = [];
  const seen = new Set();
  const add = candidate => {
    const resolved = path.resolve(candidate);
    if (!seen.has(resolved)) {
      seen.add(resolved);
      candidates.push(resolved);
    }
  };

  let current = path.resolve(startDirectory);
  while (true) {
    add(path.join(current, "node_modules", ...packageSegments));
    const virtualStore = path.join(current, "node_modules", ".pnpm");
    if (fs.existsSync(virtualStore)) {
      for (const entry of fs.readdirSync(virtualStore)) {
        if (entry.startsWith(virtualStorePrefix + "@")) {
          add(path.join(virtualStore, entry, "node_modules", ...packageSegments));
        }
      }
    }
    const parent = path.dirname(current);
    if (parent === current) break;
    current = parent;
  }

  const exactVersion = typeof expectedVersion === "string"
    ? expectedVersion.match(/\d+\.\d+\.\d+/)?.[0]
    : null;
  for (const candidate of candidates) {
    const manifestPath = path.join(candidate, "package.json");
    if (!fs.existsSync(manifestPath)) continue;
    try {
      const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
      if (
        manifest.name === packageName &&
        (!exactVersion || manifest.version === exactVersion)
      ) {
        return candidate;
      }
    } catch {
      // Keep checking other pnpm virtual-store candidates.
    }
  }

  throw new Error(
    "AFCON360 could not locate " + packageName +
    (expectedVersion ? "@" + expectedVersion : "") +
    " from " + startDirectory + "."
  );
}

function withHermesGwpAsanFramePointers(config) {
  config = withSettingsGradle(config, modConfig => {
    modConfig.modResults.contents = upsertSettingsBlock(modConfig.modResults.contents);
    return modConfig;
  });

  config = withGradleProperties(config, modConfig => {
    modConfig.modResults = upsertHermesNightlyGradleProperty(modConfig.modResults);
    return modConfig;
  });

  return withDangerousMod(config, [
    "android",
    async modConfig => {
      const projectRoot = modConfig.modRequest.projectRoot;
      const appManifest = JSON.parse(
        fs.readFileSync(path.join(projectRoot, "package.json"), "utf8")
      );
      const reactNativeRoot = findInstalledPackageRoot(
        "react-native",
        appManifest.dependencies && appManifest.dependencies["react-native"],
        projectRoot
      );
      const reactNativeManifest = JSON.parse(
        fs.readFileSync(path.join(reactNativeRoot, "package.json"), "utf8")
      );

      if (reactNativeManifest.version !== "0.88.1") {
        throw new Error(
          "AFCON360 Hermes frame-pointer patch is qualified only for React Native 0.88.1; found " +
          reactNativeManifest.version +
          ". Review the upstream Hermes Gradle integration before changing RN versions."
        );
      }

      const hermesGradleFile = path.join(
        reactNativeRoot,
        "ReactAndroid",
        "hermes-engine",
        "build.gradle.kts"
      );
      if (!fs.existsSync(hermesGradleFile)) {
        throw new Error("AFCON360 could not find the selected React Native Hermes Gradle build script.");
      }

      const original = fs.readFileSync(hermesGradleFile, "utf8");
      const updated = patchHermesGradleScript(original);
      if (updated !== original) {
        fs.writeFileSync(hermesGradleFile, updated, "utf8");
      }

      console.log(
        "AFCON360 configured Hermes V1 source build with x86_64 frame pointers. " +
        "GWP-ASan remains enabled."
      );
      return modConfig;
    }
  ]);
}

module.exports = withHermesGwpAsanFramePointers;
module.exports.__test = {
  FRAME_POINTER_CMAKE_BLOCK,
  patchHermesGradleScript,
  upsertHermesNightlyGradleProperty,
  upsertSettingsBlock
};
