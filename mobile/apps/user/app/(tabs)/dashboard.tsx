import React from "react";
import { Redirect } from "expo-router";
import { useAuth } from "../../src/auth/AuthProvider";
import { PamojaLoader } from "../../src/components/PamojaLoader";

// Dashboard is only accessible once signed in. Signed-out visits redirect to
// the single /login page, which redirects right back into /(workspace).
export default function DashboardTab() {
  const { user, loading } = useAuth();
  if (loading) return <PamojaLoader />;
  if (!user) return <Redirect href="/login" />;
  return <Redirect href="/(workspace)" />;
}
