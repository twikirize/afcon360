import React from "react";
import { Redirect } from "expo-router";

// Dashboard is the primary app tab; its full workspace shell owns the
// Dashboard → Home, Events, Wallet, Rides, Stays and Tourism destinations.
export default function DashboardTab() {
  return <Redirect href="/(workspace)" />;
}
