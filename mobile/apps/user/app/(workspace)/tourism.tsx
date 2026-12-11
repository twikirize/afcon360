import React from "react";
import { AccountWebsiteHandoff } from "../../src/components/workspace/AccountWebsiteHandoff";

export default function TourismWorkspacePage() {
  return (
    <AccountWebsiteHandoff
      eyebrow="Tourism"
      title="Explore East Africa."
      description="Tours, safaris and local experiences."
      websitePath="/tourism"
      actionLabel="Explore tourism on Pamoja website"
      explanation="The native Tourism catalogue and booking journey are not yet implemented. Open the live Pamoja Tourism service to browse the currently available experiences."
    />
  );
}
