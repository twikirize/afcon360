import React from "react";
import { Redirect } from "expo-router";
import { useAuth } from "../../src/auth/AuthProvider";
import { SignInScreen } from "../../src/auth/SignInScreen";

// Compatibility route for saved links. Activity is no longer a separate
// destination: the canonical combined trip/activity history is Dashboard → Rides.
export default function ActivityCompatibilityRoute() {
  const { user } = useAuth();
  if (!user) return <SignInScreen />;
  return <Redirect href="/(workspace)/rides" />;
}
