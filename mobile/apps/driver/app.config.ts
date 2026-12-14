import type { ExpoConfig } from "expo/config";

const isPreview = process.env.AFCON360_PREVIEW_BUILD === "true";
const isDevelopmentClient = process.env.AFCON360_DEVELOPMENT_CLIENT === "true";
if (isDevelopmentClient && !isPreview) {
  throw new Error("AFCON360 Driver development-client builds must use the internal preview identity.");
}
const appId = "space.pamoja.afcon360.driver" + (isPreview ? ".preview" : "") + (isDevelopmentClient ? ".dev" : "");
// EAS project IDs are public identifiers, not credentials. Keep the Driver
// project linked even when the optional GitHub repository variable is absent.
const easProjectId = (
  process.env.AFCON360_DRIVER_EAS_PROJECT_ID ??
  process.env.EAS_PROJECT_ID ??
  "4196f859-ddbd-47b1-82e6-8bc441ede17b"
).trim();
const updateChannel = isDevelopmentClient ? "driver-development" : isPreview ? "driver-preview" : "driver-production";
const updatesEnabled = Boolean(easProjectId);

const plugins: NonNullable<ExpoConfig["plugins"]> = [
  "expo-router",
  "./plugins/withReactNativeGradlePluginPortal",
  "expo-secure-store",
  "expo-dev-client",
  "expo-updates"
];

// Cleartext HTTP is enabled only for the internal preview APK.
// The API client additionally limits HTTP to private IPv4 staging addresses on port 5000.
if (isPreview) {
  plugins.push(["expo-build-properties", { android: { usesCleartextTraffic: true } }]);
}

plugins.push([
  "expo-location",
  {
    locationWhenInUsePermission:
      "Allow AFCON360 Driver to use your location while you are using the app for availability and trip navigation."
  }
]);

// This app config defines the binary runtime contract. Changes to its native
// update configuration require one fresh APK; later JS-only changes use OTA.

const config: ExpoConfig = {
  name: isDevelopmentClient ? "AFCON360 Driver Developer" : isPreview ? "AFCON360 Driver Preview" : "AFCON360 Driver",
  slug: "afcon360-driver",
  scheme: isDevelopmentClient ? "afcon360-driver-preview-dev" : isPreview ? "afcon360-driver-preview" : "afcon360-driver",
  version: "1.0.0",
  // Native fingerprints keep JavaScript-only changes compatible with the
  // installed binary, while forcing a new runtime when native dependencies
  // or generated native configuration genuinely change.
  runtimeVersion: { policy: "fingerprint" },
  updates: updatesEnabled && easProjectId
    ? {
        url: `https://u.expo.dev/${easProjectId}`,
        requestHeaders: { "expo-channel-name": updateChannel },
        checkAutomatically: "ON_LOAD",
        fallbackToCacheTimeout: 0,
        maxUpdatesToKeep: 3
      }
    : { enabled: false },
  orientation: "default",
  userInterfaceStyle: "automatic",
  ios: {
    bundleIdentifier: appId,
    deploymentTarget: "16.4",
    supportsTablet: true,
    infoPlist: {
      NSLocationWhenInUseUsageDescription:
        "AFCON360 Driver uses your location while you are using the app to support availability and trip navigation."
    }
  },
  android: {
    package: appId,
    versionCode: Math.max(1, Number.parseInt(process.env.AFCON360_ANDROID_VERSION_CODE ?? "1", 10) || 1),
    allowBackup: false,
    // Use scoped system pickers rather than broad legacy storage permissions.
    // Driver does not require full-screen overlay access.
    blockedPermissions: [
      "android.permission.READ_EXTERNAL_STORAGE",
      "android.permission.WRITE_EXTERNAL_STORAGE",
      "android.permission.SYSTEM_ALERT_WINDOW"
    ],
    adaptiveIcon: { backgroundColor: "#087A4B" }
  },
  plugins,
  extra: {
    apiBaseUrl: isDevelopmentClient
      ? (process.env.EXPO_PUBLIC_API_BASE_URL?.trim() || "http://127.0.0.1:5000")
      : (process.env.EXPO_PUBLIC_API_BASE_URL?.trim() || "https://www.pamoja.space"),
    allowServerSelection: isPreview,
    isDevelopmentClient,
    ...(easProjectId ? { eas: { projectId: easProjectId } } : {})
  }
};

export default config;
