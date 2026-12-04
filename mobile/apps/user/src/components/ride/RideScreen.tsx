import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Alert, BackHandler, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useRouter } from "expo-router";
import * as Location from "expo-location";
import { authClient } from "../../services/api";
import { MobileAuthError } from "@afcon360/mobile-core";
import { useAuth } from "../../auth/AuthProvider";
import { colors, spacing } from "../../theme/tokens";
import {
  PamojaScreen as AppScreen,
  PamojaPageHeader as PageHeader,
} from "../PamojaScreen";
import { ServiceHeroAccent } from "../ServiceHeroAccent";
import { Progress } from "./Progress";
import { RideWhere } from "./RideWhere";
import { RideChoose } from "./RideChoose";
import { RideConfirm } from "./RideConfirm";
import { RideMatch } from "./RideMatch";
import { loadRecentDestinations, rememberDestination } from "./recentPlaces";
import { loadDestinationSuggestions, mergeDestinationSuggestions } from "./destinationSuggestions";
import type { SuggestedDestination } from "./destinationSuggestions";
import type { Place, Quote, PaymentMethod, RideServiceType, RoadRoutePoint, Stage } from "./types";
import {
  validCoordinate,
  validRoadRouteGeometry,
  distanceSquared,
  friendlyError,
  validLocalSchedule,
  newIdempotencyKey,
} from "./utils";

// A device with no satellite fix (indoors, on a desk, in a taxi) never resolves
// getCurrentPositionAsync, so pressing "Use my current location" left the screen
// on "locating…" indefinitely. Bound the wait and accept a cached fix.
const GPS_FIX_TIMEOUT_MS = 12000;
// A Balanced fix needs satellites. On a desk or in a taxi it often never
// arrives, while a Low accuracy fix resolves from Wi-Fi and cells in seconds —
// accurate enough to mean "here" as a pickup.
const COARSE_FIX_TIMEOUT_MS = 7000;
const LAST_KNOWN_FIX_MAX_AGE_MS = 2 * 60 * 1000;
// Shared empty result. Keeping one instance means the "no server answer yet"
// branch cannot churn the memo that merges suggestions on every render.
const NO_SUGGESTIONS: SuggestedDestination[] = [];

function withTimeout<T>(promise: Promise<T>, ms: number): Promise<T | null> {
  return Promise.race([
    promise,
    new Promise<null>(resolve => setTimeout(() => resolve(null), ms)),
  ]).catch(() => null);
}

export function RideScreen() {
  const router = useRouter();
  const { user } = useAuth();
  const mapResolveSeq = useRef({ pickup: 0, dropoff: 0 });
  const [stage, setStage] = useState<Stage>("where");

  const [pickupText, setPickupText] = useState("");
  const [dropoffText, setDropoffText] = useState("");
  const [pickup, setPickup] = useState<Place | null>(null);
  const [dropoff, setDropoff] = useState<Place | null>(null);
  // Recents are scoped to the signed-in rider on this device; a guest never
  // inherits another account's places. Carry the scope with the loaded value
  // so an account switch cannot briefly render the previous rider's places.
  const recentScope = user?.public_id || "guest";
  const [recentDestinationState, setRecentDestinationState] = useState<{
    scope: string;
    items: Place[];
  }>({ scope: recentScope, items: [] });
  const recentDestinations = recentDestinationState.scope === recentScope
    ? recentDestinationState.items
    : [];
  // Destination ideas are only meaningful with an account behind them: the
  // server answers "where does this rider usually go" and "where has this area
  // been going this week". A guest gets the device list alone instead of a 401
  // round trip on every screen open.
  const riderPublicId = user?.public_id || "";
  // Rounded to ~1 km. A fresh GPS fix a few metres away is the same neighbourhood,
  // so a changing key (not a changing coordinate) is what re-runs the lookup.
  const suggestionAnchorKey = pickup && validCoordinate(pickup)
    ? pickup.latitude.toFixed(2) + "," + pickup.longitude.toFixed(2)
    : "";
  const suggestionAnchor = useMemo(() => {
    if (!suggestionAnchorKey) return null;
    const [latitude, longitude] = suggestionAnchorKey.split(",");
    return { latitude: Number(latitude), longitude: Number(longitude) };
  }, [suggestionAnchorKey]);
  const [suggestionState, setSuggestionState] = useState<{
    scope: string;
    anchorKey: string;
    items: SuggestedDestination[];
  }>({ scope: recentScope, anchorKey: "", items: NO_SUGGESTIONS });
  const [locationBusy, setLocationBusy] = useState(false);
  const [locationMessage, setLocationMessage] = useState<string | null>(null);
  const [reverseAttribution, setReverseAttribution] = useState<string | null>(null);

  const [serviceType, setServiceType] = useState<RideServiceType>("on_demand");
  const [vip, setVip] = useState(false);
  const [schedule, setSchedule] = useState<"now" | "later">("now");
  const [scheduledAt, setScheduledAt] = useState("");
  const [passengerCount, setPassengerCount] = useState(1);

  const [quotes, setQuotes] = useState<Quote[]>([]);
  const [selectedQuote, setSelectedQuote] = useState<Quote | null>(null);
  const [distanceKm, setDistanceKm] = useState<number | null>(null);
  const [durationSeconds, setDurationSeconds] = useState<number | null>(null);
  const [routeGeometry, setRouteGeometry] = useState<RoadRoutePoint[] | null>(null);
  const [routeProvider, setRouteProvider] = useState<string | null>(null);
  const [loadingQuotes, setLoadingQuotes] = useState(false);
  const [quoteError, setQuoteError] = useState<string | null>(null);

  const [paymentMethods, setPaymentMethods] = useState<PaymentMethod[]>([]);
  const [paymentMethod, setPaymentMethod] = useState("");
  const [loadingPayments, setLoadingPayments] = useState(false);
  const [paymentError, setPaymentError] = useState<string | null>(null);

  const [submitting, setSubmitting] = useState(false);
  const [requestError, setRequestError] = useState<string | null>(null);
  const [verificationRequired, setVerificationRequired] = useState(false);
  const [idempotencyKey, setIdempotencyKey] = useState(newIdempotencyKey);

  useEffect(() => {
    let active = true;
    void loadRecentDestinations(recentScope).then(items => {
      if (active) setRecentDestinationState({ scope: recentScope, items });
    });
    return () => {
      active = false;
    };
  }, [recentScope]);

  // Server suggestions load once per account and per ~1 km pickup area, not on
  // every keystroke; the module caches the answer (and a short negative answer)
  // so returning to the screen is instant. Failure is silent by design: a
  // suggestion row is a convenience and must never become an error state on the
  // screen a rider needs to book from.
  useEffect(() => {
    if (!riderPublicId) return;
    let active = true;
    void loadDestinationSuggestions(suggestionAnchor, recentScope).then(items => {
      if (active) {
        setSuggestionState({ scope: recentScope, anchorKey: suggestionAnchorKey, items });
      }
    });
    return () => {
      active = false;
    };
  }, [riderPublicId, recentScope, suggestionAnchorKey, suggestionAnchor]);

  const serverSuggestions = suggestionState.scope === recentScope &&
    suggestionState.anchorKey === suggestionAnchorKey
    ? suggestionState.items
    : NO_SUGGESTIONS;
  // One row, personal first: what this rider books most, then what they picked
  // on this device (which may never have been booked), and only then what the
  // surrounding area has been heading to. Nothing here is invented.
  const destinationSuggestions = useMemo(
    () => mergeDestinationSuggestions(serverSuggestions, recentDestinations),
    [serverSuggestions, recentDestinations]
  );

  // Ask for "while using the app" location once, when the booking screen opens —
  // the moment of intent to ride, the way Uber and Bolt ask. This asks and stops:
  // no fix is read here. The map used to raise this same OS sheet as a side
  // effect of Leaflet's locate(), on top of the pickup fields. Dropping this ask
  // leaves the rider pressing "use my current location" before the OS has ever
  // been asked, which is the slower path on every device that was never granted.
  const locationPermissionHandled = useRef(false);
  useEffect(() => {
    if (locationPermissionHandled.current) return;
    locationPermissionHandled.current = true;
    void (async () => {
      try {
        const current = await Location.getForegroundPermissionsAsync();
        if (current.granted) return;
        if (current.status !== Location.PermissionStatus.UNDETERMINED) return;
        await Location.requestForegroundPermissionsAsync();
      } catch {
        // An unavailable permission service must not block booking: search,
        // map taps and recent destinations still work.
      }
    })();
  }, []);

  const resetCommitment = useCallback(() => {
    setQuotes([]);
    setSelectedQuote(null);
    setDistanceKm(null);
    setDurationSeconds(null);
    setRouteGeometry(null);
    setRouteProvider(null);
    setQuoteError(null);
    setPaymentMethods([]);
    setPaymentMethod("");
    setPaymentError(null);
    setIdempotencyKey(newIdempotencyKey());
    setRequestError(null);
    setVerificationRequired(false);
  }, []);

  const setResolvedPlace = useCallback((side: "pickup" | "dropoff", place: Place) => {
    if (!validCoordinate(place)) return;
    if (side === "pickup") {
      setPickup(place);
      setPickupText(place.label);
    } else {
      setDropoff(place);
      setDropoffText(place.label);
      // Store only a real, resolved destination — not the transient
      // "Pinned location" placeholder that appears while reverse geocoding.
      if (place.source !== "map" || place.label !== "Pinned location") {
        void rememberDestination(recentScope, place).then(items => {
          setRecentDestinationState({ scope: recentScope, items });
        });
      }
    }
    resetCommitment();
  }, [recentScope, resetCommitment]);

// The field is a single line. A full provider string ("Kololo Terrace,
// Kampala, Uganda") truncates and raw coordinates read as data, so the visible
// label is the first place name segment.
const SHORT_LABEL_MAX = 32;
function shortPlaceLabel(displayName: string, fallback: string): string {
  const first = displayName.split(",")[0]?.trim() ?? "";
  if (!first) return fallback;
  if (first.length <= SHORT_LABEL_MAX) return first;
  return first.slice(0, SHORT_LABEL_MAX - 1).trimEnd() + "…";
}

const reverseLabel = useCallback(async (latitude: number, longitude: number, source: "gps" | "map") => {
    const fallback = source === "gps" ? "Current location" : "Pinned location";
    let label = fallback;
    let provider = source === "gps" ? "device-gps" : "map-pin";
    try {
      const response = await authClient.request<{ success?: boolean; presentable?: boolean; display_name?: string | null; provider?: string; attribution?: string | null }>(
        "/geo/api/reverse?lat=" + encodeURIComponent(String(latitude)) +
        "&lon=" + encodeURIComponent(String(longitude))
      );
      if (response.success && response.presentable && response.display_name) {
        label = shortPlaceLabel(response.display_name, fallback);
        provider = response.provider || provider;
      }
      if (response.attribution) setReverseAttribution(response.attribution);
    } catch {
      // Reverse lookup enriches a pin label only
    }
    return { label, provider };
  }, []);

  const updateFromMap = useCallback(async (
    side: "pickup" | "dropoff",
    latitude: number,
    longitude: number
  ) => {
    if (!Number.isFinite(latitude) || !Number.isFinite(longitude) ||
        latitude < -90 || latitude > 90 || longitude < -180 || longitude > 180) return;
    const seq = ++mapResolveSeq.current[side];
    const fallback = "Pinned location";
    setResolvedPlace(side, {
      label: fallback,
      latitude,
      longitude,
      provider: "map-pin",
      source: "map"
    });
    setLocationMessage(side === "pickup" ? "Pickup pin placed on the map." : "Destination pin placed on the map.");
    const resolved = await reverseLabel(latitude, longitude, "map");
    if (seq !== mapResolveSeq.current[side]) return;
    setResolvedPlace(side, {
      label: resolved.label,
      latitude,
      longitude,
      provider: resolved.provider,
      source: "map"
    });
  }, [reverseLabel, setResolvedPlace]);

  const handleMapMessage = useCallback((message: any) => {
    // "map_ready" is owned by RideWhere (it renders the map and its fallback);
    // only taps and pin drags need the screen's reverse-geocode pipeline.
    if (message.type === "map_tap") {
      let side: "pickup" | "dropoff";
      if (!pickup && !dropoff) {
        side = "pickup";
      } else if (pickup && !dropoff) {
        side = "dropoff";
      } else if (!pickup && dropoff) {
        side = "pickup";
      } else {
        const pickupDistance = distanceSquared(pickup as Place, message.latitude, message.longitude);
        const dropoffDistance = distanceSquared(dropoff as Place, message.latitude, message.longitude);
        side = pickupDistance < dropoffDistance ? "pickup" : "dropoff";
      }
      void updateFromMap(side, message.latitude, message.longitude);
    } else if (message.type === "map_drag" && message.side) {
      void updateFromMap(message.side, message.latitude, message.longitude);
    }
  }, [dropoff, pickup, updateFromMap]);

  // A rider who already answered must get the in-app explanation, never the OS
  // sheet again. Only an unanswered prompt may raise the system dialog.
  const ensureLocationPermission = useCallback(async () => {
    const current = await Location.getForegroundPermissionsAsync();
    if (current.granted) return current;
    if (current.status !== Location.PermissionStatus.UNDETERMINED) return current;
    return Location.requestForegroundPermissionsAsync();
  }, []);

  const useCurrentLocation = useCallback(async () => {
    setLocationBusy(true);
    setLocationMessage("Requesting permission and locating your device…");
    try {
      const permission = await ensureLocationPermission();
      if (!permission.granted) {
        setLocationMessage(
          permission.canAskAgain
            ? "Location permission was not granted. Search for a place or tap the map to set pickup."
            : "Location is blocked for Pamoja in Android settings. Enable it there, or search for a place or tap the map."
        );
        return;
      }

      // Prefer a recent cached fix: it is instant and accurate enough to seed a
      // pickup, while a live fix can take a minute or never arrive at all.
      const lastKnown = await Location.getLastKnownPositionAsync().catch(() => null);
      const lastKnownIsFresh = !!lastKnown && Date.now() - lastKnown.timestamp <= LAST_KNOWN_FIX_MAX_AGE_MS;

      setLocationMessage(lastKnownIsFresh ? "Using your last known location…" : "Getting a GPS fix…");
      const live = lastKnownIsFresh
        ? null
        : await withTimeout(
            Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced }),
            GPS_FIX_TIMEOUT_MS
          );

      // A stale cached fix still beats sending the rider back to search.
      const coarse = live || lastKnown
        ? null
        : await withTimeout(
            Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Low }),
            COARSE_FIX_TIMEOUT_MS
          );
      const position = live ?? lastKnown ?? coarse;
      if (!position) {
        setLocationMessage("No location fix yet. Search for a place or tap the map to set pickup.");
        return;
      }

      const latitude = position.coords.latitude;
      const longitude = position.coords.longitude;
      const resolved = await reverseLabel(latitude, longitude, "gps");
      if (!validCoordinate({ latitude, longitude })) {
        setLocationMessage("Your device reported an unusable position. Search for a place or tap the map to set pickup.");
        return;
      }
      setResolvedPlace("pickup", {
        label: resolved.label,
        latitude,
        longitude,
        provider: resolved.provider,
        source: "gps"
      });
      setLocationMessage("Current location acquired and set as pickup.");
    } catch (error) {
      setLocationMessage(friendlyError(error, "Unable to get your location. Choose a pickup from search or the map."));
    } finally {
      setLocationBusy(false);
    }
  }, [ensureLocationPermission, reverseLabel, setResolvedPlace]);

  const swapLocations = useCallback(() => {
    const oldPickup = pickup;
    const oldDropoff = dropoff;
    setPickup(oldDropoff);
    setDropoff(oldPickup);
    setPickupText(oldDropoff?.label ?? dropoffText);
    setDropoffText(oldPickup?.label ?? pickupText);
    resetCommitment();
  }, [dropoff, dropoffText, pickup, pickupText, resetCommitment]);

  const setService = useCallback((nextService: RideServiceType, nextVip: boolean) => {
    setServiceType(nextService);
    setVip(nextVip);
    resetCommitment();
  }, [resetCommitment]);

  const loadQuotes = useCallback(async (preferredClass?: string | null) => {
    if (!pickup || !dropoff) return;
    setLoadingQuotes(true);
    setQuoteError(null);
    setQuotes([]);
    setSelectedQuote(null);
    setDistanceKm(null);
    setDurationSeconds(null);
    setRouteGeometry(null);
    setRouteProvider(null);
    setPaymentMethods([]);
    setPaymentMethod("");
    setPaymentError(null);
    setIdempotencyKey(newIdempotencyKey());
    try {
      // A background/resume network interruption can leave an authenticated
      // account in offline-read-only mode even after connectivity returns.
      // Revalidate signed-in riders before live fare discovery;
      // getMe() clears the guard only after the server confirms the session.
      // Anonymous pre-booking fare discovery remains supported.
      if (user) await authClient.getMe();

      // Search suggestions carry fresh transport-area annotations. GPS and
      // map pins are checked authoritatively by ride-options before routing;
      // do not issue a duplicate client-side service-area request.
      const response = await authClient.request<{
        success: boolean;
        data?: {
          options?: Quote[];
          distance_km?: number;
          duration_s?: number;
          route_provider?: string;
          route_geometry?: RoadRoutePoint[];
          distance_basis?: string;
          note?: string;
          currency?: string;
          booking_mode?: "instant" | "scheduled";
          passenger_count?: number;
          supply_checked_at?: string;
        };
      }>("/api/mobile/v1/transport/ride-options", {
        method: "POST",
        body: {
          pickup_latitude: pickup.latitude,
          pickup_longitude: pickup.longitude,
          dropoff_latitude: dropoff.latitude,
          dropoff_longitude: dropoff.longitude,
          service_type: serviceType,
          passenger_count: passengerCount,
          booking_mode: schedule === "later" ? "scheduled" : "instant",
          currency: "USD"
        }
      });
      const routeData = response.data;
      if (response.success !== true || !routeData ||
          routeData.distance_basis !== "road_network" ||
          typeof routeData.distance_km !== "number" || !Number.isFinite(routeData.distance_km) ||
          typeof routeData.duration_s !== "number" || !Number.isFinite(routeData.duration_s) ||
          !validRoadRouteGeometry(routeData.route_geometry)) {
        throw new Error("AFCON360 did not return a verified GEO driving route for this fare. Please retry; no straight-line fare is available.");
      }
      setDistanceKm(routeData.distance_km);
      setDurationSeconds(routeData.duration_s);
      setRouteGeometry(routeData.route_geometry);
      setRouteProvider(typeof routeData.route_provider === "string" ? routeData.route_provider : null);
      let options = routeData.options ?? [];
      if (vip) {
        options = options.filter(item => item.vehicle_group === "vip");
      }
      setQuotes(options);
      if (!options.length) {
        setQuoteError(vip
          ? "No VIP vehicle is currently matchable at this pickup. Try the Ordinary options or another pickup."
          : "No eligible vehicle is currently available for this pickup and passenger count. Try another pickup or check again shortly.");
        return;
      }
      const preferred = preferredClass
        ? options.find(item => item.vehicle_class === preferredClass)
        : undefined;
      setSelectedQuote(preferred ?? options[0]);
    } catch (error) {
      setQuotes([]);
      setSelectedQuote(null);
      setDistanceKm(null);
      setDurationSeconds(null);
      setRouteGeometry(null);
      setRouteProvider(null);
      const quoteErrorCode = error instanceof MobileAuthError ? error.code : null;
      setQuoteError(quoteErrorCode === "OUTSIDE_SERVICE_AREA"
        ? "This pickup and destination are outside an active Transport service area."
        : quoteErrorCode === "ROUTING_UNAVAILABLE"
          ? "AFCON360 road routing is temporarily unavailable. Please retry; no straight-line fare is available."
          : quoteErrorCode === "NO_SUPPLY"
            ? "No eligible vehicle is currently available for this pickup and passenger count. Try another pickup or check again shortly."
            : friendlyError(error, "AFCON360 could not calculate fare options. Check your connection and try again."));
    } finally {
      setLoadingQuotes(false);
    }
  }, [pickup, dropoff, serviceType, vip, schedule, user, passengerCount]);

  const continueToOptions = useCallback(() => {
    if (!pickup || !dropoff) {
      Alert.alert("Choose both locations", "Select a verified pickup and destination, or place both pins on the map.");
      return;
    }
    if (schedule === "later" && !validLocalSchedule(scheduledAt)) {
      setLocationMessage("Enter a valid local pickup date and time before continuing.");
      return;
    }
    setStage("choose");
    void loadQuotes();
  }, [pickup, dropoff, schedule, scheduledAt, loadQuotes]);

  const continueToConfirm = useCallback(async () => {
    if (!selectedQuote) return;
    // Discovery/commitment boundary, straight from
    // templates/transport/new_home.html: anonymous riders browse the whole
    // pre-booking flow and see real fares; Confirm requires a session.
    // This screen stays mounted behind the sign-in route, so the chosen
    // pickup, destination, class and fare survive the detour.
    if (!user) { router.push("/login" as never); return; }
    setStage("confirm");
    setPaymentError(null);
    setPaymentMethods([]);
    setPaymentMethod("");
    setLoadingPayments(true);
    try {
      const response = await authClient.request<{
        success: boolean;
        data?: { payment_methods?: PaymentMethod[] };
      }>("/api/mobile/v1/transport/payment-methods/options", {
        method: "POST",
        body: {
          currency: selectedQuote.currency,
          amount: selectedQuote.fare_total
        }
      });
      setPaymentMethods(response.data?.payment_methods ?? []);
      if (!(response.data?.payment_methods ?? []).some(item => item.status === "ready")) {
        setPaymentError("No payment method is currently certified and ready for this exact fare. Return to your Wallet setup or choose another available method.");
      }
    } catch (error) {
      setPaymentError(friendlyError(error, "AFCON360 could not check payment readiness. Retry before confirming."));
    } finally {
      setLoadingPayments(false);
    }
  }, [selectedQuote, user, router]);

  const requestRide = useCallback(async () => {
    if (!pickup || !dropoff || !selectedQuote || !paymentMethod || submitting) return;
    if (schedule === "later" && !validLocalSchedule(scheduledAt)) {
      setStage("where");
      setLocationMessage("Enter a valid local pickup date and time before confirming.");
      return;
    }
    const usesRequestFirstFlow = serviceType === "on_demand" && schedule === "now";
    setSubmitting(true);
    setRequestError(null);
    setVerificationRequired(false);
    try {
      // The session can become offline-read-only again while the rider reviews
      // the fare (for example, after an app resume). Revalidate immediately at
      // the commitment boundary. The shared client keeps ride-request/booking
      // POSTs blocked until /auth/me succeeds; never allow a cached identity to
      // create a ride.
      await authClient.getMe();
      setStage("match");

      const endpoint = usesRequestFirstFlow
        ? "/api/mobile/v1/transport/ride-requests"
        : "/api/mobile/v1/transport/bookings";
      const response = await authClient.request<{
        success: boolean;
        code?: string;
        message?: string;
        booking_reference?: string;
        data?: { request_id?: string; booking_reference?: string };
      }>(endpoint, {
        method: "POST",
        body: {
          idempotency_key: idempotencyKey,
          pickup: {
            latitude: pickup.latitude,
            longitude: pickup.longitude,
            address: pickup.label,
            provider: pickup.provider,
            osm_type: pickup.osm_type,
            osm_id: pickup.osm_id
          },
          dropoff: {
            latitude: dropoff.latitude,
            longitude: dropoff.longitude,
            address: dropoff.label,
            provider: dropoff.provider,
            osm_type: dropoff.osm_type,
            osm_id: dropoff.osm_id
          },
          pickup_source: pickup.source,
          dropoff_source: dropoff.source,
          pickup_geocode: pickup.source === "search" ? pickup.geocode : undefined,
          dropoff_geocode: dropoff.source === "search" ? dropoff.geocode : undefined,
          service_type: serviceType,
          vehicle_class: selectedQuote.vehicle_class,
          passenger_count: passengerCount,
          booking_mode: schedule === "later" ? "scheduled" : "instant",
          pickup_time: schedule === "later" ? scheduledAt : undefined,
          payment_method: paymentMethod,
          currency: selectedQuote.currency,
          fare_quote_token: selectedQuote.quote_token,
          confirmed_fare_amount: String(selectedQuote.fare_total)
        }
      });
      // A 200 that carries success:false is a refusal, not a ride. Treating it
      // as "no reference returned" hid the server's own reason (KYC, profile)
      // behind a generic error while the rider waited for a match.
      if (response.success === false) {
        throw new MobileAuthError(
          response.message ?? "AFCON360 refused this ride request.",
          response.code ?? "ride_request_refused"
        );
      }
      const reference = response.booking_reference ??
        response.data?.request_id ??
        response.data?.booking_reference;
      if (!reference) {
        throw new Error("The ride was accepted but no tracking reference was returned. Reopen Activity before trying again.");
      }
      router.replace({
        pathname: "/(service)/ride-status/[reference]",
        params: {
          reference,
          kind: usesRequestFirstFlow ? "request" : "booking"
        }
      } as never);
    } catch (error) {
      // The commitment gate answers with a machine-readable refusal. Keep the
      // server's sentence, but mark it so the rider is told what will unblock
      // them instead of watching a match that has already been decided.
      const code = error instanceof MobileAuthError ? error.code : null;
      if (code === "kyc_upgrade_required" || code === "profile_completion_required") {
        setVerificationRequired(true);
        setRequestError(
          friendlyError(error, "AFCON360 needs more account verification before this ride can be requested.")
        );
        return;
      }
      if (code === "offline_read_only") {
        // A cached identity cannot book. Say so, instead of letting the
        // rider retry a request the client already knows will be refused.
        setRequestError(
          "You are working from saved offline information, so this ride was not sent. Reconnect to AFCON360 and try again."
        );
        return;
      }
      setRequestError(friendlyError(
        error,
        "AFCON360 could not create the ride booking. Your Wallet has not been charged."
      ));
    } finally {
      setSubmitting(false);
    }
  }, [
    pickup, dropoff, selectedQuote, paymentMethod, submitting, schedule,
    scheduledAt, idempotencyKey, serviceType, router, passengerCount
  ]);

  // The stages are internal state, not routes, so the hardware back key has no
  // navigator entry to pop. Left alone it closes the Activity and throws away a
  // trip the rider has already typed in, so back walks the stages backwards
  // instead. While a request is in flight the key is swallowed rather than
  // silently abandoning a booking that may already exist on the server.
  useEffect(() => {
    if (stage === "where") return;
    const subscription = BackHandler.addEventListener("hardwareBackPress", () => {
      if (stage === "match") {
        if (!submitting) setStage("choose");
        return true;
      }
      setStage(stage === "confirm" ? "choose" : "where");
      return true;
    });
    return () => subscription.remove();
  }, [stage, submitting]);

  // The picker is a full screen, not a scrolling article: search on top, the
  // map filling whatever is left, and the sticky CTA below the fold-line-free
  // sheet. Uber / Go Dudu / SafeBoda make booking reachable in two taps; the
  // stacked-cards version hid the map and the CTA behind a scroll.
  if (stage === "where") {
    return (
      <SafeAreaView style={styles.whereSafe} edges={["top", "left", "right"]}>
      <RideWhere
        pickup={pickup}
        dropoff={dropoff}
        pickupText={pickupText}
        dropoffText={dropoffText}
        serviceType={serviceType}
        vip={vip}
        schedule={schedule}
        scheduledAt={scheduledAt}
        passengerCount={passengerCount}
        destinationSuggestions={destinationSuggestions}
        locationBusy={locationBusy}
        locationMessage={locationMessage}
        reverseAttribution={reverseAttribution}
        onPickupTextChange={value => { setPickupText(value); setPickup(null); resetCommitment(); }}
        onDropoffTextChange={value => { setDropoffText(value); setDropoff(null); resetCommitment(); }}
        onPickupSelect={place => setResolvedPlace("pickup", place)}
        onDropoffSelect={place => setResolvedPlace("dropoff", place)}
        onUseCurrentLocation={useCurrentLocation}
        onSwapLocations={swapLocations}
        onServiceTypeChange={setService}
        onScheduleChange={schedule => { setSchedule(schedule); resetCommitment(); }}
        onScheduledAtChange={value => { setScheduledAt(value); resetCommitment(); }}
        onPassengerCountChange={value => { setPassengerCount(value); resetCommitment(); }}
        onContinue={continueToOptions}
        resetCommitment={resetCommitment}
        onMapMessage={handleMapMessage}
      />
      </SafeAreaView>
    );
  }

  return (
    <AppScreen>
      <PageHeader
        eyebrow="Transport"
        title="Your ride, your game!"
        description="Book match-day shuttles, airport transfers and everyday rides through the same AFCON360 booking process available on the website."
      />

      <ServiceHeroAccent serviceKey="rides" title="Book your ride" subtitle="Pickup, destination, fare & payment" />

      <Progress stage={stage} />


      {stage === "choose" && (
        <RideChoose
          quotes={quotes}
          selectedQuote={selectedQuote}
          pickup={pickup}
          dropoff={dropoff}
          distanceKm={distanceKm}
          durationSeconds={durationSeconds}
          routeGeometry={routeGeometry}
          routeProvider={routeProvider}
          loadingQuotes={loadingQuotes}
          quoteError={quoteError}
          onQuoteSelect={quote => { setSelectedQuote(quote); setPaymentMethods([]); setPaymentMethod(""); setPaymentError(null); setIdempotencyKey(newIdempotencyKey()); }}
          onContinue={continueToConfirm}
          onBack={() => setStage("where")}
        />
      )}

      {stage === "confirm" && (
        <RideConfirm
          pickup={pickup}
          dropoff={dropoff}
          selectedQuote={selectedQuote}
          distanceKm={distanceKm}
          durationSeconds={durationSeconds}
          schedule={schedule}
          scheduledAt={scheduledAt}
          vip={vip}
          serviceType={serviceType}
          paymentMethods={paymentMethods}
          paymentMethod={paymentMethod}
          loadingPayments={loadingPayments}
          paymentError={paymentError}
          onPaymentMethodSelect={setPaymentMethod}
          onConfirm={requestRide}
          onBackToChoose={() => setStage("choose")}
          onBackToWhere={() => setStage("where")}
        />
      )}

      {stage === "match" && (
        <RideMatch
          submitting={submitting}
          requestError={requestError}
          verificationRequired={verificationRequired}
          onRetry={requestRide}
          onChangeRide={() => setStage("choose")}
        />
      )}
    </AppScreen>
  );
}

const styles = StyleSheet.create({
  whereSafe: { flex: 1, backgroundColor: colors.surface.canvas },
  whereProgress: { paddingHorizontal: 12 },
  whereHeader: {
    paddingHorizontal: 18,
    paddingTop: spacing.sm,
    paddingBottom: 2,
  },
  whereEyebrow: {
    color: colors.brand.dark,
    fontSize: 9,
    fontWeight: "900",
    letterSpacing: 1.35,
  },
  whereTitle: {
    color: colors.text.ink,
    fontFamily: "serif",
    fontSize: 20,
    lineHeight: 25,
    fontWeight: "700",
  },
});

export default RideScreen;