import React, {
  createContext,
  ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { AppState, Linking, Platform } from "react-native";
import Constants from "expo-constants";
import * as Notifications from "expo-notifications";
import { useRouter } from "expo-router";
import { useAuth } from "./AuthProvider";
import {
  clearRegisteredPushToken,
  getNativeDeviceId,
  getRegisteredPushToken,
  storeRegisteredPushToken,
} from "../services/api";
import { notificationClient } from "../services/notifications";

export type NativePushStatus =
  | "unavailable"
  | "permission-needed"
  | "denied"
  | "registering"
  | "enabled"
  | "error";

type NotificationContextValue = {
  unreadCount: number;
  unreadByModule: Record<string, number>;
  refreshUnreadCount(): Promise<void>;
  markNotificationRead(notificationRef: string): Promise<void>;
  markAllNotificationsRead(): Promise<number>;
  pushStatus: NativePushStatus;
  pushBusy: boolean;
  enablePushNotifications(): Promise<boolean>;
};

const NotificationContext = createContext<NotificationContextValue | null>(null);
const androidFcmEnabled = Constants.expoConfig?.extra?.androidFcmEnabled === true;

Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true,
    shouldShowList: true,
    shouldPlaySound: true,
    shouldSetBadge: false,
  }),
});

function openNotificationsFromPush(router: ReturnType<typeof useRouter>) {
  router.push("/(service)/notifications" as never);
}

export function NotificationProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const { user, isOffline } = useAuth();
  const userId = user?.public_id ?? null;
  const [unreadCount, setUnreadCount] = useState(0);
  const [unreadByModule, setUnreadByModule] = useState<Record<string, number>>({});
  const [pushStatus, setPushStatus] = useState<NativePushStatus>("unavailable");
  const [pushBusy, setPushBusy] = useState(false);
  const [pushCanAskAgain, setPushCanAskAgain] = useState(true);
  const sessionVersion = useRef(0);
  const pushRegistrationInFlight = useRef(false);

  const refreshUnreadCount = useCallback(async () => {
    if (!userId || isOffline) return;
    const version = sessionVersion.current;
    try {
      const result = await notificationClient.list({ limit: 1, offset: 0 });
      if (sessionVersion.current !== version) return;
      setUnreadCount(result.unread_count ?? 0);
      setUnreadByModule(result.unread_by_module ?? {});
    } catch {
      // Keep the last verified badge during a temporary outage. A badge
      // request must never sign the rider out or block the home screen.
    }
  }, [userId, isOffline]);

  const registerDeviceToken = useCallback(async (token: string): Promise<boolean> => {
    if (
      !userId ||
      isOffline ||
      Platform.OS !== "android" ||
      !androidFcmEnabled ||
      !token ||
      pushRegistrationInFlight.current
    ) {
      return false;
    }

    pushRegistrationInFlight.current = true;
    const version = sessionVersion.current;
    setPushBusy(true);
    setPushStatus("registering");
    try {
      const deviceId = await getNativeDeviceId();
      await notificationClient.registerDevice({
        token,
        device_id: deviceId,
        platform: "android",
        provider: "fcm",
        device_name: Constants.deviceName || "Pamoja Android device",
        app_version: Constants.expoConfig?.version,
      });
      if (sessionVersion.current !== version) return false;
      await storeRegisteredPushToken(token);
      setPushCanAskAgain(true);
      setPushStatus("enabled");
      return true;
    } catch {
      if (sessionVersion.current === version) setPushStatus("error");
      return false;
    } finally {
      pushRegistrationInFlight.current = false;
      if (sessionVersion.current === version) setPushBusy(false);
    }
  }, [userId, isOffline]);

  const enablePushNotifications = useCallback(async (): Promise<boolean> => {
    if (!userId || isOffline || Platform.OS !== "android" || !androidFcmEnabled) {
      setPushStatus("unavailable");
      return false;
    }
    if (pushRegistrationInFlight.current) return false;

    setPushBusy(true);
    setPushStatus("registering");
    try {
      // Android 13+ requires a channel before the runtime notification prompt.
      await Notifications.setNotificationChannelAsync("pamoja-updates", {
        name: "Pamoja updates",
        importance: Notifications.AndroidImportance.HIGH,
        vibrationPattern: [0, 250, 250, 250],
        lightColor: "#087A4B",
        sound: "default",
      });

      let permission = await Notifications.getPermissionsAsync();
      if (!permission.granted && permission.canAskAgain) {
        permission = await Notifications.requestPermissionsAsync();
      }
      setPushCanAskAgain(Boolean(permission.canAskAgain));
      if (!permission.granted) {
        setPushStatus(permission.canAskAgain ? "permission-needed" : "denied");
        if (!permission.canAskAgain) await Linking.openSettings();
        return false;
      }

      const nativeToken = await Notifications.getDevicePushTokenAsync();
      const token = String(nativeToken.data ?? "").trim();
      if (!token) {
        setPushStatus("error");
        return false;
      }
      // Re-use the shared registration path; release the guard set by this
      // method before it enters registerDeviceToken.
      setPushBusy(false);
      return await registerDeviceToken(token);
    } catch {
      setPushStatus("error");
      return false;
    } finally {
      setPushBusy(false);
    }
  }, [userId, isOffline, registerDeviceToken]);

  useEffect(() => {
    sessionVersion.current += 1;
    if (!userId) {
      setUnreadCount(0);
      setUnreadByModule({});
      setPushStatus("unavailable");
      setPushBusy(false);
      setPushCanAskAgain(true);
      void clearRegisteredPushToken().catch(() => undefined);
    }
  }, [userId]);

  useEffect(() => {
    if (!userId || isOffline) return undefined;
    void refreshUnreadCount();

    const refreshWhenActive = (state: string) => {
      if (state === "active") {
        void refreshUnreadCount();
      }
    };
    const subscription = AppState.addEventListener("change", refreshWhenActive);
    const interval = setInterval(() => {
      if (AppState.currentState === "active") void refreshUnreadCount();
    }, 60_000);

    return () => {
      subscription.remove();
      clearInterval(interval);
    };
  }, [userId, isOffline, refreshUnreadCount]);

  useEffect(() => {
    if (!userId || isOffline) return undefined;
    if (Platform.OS !== "android" || !androidFcmEnabled) {
      setPushStatus("unavailable");
      return undefined;
    }

    let active = true;
    const registerIfAlreadyGranted = async () => {
      try {
        await Notifications.setNotificationChannelAsync("pamoja-updates", {
          name: "Pamoja updates",
          importance: Notifications.AndroidImportance.HIGH,
          vibrationPattern: [0, 250, 250, 250],
          lightColor: "#087A4B",
          sound: "default",
        });
        const permission = await Notifications.getPermissionsAsync();
        if (!active) return;
        setPushCanAskAgain(Boolean(permission.canAskAgain));
        if (!permission.granted) {
          setPushStatus(permission.canAskAgain ? "permission-needed" : "denied");
          return;
        }
        const nativeToken = await Notifications.getDevicePushTokenAsync();
        if (!active) return;
        const token = String(nativeToken.data ?? "").trim();
        if (token) await registerDeviceToken(token);
        else setPushStatus("error");
      } catch {
        if (active) setPushStatus("error");
      }
    };

    void registerIfAlreadyGranted();
    const tokenSubscription = Notifications.addPushTokenListener(token => {
      if (active && typeof token.data === "string" && token.data) {
        void registerDeviceToken(token.data);
      }
    });
    const receivedSubscription = Notifications.addNotificationReceivedListener(() => {
      void refreshUnreadCount();
    });
    const responseSubscription = Notifications.addNotificationResponseReceivedListener(() => {
      openNotificationsFromPush(router);
      void refreshUnreadCount();
    });
    void Notifications.getLastNotificationResponseAsync().then(response => {
      if (active && response) {
        openNotificationsFromPush(router);
        void Notifications.clearLastNotificationResponseAsync();
      }
    }).catch(() => undefined);

    return () => {
      active = false;
      tokenSubscription.remove();
      receivedSubscription.remove();
      responseSubscription.remove();
    };
  }, [userId, isOffline, registerDeviceToken, refreshUnreadCount, router]);

  const markNotificationRead = useCallback(async (notificationRef: string) => {
    if (!userId || isOffline) throw new Error("Reconnect to mark this notification as read.");
    const version = sessionVersion.current;
    const result = await notificationClient.markRead(notificationRef);
    if (sessionVersion.current !== version) return;
    setUnreadCount(result.unread_count ?? 0);
    setUnreadByModule(result.unread_by_module ?? {});
  }, [userId, isOffline]);

  const markAllNotificationsRead = useCallback(async () => {
    if (!userId || isOffline) throw new Error("Reconnect to mark notifications as read.");
    const version = sessionVersion.current;
    const result = await notificationClient.markAllRead();
    if (sessionVersion.current !== version) return 0;
    setUnreadCount(result.unread_count ?? 0);
    setUnreadByModule(result.unread_by_module ?? {});
    return result.marked;
  }, [userId, isOffline]);

  const value = useMemo<NotificationContextValue>(() => ({
    unreadCount,
    unreadByModule,
    refreshUnreadCount,
    markNotificationRead,
    markAllNotificationsRead,
    pushStatus,
    pushBusy,
    enablePushNotifications,
  }), [
    unreadCount,
    unreadByModule,
    refreshUnreadCount,
    markNotificationRead,
    markAllNotificationsRead,
    pushStatus,
    pushBusy,
    enablePushNotifications,
  ]);

  return <NotificationContext.Provider value={value}>{children}</NotificationContext.Provider>;
}

export function useNotifications() {
  const value = useContext(NotificationContext);
  if (!value) throw new Error("useNotifications must be used inside NotificationProvider");
  return value;
}
