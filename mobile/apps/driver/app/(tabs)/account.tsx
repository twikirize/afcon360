import React, { useCallback, useState } from "react";
import { ActivityIndicator, Alert, Linking, Share, Text, View } from "react-native";
import * as WebBrowser from "expo-web-browser";
import * as Updates from "expo-updates";
import { useFocusEffect, useRouter } from "expo-router";
import {
  ActionButton,
  AppScreen,
  EmptyState,
  PageHeader,
  Panel,
  SectionTitle,
  StatusPill,
  palette
} from "@afcon360/mobile-ui";
import { useAuth } from "../../src/auth/AuthProvider";
import { authClient, SERVER_SELECTION_ENABLED } from "../../src/services/api";

type ReadinessCheck = {
  key: string;
  label: string;
  ok: boolean;
  required: boolean;
  hint?: string;
};

type DriverProfileSummary = {
  driver_code: string;
  verification_tier: string;
  compliance_status: string;
  is_online: boolean;
  is_available: boolean;
  go_live: {
    ready: boolean;
    checks: ReadinessCheck[];
  };
  performance?: {
    reliability_score?: number | null;
    safety_score?: number | null;
    acceptance_rate?: string | null;
    cancellation_rate?: string | null;
    total_trips?: number | null;
    completed_trips?: number | null;
    total_duration_minutes?: number | null;
    total_distance_km?: string | null;
    average_rating?: string | null;
    total_ratings?: number | null;
  };
  assigned_vehicle?: {
    make?: string | null;
    model?: string | null;
    year?: number | null;
    license_plate?: string | null;
    vehicle_class?: string | null;
    passenger_capacity?: number | null;
  } | null;
};

function AccountValue({ label, value }: { label: string; value: string }) {
  return (
    <View style={{ flex: 1, minWidth: 125, gap: 3 }}>
      <Text style={{ color: palette.muted, fontSize: 11, fontWeight: "700" }}>{label}</Text>
      <Text style={{ color: palette.ink, fontSize: 13, fontWeight: "800" }}>{value}</Text>
    </View>
  );
}

export default function DriverAccount() {
  const router = useRouter();
  const { user, logout } = useAuth();
  const [profile, setProfile] = useState<DriverProfileSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [updateBusy, setUpdateBusy] = useState(false);
  const [updateReady, setUpdateReady] = useState(false);
  const [updateMessage, setUpdateMessage] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const response = await authClient.request<{ data: DriverProfileSummary }>(
        "/api/mobile/v1/driver/me"
      );
      setProfile(response.data);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Driver approval and readiness could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, []);

  useFocusEffect(
    useCallback(() => {
      void load();
    }, [load])
  );

  const share = async (url: string, message: string) => {
    try {
      await Share.share({ message: message + " " + url, url });
    } catch {
      Alert.alert("Share unavailable", "Copy this link: " + url);
    }
  };

  const checkAppUpdates = async () => {
    if (!Updates.isEnabled) {
      setUpdateMessage("Automatic updates are not configured in this installed build yet.");
      return;
    }
    setUpdateBusy(true);
    setUpdateMessage(null);
    try {
      const check = await Updates.checkForUpdateAsync();
      if (!check.isAvailable) {
        setUpdateReady(false);
        setUpdateMessage("This Driver app is already up to date.");
        return;
      }
      const result = await Updates.fetchUpdateAsync();
      setUpdateReady(result.isNew);
      setUpdateMessage(
        result.isNew
          ? "An update is downloaded. Apply it when you are safely off duty; your next launch will use the new version."
          : "No new compatible update was downloaded."
      );
    } catch (e) {
      setUpdateMessage(
        e instanceof Error
          ? "Update check failed: " + e.message
          : "AFCON360 could not check for updates. Try again later."
      );
    } finally {
      setUpdateBusy(false);
    }
  };

  const applyAppUpdate = async () => {
    if (!updateReady || updateBusy) return;
    setUpdateBusy(true);
    try {
      await Updates.reloadAsync();
    } catch (e) {
      setUpdateMessage(
        e instanceof Error
          ? "The update is ready, but the app could not restart: " + e.message
          : "The update is ready. Close and reopen AFCON360 Driver to apply it."
      );
      setUpdateBusy(false);
    }
  };

  const signOut = () => {
    Alert.alert("Sign out", "Sign out this driver device?", [
      { text: "Cancel", style: "cancel" },
      {
        text: "Sign out",
        onPress: () => {
          void logout()
            .then(() => router.replace("/login"))
            .catch(() => router.replace("/login"));
        }
      }
    ]);
  };

  return (
    <AppScreen>
      <PageHeader
        eyebrow="Driver account"
        title="Your AFCON360 identity."
        description="Review your server-verified driver status and the requirements for going online."
      />

      <Panel>
        <StatusPill tone="green">Signed in securely</StatusPill>
        <SectionTitle>{user?.display_name ?? user?.username ?? "Driver account"}</SectionTitle>
        <Text style={{ color: palette.muted, fontSize: 12 }}>{user?.email ?? ""}</Text>
      </Panel>

      <Panel>
        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
          <SectionTitle>Driver approval and readiness</SectionTitle>
          {profile ? (
            <StatusPill tone={profile.go_live?.ready ? "green" : "gold"}>
              {profile.go_live?.ready ? "Ready to go live" : "Not ready"}
            </StatusPill>
          ) : null}
        </View>

        {loading && !profile ? <ActivityIndicator color={palette.green} /> : null}
        {error ? (
          <View style={{ gap: 8 }}>
            <Text accessibilityRole="alert" style={{ color: "#9A3A2F", fontSize: 13, lineHeight: 19 }}>
              {error}
            </Text>
            <ActionButton
              label={loading ? "Refreshing…" : "Retry driver status"}
              disabled={loading}
              onPress={() => { setLoading(true); void load(); }}
            />
          </View>
        ) : null}

        {profile ? (
          <>
            <Text style={{ color: palette.ink, fontSize: 18, fontWeight: "900" }}>
              Driver {profile.driver_code}
            </Text>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 14 }}>
              <AccountValue label="Verification" value={profile.verification_tier} />
              <AccountValue label="Compliance" value={profile.compliance_status} />
              <AccountValue label="Availability" value={profile.is_available ? "Available" : "Not available"} />
              <AccountValue label="Operating status" value={profile.is_online ? "Online" : "Offline"} />
            </View>
            <View style={{ height: 1, backgroundColor: palette.border }} />
            <Text style={{ color: palette.ink, fontSize: 14, fontWeight: "900" }}>
              Go-live checklist
            </Text>
            {(profile.go_live?.checks ?? []).map(check => (
              <View
                key={check.key}
                style={{ flexDirection: "row", alignItems: "flex-start", gap: 9 }}
              >
                <Text style={{ color: check.ok ? palette.greenDark : "#9A6B12", fontSize: 15, fontWeight: "900" }}>
                  {check.ok ? "✓" : "•"}
                </Text>
                <View style={{ flex: 1, gap: 3 }}>
                  <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: 6 }}>
                    <Text style={{ color: palette.ink, fontSize: 12, fontWeight: "800" }}>
                      {check.label}
                    </Text>
                    <Text style={{ color: palette.muted, fontSize: 10 }}>
                      {check.required ? "Required" : "Optional"}
                    </Text>
                  </View>
                  {!check.ok && check.hint ? (
                    <Text style={{ color: palette.muted, fontSize: 11, lineHeight: 16 }}>
                      {check.hint}
                    </Text>
                  ) : null}
                </View>
                <StatusPill tone={check.ok ? "green" : "gold"}>
                  {check.ok ? "Met" : "Pending"}
                </StatusPill>
              </View>
            ))}
            {(profile.go_live?.checks ?? []).length === 0 ? (
              <EmptyState
                title="Checklist unavailable"
                description="AFCON360 did not return the current go-live requirements. Refresh to try again."
              />
            ) : null}
            <Text style={{ color: palette.muted, fontSize: 11, lineHeight: 16 }}>
              These checks are read directly from AFCON360 Transport. The app cannot approve a driver or bypass a requirement.
            </Text>
          </>
        ) : null}

        <ActionButton
          label={loading ? "Refreshing…" : "Refresh driver status"}
          disabled={loading}
          onPress={() => { setLoading(true); void load(); }}
        />
      </Panel>

      {profile?.performance ? (
        <Panel>
          <SectionTitle>Driving performance</SectionTitle>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 14 }}>
            <AccountValue
              label="Average rating"
              value={profile.performance.average_rating ?? "Not rated"}
            />
            <AccountValue
              label="Total ratings"
              value={profile.performance.total_ratings === null || profile.performance.total_ratings === undefined
                ? "Not available"
                : String(profile.performance.total_ratings)}
            />
            <AccountValue
              label="Reliability score"
              value={profile.performance.reliability_score === null || profile.performance.reliability_score === undefined
                ? "Not available"
                : String(profile.performance.reliability_score) + "/100"}
            />
            <AccountValue
              label="Safety score"
              value={profile.performance.safety_score === null || profile.performance.safety_score === undefined
                ? "Not available"
                : String(profile.performance.safety_score) + "/100"}
            />
            <AccountValue
              label="Acceptance rate"
              value={profile.performance.acceptance_rate
                ? profile.performance.acceptance_rate + "%"
                : "Not available"}
            />
            <AccountValue
              label="Cancellation rate"
              value={profile.performance.cancellation_rate
                ? profile.performance.cancellation_rate + "%"
                : "Not available"}
            />
            <AccountValue
              label="Completed trips"
              value={profile.performance.completed_trips === null || profile.performance.completed_trips === undefined
                ? "Not available"
                : String(profile.performance.completed_trips)}
            />
            <AccountValue
              label="Total trips"
              value={profile.performance.total_trips === null || profile.performance.total_trips === undefined
                ? "Not available"
                : String(profile.performance.total_trips)}
            />
            <AccountValue
              label="Driving distance"
              value={profile.performance.total_distance_km
                ? profile.performance.total_distance_km + " km"
                : "Not available"}
            />
            <AccountValue
              label="Total driving time"
              value={profile.performance.total_duration_minutes === null || profile.performance.total_duration_minutes === undefined
                ? "Not available"
                : String(profile.performance.total_duration_minutes) + " min"}
            />
          </View>
          <Text style={{ color: palette.muted, fontSize: 11, lineHeight: 16 }}>
            These figures come from AFCON360 Transport. The app does not calculate or alter your performance scores.
          </Text>
        </Panel>
      ) : null}

      <Panel>
        <SectionTitle>Current assigned vehicle</SectionTitle>
        {profile?.assigned_vehicle ? (
          <>
            <Text style={{ color: palette.ink, fontSize: 16, fontWeight: "900" }}>
              {[profile.assigned_vehicle.make, profile.assigned_vehicle.model, profile.assigned_vehicle.year]
                .filter(value => value !== undefined && value !== null && value !== "")
                .join(" ")}
            </Text>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 14 }}>
              <AccountValue label="Registration" value={profile.assigned_vehicle.license_plate ?? "Not provided"} />
              <AccountValue label="Vehicle class" value={profile.assigned_vehicle.vehicle_class ?? "Not provided"} />
              <AccountValue
                label="Passenger capacity"
                value={profile.assigned_vehicle.passenger_capacity === null || profile.assigned_vehicle.passenger_capacity === undefined
                  ? "Not provided"
                  : String(profile.assigned_vehicle.passenger_capacity)}
              />
            </View>
          </>
        ) : (
          <EmptyState
            title="No vehicle assigned"
            description="AFCON360 Transport has not assigned an operating vehicle to this Driver profile."
          />
        )}
        <Text style={{ color: palette.muted, fontSize: 11, lineHeight: 16 }}>
          This is your current assignment, not a list of vehicles you own.
        </Text>
      </Panel>

      <Panel>
        <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
          <SectionTitle>App updates</SectionTitle>
          <StatusPill tone={Updates.isEnabled ? "green" : "neutral"}>
            {Updates.isEnabled ? "Update service enabled" : "Setup required"}
          </StatusPill>
        </View>
        <Text style={{ color: palette.muted, fontSize: 12, lineHeight: 18 }}>
          Compatible JavaScript updates can arrive through the Driver preview update channel. Changes to native Android components, permissions or build configuration require a new APK.
        </Text>
        {updateMessage ? (
          <Text accessibilityRole="status" style={{ color: palette.ink, fontSize: 12, lineHeight: 18 }}>
            {updateMessage}
          </Text>
        ) : null}
        <ActionButton
          label={updateBusy ? "Checking…" : "Check for app updates"}
          disabled={updateBusy || !Updates.isEnabled}
          onPress={() => { void checkAppUpdates(); }}
        />
        {updateReady ? (
          <ActionButton
            label="Apply downloaded update"
            disabled={updateBusy}
            onPress={() => { void applyAppUpdate(); }}
          />
        ) : null}
      </Panel>

      <Panel>
        <SectionTitle>Account and help</SectionTitle>
        {SERVER_SELECTION_ENABLED ? (
          <ActionButton
            label="Connection settings (preview)"
            onPress={() => router.push("/server-settings" as never)}
          />
        ) : null}
        <ActionButton
          label="Transport notifications"
          onPress={() => router.push("/notifications")}
        />
        <ActionButton
          label="Report a safety or service incident"
          onPress={() => router.push("/incidents")}
        />
        <ActionButton
          label="Email AFCON360 support"
          onPress={() => {
            void Linking.openURL("mailto:support@afcon360.com?subject=AFCON360%20Driver%20Support")
              .catch(() => Alert.alert("Email unavailable", "Contact support@afcon360.com from your email app."));
          }}
        />
        <ActionButton
          label="Contact AFCON360 support"
          onPress={() => { void WebBrowser.openBrowserAsync("https://www.pamoja.space/support"); }}
        />
        <ActionButton
          label="Share AFCON360 Driver page"
          onPress={() => share("https://www.pamoja.space/apps", "AFCON360 Driver — official app information and downloads.")}
        />
        <ActionButton
          label="Privacy notice (working draft)"
          onPress={() => { void WebBrowser.openBrowserAsync("https://www.pamoja.space/apps/privacy"); }}
        />
        <Text style={{ color: palette.muted, fontSize: 11, lineHeight: 16 }}>
          Legal approval pending. This notice remains a working draft and is not the final approved privacy policy.
        </Text>
        <ActionButton label="Delete AFCON360 account" onPress={() => router.push("/delete-account")} />
        <ActionButton label="Sign out" onPress={signOut} />
      </Panel>
      <Text style={{ color: palette.muted, fontSize: 12 }}>
        Vehicle registration, ownership changes and document review remain governed by AFCON360 Transport.
      </Text>
    </AppScreen>
  );
}
