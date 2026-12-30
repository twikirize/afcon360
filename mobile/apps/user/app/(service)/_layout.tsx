import React from "react";
import { Stack } from "expo-router";
import { useAuth } from "../../src/auth/AuthProvider";
import { PamojaLoader } from "../../src/components/PamojaLoader";

/**
 * The service stack reproduces the Jinja surfaces rather than re-deciding who
 * may look at them.
 *
 * On the web, transport, accommodation, events and tourism are public pages:
 * `transport.routes.home`, `accommodation.routes.guest_search`,
 * `events.routes.list` and `tourism.routes.home` carry no `login_required`.
 * The only fencing on those pages is `{% if current_user.is_authenticated %}`
 * around the reader's own records — recent rides in
 * `templates/transport/new_home.html`, "Login to Book" in
 * `templates/accommodation/guest/detail.html`, the organizer block in
 * `templates/events/public/list.html`.
 *
 * A native route group cannot render one page two ways, so that fence moves
 * from the page onto the routes that exist only for a signed-in reader:
 * account verification, notifications, account deletion, and one rider's own trip. App/device settings are public. The four
 * public pages stay open to everyone.
 */
export default function UserServiceRoutes() {
  const { user, loading } = useAuth();

  if (loading) {
    return <PamojaLoader />;
  }

  // A failed session check is not a dead end here either: the four public pages
  // stay open, and the signed-in-only routes below already redirect to /login
  // through the guard, which mounts the sign-in screen with the restore notice
  // and the retry action. Nothing here clears the saved credentials.

  return (
    <Stack screenOptions={{ headerShown: false }}>
      {/* App/device settings are public so More works before sign-in. */}
      <Stack.Screen name="settings" />
      <Stack.Protected guard={Boolean(user)} redirectTo="/login">
        <Stack.Screen name="verification" />
        <Stack.Screen name="notifications" />
        <Stack.Screen name="delete-account" />
        <Stack.Screen name="ride-status/[reference]" />
      </Stack.Protected>
    </Stack>
  );
}
