import { authClient } from "./api";

export type UserNotification = {
  notification_ref: string;
  type: string;
  module: string;
  module_label: string;
  module_icon: string;
  module_color: string;
  subject: string;
  body: string;
  priority: string;
  status: string;
  is_read: boolean;
  is_important: boolean;
  created_at: string | null;
  read_at: string | null;
  link: string | null;
};

export type UserNotificationPage = {
  items: UserNotification[];
  count: number;
  total: number;
  unread_count: number;
  unread_by_module: Record<string, number>;
  limit: number;
  offset: number;
};

export type NotificationUnreadCounts = {
  unread_count: number;
  unread_by_module: Record<string, number>;
};

type ApiEnvelope<T> = {
  success?: boolean;
  data?: T;
  code?: string;
  message?: string;
};

type NotificationListOptions = {
  limit?: number;
  offset?: number;
  unreadOnly?: boolean;
  module?: string | null;
};

function requireData<T>(response: ApiEnvelope<T>, fallback: string): T {
  if (!response.success || response.data == null) {
    throw new Error(response.message || fallback);
  }
  return response.data;
}

export async function fetchUserNotifications(
  options: NotificationListOptions = {}
): Promise<UserNotificationPage> {
  const params = new URLSearchParams();
  params.set("limit", String(options.limit ?? 30));
  params.set("offset", String(options.offset ?? 0));
  if (options.unreadOnly) params.set("unread_only", "true");
  if (options.module) params.set("module", options.module);

  const response = await authClient.request<ApiEnvelope<UserNotificationPage>>(
    "/api/mobile/v1/user/notifications?" + params.toString()
  );
  return requireData(response, "Your notifications could not be loaded.");
}

export async function fetchUserNotificationUnreadCounts(): Promise<NotificationUnreadCounts> {
  const response = await authClient.request<ApiEnvelope<NotificationUnreadCounts>>(
    "/api/mobile/v1/user/notifications/unread-count"
  );
  return requireData(response, "Unread notification count is unavailable.");
}

export async function markUserNotificationRead(notificationRef: string): Promise<NotificationUnreadCounts> {
  const response = await authClient.request<ApiEnvelope<NotificationUnreadCounts>>(
    "/api/mobile/v1/user/notifications/" + encodeURIComponent(notificationRef) + "/read",
    { method: "POST" }
  );
  return requireData(response, "This notification could not be marked as read.");
}

export async function markAllUserNotificationsRead(): Promise<NotificationUnreadCounts & { marked: number }> {
  const response = await authClient.request<ApiEnvelope<NotificationUnreadCounts & { marked: number }>>(
    "/api/mobile/v1/user/notifications/read-all",
    { method: "POST" }
  );
  return requireData(response, "Your notifications could not be marked as read.");
}
