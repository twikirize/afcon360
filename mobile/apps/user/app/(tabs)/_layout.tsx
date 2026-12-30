import React from 'react';
import { Tabs } from 'expo-router';
import { useAuth } from '../../src/auth/AuthProvider';
import { PamojaTabBar } from '../../src/components/home/PamojaTabBar';
import { PamojaLoader } from '../../src/components/PamojaLoader';

export default function UserTabs() {
  const { loading } = useAuth();
  if (loading) return <PamojaLoader />;
  // Signed out still lands on the tabs: Home, Explore, Wallet and More remain
  // browsable. More is limited to app/system management; the Home header opens
  // the standalone /login route when a guest chooses to sign in.
  //
  // A failed session check is not a dead end. Home keeps its offline/retry
  // affordance, and the existing /login form retains session restore, retry,
  // MFA and preview connection settings.
  // Nothing here clears the saved credentials, so an expired access token or a
  // server outage leaves the app usable and the session recoverable.
  return (
    <Tabs
      screenOptions={{ headerShown: false }}
      tabBar={(props) => <PamojaTabBar {...(props as any)} />}
    >
      <Tabs.Screen name="index" options={{ title: 'Home' }} />
      <Tabs.Screen name="dashboard" options={{ title: 'Dashboard' }} />
      <Tabs.Screen name="explore" options={{ title: 'Explore' }} />
      <Tabs.Screen name="wallet" options={{ title: 'Wallet' }} />
      <Tabs.Screen name="account" options={{ title: 'More' }} />
      <Tabs.Screen name="activity" options={{ href: null }} />
    </Tabs>
  );
}
