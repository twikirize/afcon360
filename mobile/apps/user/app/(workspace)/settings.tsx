import React from "react";
import { AccountWebsiteHandoff } from "../../src/components/workspace/AccountWebsiteHandoff";

export default function AccountSettingsWorkspacePage() {
  return (
    <AccountWebsiteHandoff
      eyebrow="Account settings"
      title="Your account settings."
      description="Manage your Pamoja profile preferences and personal settings."
      websitePath="/settings-pane"
      explanation="This is the Settings destination used by the signed-in website dashboard. Native app version and connection controls remain available from Account → App settings."
      actionLabel="Open account settings on Pamoja"
    />
  );
}
