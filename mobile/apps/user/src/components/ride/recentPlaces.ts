import * as SecureStore from "expo-secure-store";
import type { Place } from "./types";

// Recent destinations are generated from the places this rider actually chose
// in Pamoja (search results, the map pin, or the device location). Nothing is
// seeded with invented Home/Work/popular records: an empty list means the rider
// has not picked a destination on this device yet.
const KEY_PREFIX = "afcon360.user.recent-destinations.v1.";
const MAX_RECENT = 6;
const MAX_COUNTED_USES = 999;

// Ranking answers "which places does this rider actually go to", not "what was
// the last thing they tapped". Count of uses is the habit; the half-life is
// what stops a hotel booked once on holiday from holding the row for a year,
// and stops a workplace from losing to a single newer tap.
const USE_HALF_LIFE_MS = 14 * 24 * 60 * 60 * 1000;

export type RecentDestination = Place & { lastUsedAt: number; uses: number };

function storageKey(scope: string): string {
  const safeScope = (scope || "guest").replace(/[^a-zA-Z0-9._-]/g, "").slice(0, 64) || "guest";
  return KEY_PREFIX + safeScope;
}

function isRecentDestination(value: unknown): value is Place & { lastUsedAt: number } {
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

/** Reads one stored row, counting uses for records written before counting.
 *  A v1 row is a real place the rider chose, so dropping it over a missing
 *  counter would silently erase somebody's history on app update. */
function asRecentDestination(value: unknown): RecentDestination | null {
  if (!isRecentDestination(value)) return null;
  const raw = (value as Partial<RecentDestination>).uses;
  const uses = typeof raw === "number" && Number.isFinite(raw) && raw >= 1
    ? Math.min(MAX_COUNTED_USES, Math.floor(raw))
    : 1;
  return { ...value, uses };
}

export function recentDestinationScore(
  item: Pick<RecentDestination, "lastUsedAt" | "uses">,
  now: number = Date.now()
): number {
  const ageMs = Math.max(0, now - item.lastUsedAt);
  return item.uses * Math.pow(0.5, ageMs / USE_HALF_LIFE_MS);
}

/** Habit strength, newest-first on a tie, then by name so the row is
 *  stable across reloads instead of depending on storage order. */
export function rankRecentDestinations(
  items: RecentDestination[],
  now: number = Date.now()
): RecentDestination[] {
  return [...items].sort((a, b) =>
    recentDestinationScore(b, now) - recentDestinationScore(a, now) ||
    b.lastUsedAt - a.lastUsedAt ||
    a.label.localeCompare(b.label)
  );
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
    const items = parsed
      .map(asRecentDestination)
      .filter((item): item is RecentDestination => item !== null);
    return rankRecentDestinations(items).slice(0, MAX_RECENT);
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
  const previous = existing.find(item => placeKey(item) === placeKey(place));
  const entry: RecentDestination = {
    ...place,
    lastUsedAt: Date.now(),
    uses: Math.min(MAX_COUNTED_USES, (previous?.uses ?? 0) + 1),
  };
  const next = rankRecentDestinations(
    [entry, ...existing.filter(item => placeKey(item) !== placeKey(entry))]
  ).slice(0, MAX_RECENT);
  try {
    await SecureStore.setItemAsync(storageKey(scope), JSON.stringify(next));
  } catch {
    // Not fatal: recents are a convenience, not a booking control.
  }
  return next;
}
