import React, { useState } from "react";
import { useRouter } from "expo-router";
import { AuthField, AuthLink, AuthNotice, AuthPasswordField, AuthSubmit } from "@afcon360/mobile-ui/auth";
import { useAuth } from "./AuthProvider";

/** The API client's own placeholder for a body it could not read. */
const GENERIC_SERVER_MESSAGE = "The server could not complete the request.";

/**
 * Say what went wrong the way the website's flash message does. The API now
 * sends the web sign-in form's exact sentences ("3 attempt(s) remaining before
 * lockout", "Account locked ... Try again in 12 minute(s)."), so pass those
 * through verbatim and only write our own copy when there is no response at all
 * or the body carried nothing worth showing.
 *
 * The error is read structurally instead of with `instanceof`: the auth client
 * ships in a shared package, and when two copies load the check fails and every
 * server message degrades to "check your connection".
 */
export function describeSignInError(error: unknown): string {
  const candidate = error as { message?: unknown; status?: unknown } | null;
  const status = typeof candidate?.status === "number" ? candidate.status : 0;
  const message = typeof candidate?.message === "string" ? candidate.message.trim() : "";

  // No status means the request never produced a response: offline, DNS, TLS or
  // a timeout. There is no server wording to show.
  if (!status) return "AFCON360 could not reach the sign-in service. Check your connection and try again.";
  if (message && message !== GENERIC_SERVER_MESSAGE) return message;
  if (status === 429) return "Too many sign-in attempts. Wait a minute, then try again.";
  if (status === 423) return "This account is locked after too many failed attempts. Try again later, or reset your password.";
  if (status >= 500) return "AFCON360 could not sign you in right now. Try again in a moment.";
  return "AFCON360 could not sign you in. Check your username and password and try again.";
}

/**
 * The sign-in form shared by the standalone /login route and the Account tab.
 * It performs no navigation on success: signing in changes auth state, and the
 * caller re-renders whatever a session unlocks. That keeps the form usable
 * wherever a session is required instead of bouncing the whole app to /login.
 */
export function SignInForm() {
  const router = useRouter();
  const { signingIn, mfaChallenge, mfaType, mfaDestinationHint, signIn, verifyMfa, cancelMfa } = useAuth();
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);

  const fail = (cause: unknown) => setError(describeSignInError(cause));

  if (mfaChallenge) {
    return (
      <>
        <AuthNotice>{mfaType === "sms" ? "Enter the 6-digit code sent to your verified phone. It can only be used once; never share it." : "This authenticator challenge expires shortly and can only be used once. Do not share your code."}</AuthNotice>
        {error ? <AuthNotice tone="danger">{error}</AuthNotice> : null}
        <AuthField label={mfaType === "sms" ? "SMS verification code" : "Authenticator code"} value={code} onChangeText={setCode} keyboardType={mfaType === "sms" ? "number-pad" : "default"} autoCapitalize="characters" autoCorrect={false} autoComplete="one-time-code" maxLength={mfaType === "sms" ? 6 : 8} placeholder={mfaType === "sms" ? "6-digit text message code" : "6-digit code or backup code"} />
        <AuthSubmit label="Verify and continue" loading={signingIn} disabled={code.trim().length < 6} onPress={() => { setError(null); void verifyMfa(code).catch(fail); }} />
        <AuthLink label="Use a different account" onPress={() => { cancelMfa(); setCode(""); setPassword(""); setError(null); }} />
      </>
    );
  }

  return (
    <>
      <AuthField label="Username or email" value={identifier} onChangeText={setIdentifier} autoCapitalize="none" autoCorrect={false} keyboardType="email-address" placeholder="Your AFCON360 username or email" returnKeyType="next" />
      <AuthPasswordField label="Password" value={password} onChangeText={setPassword} visible={showPassword} onToggle={() => setShowPassword(value => !value)} autoComplete="password" placeholder="Your password" />
      {error ? <AuthNotice tone="danger">{error}</AuthNotice> : null}
      <AuthSubmit label="Sign in securely" loading={signingIn} disabled={!identifier.trim() || !password} onPress={() => { setError(null); void signIn(identifier, password).catch(fail); }} />
      <AuthLink label="Create an AFCON360 account" onPress={() => router.push("/register")} />
      <AuthLink label="Forgot your password?" onPress={() => router.push("/forgot-password")} />
    </>
  );
}

export default SignInForm;
