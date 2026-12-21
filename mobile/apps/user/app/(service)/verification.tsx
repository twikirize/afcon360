import React, { useCallback } from "react";
import { Alert, StyleSheet, Text, View } from "react-native";
import * as WebBrowser from "expo-web-browser";
import { useAuth } from "../../src/auth/AuthProvider";
import {
  PamojaActionButton,
  PamojaPageHeader,
  PamojaPanel,
  PamojaScreen,
  PamojaSectionTitle,
  PamojaStatusPill,
} from "../../src/components/PamojaScreen";
import { createWebsiteHandoffUrl } from "../../src/services/api";

function VerificationFact({
  label,
  detail,
  confirmed,
  status,
}: {
  label: string;
  detail: string;
  confirmed: boolean;
  status: string;
}) {
  return (
    <View style={styles.fact}>
      <View style={styles.factCopy}>
        <Text style={styles.factLabel}>{label}</Text>
        <Text style={styles.factDetail}>{detail}</Text>
      </View>
      <PamojaStatusPill tone={confirmed ? "green" : "gold"}>
        {status}
      </PamojaStatusPill>
    </View>
  );
}

export default function VerificationScreen() {
  const { user } = useAuth();
  const emailVerified = user?.email_verified === true;
  const mfaEnabled = user?.mfa_enabled === true;

  const openKycCentre = useCallback(async () => {
    try {
      const handoffUrl = await createWebsiteHandoffUrl("/kyc/");
      await WebBrowser.openBrowserAsync(handoffUrl);
    } catch (error) {
      Alert.alert(
        "Verification centre unavailable",
        error instanceof Error
          ? error.message
          : "Pamoja could not open your secure identity-verification centre."
      );
    }
  }, []);

  return (
    <PamojaScreen>
      <PamojaPageHeader
        eyebrow="Account verification"
        title="Verification & identity."
        description="Review your account checks and manage your identity-verification submissions."
      />

      <PamojaPanel>
        <PamojaSectionTitle>Account checks</PamojaSectionTitle>
        <VerificationFact
          label="Email address"
          detail={user?.email || "No email address is recorded on this account."}
          confirmed={emailVerified}
          status={emailVerified ? "Verified" : "Not verified"}
        />
        <VerificationFact
          label="Two-step sign-in"
          detail="An additional sign-in check protects your account."
          confirmed={mfaEnabled}
          status={mfaEnabled ? "Enabled" : "Not enabled"}
        />
      </PamojaPanel>

      <PamojaPanel>
        <PamojaSectionTitle>Identity documents & KYC</PamojaSectionTitle>
        <Text style={styles.body}>
          Submit and manage your identity documents, address evidence and any
          requested replacements in the secure Pamoja verification centre.
        </Text>
        <Text style={styles.boundary}>
          Native document history, per-file review status and private document
          previews are not yet provided by the mobile API. This screen will not
          guess those results or store copies of your identity documents. The
          secure website action below keeps your signed-in User account.
        </Text>
        <PamojaActionButton
          label="Open secure verification centre"
          onPress={() => void openKycCentre()}
        />
      </PamojaPanel>
    </PamojaScreen>
  );
}

const styles = StyleSheet.create({
  fact: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 12,
    paddingVertical: 10,
    borderBottomWidth: 1,
    borderBottomColor: "#EEF1EC",
  },
  factCopy: {
    flex: 1,
    gap: 4,
  },
  factLabel: {
    color: "#122419",
    fontSize: 13,
    fontWeight: "800",
  },
  factDetail: {
    color: "#6C766E",
    fontSize: 12,
    lineHeight: 18,
  },
  body: {
    color: "#536157",
    fontSize: 13,
    lineHeight: 20,
  },
  boundary: {
    color: "#7B6841",
    backgroundColor: "#FFF8E8",
    borderColor: "#F2E3BC",
    borderWidth: 1,
    borderRadius: 12,
    padding: 12,
    fontSize: 12,
    lineHeight: 18,
  },
});
