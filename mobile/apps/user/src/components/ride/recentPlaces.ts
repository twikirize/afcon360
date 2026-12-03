import * as SecureStore from "expo-secure-store";
import type { Place } from "./types";

// Recent destinations are generated from the places this rider actually chose
// in Pamoja (search results, the map pin, or the device location). Nothing is
// seeded with invented Home/Work/popular records: an empty list means the rider
// has not picked a destination on this device yet.
const KEY_PREFIX = "afcon360.user.recent-destinations.v1.";
const MAX_RECENT = 6;

export type RecentDestination = Place & { lastUsedAt: number };

function storageKey(scope: string): string {
  const safeScope = (scope || "guest").replace(/[^a-zA-Z0-9._-]/g, "").slice(0, 64) || "guest";
  return KEY_PREFIX + safeScope;
}

function isRecentDestination(value: unknown): value is RecentDestination {
  if (!value || typeof value !== "object") return false;
  const place = value as Partial<RecentDestination>;
  return typeof place.label === "string" && place.label.trim().length > 0 &&
    typeof place.provider === "string" && place.provider.trim().length > 0 &&
    typeof place.latitude === "number" && Number.isFinite(place.latitude) &&
    place.latitude >= -90 && place.latitude <= 90 &&
    typeof place.longitude === "number" && Number.isFinite(place.longitude) &&
    place.longitude >= -180 && place.longitude <= 180 &&
    typeof place.lastUsedAt === "number" && Number.isFinite(place.lastUsedAt) &&
    (place.source === "search" || place.source === "gps" || place.source === "map");
}

function placeKey(place: Pick<Place, "label" | "latitude" | "longitude">): string {
  return place.label.trim().toLowerCase() + "|" +
    place.latitude.toFixed(5) + "|" + place.longitude.toFixed(5);
}

export async function loadRecentDestinations(scope: string): Promise<RecentDestination[]> {
  try {
    const raw = await SecureStore.getItemAsync(storageKey(scope));
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter(isRecentDestination)
      .sort((a, b) => b.lastUsedAt - a.lastUsedAt)
      .slice(0, MAX_RECENT);
  } catch {
    // A corrupt or unavailable store must never block booking; the rider can
    // still search for every destination.
    return [];
  }
}

export async function rememberDestination(
  scope: string,
  place: Place
): Promise<RecentDestination[]> {
  if (!place || !place.label || !Number.isFinite(place.latitude) || !Number.isFinite(place.longitude)) {
    return loadRecentDestinations(scope);
  }
  const existing = await loadRecentDestinations(scope);
  const entry: RecentDestination = { ...place, lastUsedAt: Date.now() };
  const next = [entry, ...existing.filter(item => placeKey(item) !== placeKey(entry))]
    .slice(0, MAX_RECENT);
  try {
    await SecureStore.setItemAsync(storageKey(scope), JSON.stringify(next));
  } catch {
    // Not fatal: recents are a convenience, not a booking control.
  }
  return next;
}
