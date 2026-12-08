import { authClient } from "../../services/api";
import type { GeocodeCandidate, Place } from "./types";
import { distanceSquared, validGeocodeCandidate } from "./utils";

// Destination ideas come from three places, in this order of trustworthiness:
//   1. places this rider has actually booked to before (server-side, so they
//      survive a new phone and are ranked by how often they were used);
//   2. places this rider picked on this device, which may not be booked yet;
//   3. places other riders around the same pickup have been going to lately,
//      aggregated server-side behind a distinct-rider threshold.
// Nothing here is ever seeded with an invented place. An empty result is the
// honest answer for a new city or a quiet week, and the caller hides the row.
//
// A suggestion is a coordinate plus a name, not a verified place. Tapping one
// therefore resolves it through the same /geo/api/geocode search a typed query
// uses, so the rider books a provider-verified destination with a current
// service-area verdict instead of a stale coordinate from our own history.

export type DestinationReason = "frequent" | "popular";

export type DestinationSuggestion = {
  label: string;
  latitude: number;
  longitude: number;
  reason: DestinationReason;
  trip_count?: number;
};

export type SuggestedDestination = DestinationSuggestion & {
  /** Deduplication key: the ~110 m cell the place sits in. */
  cell: string;
};

type SuggestionResponse = {
  success?: unknown;
  state?: unknown;
  suggestions?: unknown;
};

type GeocodeResponse = {
  success?: unknown;
  results?: unknown;
};

const SUGGESTION_PATH = "/api/mobile/v1/transport/destination-suggestions";
const SUGGESTION_TTL_MS = 5 * 60 * 1000;
// A failed or empty lookup must not be retried on every keystroke, but it must
// not define the row for the rest of the session either.
const SUGGESTION_NEGATIVE_TTL_MS = 60 * 1000;
const MAX_CELL_DECIMALS = 3;
// The row is one horizontal strip of chips inside a fixed-height search card.
// Six is what the card was tuned for; both the merge and the render cap share
// this constant so the list cannot quietly outgrow the space the layout owns.
export const MAX_SUGGESTION_CHIPS = 6;
const EARTH_METRES_PER_DEGREE = 111_320;
// A candidate must sit this close to the suggested point to count as the same
// place. Beyond it the name matched something else and the rider has to choose.
const RESOLVE_MATCH_RADIUS_M = 250;

const cache = new Map<string, { expiresAt: number; items: SuggestedDestination[] }>();

function isLatitude(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) &&
    value >= -90 && value <= 90;
}

function isLongitude(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) &&
    value >= -180 && value <= 180;
}

function isAnchor(value: { latitude: number; longitude: number } | null): boolean {
  return Boolean(value) && isLatitude(value?.latitude) && isLongitude(value?.longitude);
}

export function suggestionCell(latitude: number, longitude: number): string {
  return latitude.toFixed(MAX_CELL_DECIMALS) + "," + longitude.toFixed(MAX_CELL_DECIMALS);
}

function isSuggestion(value: unknown): value is DestinationSuggestion {
  if (!value || typeof value !== "object") return false;
  const item = value as Partial<DestinationSuggestion>;
  return typeof item.label === "string" && item.label.trim().length > 0 &&
    isLatitude(item.latitude) && isLongitude(item.longitude) &&
    (item.reason === "frequent" || item.reason === "popular");
}

/** Server suggestions for this rider, optionally anchored on their pickup.
 *  Returns [] whenever the answer is unknown: offline, a non-numeric payload.
 *  A convenience row must never become an error state. */
export async function loadDestinationSuggestions(
  anchor: { latitude: number; longitude: number } | null,
  scope: string
): Promise<SuggestedDestination[]> {
  // No anchor is a real question — "where does this rider usually go" — so it
  // still asks. An unusable anchor is not a question at all, so it is dropped
  // rather than sent to a server that would only answer "location_unavailable".
  if (anchor && !isAnchor(anchor)) {
    return [];
  }
  // Scope keeps one rider's frequent places from being served to the next
  // signed-in account on the same device, cache included.
  const key = (scope || "guest") + "@" + (anchor
    ? anchor.latitude.toFixed(2) + "," + anchor.longitude.toFixed(2)
    : "no-anchor");
  const hit = cache.get(key);
  if (hit && hit.expiresAt > Date.now()) return hit.items;

  try {
    const data = await authClient.request<SuggestionResponse>(
      SUGGESTION_PATH + (anchor
        ? "?lat=" + encodeURIComponent(String(anchor.latitude)) +
          "&lon=" + encodeURIComponent(String(anchor.longitude))
        : "")
    );
    const items = data.success === true && Array.isArray(data.suggestions)
      ? data.suggestions.filter(isSuggestion).map(item => ({
        ...item,
        label: item.label.trim(),
        cell: suggestionCell(item.latitude, item.longitude),
      }))
      : [];
    cache.set(key, {
      expiresAt: Date.now() + (items.length ? SUGGESTION_TTL_MS : SUGGESTION_NEGATIVE_TTL_MS),
      items,
    });
    return items;
  } catch {
    cache.set(key, { expiresAt: Date.now() + SUGGESTION_NEGATIVE_TTL_MS, items: [] });
    return [];
  }
}

/** One row, no duplicates, personal places first.
 *  Local recents fill the gaps the server cannot: a destination chosen but not
 *  yet booked, and everything a signed-out rider can still legitimately use. */
export function mergeDestinationSuggestions(
  server: SuggestedDestination[],
  local: Place[],
  limit = MAX_SUGGESTION_CHIPS
): SuggestedDestination[] {
  const merged: SuggestedDestination[] = [];
  const cells = new Set<string>();
  const labels = new Set<string>();

  const push = (item: SuggestedDestination): void => {
    if (merged.length >= limit) return;
    if (cells.has(item.cell) || labels.has(item.label.trim().toLowerCase())) return;
    cells.add(item.cell);
    labels.add(item.label.trim().toLowerCase());
    merged.push(item);
  };

  for (const item of server.filter(entry => entry.reason === "frequent")) push(item);
  for (const place of local) {
    push({
      label: place.label.trim(),
      latitude: place.latitude,
      longitude: place.longitude,
      reason: "frequent",
      cell: suggestionCell(place.latitude, place.longitude),
    });
  }
  for (const item of server.filter(entry => entry.reason === "popular")) push(item);
  return merged;
}

function nearestCandidate(
  candidates: GeocodeCandidate[],
  suggestion: SuggestedDestination
): GeocodeCandidate | null {
  const limit = (RESOLVE_MATCH_RADIUS_M / EARTH_METRES_PER_DEGREE) ** 2;
  let best: GeocodeCandidate | null = null;
  let bestDistance = Number.POSITIVE_INFINITY;
  for (const candidate of candidates) {
    const distance = distanceSquared(candidate, suggestion.latitude, suggestion.longitude);
    if (distance <= limit && distance < bestDistance) {
      best = candidate;
      bestDistance = distance;
    }
  }
  return best;
}

/** Turns a suggestion into a bookable Place with real provider evidence.
 *  Returns null when AFCON360 cannot verify the place: the caller then puts
 *  the name in the field so the rider selects a verified result themselves,
 *  rather than booking a coordinate nobody has confirmed is still that place. */
export async function resolveSuggestion(
  suggestion: SuggestedDestination
): Promise<Place | null> {
  try {
    const data = await authClient.request<GeocodeResponse>(
      "/geo/api/geocode?service=transport&q=" +
      encodeURIComponent(suggestion.label) + "&limit=5"
    );
    if (data.success !== true || !Array.isArray(data.results)) return null;
    const candidates = data.results.filter(validGeocodeCandidate);
    const match = nearestCandidate(candidates, suggestion);
    if (!match) return null;
    return { ...match, source: "search", geocode: match };
  } catch {
    return null;
  }
}

export function __resetDestinationSuggestionCache(): void {
  cache.clear();
}
