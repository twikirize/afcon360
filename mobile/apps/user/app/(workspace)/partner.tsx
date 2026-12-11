import React from "react";
import { AccountWebsiteHandoff } from "../../src/components/workspace/AccountWebsiteHandoff";

export default function PartnerWorkspacePage() {
  return (
    <AccountWebsiteHandoff
      eyebrow="Partner with Pamoja"
      title="Grow with Pamoja."
      description="Explore opportunities to provide services and operate with the platform."
      websitePath="/onboarding/choose"
      explanation="Continue through the existing Pamoja partner onboarding journey. The native workspace does not create a parallel partner application."
      actionLabel="Continue to partner onboarding"
    />
  );
}
