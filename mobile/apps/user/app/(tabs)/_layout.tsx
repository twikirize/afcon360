import React from 'react';
import { Tabs } from 'expo-router';
import { useAuth } from '../../src/auth/AuthProvider';
import { PamojaTabBar } from '../../src/components/home/PamojaTabBar';
import { PamojaLoader } from '../../src/components/PamojaLoader';

export default function UserTabs() {
  const { loading } = useAuth();
  if (loading) return <PamojaLoader />;
  // Signed out still lands on the tabs: Home and Explore are public, and the
  // Account and Wallet tabs render their own signed-out surfaces. The app is
  // never forced through /login just to be opened.
  //
  // A failed session check is not a dead end. Home and Explore stay open, and
  // the Account tab mounts the sign-in screen in place, which already carries
  // the restore notice, the retry action and the preview connection settings.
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
      <Tabs.Screen name="account" options={{ title: 'Account' }} />
      <Tabs.Screen name="activity" options={{ href: null }} />
    </Tabs>
  );
}
