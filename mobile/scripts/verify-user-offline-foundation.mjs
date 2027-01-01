import fs from "node:fs";
import path from "node:path";

const read = file => fs.readFileSync(path.join(process.cwd(), file), "utf8");
const checks = [
  ["SDK 58 SQLite package and lockfile remain aligned", (() => { const pkg = JSON.parse(read("apps/user/package.json")); const lock = read("pnpm-lock.yaml"); const spec = pkg.dependencies?.["expo-sqlite"]; const match = lock.match(/^\s{6}expo-sqlite:\s*\n^\s{8}specifier: ([^\r\n]+)\s*\n^\s{8}version: ([^\n]+)/m); return typeof spec === "string" && /^~58\.0\.\d+$/.test(spec) && match?.[1] === spec && /^58\.0\.\d+/.test(match?.[2] ?? ""); })()],
  ["SDK 58 cryptographic random package is declared", read("apps/user/package.json").includes('"expo-crypto": "~58.0.9"')],
  ["SQLCipher native build plugin is enabled", /useSQLCipher:\s*true/.test(read("apps/user/app.config.ts"))],
  // Floor, not a pinned literal: any version at or above the 1.0.2 binary change
  // satisfies this, so a future legitimate bump does not read as a regression.
  ["Native app version is incremented for this binary change", (() => {
    const v = read("apps/user/app.config.ts").match(/version:\s*"(\d+)\.(\d+)\.(\d+)"/);
    if (!v) return false;
    const [major, minor, patch] = [Number(v[1]), Number(v[2]), Number(v[3])];
    return major > 1 || (major === 1 && (minor > 0 || patch >= 2));
  })()],
  ["Runtime SQLCipher support is verified", /PRAGMA cipher_version/.test(read("apps/user/src/offline/storage.ts"))],
  ["Database key is generated with secure random bytes", /getRandomBytesAsync\(32\)/.test(read("apps/user/src/offline/storage.ts"))],
  ["Database key is stored in platform secure storage", /SecureStore\.setItemAsync/.test(read("apps/user/src/offline/storage.ts"))],
  ["SQLCipher key is applied before schema access", /PRAGMA key/.test(read("apps/user/src/offline/storage.ts"))],
  ["Cache scope includes the API environment and account", /getOfflineAccountScope/.test(read("apps/user/src/offline/storage.ts")) && /new URL\(environmentOrigin\)\.origin/.test(read("apps/user/src/offline/storage.ts"))],
  ["Offline identity and server-only verification are wired", /readOfflineIdentity/.test(read("apps/user/src/auth/AuthProvider.tsx")) && /getMe/.test(read("packages/core/src/auth/mobile-auth-client.ts"))],
  ["Offline read-only mode permits only non-mutating service-area, route-quote and payment-readiness POSTs",
  (() => {
    const core = read("packages/core/src/auth/mobile-auth-client.ts");
    const start = core.indexOf("private isOfflineSafeRead(");
    const end = core.indexOf("\n  }", start);
    const safeRead = start >= 0 && end > start ? core.slice(start, end) : "";
    return (
      /offlineReadOnly/.test(core) &&
      /offline_read_only/.test(core) &&
      safeRead.includes('path === "/geo/api/service-area/check"') &&
      safeRead.includes('path.startsWith("/api/mobile/v1/transport/ride-options")') &&
      safeRead.includes('path.startsWith("/api/mobile/v1/transport/payment-methods/options")') &&
      !safeRead.includes("ride-requests") &&
      !safeRead.includes("/transport/bookings")
    );
  })()],
  ["Home feed cache is accessed through a repository", /readHomeFeed/.test(read("apps/user/src/offline/repositories.ts")) && /refreshHomeFeed/.test(read("apps/user/src/offline/repositories.ts"))],
  ["My Events cache strips legacy ticket QR payloads before persistence", /qr_code: _legacyQr/.test(read("apps/user/src/offline/repositories.ts")) && /return safeItem/.test(read("apps/user/src/offline/repositories.ts"))],
  ["Selected Pamoja Home composition and offline cache integration remain intact",
  (() => {
    const home = read("apps/user/app/(tabs)/index.tsx");

    return (
      /<HomeHeader\s*\/>/.test(home) &&
      /<HomeHeroBanner\b/.test(home) &&
      /<HomeServiceGrid\b/.test(home) &&
      /<HomeSectionHeader\b/.test(home) &&
      /<WalletCard\s*\/>/.test(home) &&
      /<AdventureFeed\b/.test(home) &&
      /<RefreshControl\b/.test(home) &&
      /onRefresh=\{onRefresh\}/.test(home) &&
      /userOfflineRepository\.readHomeFeed\(user\.public_id\)/.test(home) &&
      /setCachedFeedAt\(cachedEntry\.storedAt\)/.test(home) &&
      /isOffline \|\| offlineStorageError/.test(home) &&
      /retryRestoreSession/.test(home)
    );
  })()
],
  ["Expo Updates native module remains installed", read("apps/user/package.json").includes('"expo-updates"')],
  ["Expo Updates native config plugin remains enabled", /"expo-updates"/.test(read("apps/user/app.config.ts"))],
  ["Production release OTA compatibility uses native fingerprint; internal builds use app version",
  (() => {
    const config = read("apps/user/app.config.ts");
    const eas = JSON.parse(read("apps/user/eas.json"));
    const production = eas.build?.production;

    return (
      /const isReleaseBuild = process\.env\.AFCON360_RELEASE_BUILD === "true"/.test(config) &&
      /runtimeVersion:\s*isReleaseBuild\s*\?\s*\{\s*policy:\s*"fingerprint"\s*\}\s*:\s*\{\s*policy:\s*"appVersion"\s*\}/.test(config) &&
      production?.environment === "production" &&
      production?.channel === "production" &&
      production?.env?.AFCON360_RELEASE_BUILD === "true" &&
      production?.env?.AFCON360_PREVIEW_BUILD === "false"
    );
  })()
],
  ["Internal preview builds alone opt into Android cleartext for private laptop testing", /withPreviewCleartextTraffic/.test(read("apps/user/app.config.ts")) && /enabled:\s*isPreview/.test(read("apps/user/app.config.ts")) && /options\.enabled !== true/.test(read("apps/user/plugins/withPreviewCleartextTraffic.js")) && /android:usesCleartextTraffic/.test(read("apps/user/plugins/withPreviewCleartextTraffic.js"))],
  ["Preview API validation permits USB ADB-reverse loopback only on port 5000", /isUsbLoopback/.test(read("apps/user/src/services/api.ts")) && /parsed\.port === "5000"/.test(read("apps/user/src/services/api.ts"))],
  ["Server settings uses the active Metro runtime API address", /Constants\.expoConfig\?\.extra\?\.apiBaseUrl/.test(read("apps/user/app/server-settings.tsx")) && /Use server for this development session/.test(read("apps/user/app/server-settings.tsx"))],
  ["Connection screen identifies the development client by its existing dedicated app scheme", /afcon360-preview-dev/.test(read("apps/user/app/server-settings.tsx")) && /const appScheme = isDevelopmentClient \? "afcon360-preview-dev"/.test(read("apps/user/app.config.ts"))],
  ["Server settings identifies live Pamoja and explains that live users do not need Metro", /isPamojaServerUrl/.test(read("apps/user/app/server-settings.tsx")) && /PUBLIC PAMOJA — LIVE SERVER/.test(read("apps/user/app/server-settings.tsx")) && /ordinary live users do not need Metro/i.test(read("apps/user/app/server-settings.tsx"))],
  ["Metro controls are restricted to the dedicated development-client build", /isDevelopmentClient && \(/.test(read("apps/user/app/server-settings.tsx")) && /Metro — developer-only Fast Refresh/.test(read("apps/user/app/server-settings.tsx"))],
  ["Server settings checks database readiness and no longer calls missing URL discovery endpoint", /\/api\/health\/ready/.test(read("apps/user/app/server-settings.tsx")) && !/server-urls/.test(read("apps/user/app/server-settings.tsx"))],
  ["Windows development startup supports Auto, LAN and USB and has no machine-specific path", /ValidateSet\("Auto", "Lan", "Usb"\)/.test(read("scripts/windows/start-user-dev.ps1")) && !/C:\\\\Users\\\\/.test(read("scripts/windows/start-user-dev.ps1"))],
  ["Windows helper supports Auto, Local and Pamoja targets", /ValidateSet\("Auto", "Local", "Pamoja"\)/.test(read("scripts/windows/start-user-dev.ps1"))],
  ["Auto mode detects the public Pamoja API target", /AFCON360_API_BASE_URL/.test(read("scripts/windows/start-user-dev.ps1")) && /www\.pamoja\.space/.test(read("scripts/windows/start-user-dev.ps1"))],
  ["Pamoja mode health-checks the live API and exits before Metro startup", (() => { const s = read("scripts/windows/start-user-dev.ps1"); const live = s.indexOf('if ($TargetEnvironment -eq "Pamoja") {'); const metro = s.indexOf('Start-Process -FilePath "powershell.exe"', live); return live >= 0 && metro > live && /Test-ApiReady -Url \$liveApiBaseUrl/.test(s.slice(live, metro)) && /Metro\s+: not started/.test(s.slice(live, metro)) && /return/.test(s.slice(live, metro)); })()],
  ["Auto connection mode checks that the development APK is installed before choosing USB", /pm path \$PackageId/.test(read("scripts/windows/start-user-dev.ps1")) && /Auto will use Wi-Fi\/hotspot and the Metro QR flow/.test(read("scripts/windows/start-user-dev.ps1"))],
  ["LAN development preserves the Flask-advertised IP selection instead of guessing an adapter", /Flask startup and active network adapters/.test(read("scripts/windows/start-user-dev.ps1")) && /Read-Host \("Enter the number/.test(read("scripts/windows/start-user-dev.ps1")) && /Select the address that matches/.test(read("scripts/windows/start-user-dev.ps1")) && !/Find-LanAddress/.test(read("scripts/windows/start-user-dev.ps1"))],

  ["LAN startup binds Flask to all interfaces only with debugger disabled", /\$env:FLASK_HOST = \$BindAddress/.test(read("scripts/windows/start-user-dev.ps1")) && /\$env:FLASK_DEBUG = "false"/.test(read("scripts/windows/start-user-dev.ps1")) && /\$BindAddress = "0\.0\.0\.0"/.test(read("scripts/windows/start-user-dev.ps1"))],
  ["USB startup creates reverse tunnels for both Metro and local API", /reverse "tcp:\$Port" "tcp:\$Port"/.test(read("scripts/windows/launch-user-dev-client.ps1")) && /reverse "tcp:\$ApiPort" "tcp:\$ApiPort"/.test(read("scripts/windows/launch-user-dev-client.ps1"))],
  ["Dev-client launcher targets the current package and deep-link scheme", /space\.pamoja\.afcon360\.user\.preview\.dev/.test(read("scripts/windows/launch-user-dev-client.ps1")) && /afcon360-preview-dev/.test(read("scripts/windows/launch-user-dev-client.ps1"))],
  ["Unknown API listeners are not silently reused or terminated", /unmanaged or differently-bound process/.test(read("scripts/windows/start-user-dev.ps1")) && /does not kill an unknown process/.test(read("scripts/windows/README.md"))],
  ["Generated native projects are excluded from Git and EAS archives", /\/mobile\/apps\/user\/android\//.test(read("../.gitignore")) && /\/mobile\/apps\/user\/android\//.test(read("../.easignore"))],
  ["Signed APK metadata parser is self-tested before builds and checks package/version/SDK identity", read("scripts/verify-user-dev-apk-metadata.mjs").includes("targetSdk must be at least 36") && read("../.github/workflows/mobile-workspace.yml").includes("verify-user-dev-apk-metadata.mjs --self-test") && read("../.github/workflows/mobile-workspace.yml").includes("verify-user-dev-apk-metadata.mjs \"$RUNNER_TEMP/afcon360-user-dev-badging.txt\" \"$EXPECTED_VERSION_NAME\"")],
  ["Explicit Metro APK verification-recipe changes request one gated candidate requalification", /^\s*AFCON360_USER_DEV_APK_RECIPE_VERSION: "v\d+"$/m.test(read("../.github/workflows/mobile-workspace.yml")) && read("../.github/workflows/mobile-workspace.yml").includes("outputs.dev_apk_recipe == \'true\'") && read("../.github/workflows/mobile-workspace.yml").includes("dev_apk_recipe = any(")],
  ["E2E APK cache uses the v7 channel-and-native-fingerprint key without legacy restore keys", (() => {
    const workflow = read("../.github/workflows/mobile-workspace.yml");
    const restoreStart = workflow.indexOf("      - name: Restore native-fingerprint-keyed User E2E APK");
    const validateStart = workflow.indexOf("      - name: Validate cached User APK", restoreStart);
    const cacheRestore = restoreStart >= 0 && validateStart > restoreStart
      ? workflow.slice(restoreStart, validateStart)
      : "";
    return workflow.includes('AFCON360_USER_E2E_APK_RECIPE_VERSION: "v7"')
      && cacheRestore.includes("key: ${{ steps.user-apk-key.outputs.key }}")
      && !cacheRestore.includes("restore-keys:");
  })()],
  ["Authenticated-journey APK is reused across OTA-only commits when its isolated E2E channel and native fingerprint match", /afcon360-user-e2e-apk-recipe-\$\{AFCON360_USER_E2E_APK_RECIPE_VERSION\}-channel-\$\{AFCON360_USER_E2E_UPDATE_CHANNEL\}-native-\$FINGERPRINT/.test(read("../.github/workflows/mobile-workspace.yml")) && !/source-\$GITHUB_SHA/.test(read("../.github/workflows/mobile-workspace.yml")) && !/EXPECTED_SOURCE_COMMIT/.test(read("../.github/workflows/mobile-workspace.yml"))],

  ["CI parses PowerShell development helpers before APK-related validation", /Parse Windows User App development helpers/.test(read("../.github/workflows/mobile-workspace.yml")) && /Parser\]::ParseFile/.test(read("../.github/workflows/mobile-workspace.yml"))],
  ["Reconciliation branch runs pre-build checks before the Metro APK", (() => {
    const workflow = read("../.github/workflows/mobile-workspace.yml");
    const prebuildStart = workflow.indexOf("  user-prebuild-tests:");
    const prebuildEnd = workflow.indexOf("  user-authenticated-journey:", prebuildStart);
    const metroStart = workflow.indexOf("  build-user-dev-apk:");
    const throwawayStart = workflow.indexOf("  user-authenticated-journey:");
    const previewStart = workflow.indexOf("  publish-preview-ota:");
    const previewEnd = workflow.indexOf("  user-prebuild-tests:", previewStart);
    const previewJob = previewStart >= 0 && previewEnd > previewStart ? workflow.slice(previewStart, previewEnd) : "";
    const throwawayEnd = workflow.indexOf("  user-android-version-compatibility:", throwawayStart);
    const prebuildJob = prebuildStart >= 0 && prebuildEnd > prebuildStart
      ? workflow.slice(prebuildStart, prebuildEnd) : "";
    const metroJob = metroStart >= 0 ? workflow.slice(metroStart) : "";
    const throwawayJob = throwawayStart >= 0 && throwawayEnd > throwawayStart
      ? workflow.slice(throwawayStart, throwawayEnd) : "";
    return workflow.includes("- reconcile/user-local-files-20261121") &&
      workflow.includes('docs/engineering/AFCON360_MOBILE_UPDATE_REBUILD_CONSTITUTION.md') &&
      prebuildJob.includes("needs: [classify-user-changes, mobile-typecheck]") &&
      prebuildJob.includes("mobile-user-e2e-backend.py prebuild") &&
      !/sdkmanager|gradlew|assembleRelease|android-emulator-runner|expo prebuild/i.test(prebuildJob) &&
      metroJob.includes("needs: [classify-user-changes, mobile-typecheck, user-prebuild-tests]") &&
      metroJob.includes("needs.user-prebuild-tests.result == 'success'") &&
      metroJob.includes("outputs.e2e_harness == 'true'") &&
      metroJob.includes("steps.validate-dev-apk.outputs.reusable != 'true'") &&
      metroJob.includes("Exact signed developer APK cache hit; SHA-256 verified") &&
      previewJob.includes("needs: [classify-user-changes, mobile-typecheck, user-prebuild-tests]") &&
      previewJob.includes("needs.user-prebuild-tests.result == 'success'") &&
      throwawayJob.includes("needs: [classify-user-changes, mobile-typecheck, user-prebuild-tests]") &&
      throwawayJob.includes("needs.user-prebuild-tests.result == 'success'") &&
      !throwawayJob.includes("github.ref_name != 'reconcile/user-local-files-20261121'");
  })()],
  ["Hybrid Android config plugins execute in CI before any APK build", (() => {
    const workflow = read("../.github/workflows/mobile-workspace.yml");
    const typecheckStart = workflow.indexOf("  mobile-typecheck:");
    const typecheckEnd = workflow.indexOf("  publish-preview-ota:", typecheckStart);
    const typecheckJob = typecheckStart >= 0 && typecheckEnd > typecheckStart
      ? workflow.slice(typecheckStart, typecheckEnd) : "";
    return typecheckJob.includes("Execute hybrid Android config plugins before any EAS APK build") &&
      typecheckJob.includes("expo prebuild --platform android --no-install --clean") &&
      typecheckJob.includes("PREBUILD_LOG") &&
      typecheckJob.includes("AFCON360 automatic fallback enabled: Metro -> EAS Update -> embedded app") &&
      typecheckJob.includes("debuggableVariants = []") &&
      typecheckJob.indexOf("Bundle User app for Android and iOS") <
        typecheckJob.indexOf("Execute hybrid Android config plugins before any EAS APK build");
  })()],
  ["Hybrid config plugin resolves the matching nested Expo Dev Launcher from pnpm", (() => {
    const plugin = read("apps/user/plugins/withDevClientEmbeddedBundle.js");
    return plugin.includes("findPackageRootFromEntry") &&
      plugin.includes("findInstalledPackageRoot") &&
      plugin.includes('entry.startsWith(packageName + "@")') &&
      plugin.includes('devClientPackage.dependencies?.["expo-dev-launcher"]') &&
      plugin.includes("package root for ");
  })()],
  ["Metro Fast Refresh qualification uses a temporary root route and restores the original source byte-for-byte", (() => {
    const script = read("scripts/verify-user-dev-client-delivery.py");
    const unit = read("scripts/test-user-dev-client-delivery.py");
    return script.includes('ROUTE = Path("apps/user/app/index.tsx")') &&
      script.includes("ROUTE_BACKUP = ROUTE.read_bytes()") &&
      script.includes("def restore_qa_route()") &&
      script.includes("restore_qa_route()") &&
      unit.includes("restored byte-for-byte") &&
      unit.includes("TEMPORARY_ROOT_ROUTE") &&
      read("../.github/workflows/mobile-workspace.yml").includes("python scripts/test-user-dev-client-delivery.py");
  })()],
  ["SDK 58 automated Dev Client launch suppresses onboarding, floating tool and automatic dev menu", (() => {
    const script = read("scripts/verify-user-dev-client-delivery.py");
    return script.includes("__expo_disable_onboarding=1") &&
      script.includes("__expo_disable_fab=1") &&
      script.includes("__expo_disable_auto_launch=1");
  })()],
  ["Offline development-client qualification records whether EAS content or embedded fallback launched", (() => {
    const script = read("scripts/verify-user-dev-client-delivery.py");
    return script.includes("offline_cached_marker or offline_embedded_fallback") &&
      script.includes("persistent_eas_cache_qualification") &&
      script.includes("not_proven_by_development_client");
  })()],
  ["Metro qualification removes GitHub CI mode so Metro WebSocket reloads and Fast Refresh remain enabled", (() => { const script = read("scripts/verify-user-dev-client-delivery.py"); const start = script.indexOf("def start_metro"); const end = script.indexOf("def open_dev_url", start); const block = script.slice(start, end); return block.includes("env.pop(\"CI\", None)") && !block.includes('"CI": "1"'); })()],
  ["EAS fallback qualification follows the development APK configured channel URL", read("scripts/verify-user-dev-client-delivery.py").includes('update_url = f"https://u.expo.dev/{project_id}?channel-name=user-development-client"') && read("apps/user/app.config.ts").includes('"https://u.expo.dev/" + easProjectId + "?channel-name=" + updateChannel')],
  ["Temporary EAS qualification channel routing is restored after emulator tests, including failures", (() => { const workflow = read("../.github/workflows/mobile-workspace.yml"); return workflow.includes('channel:edit "$CHANNEL" --branch "$QA_BRANCH" --non-interactive') && workflow.includes("Restore User development channel after Android qualification") && workflow.includes("if: always()") && workflow.includes("channel:edit user-development-client --branch user-development-client --non-interactive"); })()],
  ["Mobile update/rebuild constitution is versioned and included in workflow path filters", read("../docs/engineering/AFCON360_MOBILE_UPDATE_REBUILD_CONSTITUTION.md").includes("PRE-BUILD TEST GATE") && read("../.github/workflows/mobile-workspace.yml").includes('docs/engineering/AFCON360_MOBILE_UPDATE_REBUILD_CONSTITUTION.md')],
  ["Test-harness-only changes reuse an exact compatible APK and build one baseline only when cache is absent", (() => {
    const workflow = read("../.github/workflows/mobile-workspace.yml");
    return workflow.includes("build-user-dev-apk:") &&
      workflow.includes("outputs.e2e_harness == 'true'") &&
      workflow.includes("if: steps.validate-dev-apk.outputs.reusable != 'true'") &&
      workflow.includes("eas-cli@latest build") &&
      workflow.includes('grep -Fxq "apk_sha256=$ACTUAL_SHA" "$INFO"');
  })()],
  ["Disposable authenticated-journey APK is gated behind strict TypeScript and Android/iOS bundle exports", /user-authenticated-journey:[\s\S]*?needs: \[classify-user-changes, mobile-typecheck, user-prebuild-tests\]/.test(read("../.github/workflows/mobile-workspace.yml")) && /name: Bundle User app for Android and iOS/.test(read("../.github/workflows/mobile-workspace.yml"))],
  ["Compatible preview updates are also published to the release-like user-development channel", /Publish compatible bundle to release-like User preview OTA channel/.test(read("../.github/workflows/mobile-workspace.yml")) && /AFCON360_UPDATE_CHANNEL: "user-development"/.test(read("../.github/workflows/mobile-workspace.yml"))],

  ["E2E OTA channel is CI-only and maps to a PR/ref-specific branch", (() => {
    const appConfig = read("apps/user/app.config.ts");
    const workflow = read("../.github/workflows/mobile-workspace.yml");
    const channelStart = workflow.indexOf("      - name: Resolve isolated User E2E update channel");
    const channelEnd = workflow.indexOf("      - name: Prepare User APK cache directory", channelStart);
    const publishStart = workflow.indexOf("      - name: Publish current JavaScript bundle to isolated User E2E OTA channel");
    const publishEnd = workflow.indexOf("      - name: Upload verified APK for independent Android compatibility matrix", publishStart);
    const journeyStart = workflow.indexOf("  user-authenticated-journey:");
    const journeyEnd = workflow.indexOf("  user-android-version-compatibility:", journeyStart);
    const channelSetup = channelStart >= 0 && channelEnd > channelStart
      ? workflow.slice(channelStart, channelEnd) : "";
    const publish = publishStart >= 0 && publishEnd > publishStart
      ? workflow.slice(publishStart, publishEnd) : "";
    const journey = journeyStart >= 0 && journeyEnd > journeyStart
      ? workflow.slice(journeyStart, journeyEnd) : "";

    return (
      appConfig.includes('process.env.AFCON360_USER_E2E_UPDATE_CHANNEL?.trim() || "afcon360-user-e2e"') &&
      /const updateChannel = isE2EBuild\s*\?\s*e2eUpdateChannel/.test(appConfig) &&
      channelSetup.includes('LANE="pr-$PR_NUMBER"') &&
      channelSetup.includes('LANE="ref-$REF_HASH"') &&
      channelSetup.includes('CHANNEL="afcon360-user-e2e"') &&
      channelSetup.includes('BRANCH="afcon360-user-e2e-$LANE"') &&
      channelSetup.includes('echo "AFCON360_USER_E2E_UPDATE_CHANNEL=$CHANNEL" >> "$GITHUB_ENV"') &&
      publish.includes('channel:edit "$CHANNEL" --branch "$BRANCH" --non-interactive') &&
      publish.includes('npx --yes eas-cli@latest update') &&
      publish.includes('--branch "$BRANCH"') &&
      publish.includes('AFCON360_E2E_BUILD: "true"') &&
      publish.includes('AFCON360_USER_E2E_UPDATE_CHANNEL: ${{ steps.user-e2e-channel.outputs.channel }}') &&
      !publish.includes('AFCON360_UPDATE_CHANNEL: "preview"') &&
      journey.includes("group: afcon360-user-e2e-shared-channel") &&
      journey.includes("cancel-in-progress: false")
    );
  })()],
  ["E2E startup waits briefly for the isolated OTA bundle", /fallbackToCacheTimeout: isE2EBuild \? 30_000 : 0/.test(read("apps/user/app.config.ts"))],
  ["Preview APK retains its user-facing preview channel", /"apk-share"[\s\S]*?"channel": "preview"[\s\S]*?"buildType": "apk"/.test(read("apps/user/eas.json"))],
  ["Metro development APK uses its dedicated development-client profile and identity", /"development"[\s\S]*?"developmentClient": true[\s\S]*?"channel": "user-development-client"/.test(read("apps/user/eas.json")) && /package: c\.android\?\.package === "space\.pamoja\.afcon360\.user\.preview\.dev"/.test(read("../.github/workflows/mobile-workspace.yml"))],
  ["Metro development APK uses frozen remote credentials and EAS auto-increment", /"development"[\s\S]*?"autoIncrement": true[\s\S]*?"credentialsSource": "remote"/.test(read("apps/user/eas.json"))],
  ["Metro development APK package is isolated by the tested metadata validator", /package: c\.android\?\.package === "space\.pamoja\.afcon360\.user\.preview\.dev"/.test(read("../.github/workflows/mobile-workspace.yml")) && /verify-user-dev-apk-metadata\.mjs/.test(read("../.github/workflows/mobile-workspace.yml")) && /space\.pamoja\.afcon360\.user\.preview\.dev/.test(read("scripts/verify-user-dev-apk-metadata.mjs"))],
  ["APK post-build metadata validation uses the repository-root-relative mobile/scripts path", read("../.github/workflows/mobile-workspace.yml").includes('node mobile/scripts/verify-user-dev-apk-metadata.mjs "$RUNNER_TEMP/afcon360-user-dev-badging.txt" "$EXPECTED_VERSION_NAME"')],
  ["Android emulator action switches to mobile before running its qualification script", read("../.github/workflows/mobile-workspace.yml").includes("script: cd mobile && python scripts/verify-user-dev-client-delivery.py user-dev-apk-artifact/afcon360-user-metro-development.apk")],
  ["Metro development APK is signature-verified without depending on the old preview app certificate", /apksigner verify --verbose --print-certs/.test(read("../.github/workflows/mobile-workspace.yml")) && /signing_certificate_sha256=\$CERT_SHA256/.test(read("../.github/workflows/mobile-workspace.yml"))],
  ["Metro development APK cache is keyed by recipe, native fingerprint, EAS profile and app version", /afcon360-user-dev-apk-\$\{AFCON360_USER_DEV_APK_RECIPE_VERSION\}-native-\$FINGERPRINT-profile-\$PROFILE_SHA256-version-\$VERSION_SHA256/.test(read("../.github/workflows/mobile-workspace.yml"))],
  ["Compatible User changes publish to the isolated Metro development-client OTA branch", /outputs\.ota == 'true'[\s\S]*?Publish current User bundle to the isolated Metro development-client OTA channel[\s\S]*?CHANNEL="user-development-client"[\s\S]*?eas-cli@latest update/.test(read("../.github/workflows/mobile-workspace.yml"))],
  ["Manual OTA update flow still checks, downloads and reloads updates", /Updates\.checkForUpdateAsync/.test(read("apps/user/app/(service)/settings.tsx")) && /Updates\.fetchUpdateAsync/.test(read("apps/user/app/(service)/settings.tsx")) && /Updates\.reloadAsync/.test(read("apps/user/app/(service)/settings.tsx"))],
  ["Android uninstall uses an explicit in-app confirmation", /Uninstall AFCON360\?/.test(read("apps/user/app/(service)/settings.tsx")) && /Linking\.openSettings/.test(read("apps/user/app/(service)/settings.tsx"))],
  ["React Native Foojay resolver can use Gradle Plugin Portal", /gradlePluginPortal\(\)/.test(read("apps/user/plugins/withReactNativeGradlePluginPortal.js"))],
  ["More-to-settings journey taps the real Version and updates action", /tap_text_scrolling\("Version and updates"\)/.test(read("scripts/verify-user-authenticated-journey.py")) && /tap_text\("More", last=True, allow_tab_bar=True\)/.test(read("scripts/verify-user-authenticated-journey.py"))],
  ["Dashboard Account return restores the scroll position before asserting the heading", /def wait_for_text_scrolling_to_top/.test(read("scripts/verify-user-authenticated-journey.py")) && /wait_for_text_scrolling_to_top\(\s*"Your account\."/s.test(read("scripts/verify-user-authenticated-journey.py"))],
  ["Login route has one authenticated-state redirect, not duplicate submit-handler navigation", read("apps/user/app/login.tsx").includes('if (!loading && user) router.replace("/(tabs)");') && !read("apps/user/app/login.tsx").includes('onPress={() => signIn(identifier, password).then') && !read("apps/user/app/login.tsx").includes('onPress={() => verifyMfa(code).then')],
  ["First launch always opens the tabs, never the login route", (() => {
    const root = read("apps/user/app/index.tsx");
    return root.includes('<Redirect href="/(tabs)" />') && !root.includes('"/login"') && !root.includes("useAuth");
  })()],
  ["ServiceEntry receives serviceKey because React reserves the key attribute", /serviceKey: ServiceKey/.test(read("apps/user/src/components/ServiceEntry.tsx")) && /function ServiceEntry\(\{\s*serviceKey,/.test(read("apps/user/src/components/ServiceEntry.tsx")) && !/function ServiceEntry\(\{\s*key,/.test(read("apps/user/src/components/ServiceEntry.tsx"))],
  ["Every Pamoja Home service card supplies its explicit serviceKey", (read("apps/user/src/components/GeminiHomeTop.tsx").match(/<ServiceEntry\b[^>]*serviceKey=/g) || []).length === 6 && !/<ServiceEntry\b(?![^>]*serviceKey=)[^>]*>/.test(read("apps/user/src/components/GeminiHomeTop.tsx"))],
  ["Signed-out journey follows public Home, guest Wallet, app-only More and Home-header sign-in", (() => {
    const journey = read("scripts/verify-user-authenticated-journey.py");
    const more = read("apps/user/app/(tabs)/account.tsx");
    const wallet = read("apps/user/app/(tabs)/wallet.tsx");
    const tabs = read("apps/user/app/(tabs)/_layout.tsx");
    const homeHeader = read("apps/user/src/components/home/HomeHeader.tsx");
    const login = read("apps/user/app/login.tsx");
    return /label="signed-out curated Pamoja Home"/.test(journey) &&
      /tap_text\("Wallet", last=True, allow_tab_bar=True\)/.test(journey) &&
      /label="signed-out Wallet guest page"/.test(journey) &&
      /tap_text\("More", last=True, allow_tab_bar=True\)/.test(journey) &&
      /label="signed-out More app settings"/.test(journey) &&
      /assert_more_option_selected\("Kiswahili"\)/.test(journey) &&
      /assert_more_option_selected\("Kenya"\)/.test(journey) &&
      /01-more-preferences-restored-after-restart/.test(journey) &&
      /run_adb\("shell", "am", "force-stop", PACKAGE\)/.test(journey) &&
      /tap_text\("Sign in"\)/.test(journey) &&
      /label="standalone sign-in route"/.test(journey) &&
      /<SignInScreen \/>/.test(login) &&
      /<SignInForm \/>/.test(read("apps/user/src/auth/SignInScreen.tsx")) &&
      !/<SignInScreen \/>/.test(more) &&
      /WalletGuestView/.test(wallet) &&
      /accessibilityLabel=\{user \? "Open Account" : "Sign in"\}/.test(homeHeader) &&
      tabs.includes("title: 'More'") &&
      !tabs.includes('if (!user) return <Redirect href="/login" />;') &&
      read("apps/user/app/(workspace)/_layout.tsx").includes('if (!user) return <Redirect href="/(tabs)" />;');
  })()],
  ["Authenticated journey routes through Home-header sign-in to Dashboard Account, then guarded logout", (() => {
    const journey = read("scripts/verify-user-authenticated-journey.py");
    const accountManagement = read("apps/user/src/components/workspace/AccountManagementScreen.tsx");
    const signInForm = read("apps/user/src/auth/SignInForm.tsx");
    const signOut = accountManagement.slice(accountManagement.indexOf("const signOut"), accountManagement.indexOf("const displayName"));
    return /label="authenticated Dashboard Account after Home header sign-in"/.test(journey) &&
      /open_dashboard_account/.test(journey) &&
      /label="public Home after Dashboard Account logout"/.test(journey) &&
      /tap_text\("Open Account"\)/.test(journey) &&
      !journey.includes("AFCON360_E2E_LOGIN_NAVIGATION_ONLY") &&
      !/router\.(replace|push)\("\/login"\)/.test(signOut) &&
      !/router\.(replace|push)\("\/login"\)/.test(signInForm);
  })()],
  ["CI runs the complete authenticated User journey in the same Android emulator session as the Hermes preflight", (() => {
    const workflow = read("../.github/workflows/mobile-workspace.yml");
    const stepStart = workflow.indexOf("- name: Authenticate and verify User journeys");
    const nextStep = workflow.indexOf("\n      - name:", stepStart + 1);
    const step = stepStart >= 0
      ? workflow.slice(stepStart, nextStep < 0 ? workflow.length : nextStep)
      : "";
    const scriptStart = step.indexOf("script:");
    const script = scriptStart >= 0 ? step.slice(scriptStart) : "";
    const hermesPreflight = "python mobile/scripts/verify-user-hermes-gwp-asan-preflight.py";
    const preflightInvocation = hermesPreflight + ' --iterations 20 --apk "$AFCON360_USER_E2E_APK" --evidence-dir "$AFCON360_E2E_EVIDENCE_DIR/hermes-gwp-asan"';
    const authenticatedJourney = "python mobile/scripts/verify-user-authenticated-journey.py";
    const runtimePreflightLines = workflow.split("\\n").filter(line =>
      line.includes(hermesPreflight) && line.includes("--iterations 20")
    );
    return step.includes("id: android_journey") &&
      step.includes("uses: reactivecircus/android-emulator-runner@") &&
      script.includes(preflightInvocation) &&
      runtimePreflightLines.length === 2 &&
      runtimePreflightLines.every(line => line.includes("--apk ") && line.includes("--evidence-dir ")) &&
      script.includes(authenticatedJourney) &&
      script.indexOf(hermesPreflight) < script.indexOf(authenticatedJourney) &&
      !workflow.includes("login_navigation_journey") &&
      !workflow.includes("AFCON360_E2E_LOGIN_NAVIGATION_ONLY=1");
  })()],
  ["Hermes source APK build allocates sufficient Gradle heap and Metaspace", (() => {
    const workflow = read("../.github/workflows/mobile-workspace.yml");
    const buildStart = workflow.indexOf("      - name: Build isolated User release APK");
    const cacheStart = workflow.indexOf("      - name: Save User Gradle dependency and task cache", buildStart);
    const buildStep = buildStart >= 0 && cacheStart > buildStart
      ? workflow.slice(buildStart, cacheStart) : "";
    return buildStep.includes("-Xmx3g -XX:MaxMetaspaceSize=1536m") &&
      buildStep.includes("Gradle JVM configuration:") &&
      buildStep.includes("./gradlew --no-daemon --build-cache --stacktrace assembleRelease");
  })()],
  ["Newer commits supersede stale same-PR runs while the shared EAS channel remains serialized", (() => {
    const workflow = read("../.github/workflows/mobile-workspace.yml");
    const concurrencyStart = workflow.indexOf("concurrency:");
    const permissionsStart = workflow.indexOf("\npermissions:", concurrencyStart);
    const workflowConcurrency = concurrencyStart >= 0
      ? workflow.slice(concurrencyStart, permissionsStart < 0 ? workflow.length : permissionsStart)
      : "";
    const journeyStart = workflow.indexOf("  user-authenticated-journey:");
    const journeyEnd = workflow.indexOf("  user-android-version-compatibility:", journeyStart);
    const journey = journeyStart >= 0
      ? workflow.slice(journeyStart, journeyEnd < 0 ? workflow.length : journeyEnd)
      : "";
    return workflowConcurrency.includes("cancel-in-progress: true") &&
      journey.includes("group: afcon360-user-e2e-shared-channel") &&
      journey.includes("cancel-in-progress: false");
  })()],
  ["Android E2E selects Explore through the FAB accessibility label, not the obsolete five-equal-tab coordinate fallback", read("scripts/verify-user-authenticated-journey.py").includes('tap_text("Explore Pamoja", last=True, allow_tab_bar=True)') && /accessibilityLabel="Explore Pamoja"/.test(read("apps/user/src/components/home/PamojaTabBar.tsx"))],
  ["Android-version matrix runs only after the primary journey succeeds", /needs\.user-authenticated-journey\.result == 'success'[\s\S]*?needs\.user-authenticated-journey\.outputs\.apk_rebuilt == 'true'/.test(read("../.github/workflows/mobile-workspace.yml"))],
  ["Failure diagnostics capture the app process log independently", /failure-app-logcat\.txt/.test(read("scripts/verify-user-authenticated-journey.py")) && /failure-activity-top\.txt/.test(read("scripts/verify-user-authenticated-journey.py"))],
  ["Android journey checks the updated Home wallet card, not the removed My bookings tile", /wait_for_text_scrolling\(\s*"Open your Pamoja wallet"/.test(read("scripts/verify-user-authenticated-journey.py")) && !/My bookings|Manage your stays and rides/.test(read("scripts/verify-user-authenticated-journey.py"))],
  ["Active offline foundation branch is included in CI", /feat\/user-offline-first-foundation-20261117/.test(read("../.github/workflows/mobile-workspace.yml"))],
];

let failed = false;
for (const [label, passed] of checks) {
  process.stdout.write((passed ? "PASS " : "FAIL ") + label + "\n");
  failed ||= !passed;
}
if (failed) process.exit(1);
