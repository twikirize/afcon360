import React, { useEffect, useState } from "react";
import Constants from "expo-constants";
import { Alert, Linking, Text, TextInput } from "react-native";
import { useRouter } from "expo-router";
import * as SecureStore from "expo-secure-store";
import { ActionButton, AppScreen, PageHeader, Panel, palette } from "@afcon360/mobile-ui";
import { SERVER_SELECTION_ENABLED, getSelectedApiBaseUrl, normalizePreviewApiBaseUrl } from "../src/services/api";
import { useAuth } from "../src/auth/AuthProvider";

const PUBLIC_PAMOJA_URL = "https://www.pamoja.space";
const METRO_URL_KEY = "afcon360.driver.metro-url";

function isPrivateIpv4(hostname: string): boolean {
  const parts = hostname.split(".");
  if (parts.length !== 4 || !parts.every(part => /^\d{1,3}$/.test(part))) return false;
  const octets = parts.map(Number);
  if (octets.some(value => value < 0 || value > 255)) return false;
  const [first, second] = octets;
  return first === 10 ||
    (first === 172 && second >= 16 && second <= 31) ||
    (first === 192 && second === 168);
}

function isLocalHost(hostname: string): boolean {
  const host = hostname.toLowerCase();
  return host === "localhost" || host === "127.0.0.1" ||
    host === "::1" || host === "[::1]" || host.endsWith(".localhost") ||
    host.endsWith(".local") || isPrivateIpv4(host);
}

function isPamojaServerUrl(value: string | null): boolean {
  if (!value) return false;
  try {
    const parsed = new URL(value);
    const host = parsed.hostname.toLowerCase();
    return parsed.protocol === "https:" &&
      (host === "pamoja.space" || host.endsWith(".pamoja.space"));
  } catch {
    return false;
  }
}

export default function ServerSettingsScreen() {
  const router = useRouter();
  const { changeApiServer } = useAuth();
  const [currentUrl, setCurrentUrl] = useState<string | null>(null);
  const [draftUrl, setDraftUrl] = useState("");
  const [metroDraft, setMetroDraft] = useState("");
  const [busy, setBusy] = useState(false);

  const configuredScheme = Constants.expoConfig?.scheme;
  const isDevelopmentClient = Constants.expoConfig?.extra?.isDevelopmentClient === true ||
    (Array.isArray(configuredScheme)
      ? configuredScheme.includes("afcon360-driver-preview-dev")
      : configuredScheme === "afcon360-driver-preview-dev");
  const runtimeApiBaseUrl = String(
    Constants.expoConfig?.extra?.apiBaseUrl ?? PUBLIC_PAMOJA_URL
  );
  const hasRuntimeLocalApi = runtimeApiBaseUrl.startsWith("http://");
  const isLivePamojaServer = isPamojaServerUrl(currentUrl);

  useEffect(() => {
    let active = true;
    void getSelectedApiBaseUrl().then(value => {
      if (active) {
        setCurrentUrl(value);
        setDraftUrl(value);
      }
    }).catch(() => {
      if (active) Alert.alert(
        "Connection settings unavailable",
        "AFCON360 Driver could not read the saved server setting."
      );
    });
    void SecureStore.getItemAsync(METRO_URL_KEY).then(value => {
      if (active) setMetroDraft(value ?? "");
    });
    return () => { active = false; };
  }, []);

  const save = async (value = draftUrl) => {
    if (busy) return;
    setBusy(true);
    try {
      const nextBaseUrl = normalizePreviewApiBaseUrl(value);
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 10000);
      let healthResponse: Response;
      try {
        healthResponse = await fetch(nextBaseUrl + "/api/health/ready", {
          method: "GET",
          headers: { Accept: "application/json" },
          signal: controller.signal
        });
      } catch {
        throw new Error(
          "AFCON360 could not reach a ready server. For Wi-Fi/hotspot, check that the phone and laptop share the same network, the Flask server listens on all interfaces, and Windows Firewall permits port 5000. For USB, start the laptop helper so ADB reverse can forward 127.0.0.1:5000."
        );
      } finally {
        clearTimeout(timeout);
      }
      const readiness = await healthResponse.json().catch(() => null) as { status?: string } | null;
      if (!healthResponse.ok || readiness?.status !== "ready") {
        throw new Error(
          "The server responded with HTTP " + healthResponse.status +
          ", but its database readiness check did not pass. Check the laptop API log and database connection."
        );
      }

      const result = await changeApiServer(nextBaseUrl);
      setCurrentUrl(result.baseUrl);
      setDraftUrl(result.baseUrl);
      if (!result.changed) {
        Alert.alert("Server already selected", "This Driver app is already connected to the selected ready server.");
        return;
      }
      const message = result.remoteLogoutConfirmed
        ? "The server has changed. Sign in again using a Driver test account that belongs to this environment."
        : "The server has changed and this device's saved credentials were cleared. The old server could not be contacted to confirm remote session revocation; its session may remain until it expires or is revoked there.";
      Alert.alert("Connection changed", message, [
        { text: "Continue", onPress: () => router.replace("/login" as never) }
      ]);
    } catch (error) {
      Alert.alert(
        "Could not change server",
        error instanceof Error ? error.message : "Check the address and try again."
      );
    } finally {
      setBusy(false);
    }
  };

  const connectToMetro = async () => {
    if (busy) return;
    setBusy(true);
    try {
      let parsed: URL;
      try {
        parsed = new URL(metroDraft.trim());
      } catch {
        throw new Error("Enter a complete Metro URL, for example http://192.168.1.20:8081.");
      }
      if (!["http:", "https:"].includes(parsed.protocol) ||
          !isLocalHost(parsed.hostname) ||
          parsed.username || parsed.password || parsed.search || parsed.hash ||
          (parsed.pathname && parsed.pathname !== "/")) {
        throw new Error("Metro must use a trusted laptop/private-network host without credentials, paths, queries or fragments.");
      }
      const metroOrigin = parsed.toString().replace(/\/$/, "");
      await SecureStore.setItemAsync(METRO_URL_KEY, metroOrigin);
      setMetroDraft(metroOrigin);
      const scheme = Array.isArray(configuredScheme)
        ? configuredScheme[0]
        : configuredScheme || "afcon360-driver-preview-dev";
      const deepLink = scheme + "://expo-development-client/?url=" + encodeURIComponent(metroOrigin);
      const supported = await Linking.canOpenURL(deepLink);
      if (!supported) {
        throw new Error("The Driver development client could not open the Metro link. Confirm the development APK is installed.");
      }
      await Linking.openURL(deepLink);
    } catch (error) {
      Alert.alert(
        "Could not connect to Metro",
        error instanceof Error ? error.message : "Check the laptop Metro address and try again."
      );
    } finally {
      setBusy(false);
    }
  };

  if (!SERVER_SELECTION_ENABLED) {
    return (
      <AppScreen>
        <Panel>
          <PageHeader
            eyebrow="Connection"
            title="Server selection unavailable."
            description="This setting is available only in an AFCON360 internal Driver preview build."
          />
          <ActionButton label="Back" onPress={() => router.back()} />
        </Panel>
      </AppScreen>
    );
  }

  return (
    <AppScreen>
      <PageHeader
        eyebrow={isLivePamojaServer ? "Pamoja live connection" : "Preview connection"}
        title="Choose your AFCON360 server."
        description="Use public Pamoja or connect this preview app to the laptop development server. Switching servers clears this device's saved sign-in credentials."
      />

      <Panel>
        <Text style={{ color: palette.muted, fontSize: 12, fontWeight: "800" }}>CURRENT SERVER</Text>
        <Text style={{ color: palette.ink, fontSize: 13, fontWeight: "800" }}>
          {currentUrl
            ? (isLivePamojaServer ? "PUBLIC PAMOJA — LIVE SERVER" : "DEVELOPMENT / PREVIEW SERVER")
            : "Checking saved server…"}
        </Text>
        <Text selectable style={{ color: palette.ink, fontSize: 14, fontWeight: "700" }}>
          {currentUrl ?? "Loading saved server…"}
        </Text>
        {isLivePamojaServer ? (
          <Text style={{ color: palette.muted, lineHeight: 20 }}>
            This app is using the live Pamoja API. Ordinary live use does not require Metro; compatible JavaScript updates use the Driver preview update channel, while native configuration or dependency changes require a new APK.
          </Text>
        ) : null}
      </Panel>

      <Panel>
        <Text style={{ color: palette.ink, fontSize: 14, fontWeight: "800" }}>Public Pamoja</Text>
        <Text style={{ color: palette.muted, lineHeight: 20 }}>
          Connect to the live public API over HTTPS. Use this only when you intend to test the live environment.
        </Text>
        <ActionButton
          label={busy ? "Checking server…" : "Use public Pamoja"}
          disabled={busy}
          onPress={() => { setDraftUrl(PUBLIC_PAMOJA_URL); void save(PUBLIC_PAMOJA_URL); }}
        />
      </Panel>

      {hasRuntimeLocalApi ? (
        <Panel>
          <Text style={{ color: palette.ink, fontSize: 14, fontWeight: "800" }}>Laptop development server</Text>
          <Text style={{ color: palette.muted, lineHeight: 20 }}>
            The current development session supplied this API origin. It may point to your laptop over Wi-Fi/hotspot or use 127.0.0.1 through an active USB ADB reverse tunnel.
          </Text>
          <Text selectable style={{ color: palette.ink, fontSize: 13, fontWeight: "700" }}>{runtimeApiBaseUrl}</Text>
          <ActionButton
            label={busy ? "Checking laptop server…" : "Use runtime laptop server"}
            disabled={busy}
            onPress={() => { setDraftUrl(runtimeApiBaseUrl); void save(runtimeApiBaseUrl); }}
          />
        </Panel>
      ) : null}

      <Panel>
        <Text style={{ color: palette.ink, fontSize: 14, fontWeight: "800" }}>Enter another preview server</Text>
        <Text style={{ color: palette.muted, lineHeight: 20 }}>
          For Wi-Fi/hotspot, enter the laptop's private IPv4 address on port 5000. For USB, enter http://127.0.0.1:5000 after the laptop helper has activated ADB reverse.
        </Text>
        <TextInput
          accessibilityLabel="API server address"
          autoCapitalize="none"
          autoCorrect={false}
          keyboardType="url"
          value={draftUrl}
          onChangeText={setDraftUrl}
          placeholder="http://192.168.x.x:5000 or http://127.0.0.1:5000"
          placeholderTextColor={palette.muted}
          editable={!busy}
          style={{ borderWidth: 1, borderColor: palette.border, borderRadius: 10, padding: 12, color: palette.ink, backgroundColor: palette.surface }}
        />
        <ActionButton
          label={busy ? "Checking server…" : "Test and save server"}
          disabled={busy || !draftUrl.trim()}
          onPress={() => { void save(); }}
        />
      </Panel>

      {isDevelopmentClient ? (
        <Panel>
          <Text style={{ color: palette.ink, fontSize: 14, fontWeight: "800" }}>Metro — developer-only Fast Refresh</Text>
          <Text style={{ color: palette.muted, lineHeight: 20 }}>
            Metro serves in-progress React Native code from your laptop to this separate development-client build. It does not replace the Pamoja API connection and is not required by ordinary preview users.
          </Text>
          <TextInput
            accessibilityLabel="Metro bundler address"
            autoCapitalize="none"
            autoCorrect={false}
            keyboardType="url"
            value={metroDraft}
            onChangeText={setMetroDraft}
            placeholder="http://laptop-ip:8081 or http://127.0.0.1:8081"
            placeholderTextColor={palette.muted}
            editable={!busy}
            style={{ borderWidth: 1, borderColor: palette.border, borderRadius: 10, padding: 12, color: palette.ink, backgroundColor: palette.surface }}
          />
          <ActionButton
            label={busy ? "Connecting…" : "Save and connect to Metro"}
            disabled={busy || !metroDraft.trim()}
            onPress={() => { void connectToMetro(); }}
          />
        </Panel>
      ) : null}

      <Text style={{ color: palette.muted, fontSize: 12, lineHeight: 18 }}>
        Security: public and remote servers must use HTTPS. Plain HTTP is restricted to private-network preview testing on port 5000 or a local USB ADB tunnel. Wi-Fi/hotspot HTTP is not encrypted; use trusted test networks and synthetic test accounts only. Never send production credentials or financial information over HTTP.
      </Text>
      <ActionButton label="Back" disabled={busy} onPress={() => router.back()} />
    </AppScreen>
  );
}
