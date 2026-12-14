import { useEffect } from "react";
import { AppState, AppStateStatus } from "react-native";
import * as Location from "expo-location";
import { authClient } from "../services/api";
import { useDriverLocationStatus } from "./DriverLocationStatusContext";

/**
 * Foreground-only location publisher for an online Driver.
 *
 * The server remains authoritative for dispatch eligibility and location
 * freshness. This publisher sends device fixes only; it never changes Driver
 * online state and never requests background-location permission.
 */
export function DriverLocationPublisher({ active }: { active: boolean }) {
  const { reportStatus } = useDriverLocationStatus();

  useEffect(() => {
    let mounted = true;
    let online = false;
    let publishInFlight = false;
    let permissionRequested = false;
    let watcher: Location.LocationSubscription | null = null;
    let pollTimer: ReturnType<typeof setInterval> | null = null;
    let lastPublishedAt = 0;
    let lastAttemptAt = 0;
    let retryDelayMs = 15_000;
    let statusRequestInFlight = false;

    const status = (
      state: Parameters<typeof reportStatus>[0],
      message: string,
      updatedAt: number | null = null
    ) => {
      if (mounted) reportStatus(state, message, updatedAt);
    };

    const stopWatcher = () => {
      if (watcher) {
        watcher.remove();
        watcher = null;
      }
    };

    const publish = async (location: Location.LocationObject) => {
      if (
        !mounted ||
        !online ||
        publishInFlight ||
        AppState.currentState !== "active"
      ) return;

      const now = Date.now();
      if (!Number.isFinite(location.timestamp) || location.timestamp <= 0) {
        status("retrying", "The device did not provide a valid GPS observation. Waiting for a fresh fix.");
        return;
      }
      if (now - location.timestamp > 5 * 60_000 || location.timestamp - now > 30_000) {
        status("retrying", "The latest GPS observation is stale. Waiting for a fresh location fix.");
        return;
      }
      if (now - lastPublishedAt < 90_000) return;
      if (lastAttemptAt && now - lastAttemptAt < retryDelayMs) {
        status("retrying", "Location publishing is backing off after a network error. Waiting for the next safe retry.");
        return;
      }

      publishInFlight = true;
      lastAttemptAt = now;
      status("publishing", "Sending a fresh foreground location to AFCON360 Transport…");
      try {
        await authClient.request("/api/mobile/v1/driver/location", {
          method: "POST",
          body: {
            latitude: location.coords.latitude,
            longitude: location.coords.longitude,
            accuracy: location.coords.accuracy,
            speed: location.coords.speed,
            heading: location.coords.heading,
            client_ts: location.timestamp
          }
        });
        lastPublishedAt = now;
        retryDelayMs = 15_000;
        status(
          "published",
          "Your latest foreground location was accepted by AFCON360 Transport.",
          location.timestamp
        );
      } catch {
        // Never replay stale coordinates. A later fresh GPS fix may retry.
        retryDelayMs = Math.min(5 * 60_000, Math.max(15_000, retryDelayMs * 2));
        status(
          "retrying",
          "Location could not be sent. Driver work remains available; the app will retry with a fresh GPS fix."
        );
      } finally {
        publishInFlight = false;
      }
    };

    const startWatcher = async () => {
      if (
        !mounted ||
        !active ||
        !online ||
        AppState.currentState !== "active" ||
        watcher
      ) return;

      try {
        let permission = await Location.getForegroundPermissionsAsync();
        if (permission.status !== "granted" && !permissionRequested) {
          permissionRequested = true;
          permission = await Location.requestForegroundPermissionsAsync();
        }
        if (!mounted) return;
        if (permission.status !== "granted") {
          status(
            "permission_required",
            "Allow location while using AFCON360 Driver to share your position and refresh pickup navigation."
          );
          return;
        }

        watcher = await Location.watchPositionAsync(
          {
            accuracy: Location.Accuracy.Balanced,
            timeInterval: 120_000,
            distanceInterval: 50,
            mayShowUserSettingsDialog: true
          },
          location => { void publish(location); }
        );
        if (!mounted || AppState.currentState !== "active" || !online) {
          stopWatcher();
        } else {
          status(
            "waiting_for_fix",
            lastPublishedAt
              ? "Your last location was accepted. Waiting for the next fresh GPS fix."
              : "Location permission is ready. Waiting for a fresh GPS fix.",
            lastPublishedAt || null
          );
        }
      } catch {
        stopWatcher();
        status(
          "unavailable",
          "The device location service is unavailable. Check Android location settings and retry."
        );
      }
    };

    const refreshStatus = async () => {
      if (!mounted || !active || statusRequestInFlight) return;
      if (AppState.currentState !== "active") {
        stopWatcher();
        status("paused", "Location sharing pauses while AFCON360 Driver is in the background.");
        return;
      }
      statusRequestInFlight = true;
      try {
        const response = await authClient.request<{ data: { is_online: boolean } }>(
          "/api/mobile/v1/driver/me"
        );
        if (!mounted) return;
        online = response.data.is_online === true;
        if (online) {
          await startWatcher();
        } else {
          stopWatcher();
          status("offline", "You are offline. Location publishing will resume only after you go online.");
        }
      } catch {
        // Fail closed for publishing when the server cannot confirm online state.
        online = false;
        stopWatcher();
        status(
          "unavailable",
          "AFCON360 could not confirm your online status. Location publishing is paused until the server connection returns."
        );
      } finally {
        statusRequestInFlight = false;
      }
    };

    if (!active) {
      status("paused", "Location sharing is not active for this session.");
      return () => { mounted = false; };
    }

    void refreshStatus();
    pollTimer = setInterval(() => {
      if (AppState.currentState === "active") void refreshStatus();
    }, 30_000);

    const onAppState = (state: AppStateStatus) => {
      if (state === "active") {
        void refreshStatus();
      } else {
        stopWatcher();
        status("paused", "Location sharing pauses while AFCON360 Driver is in the background.");
      }
    };
    const subscription = AppState.addEventListener("change", onAppState);

    return () => {
      mounted = false;
      online = false;
      stopWatcher();
      subscription.remove();
      if (pollTimer) clearInterval(pollTimer);
    };
  }, [active, reportStatus]);

  return null;
}
