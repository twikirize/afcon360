import type {
  AccommodationPropertyList,
  NativeEventList,
  NativeEventRegistrationList,
} from "@afcon360/mobile-core";
import { accommodationClient, authClient, eventClient, getSelectedApiBaseUrl } from "../services/api";
import type {
  DashboardFeedPage,
  DashboardNextUp,
  DashboardScope,
} from "../types/dashboard";
import type { FeedResponse } from "../types/feed";
import {
  getOfflineAccountScope,
  readOfflineCache,
  writeOfflineCache,
  type OfflineCacheEntry,
} from "./storage";

export type CachedSnapshot<T> = Pick<
  OfflineCacheEntry<T>,
  "value" | "storedAt" | "expiresAt" | "isFresh"
>;

async function scopeFor(userPublicId: string): Promise<string> {
  return getOfflineAccountScope(userPublicId, await getSelectedApiBaseUrl());
}

function snapshot<T>(entry: OfflineCacheEntry<T> | null): CachedSnapshot<T> | null {
  if (!entry) return null;
  return {
    value: entry.value,
    storedAt: entry.storedAt,
    expiresAt: entry.expiresAt,
    isFresh: entry.isFresh,
  };
}

async function saveBestEffort<T>(
  scope: string,
  key: string,
  value: T,
  ttlMs: number
): Promise<void> {
  try {
    await writeOfflineCache(scope, key, value, ttlMs);
  } catch {
    // A local cache failure must never turn a successful online API read into
    // a failed user journey. Offline availability is reported separately.
  }
}

const HOME_FEED_KEY = "home.feed.page1.v1";
const HOME_DOMAIN_KEY = (domain: "rides" | "stays" | "events" | "wallet") =>
  `dashboard.home.${domain}.v1`;
const DASHBOARD_FEED_KEY = (scope: DashboardScope) => `dashboard.feed.${scope}.v1`;
const DASHBOARD_NEXT_UP_KEY = "dashboard.next-up.v1";
const DISCOVER_EVENTS_KEY = "dashboard.discover.events.v1";
const DISCOVER_STAYS_KEY = "dashboard.discover.stays.v1";
const EVENT_REGISTRATIONS_KEY = "events.registrations.summary.v1";
const WISHLIST_KEY = "stays.wishlist.v1";
const HOME_FEED_TTL_MS = 15 * 60 * 1000;
const DASHBOARD_TTL_MS = 5 * 60 * 1000;
const DISCOVER_TTL_MS = 10 * 60 * 1000;
const EVENT_REGISTRATIONS_TTL_MS = 5 * 60 * 1000;
const WISHLIST_TTL_MS = 30 * 24 * 60 * 60 * 1000;
const MAX_STALE_MS = 7 * 24 * 60 * 60 * 1000;

export type WishlistItem = {
  propertyId: string;
  propertyTitle: string;
  propertyCity: string;
  propertyCountry: string;
  propertyImage: string | null;
  propertyStartingPrice: string;
  propertyCurrency: string;
  addedAt: number;
};

export type WishlistData = {
  items: WishlistItem[];
  updatedAt: number;
};

export const userOfflineRepository = {
  async readHomeDomain<T>(
    userPublicId: string,
    domain: "rides" | "stays" | "events" | "wallet"
  ): Promise<CachedSnapshot<T> | null> {
    return snapshot(await readOfflineCache<T>(
      await scopeFor(userPublicId),
      HOME_DOMAIN_KEY(domain),
      MAX_STALE_MS
    ));
  },

  async saveHomeDomain<T>(
    userPublicId: string,
    domain: "rides" | "stays" | "events" | "wallet",
    value: T
  ): Promise<void> {
    await saveBestEffort(
      await scopeFor(userPublicId),
      HOME_DOMAIN_KEY(domain),
      value,
      DASHBOARD_TTL_MS
    );
  },

  async readDashboardFeed(
    userPublicId: string,
    scope: DashboardScope = "all"
  ): Promise<CachedSnapshot<DashboardFeedPage> | null> {
    return snapshot(await readOfflineCache<DashboardFeedPage>(
      await scopeFor(userPublicId),
      DASHBOARD_FEED_KEY(scope),
      MAX_STALE_MS
    ));
  },

  async saveDashboardFeed(
    userPublicId: string,
    page: DashboardFeedPage
  ): Promise<void> {
    await saveBestEffort(
      await scopeFor(userPublicId),
      DASHBOARD_FEED_KEY(page.scope),
      page,
      DASHBOARD_TTL_MS
    );
  },

  async readDashboardNextUp(
    userPublicId: string
  ): Promise<CachedSnapshot<DashboardNextUp> | null> {
    return snapshot(await readOfflineCache<DashboardNextUp>(
      await scopeFor(userPublicId),
      DASHBOARD_NEXT_UP_KEY,
      MAX_STALE_MS
    ));
  },

  async saveDashboardNextUp(
    userPublicId: string,
    result: DashboardNextUp
  ): Promise<void> {
    await saveBestEffort(
      await scopeFor(userPublicId),
      DASHBOARD_NEXT_UP_KEY,
      result,
      DASHBOARD_TTL_MS
    );
  },

  async readDiscoverEvents(
    userPublicId: string
  ): Promise<CachedSnapshot<NativeEventList> | null> {
    return snapshot(await readOfflineCache<NativeEventList>(
      await scopeFor(userPublicId),
      DISCOVER_EVENTS_KEY,
      MAX_STALE_MS
    ));
  },

  async refreshDiscoverEvents(userPublicId: string): Promise<NativeEventList> {
    const response = await eventClient.listEvents({ limit: 6, offset: 0 });
    await saveBestEffort(
      await scopeFor(userPublicId),
      DISCOVER_EVENTS_KEY,
      response,
      DISCOVER_TTL_MS
    );
    return response;
  },

  async readDiscoverStays(
    userPublicId: string
  ): Promise<CachedSnapshot<AccommodationPropertyList> | null> {
    return snapshot(await readOfflineCache<AccommodationPropertyList>(
      await scopeFor(userPublicId),
      DISCOVER_STAYS_KEY,
      MAX_STALE_MS
    ));
  },

  async refreshDiscoverStays(userPublicId: string): Promise<AccommodationPropertyList> {
    const response = await accommodationClient.listProperties({ limit: 6, offset: 0 });
    await saveBestEffort(
      await scopeFor(userPublicId),
      DISCOVER_STAYS_KEY,
      response,
      DISCOVER_TTL_MS
    );
    return response;
  },

  async readHomeFeed(userPublicId: string): Promise<CachedSnapshot<FeedResponse> | null> {
    return snapshot(await readOfflineCache<FeedResponse>(
      await scopeFor(userPublicId),
      HOME_FEED_KEY,
      MAX_STALE_MS
    ));
  },

  async refreshHomeFeed(
    userPublicId: string | null,
    page: number,
    seed: string | null
  ): Promise<FeedResponse> {
    const params = new URLSearchParams({
      page: String(page),
      per_page: "10",
      layout: "mixed",
    });
    if (seed) params.set("seed", seed);
    const response = await authClient.request<FeedResponse>(
      "/api/home/feed?" + params.toString()
    );
    if (userPublicId && page === 1 && !seed) {
      await saveBestEffort(
        await scopeFor(userPublicId),
        HOME_FEED_KEY,
        response,
        HOME_FEED_TTL_MS
      );
    }
    return response;
  },

  async readEventRegistrations(
    userPublicId: string
  ): Promise<CachedSnapshot<NativeEventRegistrationList> | null> {
    return snapshot(await readOfflineCache<NativeEventRegistrationList>(
      await scopeFor(userPublicId),
      EVENT_REGISTRATIONS_KEY,
      MAX_STALE_MS
    ));
  },

  async refreshEventRegistrations(
    userPublicId: string,
    limit = 50,
    offset = 0
  ): Promise<NativeEventRegistrationList> {
    const response = await eventClient.listRegistrations(limit, offset);
    // The Home summary is read-only. Do not cache ticket QR payloads.
    const summary: NativeEventRegistrationList = {
      ...response,
      // Remove the credential property entirely from persisted summary items.
      // Access passes are fetched separately, on demand, from the live API.
      items: (response.items ?? []).map(item => {
        const { qr_code: _legacyQr, ...safeItem } = item as typeof item & {
          qr_code?: string;
        };
        return safeItem as typeof item;
      }),
    };
    await saveBestEffort(
      await scopeFor(userPublicId),
      EVENT_REGISTRATIONS_KEY,
      summary,
      EVENT_REGISTRATIONS_TTL_MS
    );
    return summary;
  },

  async readWishlist(userPublicId: string): Promise<CachedSnapshot<WishlistData> | null> {
    return snapshot(await readOfflineCache<WishlistData>(
      await scopeFor(userPublicId),
      WISHLIST_KEY,
      MAX_STALE_MS
    ));
  },

  async addToWishlist(userPublicId: string, item: WishlistItem): Promise<WishlistData> {
    const cached = await this.readWishlist(userPublicId);
    const existing = cached?.value ?? { items: [], updatedAt: Date.now() };
    const filtered = existing.items.filter((i) => i.propertyId !== item.propertyId);
    const updated: WishlistData = {
      items: [{ ...item, addedAt: Date.now() }, ...filtered],
      updatedAt: Date.now(),
    };
    await saveBestEffort(await scopeFor(userPublicId), WISHLIST_KEY, updated, WISHLIST_TTL_MS);
    return updated;
  },

  async removeFromWishlist(userPublicId: string, propertyId: string): Promise<WishlistData> {
    const cached = await this.readWishlist(userPublicId);
    const existing = cached?.value ?? { items: [], updatedAt: Date.now() };
    const updated: WishlistData = {
      items: existing.items.filter((i) => i.propertyId !== propertyId),
      updatedAt: Date.now(),
    };
    await saveBestEffort(await scopeFor(userPublicId), WISHLIST_KEY, updated, WISHLIST_TTL_MS);
    return updated;
  },

  async clearWishlist(userPublicId: string): Promise<void> {
    const empty: WishlistData = { items: [], updatedAt: Date.now() };
    await saveBestEffort(await scopeFor(userPublicId), WISHLIST_KEY, empty, WISHLIST_TTL_MS);
  },
};
