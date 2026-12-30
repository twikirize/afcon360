import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ActivityIndicator,
  Image,
  Text,
  TouchableOpacity,
  View,
  StyleSheet,
} from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { useRouter } from "expo-router";
import type {
  AccommodationProperty,
  NativeEventSummary,
} from "@afcon360/mobile-core";
import { useAuth } from "../../auth/AuthProvider";
import { userOfflineRepository } from "../../offline/repositories";

interface AdventureFeedProps {
  onNavigate?: (route: string) => void;
  fontFamily?: string;
  loadImages?: boolean;
}

type DiscoveryItem = {
  id: string;
  title: string;
  image: string | null;
  imageFallbackColor: string;
  badge: string;
  location: string;
  meta: string;
  actionLabel: string;
  actionRoute: string;
  icon: React.ComponentProps<typeof Ionicons>["name"];
  rating: string | null;
};

function safeImageUrl(value: string | null | undefined): string | null {
  if (!value) return null;
  return /^https?:\/\//i.test(value) ? value : null;
}

function eventDate(value: string | null): string {
  if (!value) return "Date to be announced";
  const parsed = new Date(value);
  return Number.isFinite(parsed.getTime())
    ? parsed.toLocaleDateString(undefined, { dateStyle: "medium" })
    : "Date to be announced";
}

export const AdventureFeed = ({
  onNavigate,
  fontFamily,
  loadImages = true,
}: AdventureFeedProps) => {
  const router = useRouter();
  const { user } = useAuth();
  const ownerId = user?.public_id ?? null;
  const activeOwnerRef = useRef<string | null>(ownerId);
  activeOwnerRef.current = ownerId;
  const [catalogueOwnerId, setCatalogueOwnerId] = useState<string | null>(ownerId);
  const [events, setEvents] = useState<NativeEventSummary[]>([]);
  const [properties, setProperties] = useState<AccommodationProperty[]>([]);
  const [eventsLoading, setEventsLoading] = useState(true);
  const [staysLoading, setStaysLoading] = useState(true);
  const [eventsError, setEventsError] = useState<string | null>(null);
  const [staysError, setStaysError] = useState<string | null>(null);

  const loadEvents = useCallback(async (accountId: string) => {
    setEventsError(null);
    setEventsLoading(true);
    try {
      const cached = await userOfflineRepository.readDiscoverEvents(accountId);
      if (activeOwnerRef.current !== accountId) return;
      if (cached) setEvents(cached.value.items ?? []);
    } catch {
      // Cache access is optional; the live catalogue remains authoritative.
    }

    try {
      const response = await userOfflineRepository.refreshDiscoverEvents(accountId);
      if (activeOwnerRef.current !== accountId) return;
      setEvents(response.items ?? []);
    } catch (cause) {
      if (activeOwnerRef.current === accountId) {
        setEventsError(cause instanceof Error ? cause.message : "Events could not be refreshed.");
      }
    } finally {
      if (activeOwnerRef.current === accountId) setEventsLoading(false);
    }
  }, []);

  const loadStays = useCallback(async (accountId: string) => {
    setStaysError(null);
    setStaysLoading(true);
    try {
      const cached = await userOfflineRepository.readDiscoverStays(accountId);
      if (activeOwnerRef.current !== accountId) return;
      if (cached) setProperties(cached.value.items ?? []);
    } catch {
      // Cache access is optional; the live catalogue remains authoritative.
    }

    try {
      const response = await userOfflineRepository.refreshDiscoverStays(accountId);
      if (activeOwnerRef.current !== accountId) return;
      setProperties(response.items ?? []);
    } catch (cause) {
      if (activeOwnerRef.current === accountId) {
        setStaysError(cause instanceof Error ? cause.message : "Stays could not be refreshed.");
      }
    } finally {
      if (activeOwnerRef.current === accountId) setStaysLoading(false);
    }
  }, []);

  useEffect(() => {
    setCatalogueOwnerId(ownerId);
    setEvents([]);
    setProperties([]);
    setEventsError(null);
    setStaysError(null);
    if (!ownerId) {
      setEventsLoading(false);
      setStaysLoading(false);
      return;
    }
    setEventsLoading(true);
    setStaysLoading(true);
    void loadEvents(ownerId);
    void loadStays(ownerId);
  }, [loadEvents, loadStays, ownerId]);

  const open = (route: string) => {
    if (onNavigate) onNavigate(route);
    router.push(route as never);
  };

  const visibleEvents = catalogueOwnerId === ownerId ? events : [];
  const visibleProperties = catalogueOwnerId === ownerId ? properties : [];

  const items: DiscoveryItem[] = [
    ...visibleEvents.slice(0, 3).map(event => ({
      id: "event:" + event.public_id,
      title: event.name,
      image: safeImageUrl(event.image_url),
      imageFallbackColor: "#E8EFE7",
      badge: event.featured ? "Featured event" : "Event",
      location: [event.city, event.country].filter(Boolean).join(", ") || "Location to be confirmed",
      meta: eventDate(event.start_date),
      actionLabel: "Explore",
      actionRoute: "/(service)/events",
      icon: "calendar-outline" as const,
      rating: null,
    })),
    ...visibleProperties.slice(0, 3).map(property => ({
      id: "stay:" + property.public_id,
      title: property.title,
      image: safeImageUrl(property.main_image),
      imageFallbackColor: "#E9ECE1",
      badge: property.verified ? "Verified stay" : "Accommodation",
      location: [property.city, property.country].filter(Boolean).join(", "),
      meta: `${property.currency} ${property.starting_price} · per night`,
      actionLabel: "View stays",
      actionRoute: "/(service)/stays",
      icon: "bed-outline" as const,
      rating: property.rating > 0 && property.review_count > 0
        ? `${property.rating.toFixed(1)} · ${property.review_count} reviews`
        : null,
    })),
  ];

  return (
    <View style={styles.container}>
      {items.map(item => (
        <TouchableOpacity
          key={item.id}
          style={styles.card}
          activeOpacity={0.95}
          accessibilityRole="button"
          accessibilityLabel={`${item.title}, ${item.location}`}
          onPress={() => open(item.actionRoute)}
        >
          <View style={[styles.imageFrame, { backgroundColor: item.imageFallbackColor }]}>
            {loadImages && item.image ? (
              <Image source={{ uri: item.image }} style={styles.image} resizeMode="cover" />
            ) : (
              <View style={styles.imageFallback}>
                <Ionicons name={item.icon} size={26} color="#477257" />
              </View>
            )}
          </View>
          <View style={styles.content}>
            <View style={styles.topRow}>
              <View style={styles.badge}>
                <Text style={[styles.badgeText, fontFamily ? { fontFamily } : undefined]}>
                  {item.badge}
                </Text>
              </View>
              <Ionicons name={item.icon} size={16} color="#789083" />
            </View>
            <Text style={[styles.title, fontFamily ? { fontFamily } : undefined]} numberOfLines={1}>
              {item.title}
            </Text>
            <View style={styles.bottomRow}>
              <View style={styles.details}>
                <View style={styles.detailRow}>
                  <Ionicons name="location-outline" size={11} color="#D97706" />
                  <Text style={[styles.detailText, fontFamily ? { fontFamily } : undefined]} numberOfLines={1}>
                    {item.location}
                  </Text>
                </View>
                <View style={[styles.detailRow, styles.detailRowSpacing]}>
                  <Ionicons name="calendar-outline" size={11} color="#6B8A76" />
                  <Text style={[styles.detailText, fontFamily ? { fontFamily } : undefined]} numberOfLines={1}>
                    {item.meta}
                  </Text>
                </View>
                {item.rating ? (
                  <View style={[styles.detailRow, styles.detailRowSpacing]}>
                    <Ionicons name="star" size={10} color="#D9A91B" />
                    <Text style={[styles.detailText, fontFamily ? { fontFamily } : undefined]}>
                      {item.rating}
                    </Text>
                  </View>
                ) : null}
              </View>
              <View style={styles.actionBtn}>
                <Text style={[styles.actionText, fontFamily ? { fontFamily } : undefined]}>
                  {item.actionLabel}
                </Text>
              </View>
            </View>
          </View>
        </TouchableOpacity>
      ))}

      {(eventsLoading || staysLoading) && items.length === 0 ? (
        <View style={styles.catalogueState}>
          <ActivityIndicator size="small" color="#17623C" />
          <Text style={styles.stateText}>Loading nearby discoveries…</Text>
        </View>
      ) : null}

      {eventsError ? (
        <View style={styles.catalogueError}>
          <Text style={styles.errorText}>Events: {eventsError}</Text>
          <TouchableOpacity
            accessibilityRole="button"
            accessibilityLabel="Retry event discoveries"
            onPress={() => ownerId && void loadEvents(ownerId)}
          >
            <Text style={styles.retryText}>Retry events</Text>
          </TouchableOpacity>
        </View>
      ) : null}

      {staysError ? (
        <View style={styles.catalogueError}>
          <Text style={styles.errorText}>Stays: {staysError}</Text>
          <TouchableOpacity
            accessibilityRole="button"
            accessibilityLabel="Retry stay discoveries"
            onPress={() => ownerId && void loadStays(ownerId)}
          >
            <Text style={styles.retryText}>Retry stays</Text>
          </TouchableOpacity>
        </View>
      ) : null}

      {!eventsLoading && !staysLoading && items.length === 0 && !eventsError && !staysError ? (
        <View style={styles.catalogueState}>
          <Text style={styles.stateText}>Live event and stay listings will appear here.</Text>
        </View>
      ) : null}
    </View>
  );
};

const styles = StyleSheet.create({
  container: { paddingHorizontal: 20, gap: 12, marginBottom: 20 },
  card: {
    flexDirection: "row",
    backgroundColor: "#FFFFFF",
    borderRadius: 16,
    padding: 10,
    elevation: 3,
    shadowColor: "#09381B",
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.05,
    shadowRadius: 10,
  },
  imageFrame: {
    width: 100,
    height: 105,
    borderRadius: 12,
    overflow: "hidden",
    backgroundColor: "#E6EEE6",
  },
  image: { ...StyleSheet.absoluteFillObject },
  imageFallback: { flex: 1, alignItems: "center", justifyContent: "center" },
  content: { flex: 1, marginLeft: 12, justifyContent: "space-between", minWidth: 0 },
  topRow: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  badge: { paddingHorizontal: 8, paddingVertical: 3, borderRadius: 10, backgroundColor: "#0A4222" },
  badgeText: { color: "#FFFFFF", fontSize: 8, fontWeight: "bold", textTransform: "uppercase" },
  title: { color: "#09381B", fontSize: 14, fontWeight: "bold", marginTop: 4 },
  bottomRow: { flexDirection: "row", justifyContent: "space-between", alignItems: "flex-end", marginTop: 6, gap: 8 },
  details: { flex: 1, minWidth: 0 },
  detailRow: { flexDirection: "row", alignItems: "center", gap: 4, minWidth: 0 },
  detailRowSpacing: { marginTop: 2 },
  detailText: { color: "#6B7280", fontSize: 10, fontWeight: "500", flexShrink: 1 },
  actionBtn: { backgroundColor: "#E5F3E9", paddingVertical: 6, paddingHorizontal: 10, borderRadius: 10 },
  actionText: { color: "#09381B", fontSize: 10.5, fontWeight: "bold" },
  catalogueState: { minHeight: 52, flexDirection: "row", justifyContent: "center", alignItems: "center", gap: 9 },
  stateText: { color: "#68766D", fontSize: 11.5 },
  catalogueError: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 8, paddingHorizontal: 2 },
  errorText: { color: "#8B4238", fontSize: 10.5, flex: 1 },
  retryText: { color: "#17623C", fontSize: 11, fontWeight: "800" },
});

export default AdventureFeed;
