import React from "react";
import { AccountWebsiteHandoff } from "../../src/components/workspace/AccountWebsiteHandoff";

export default function EditProfileWorkspacePage() {
  return (
    <AccountWebsiteHandoff
      eyebrow="Profile"
      title="Edit your profile."
      description="Update your display name, photo, bio and personal details."
      websitePath="/profile/edit"
      explanation="Profile editing still uses the established Pamoja website flow. Native editing will be added only when the matching profile API and validation contract are available."
    />
  );
}
