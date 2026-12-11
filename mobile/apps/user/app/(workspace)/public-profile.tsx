import React from "react";
import { AccountWebsiteHandoff } from "../../src/components/workspace/AccountWebsiteHandoff";

export default function PublicProfileWorkspacePage() {
  return (
    <AccountWebsiteHandoff
      eyebrow="Profile"
      title="Your public profile."
      description="Review how your identity appears to other people."
      websitePath="/profile/me"
      explanation="The native public-profile view is not available yet. Your current public profile remains on Pamoja, and this workspace keeps the destination in the same right-hand content area until you choose to open it."
    />
  );
}
