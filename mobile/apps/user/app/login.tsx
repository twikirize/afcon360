import React, { useEffect } from "react";
import { useRouter } from "expo-router";
import { useAuth } from "../src/auth/AuthProvider";
import { SignInScreen } from "../src/auth/SignInScreen";

/**
 * The standalone sign-in route opened by the Home header for signed-out users.
 * More remains app/system management only; user authentication stays here.
 */
export default function LoginScreen() {
  const router = useRouter();
  const { user, loading } = useAuth();

  useEffect(() => {
    if (!loading && user) router.replace("/(tabs)");
  }, [loading, user, router]);

  return <SignInScreen />;
}
