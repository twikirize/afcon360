import React from "react";
import { Redirect } from "expo-router";
import { useAuth } from "../../src/auth/AuthProvider";
import { PamojaLoader } from "../../src/components/PamojaLoader";
import { UserWorkspaceShell } from "../../src/components/workspace/UserWorkspaceShell";

export default function UserWorkspaceLayout() {
  const { user, loading } = useAuth();

  if (loading) return <PamojaLoader />;
  if (!user) return <Redirect href="/(tabs)" />;

  return <UserWorkspaceShell />;
}
