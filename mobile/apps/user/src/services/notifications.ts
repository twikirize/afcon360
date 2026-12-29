import { authClient } from "./api";

export type NativeNotification = {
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

export type NotificationListResult = {
  items: NativeNotification[];
  count: number;
  total: number;
  unread_count: number;
  unread_by_module: Record<string, number>;
  limit: number;
  offset: number;
  has_more: boolean;
};

export type NotificationReadResult = {
  unread_count: number;
  unread_by_module: Record<string, number>;
};

type ApiEnvelope<T> = {
  success: boolean;
  message?: string;
  code?: string;
  data?: T;
};

async function unwrap<T>(path: string, method: "GET" | "POST" = "GET", body?: unknown): Promise<T> {
  const response = await authClient.request<ApiEnvelope<T>>(path, { method, body });
  if (!response.success || response.data === undefined) {
    throw new Error(response.message ?? "AFCON360 could not load your notifications.");
  }
  return response.data;
}

export const notificationClient = {
  registerDevice(input: {
    token: string;
    device_id: string;
    platform: "android";
    provider: "fcm";
    device_name: string;
    app_version?: string;
  }): Promise<{ registered: boolean; platform: "android"; provider: "fcm" }> {
    return unwrap<{ registered: boolean; platform: "android"; provider: "fcm" }>(
      "/api/mobile/v1/notifications/devices/register",
      "POST",
      input
    );
  },

  list(input: {
    limit?: number;
    offset?: number;
    module?: string;
    unreadOnly?: boolean;
  } = {}): Promise<NotificationListResult> {
    const params = new URLSearchParams({
      limit: String(input.limit ?? 30),
      offset: String(input.offset ?? 0),
    });
    if (input.module) params.set("module", input.module);
    if (input.unreadOnly) params.set("unread_only", "true");
    return unwrap<NotificationListResult>("/api/mobile/v1/notifications?" + params.toString());
  },

  markRead(notificationRef: string): Promise<NotificationReadResult> {
    return unwrap<NotificationReadResult>(
      "/api/mobile/v1/notifications/" + encodeURIComponent(notificationRef) + "/read",
      "POST"
    );
  },

  markAllRead(): Promise<{ marked: number } & NotificationReadResult> {
    return unwrap<{ marked: number } & NotificationReadResult>(
      "/api/mobile/v1/notifications/read-all",
      "POST"
    );
  },
};
