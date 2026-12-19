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
import { AppState } from "react-native";
import { useAuth } from "./AuthProvider";
import { notificationClient } from "../services/notifications";

type NotificationContextValue = {
  unreadCount: number;
  unreadByModule: Record<string, number>;
  refreshUnreadCount(): Promise<void>;
  markNotificationRead(notificationRef: string): Promise<void>;
  markAllNotificationsRead(): Promise<number>;
};

const NotificationContext = createContext<NotificationContextValue | null>(null);

export function NotificationProvider({ children }: { children: ReactNode }) {
  const { user, isOffline } = useAuth();
  const userId = user?.public_id ?? null;
  const [unreadCount, setUnreadCount] = useState(0);
  const [unreadByModule, setUnreadByModule] = useState<Record<string, number>>({});
  const sessionVersion = useRef(0);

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

  useEffect(() => {
    sessionVersion.current += 1;
    if (!userId) {
      setUnreadCount(0);
      setUnreadByModule({});
    }
  }, [userId]);

  useEffect(() => {
    if (!userId || isOffline) return undefined;
    void refreshUnreadCount();

    const refreshWhenActive = (state: string) => {
      if (state === "active") void refreshUnreadCount();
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
  }), [
    unreadCount,
    unreadByModule,
    refreshUnreadCount,
    markNotificationRead,
    markAllNotificationsRead,
  ]);

  return <NotificationContext.Provider value={value}>{children}</NotificationContext.Provider>;
}

export function useNotifications() {
  const value = useContext(NotificationContext);
  if (!value) throw new Error("useNotifications must be used inside NotificationProvider");
  return value;
}
