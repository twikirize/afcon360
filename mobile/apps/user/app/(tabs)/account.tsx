import React, { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Pressable,
  Share,
  StyleSheet,
  Text,
  View,
} from "react-native";
import * as SecureStore from "expo-secure-store";
import * as WebBrowser from "expo-web-browser";
import { useRouter } from "expo-router";
import {
  PamojaScreen as AppScreen,
  PamojaPageHeader as PageHeader,
} from "../../src/components/PamojaScreen";
import { SERVER_SELECTION_ENABLED } from "../../src/services/api";

type LanguageCode = "en" | "fr" | "sw" | "ar";
type RegionCode = "UG" | "KE" | "TZ" | "RW" | "NG" | "MA" | "EG" | "TN" | "GLOBAL";

type AppPreferences = {
  language: LanguageCode;
  region: RegionCode;
};

const APP_PREFERENCES_KEY = "pamoja.user.display-preferences.v1";
const DEFAULT_PREFERENCES: AppPreferences = { language: "en", region: "GLOBAL" };
const PRIVACY_URL = "https://www.pamoja.space/apps/privacy";
const DOWNLOAD_URL = "https://www.pamoja.space/download";

const LANGUAGE_OPTIONS: Array<{ value: LanguageCode; label: string }> = [
  { value: "en", label: "English" },
  { value: "fr", label: "Français" },
  { value: "sw", label: "Kiswahili" },
  { value: "ar", label: "العربية" },
];

const REGION_OPTIONS: Array<{ value: RegionCode; label: string }> = [
  { value: "UG", label: "Uganda" },
  { value: "KE", label: "Kenya" },
  { value: "TZ", label: "Tanzania" },
  { value: "RW", label: "Rwanda" },
  { value: "NG", label: "Nigeria" },
  { value: "MA", label: "Morocco" },
  { value: "EG", label: "Egypt" },
  { value: "TN", label: "Tunisia" },
  { value: "GLOBAL", label: "International" },
];

function isLanguageCode(value: unknown): value is LanguageCode {
  return LANGUAGE_OPTIONS.some((option) => option.value === value);
}

function isRegionCode(value: unknown): value is RegionCode {
  return REGION_OPTIONS.some((option) => option.value === value);
}

function normalizePreferences(value: unknown): AppPreferences {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return DEFAULT_PREFERENCES;
  }
  const record = value as Record<string, unknown>;
  return {
    language: isLanguageCode(record.language) ? record.language : DEFAULT_PREFERENCES.language,
    region: isRegionCode(record.region) ? record.region : DEFAULT_PREFERENCES.region,
  };
}

function MoreSection({
  title,
  description,
  children,
}: {
  title: string;
  description: string;
  children: React.ReactNode;
}) {
  return (
    <View style={styles.section}>
      <View style={styles.sectionHeading}>
        <Text accessibilityRole="header" style={styles.sectionTitle}>{title}</Text>
        <Text style={styles.sectionDescription}>{description}</Text>
      </View>
      <View style={styles.card}>{children}</View>
    </View>
  );
}

function MoreMenuRow({
  title,
  description,
  symbol,
  onPress,
  external = false,
  last = false,
}: {
  title: string;
  description: string;
  symbol: string;
  onPress: () => void;
  external?: boolean;
  last?: boolean;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={external ? title + ". Opens on Pamoja website" : title}
      onPress={onPress}
      style={({ pressed }) => [
        styles.menuRow,
        !last && styles.rowDivider,
        pressed && styles.rowPressed,
      ]}
    >
      <View style={styles.menuIcon}>
        <Text style={styles.menuIconText}>{symbol}</Text>
      </View>
      <View style={styles.menuCopy}>
        <Text style={styles.menuTitle}>{title}</Text>
        <Text style={styles.menuDescription}>{description}</Text>
        {external ? <Text style={styles.externalHint}>OPENS ON PAMOJA WEBSITE</Text> : null}
      </View>
      <Text style={styles.arrow}>{external ? "↗" : "›"}</Text>
    </Pressable>
  );
}

function PreferenceChoices<T extends string>({
  label,
  value,
  options,
  disabled,
  onSelect,
}: {
  label: string;
  value: T;
  options: Array<{ value: T; label: string }>;
  disabled: boolean;
  onSelect: (value: T) => void;
}) {
  return (
    <View style={styles.preferenceGroup}>
      <Text style={styles.preferenceLabel}>{label}</Text>
      <View style={styles.choiceWrap}>
        {options.map((option) => {
          const selected = option.value === value;
          return (
            <Pressable
              key={option.value}
              accessibilityRole="button"
              accessibilityState={{ selected, disabled }}
              disabled={disabled}
              onPress={() => onSelect(option.value)}
              style={[
                styles.choice,
                selected && styles.choiceSelected,
                disabled && styles.choiceDisabled,
              ]}
            >
              <Text style={[styles.choiceText, selected && styles.choiceTextSelected]}>
                {option.label}
              </Text>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

export default function MoreScreen() {
  const router = useRouter();
  const [preferences, setPreferences] = useState<AppPreferences>(DEFAULT_PREFERENCES);
  const [loadingPreferences, setLoadingPreferences] = useState(true);
  const [savingPreferences, setSavingPreferences] = useState(false);
  const [preferenceMessage, setPreferenceMessage] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    void (async () => {
      try {
        const stored = await SecureStore.getItemAsync(APP_PREFERENCES_KEY);
        if (!active) return;
        if (stored) {
          try {
            setPreferences(normalizePreferences(JSON.parse(stored)));
          } catch {
            setPreferences(DEFAULT_PREFERENCES);
          }
        }
      } catch {
        if (active) {
          setPreferenceMessage("Saved preferences could not be read on this device. Default choices are shown.");
        }
      } finally {
        if (active) setLoadingPreferences(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const savePreferences = useCallback(async (next: AppPreferences) => {
    if (savingPreferences) return;
    setSavingPreferences(true);
    try {
      await SecureStore.setItemAsync(APP_PREFERENCES_KEY, JSON.stringify(next));
      setPreferences(next);
      setPreferenceMessage("Preferences saved securely on this device.");
    } catch {
      setPreferenceMessage("Could not save that preference. Your previous saved choice remains unchanged.");
    } finally {
      setSavingPreferences(false);
    }
  }, [savingPreferences]);

  const openPrivacyNotice = async () => {
    try {
      await WebBrowser.openBrowserAsync(PRIVACY_URL);
    } catch {
      Alert.alert("Privacy notice unavailable", "Pamoja could not open the privacy notice. Please try again later.");
    }
  };

  const openOfficialDownloads = async () => {
    try {
      await WebBrowser.openBrowserAsync(DOWNLOAD_URL);
    } catch {
      Alert.alert("Downloads unavailable", "Pamoja could not open the official downloads page. Please try again later.");
    }
  };

  const sharePamoja = async () => {
    try {
      await Share.share({
        message: "Pamoja — official app information and downloads. " + DOWNLOAD_URL,
        url: DOWNLOAD_URL,
      });
    } catch {
      Alert.alert("Share unavailable", "Open the official Pamoja downloads page: " + DOWNLOAD_URL);
    }
  };

  return (
    <AppScreen>
      <PageHeader
        eyebrow="Application"
        title="More."
        description="Manage this installed Pamoja app, its preferences, updates and connection."
      />

      <MoreSection
        title="App preferences"
        description="These choices are stored securely on this device."
      >
        <View style={styles.preferenceContent}>
          <PreferenceChoices
            label="Language preference"
            value={preferences.language}
            options={LANGUAGE_OPTIONS}
            disabled={loadingPreferences || savingPreferences}
            onSelect={(language) => void savePreferences({ ...preferences, language })}
          />
          <View style={styles.innerDivider} />
          <PreferenceChoices
            label="Region preference"
            value={preferences.region}
            options={REGION_OPTIONS}
            disabled={loadingPreferences || savingPreferences}
            onSelect={(region) => void savePreferences({ ...preferences, region })}
          />
          <Text style={styles.preferenceNote}>
            These are saved preferences only. Full translated app content and Arabic right-to-left layout are not yet implemented. Region does not change wallet or payment currency, exchange rates, or financial calculations.
          </Text>
          <Text accessibilityLiveRegion="polite" style={styles.preferenceStatus}>
            {preferenceMessage ?? (loadingPreferences ? "Loading saved preferences…" : "Preferences are stored on this device only.")}
          </Text>
        </View>
      </MoreSection>

      <MoreSection
        title="App and connection"
        description="Version, update and development connection controls for this installation."
      >
        <MoreMenuRow
          title="Version and updates"
          description="View the installed app version and check for compatible updates."
          symbol="⬆"
          onPress={() => router.push("/(service)/settings" as never)}
          last={!SERVER_SELECTION_ENABLED}
        />
        {SERVER_SELECTION_ENABLED ? (
          <MoreMenuRow
            title="Connection settings"
            description="Choose the preview server used by this app."
            symbol="⇄"
            onPress={() => router.push("/server-settings" as never)}
            last
          />
        ) : null}
      </MoreSection>

      {__DEV__ ? (
        <MoreSection
          title="Developer tools"
          description="Development-only connection utilities."
        >
          <MoreMenuRow
            title="Metro connection"
            description="Connect this development app to its Metro bundler."
            symbol="⚡"
            onPress={() => router.push("/connection" as never)}
            last
          />
        </MoreSection>
      ) : null}

      <MoreSection
        title="Pamoja information"
        description="Official app information and privacy."
      >
        <MoreMenuRow
          title="Privacy notice"
          description="Read how Pamoja handles information. This notice is not represented as legal approval."
          symbol="◇"
          onPress={() => void openPrivacyNotice()}
          external
        />
        <MoreMenuRow
          title="Official downloads"
          description="Open the verified Pamoja app downloads page."
          symbol="↓"
          onPress={() => void openOfficialDownloads()}
          external
        />
        <MoreMenuRow
          title="Share Pamoja"
          description="Share the official Pamoja app information and downloads link."
          symbol="↗"
          onPress={() => void sharePamoja()}
          last
        />
      </MoreSection>

      <Text style={styles.footer}>Pamoja · Application and device settings</Text>
    </AppScreen>
  );
}

const styles = StyleSheet.create({
  section: { gap: 9 },
  sectionHeading: { gap: 3 },
  sectionTitle: { color: "#122419", fontSize: 14, fontWeight: "900", letterSpacing: 0.25 },
  sectionDescription: { color: "#6C766E", fontSize: 11, lineHeight: 16 },
  card: {
    overflow: "hidden",
    borderRadius: 16,
    borderWidth: 1,
    borderColor: "#E6EAE4",
    backgroundColor: "#FFFFFF",
  },
  menuRow: {
    minHeight: 72,
    flexDirection: "row",
    alignItems: "center",
    gap: 11,
    paddingHorizontal: 12,
    paddingVertical: 11,
  },
  rowDivider: { borderBottomWidth: 1, borderBottomColor: "#E6EAE4" },
  rowPressed: { backgroundColor: "#F1F6F2" },
  menuIcon: {
    width: 40,
    height: 40,
    borderRadius: 13,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "#E7F1E9",
  },
  menuIconText: { color: "#175D37", fontSize: 20, fontWeight: "800" },
  menuCopy: { flex: 1, minWidth: 0, gap: 2 },
  menuTitle: { color: "#122419", fontSize: 12, fontWeight: "900" },
  menuDescription: { color: "#6C766E", fontSize: 10, lineHeight: 15 },
  externalHint: { color: "#477655", fontSize: 8, fontWeight: "900", letterSpacing: 0.5, marginTop: 2 },
  arrow: { color: "#477655", fontSize: 19, fontWeight: "700", paddingHorizontal: 3 },
  preferenceContent: { padding: 14, gap: 12 },
  preferenceGroup: { gap: 8 },
  preferenceLabel: { color: "#122419", fontSize: 12, fontWeight: "900" },
  choiceWrap: { flexDirection: "row", flexWrap: "wrap", gap: 7 },
  choice: {
    minHeight: 36,
    paddingHorizontal: 11,
    paddingVertical: 8,
    borderRadius: 999,
    borderWidth: 1,
    borderColor: "#DCE5DD",
    backgroundColor: "#FFFFFF",
    justifyContent: "center",
  },
  choiceSelected: { borderColor: "#0E5B36", backgroundColor: "#E8F4EC" },
  choiceDisabled: { opacity: 0.55 },
  choiceText: { color: "#425247", fontSize: 10, fontWeight: "700" },
  choiceTextSelected: { color: "#0E5B36", fontWeight: "900" },
  innerDivider: { height: 1, backgroundColor: "#E6EAE4" },
  preferenceNote: { color: "#6C766E", fontSize: 10, lineHeight: 15 },
  preferenceStatus: { color: "#477655", fontSize: 10, lineHeight: 15 },
  footer: { color: "#6C766E", textAlign: "center", fontSize: 10, paddingVertical: 6 },
});
