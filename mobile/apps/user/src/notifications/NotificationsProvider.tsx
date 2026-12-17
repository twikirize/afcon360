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
import { useAuth } from "../auth/AuthProvider";
import {
  fetchUserNotificationUnreadCounts,
  NotificationUnreadCounts,
} from "../services/notifications";

type NotificationsContextValue = {
  unreadCount: number;
  unreadByModule: Record<string, number>;
  refreshUnreadCounts(): Promise<void>;
};

const EMPTY_COUNTS: NotificationUnreadCounts = {
  unread_count: 0,
  unread_by_module: {},
};

const NotificationsContext = createContext<NotificationsContextValue | null>(null);

export function NotificationsProvider({ children }: { children: ReactNode }) {
  const { user, isOffline } = useAuth();
  const [counts, setCounts] = useState<NotificationUnreadCounts>(EMPTY_COUNTS);
  const requestInFlight = useRef(false);

  const refreshUnreadCounts = useCallback(async () => {
    if (!user?.public_id || isOffline || requestInFlight.current) return;
    requestInFlight.current = true;
    try {
      const next = await fetchUserNotificationUnreadCounts();
      setCounts(next);
    } catch {
      // Retain the last known badge during outages. The next foreground poll
      // retries without interrupting ride, wallet, or Account workflows.
    } finally {
      requestInFlight.current = false;
    }
  }, [user?.public_id, isOffline]);

  useEffect(() => {
    if (!user?.public_id) {
      setCounts(EMPTY_COUNTS);
      return;
    }
    if (isOffline) return;

    void refreshUnreadCounts();
    const timer = setInterval(() => {
      if (AppState.currentState === "active") void refreshUnreadCounts();
    }, 60_000);
    const subscription = AppState.addEventListener("change", state => {
      if (state === "active") void refreshUnreadCounts();
    });
    return () => {
      clearInterval(timer);
      subscription.remove();
    };
  }, [user?.public_id, isOffline, refreshUnreadCounts]);

  const value = useMemo<NotificationsContextValue>(() => ({
    unreadCount: counts.unread_count,
    unreadByModule: counts.unread_by_module,
    refreshUnreadCounts,
  }), [counts, refreshUnreadCounts]);

  return (
    <NotificationsContext.Provider value={value}>
      {children}
    </NotificationsContext.Provider>
  );
}

export function useNotifications() {
  const value = useContext(NotificationsContext);
  if (!value) {
    throw new Error("useNotifications must be used inside NotificationsProvider");
  }
  return value;
}
