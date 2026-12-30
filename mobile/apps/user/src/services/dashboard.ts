import { authClient } from "./api";
import type {
  DashboardFeedPage,
  DashboardNextUp,
  DashboardScope,
} from "../types/dashboard";

type Envelope<T> = {
  success: boolean;
  code?: string;
  message?: string;
  data?: T;
};

export class MobileDashboardClient {
  private async unwrap<T>(path: string): Promise<T> {
    const response = await authClient.request<Envelope<T>>(path);
    if (!response.success || response.data === undefined) {
      const error = new Error(response.message ?? "Pamoja could not load your Dashboard.");
      Object.assign(error, { code: response.code });
      throw error;
    }
    return response.data;
  }

  getFeed(input: {
    scope?: DashboardScope;
    limit?: number;
    cursor?: string | null;
  } = {}): Promise<DashboardFeedPage> {
    const params = new URLSearchParams({
      scope: input.scope ?? "all",
      limit: String(input.limit ?? 30),
    });
    if (input.cursor) params.set("cursor", input.cursor);
    return this.unwrap<DashboardFeedPage>(`/api/mobile/v1/feed?${params.toString()}`);
  }

  getNextUp(): Promise<DashboardNextUp> {
    return this.unwrap<DashboardNextUp>("/api/mobile/v1/dashboard/next-up");
  }
}

export const dashboardClient = new MobileDashboardClient();
