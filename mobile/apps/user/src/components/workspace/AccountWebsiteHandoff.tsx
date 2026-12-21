import React, { useCallback, useEffect, useState } from "react";
import { Alert, Text } from "react-native";
import * as WebBrowser from "expo-web-browser";
import {
  PamojaActionButton as ActionButton,
  PamojaPageHeader as PageHeader,
  PamojaPanel as Panel,
  PamojaScreen as AppScreen,
  PamojaSectionTitle as SectionTitle,
} from "../PamojaScreen";
import { getSelectedApiBaseUrl } from "../../services/api";

type AccountWebsiteHandoffProps = {
  eyebrow: string;
  title: string;
  description: string;
  websitePath: string;
  actionLabel?: string;
  explanation: string;
};

export function AccountWebsiteHandoff({
  eyebrow,
  title,
  description,
  websitePath,
  actionLabel = "Open on Pamoja website",
  explanation,
}: AccountWebsiteHandoffProps) {
  const [websiteBaseUrl, setWebsiteBaseUrl] = useState("https://www.pamoja.space");

  useEffect(() => {
    let mounted = true;
    void getSelectedApiBaseUrl()
      .then((url) => {
        if (mounted) setWebsiteBaseUrl(url);
      })
      .catch(() => {
        if (mounted) setWebsiteBaseUrl("https://www.pamoja.space");
      });
    return () => {
      mounted = false;
    };
  }, []);

  const openWebsite = useCallback(async () => {
    try {
      const base = new URL(websiteBaseUrl);
      const target = new URL(websitePath, base.origin + "/");
      if (
        target.origin !== base.origin ||
        (target.protocol !== "https:" && target.protocol !== "http:")
      ) {
        throw new Error("That page is not available on the selected Pamoja server.");
      }
      await WebBrowser.openBrowserAsync(target.toString());
    } catch (error) {
      Alert.alert(
        "Pamoja website unavailable",
        error instanceof Error
          ? error.message
          : "Pamoja could not open that account page."
      );
    }
  }, [websiteBaseUrl, websitePath]);

  return (
    <AppScreen>
      <PageHeader eyebrow={eyebrow} title={title} description={description} />
      <Panel>
        <SectionTitle>Available on the website</SectionTitle>
        <Text style={{ color: "#6C766E", fontSize: 13, lineHeight: 20 }}>
          {explanation}
        </Text>
        <Text style={{ color: "#6C766E", fontSize: 11, lineHeight: 17 }}>
          This is an intentional hand-off. The app does not imitate a profile or account API that is not yet available natively.
        </Text>
        <ActionButton label={actionLabel} onPress={() => void openWebsite()} />
      </Panel>
    </AppScreen>
  );
}
