export type DashboardDomain = "transport" | "accommodation" | "events" | "wallet";
export type DashboardPhase = "ongoing" | "upcoming" | "past" | "unknown";
export type DashboardScope = "all" | "ongoing" | "upcoming" | "past";

export type DashboardSourceStatus = {
  transport: "available" | "unavailable";
  accommodation: "available" | "unavailable";
  events: "available" | "unavailable";
  wallet: "available" | "unavailable";
  tourism: "available" | "unavailable";
};

export type DashboardFeedItem = {
  reference: string;
  domain: DashboardDomain;
  kind: "ride" | "stay" | "event" | "wallet_transaction";
  title: string;
  subtitle: string | null;
  status: string;
  phase: DashboardPhase;
  created_at: string | null;
  schedule_at: string | null;
  schedule_type: "pickup" | "check_in" | "event_start" | null;
  detail_endpoint: string;
  pickup_mode?: "instant" | "scheduled" | null;
  pickup_location?: string | null;
  dropoff_location?: string | null;
  pickup_time?: string | null;
  check_in?: string | null;
  check_out?: string | null;
  event_start?: string | null;
  event_end?: string | null;
  search_cycle_status?: string | null;
  terminal_reason?: string | null;
  payment_status?: string | null;
  amount?: string | number | null;
  currency?: string | null;
  direction?: "sent" | "received";
  image_url?: string | null;
};

export type DashboardFeedPage = {
  scope: DashboardScope;
  items: DashboardFeedItem[];
  pagination: {
    limit: number;
    has_more: boolean;
    next_cursor: string | null;
  };
  source_status: DashboardSourceStatus;
};

export type DashboardNextUp = {
  status: "selected" | "empty";
  item: DashboardFeedItem | null;
  source_status: DashboardSourceStatus;
};

export type CachedDashboardFeed = {
  page: DashboardFeedPage;
  stored_at: number;
};

export type CachedDashboardNextUp = {
  result: DashboardNextUp;
  stored_at: number;
};
