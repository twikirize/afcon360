import React, { useCallback, useEffect, useRef, useState } from "react";
import * as Crypto from "expo-crypto";
import * as SecureStore from "expo-secure-store";
import { useLocalSearchParams, useRouter } from "expo-router";
import { ActivityIndicator, Alert, Image, Pressable, Text, TextInput, View } from "react-native";
import { palette as basePalette } from "@afcon360/mobile-ui";
import {
  PamojaActionButton as ActionButton,
  PamojaScreen as AppScreen,
  PamojaPageHeader as PageHeader,
  PamojaPanel as Panel,
  PamojaSectionTitle as SectionTitle,
  PamojaStatusPill as StatusPill,
} from "../../src/components/PamojaScreen";
import { ServiceHeroAccent } from "../../src/components/ServiceHeroAccent";
import {
  NativeEventAccessPass,
  NativeEventAttendeeInput,
  NativeEventDetail,
  NativeEventRegistration,
  NativeEventPaidPurchase,
  NativeEventSummary,
  NativeEventTicketType,
} from "@afcon360/mobile-core";
import { eventClient } from "../../src/services/api";
import { serviceErrorMessage } from "../../src/services/service-errors";
import { MarketplaceInvoiceCheckout } from "../../src/components/wallet/MarketplaceInvoiceCheckout";
import { useAuth } from "../../src/auth/AuthProvider";
import { userOfflineRepository } from "../../src/offline/repositories";

const palette = {
  ...basePalette,
  canvas: "#F5F6F2",
  surface: "#FFFFFF",
  ink: "#122419",
  muted: "#6C766E",
  green: "#0E5B36",
  greenDark: "#093E24",
  greenSoft: "#E8F4EC",
  border: "#E6EAE4",
  warningSoft: "#FFF4D5",
};

async function paidPurchaseRequestStoreKey(
  ownerPublicId: string,
  eventPublicId: string,
  ticket: Pick<NativeEventTicketType, "ticket_token" | "name" | "price" | "currency">
): Promise<string> {
  const digest = await Crypto.digestStringAsync(
    Crypto.CryptoDigestAlgorithm.SHA256,
    JSON.stringify({
      ownerPublicId,
      eventPublicId,
      ticketToken: ticket.ticket_token,
      ticketName: ticket.name,
      price: ticket.price,
      currency: ticket.currency.toUpperCase(),
    })
  );
  return `afcon360.user.events.paid-purchase.${digest}`;
}

async function paidGroupPurchaseRequestStoreKey(
  ownerPublicId: string,
  eventPublicId: string,
  ticket: Pick<NativeEventTicketType, "ticket_token" | "name" | "price" | "currency">,
  attendees: NativeEventAttendeeInput[],
  includeBooker: boolean
): Promise<string> {
  const normalizedAttendees = attendees.map(attendee => ({
    name: attendee.name.trim(),
    email: attendee.email.trim().toLowerCase(),
    phone: attendee.phone?.trim() || "",
    nationality: attendee.nationality?.trim() || "",
    id_type: attendee.id_type ?? "",
    id_number: attendee.id_number?.trim() || "",
  }));
  const digest = await Crypto.digestStringAsync(
    Crypto.CryptoDigestAlgorithm.SHA256,
    JSON.stringify({
      ownerPublicId,
      eventPublicId,
      ticketToken: ticket.ticket_token,
      ticketName: ticket.name,
      price: ticket.price,
      currency: ticket.currency.toUpperCase(),
      includeBooker,
      attendees: normalizedAttendees,
    })
  );
  return `afcon360.user.events.paid-group.${digest}`;
}

function displayDate(start: string | null, end: string | null): string {
  if (!start) return "Date to be announced";
  const startDate = new Date(start + "T00:00:00");
  if (Number.isNaN(startDate.getTime())) return start;
  const from = startDate.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  if (!end || end === start) return from;
  const endDate = new Date(end + "T00:00:00");
  return Number.isNaN(endDate.getTime())
    ? from
    : `${from} – ${endDate.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}`;
}

function ticketPrice(ticket: NativeEventTicketType): string {
  const amount = Number(ticket.price);
  if (Number.isFinite(amount) && amount <= 0) return "Free";
  if (!Number.isFinite(amount)) return `${ticket.price} ${ticket.currency}`;
  return `${amount.toLocaleString(undefined, { maximumFractionDigits: 2 })} ${ticket.currency}`;
}

function registrationPrice(registration: NativeEventRegistration): string {
  const amount = Number(registration.amount);
  return Number.isFinite(amount)
    ? `${amount.toLocaleString(undefined, { maximumFractionDigits: 2 })} ${registration.currency}`
    : `${registration.amount} ${registration.currency}`;
}

export default function Events({ dashboardMode = false }: { dashboardMode?: boolean } = {}) {
  const params = useLocalSearchParams<{ query?: string; registration_reference?: string }>();
  const router = useRouter();
  const { user, isOffline } = useAuth();
  const routeQuery = typeof params.query === "string" ? params.query : "";
  const routeRegistrationReference =
    typeof params.registration_reference === "string" ? params.registration_reference : "";
  const [events, setEvents] = useState<NativeEventSummary[]>([]);
  const [selectedEvent, setSelectedEvent] = useState<NativeEventDetail | null>(null);
  const [registrations, setRegistrations] = useState<NativeEventRegistration[]>([]);
  const [selectedRegistrationDetail, setSelectedRegistrationDetail] = useState<NativeEventRegistration | null>(null);
  const [registrationDetailLoading, setRegistrationDetailLoading] = useState(false);
  const [registrationDetailError, setRegistrationDetailError] = useState<string | null>(null);
  const [ticketHistoryFilter, setTicketHistoryFilter] = useState<"all" | "upcoming" | "past">("all");
  const [registrationsOwner, setRegistrationsOwner] = useState<string | null>(user?.public_id ?? null);
  const [visibleTicket, setVisibleTicket] = useState<string | null>(null);
  const [query, setQuery] = useState(routeQuery);
  const [city, setCity] = useState("");
  const [country, setCountry] = useState("");
  const [category, setCategory] = useState("");
  const [hasMoreEvents, setHasMoreEvents] = useState(false);
  const [loadingMoreEvents, setLoadingMoreEvents] = useState(false);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [registrationsLoading, setRegistrationsLoading] = useState(true);
  const [registrationsError, setRegistrationsError] = useState<string | null>(null);
  const [registrationsLive, setRegistrationsLive] = useState(false);
  const [registrationsOffline, setRegistrationsOffline] = useState(false);
  const [registrationsHasMore, setRegistrationsHasMore] = useState(false);
  const [registrationsLoadingMore, setRegistrationsLoadingMore] = useState(false);
  const [accessPass, setAccessPass] = useState<NativeEventAccessPass | null>(null);
  const [accessPassLoading, setAccessPassLoading] = useState(false);
  const [accessPassError, setAccessPassError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [pendingPaidPurchase, setPendingPaidPurchase] = useState<NativeEventPaidPurchase | null>(null);
  const [pendingPaidTicketName, setPendingPaidTicketName] = useState<string | null>(null);
  const [pendingPaidEventName, setPendingPaidEventName] = useState<string | null>(null);
  const [pendingPaidPurchaseOwner, setPendingPaidPurchaseOwner] = useState<string | null>(null);
  const [pendingPaidPurchaseStorageKey, setPendingPaidPurchaseStorageKey] = useState<string | null>(null);
  const [groupTicket, setGroupTicket] = useState<NativeEventTicketType | null>(null);
  const [groupRegistrationMode, setGroupRegistrationMode] = useState<"group" | "third_party">("group");
  const [groupAttendees, setGroupAttendees] = useState<NativeEventAttendeeInput[]>([]);
  const [groupBookingId, setGroupBookingId] = useState<string | null>(null);
  const groupOwnerRef = useRef<string | null>(user?.public_id ?? null);
  const registrationsRequestId = useRef(0);
  const registrationDetailRequestId = useRef(0);
  const accessPassRequestId = useRef(0);
  const activeOwnerRef = useRef<string | null>(user?.public_id ?? null);
  activeOwnerRef.current = user?.public_id ?? null;

  const loadEvents = useCallback(async (
    search: string,
    destination: string,
    countryFilter: string,
    categoryFilter: string,
    offset = 0
  ) => {
    if (offset === 0) setLoading(true);
    else setLoadingMoreEvents(true);
    setError(null);
    try {
      const result = await eventClient.listEvents({
        query: search.trim() || undefined,
        city: destination.trim() || undefined,
        country: countryFilter.trim() || undefined,
        category: categoryFilter.trim() || undefined,
        limit: 30,
        offset,
      });
      setEvents(current => offset === 0 ? (result.items ?? []) : [
        ...current,
        ...(result.items ?? []).filter(item => !current.some(existing => existing.public_id === item.public_id)),
      ]);
      setHasMoreEvents(Boolean(result.has_more));
    } catch (e) {
      if (offset === 0) setEvents([]);
      setError(serviceErrorMessage(e, "Events"));
    } finally {
      if (offset === 0) setLoading(false);
      else setLoadingMoreEvents(false);
    }
  }, []);

  const loadRegistrations = useCallback(async () => {
    const requestId = ++registrationsRequestId.current;
    accessPassRequestId.current += 1;

    if (!user?.public_id) {
      setRegistrations([]);
      setRegistrationsError(null);
      setRegistrationsLoading(false);
      setRegistrationsLive(false);
      setRegistrationsOffline(false);
      setRegistrationsHasMore(false);
      setRegistrationsOwner(null);
      setAccessPass(null);
      setAccessPassLoading(false);
      setVisibleTicket(null);
      return;
    }

    const isCurrentRequest = () => registrationsRequestId.current === requestId;

    setRegistrationsLoading(true);
    setRegistrationsLoadingMore(false);
    setRegistrationsOwner(user.public_id);
    setRegistrations([]);
    setRegistrationsHasMore(false);
    setRegistrationsLive(false);
    setRegistrationsOffline(false);
    setRegistrationsError(null);
    setAccessPass(null);
    setAccessPassLoading(false);
    setVisibleTicket(null);
    setAccessPassError(null);

    const loadCachedHistory = async () => {
      try {
        const cached = await userOfflineRepository.readEventRegistrations(user.public_id);
        if (!isCurrentRequest()) return false;
        if (cached) {
          setRegistrations(cached.value.items ?? []);
          setRegistrationsHasMore(Boolean(cached.value.has_more));
          setRegistrationsLive(false);
          setRegistrationsOffline(true);
          return true;
        }
      } catch {
        // Cache failure is reported below; it never creates a verified state.
      }
      return false;
    };

    if (isOffline) {
      const found = await loadCachedHistory();
      if (!isCurrentRequest()) return;
      if (!found) {
        setRegistrations([]);
        setRegistrationsError("Reconnect to load your tickets. No saved ticket history is available.");
      }
      setRegistrationsLoading(false);
      return;
    }

    try {
      const result = await userOfflineRepository.refreshEventRegistrations(user.public_id, 30, 0);
      if (!isCurrentRequest()) return;
      setRegistrations(result.items ?? []);
      setRegistrationsHasMore(Boolean(result.has_more));
      setRegistrationsLive(true);
      setRegistrationsOffline(false);
    } catch (e) {
      if (!isCurrentRequest()) return;
      const found = await loadCachedHistory();
      if (!isCurrentRequest()) return;
      if (!found) {
        setRegistrations([]);
        setRegistrationsError(serviceErrorMessage(e, "Events"));
      } else {
        setRegistrationsError("Showing saved ticket history. Reconnect to verify ticket status and access passes.");
      }
    } finally {
      if (isCurrentRequest()) setRegistrationsLoading(false);
    }
  }, [user?.public_id, isOffline]);



  useEffect(() => {
    setQuery(routeQuery);
    void loadEvents(routeQuery, "", "", "", 0);
    void loadRegistrations();
  }, [routeQuery, loadEvents, loadRegistrations]);

  useEffect(() => {
    const currentOwner = user?.public_id ?? null;
    if (groupOwnerRef.current !== currentOwner) {
      groupOwnerRef.current = currentOwner;
      setGroupTicket(null);
      setGroupRegistrationMode("group");
      setGroupAttendees([]);
      setGroupBookingId(null);
      setBusy(false);
      setPendingPaidPurchase(null);
      setPendingPaidTicketName(null);
      setPendingPaidEventName(null);
      setPendingPaidPurchaseOwner(null);
      setPendingPaidPurchaseStorageKey(null);
    }
  }, [user?.public_id]);

  const loadMoreRegistrations = async () => {
    if (!user?.public_id || !registrationsLive || !registrationsHasMore || registrationsLoadingMore || isOffline) return;
    const ownerPublicId = user.public_id;
    const requestId = registrationsRequestId.current;
    const isCurrentRequest = () =>
      requestId === registrationsRequestId.current &&
      activeOwnerRef.current === ownerPublicId;
    setRegistrationsLoadingMore(true);
    setRegistrationsError(null);
    try {
      const offset = registrations.length;
      const result = await eventClient.listRegistrations(30, offset);
      if (!isCurrentRequest()) return;
      setRegistrations(current => [
        ...current,
        ...(result.items ?? []).filter(item => !current.some(existing => existing.registration_reference === item.registration_reference)),
      ]);
      setRegistrationsHasMore(Boolean(result.has_more));
    } catch (e) {
      if (isCurrentRequest()) {
        setRegistrationsError(serviceErrorMessage(e, "Events"));
      }
    } finally {
      if (isCurrentRequest()) setRegistrationsLoadingMore(false);
    }
  };

  const openEvent = async (event: NativeEventSummary) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    setGroupTicket(null);
    setGroupAttendees([]);
    setGroupBookingId(null);
    setPendingPaidPurchase(null);
    setPendingPaidTicketName(null);
    setPendingPaidEventName(null);
    setPendingPaidPurchaseOwner(null);
    setSelectedEvent(null);
    try {
      const detail = await eventClient.getEvent(event.public_id);
      setSelectedEvent(detail);
    } catch (e) {
      setError(serviceErrorMessage(e, "Events"));
    } finally {
      setBusy(false);
    }
  };

  const loadMoreEvents = () => {
    if (!hasMoreEvents || loading || loadingMoreEvents) return;
    void loadEvents(query, city, country, category, events.length);
  };

  const loadRegistrationDetail = useCallback(async (reference: string) => {
    const ownerId = user?.public_id ?? null;
    if (!ownerId) return;
    const requestId = ++registrationDetailRequestId.current;
    setSelectedRegistrationDetail(null);
    setRegistrationDetailError(null);
    setRegistrationDetailLoading(true);
    try {
      const detail = await eventClient.getRegistration(reference);
      if (
        activeOwnerRef.current === ownerId &&
        registrationDetailRequestId.current === requestId
      ) {
        setSelectedRegistrationDetail(detail);
      }
    } catch (cause) {
      if (
        activeOwnerRef.current === ownerId &&
        registrationDetailRequestId.current === requestId
      ) {
        setRegistrationDetailError(serviceErrorMessage(cause, "Events"));
      }
    } finally {
      if (
        activeOwnerRef.current === ownerId &&
        registrationDetailRequestId.current === requestId
      ) {
        setRegistrationDetailLoading(false);
      }
    }
  }, [user?.public_id]);

  useEffect(() => {
    if (!routeRegistrationReference || !user?.public_id) return;
    void loadRegistrationDetail(routeRegistrationReference);
  }, [loadRegistrationDetail, routeRegistrationReference, user?.public_id]);

  useEffect(() => {
    registrationDetailRequestId.current += 1;
    setSelectedRegistrationDetail(null);
    setRegistrationDetailError(null);
    setRegistrationDetailLoading(false);
  }, [user?.public_id]);

  const showAccessPass = async (registrationReference: string) => {
    if (!registrationsLive || isOffline) {
      setAccessPassError("Reconnect to verify this ticket before displaying its entry pass.");
      return;
    }
    if (accessPass?.registration_reference === registrationReference) {
      accessPassRequestId.current += 1;
      setAccessPass(null);
      setAccessPassLoading(false);
      setAccessPassError(null);
      setVisibleTicket(null);
      return;
    }
    const requestId = ++accessPassRequestId.current;
    const parentRequestId = registrationsRequestId.current;
    setAccessPass(null);
    setVisibleTicket(registrationReference);
    setAccessPassError(null);
    setAccessPassLoading(true);
    try {
      const result = await eventClient.getAccessPass(registrationReference);
      if (
        requestId === accessPassRequestId.current &&
        parentRequestId === registrationsRequestId.current
      ) {
        setAccessPass(result);
      }
    } catch (e) {
      if (
        requestId === accessPassRequestId.current &&
        parentRequestId === registrationsRequestId.current
      ) {
        setVisibleTicket(null);
        setAccessPassError(serviceErrorMessage(e, "ticket access pass"));
      }
    } finally {
      if (requestId === accessPassRequestId.current) setAccessPassLoading(false);
    }
  };

  const cancelFreeRegistration = (ticket: NativeEventRegistration) => {
    if (!registrationsLive || !ticket.can_cancel) return;
    Alert.alert(
      "Cancel free ticket?",
      "This will cancel the registration and release its ticket. No payment or refund is involved.",
      [
        { text: "Keep ticket", style: "cancel" },
        {
          text: "Cancel ticket",
          style: "destructive",
          onPress: () => {
            void (async () => {
              const ownerPublicId = user?.public_id ?? null;
              if (!ownerPublicId) return;
              setBusy(true);
              setError(null);
              setNotice(null);
              try {
                const result = await eventClient.cancelRegistration(ticket.registration_reference);
                if (activeOwnerRef.current !== ownerPublicId) return;
                setNotice(result.message);
                setAccessPass(null);
                setVisibleTicket(null);
                setBusy(false);
                await loadRegistrations();
              } catch (e) {
                if (activeOwnerRef.current === ownerPublicId) {
                  await loadRegistrations();
                  setError(serviceErrorMessage(e, "ticket cancellation"));
                }
              } finally {
                if (activeOwnerRef.current === ownerPublicId) setBusy(false);
              }
            })();
          },
        },
      ]
    );
  };

  const beginGroupRegistration = (ticket: NativeEventTicketType) => {
    if (!user?.public_id) {
      router.push("/login" as never);
      return;
    }
    groupOwnerRef.current = user.public_id;
    setError(null);
    setGroupRegistrationMode("group");
    setGroupTicket(ticket);
    setGroupAttendees([{ name: "", email: "", phone: "", nationality: "" }]);
    setGroupBookingId(Crypto.randomUUID());
  };

  const beginThirdPartyRegistration = (ticket: NativeEventTicketType) => {
    if (!user?.public_id) {
      router.push("/login" as never);
      return;
    }
    groupOwnerRef.current = user.public_id;
    setError(null);
    setGroupRegistrationMode("third_party");
    setGroupTicket(ticket);
    setGroupAttendees([{ name: "", email: "", phone: "", nationality: "" }]);
    setGroupBookingId(Crypto.randomUUID());
  };

  const updateGroupAttendee = (
    index: number,
    field: keyof NativeEventAttendeeInput,
    value: string
  ) => {
    setGroupAttendees(current => current.map((attendee, currentIndex) => {
      if (currentIndex !== index) return attendee;
      switch (field) {
        case "name": return { ...attendee, name: value };
        case "email": return { ...attendee, email: value };
        case "phone": return { ...attendee, phone: value };
        case "nationality": return { ...attendee, nationality: value };
        case "id_type":
          return {
            ...attendee,
            id_type: value === "passport" || value === "national_id" || value === "drivers_license"
              ? value
              : undefined,
          };
        case "id_number": return { ...attendee, id_number: value };
        default: return attendee;
      }
    }));
  };

  const submitGroupRegistration = async () => {
    if (!user?.public_id) {
      router.push("/login" as never);
      return;
    }
    const ownerPublicId = user.public_id;
    if (groupOwnerRef.current !== ownerPublicId) {
      setGroupTicket(null);
      setGroupAttendees([]);
      setGroupBookingId(null);
      setError("Your account changed. Start a new registration.");
      return;
    }
    if (!selectedEvent || !groupTicket || !groupBookingId) return;
    const attendees = groupAttendees.map(attendee => ({
      name: attendee.name.trim(),
      email: attendee.email.trim().toLowerCase(),
      phone: attendee.phone?.trim() || "",
      nationality: attendee.nationality?.trim() || "",
      id_type: attendee.id_type,
      id_number: attendee.id_number?.trim() || "",
    }));
    const isThirdPartyOnly = groupRegistrationMode === "third_party";
    if (
      attendees.length < 1 ||
      attendees.length > 24 ||
      (isThirdPartyOnly && attendees.length !== 1) ||
      attendees.some(attendee => !attendee.name || !attendee.email)
    ) {
      setError(
        isThirdPartyOnly
          ? "Enter the guest's name and email address."
          : "Enter a name and email address for every additional attendee. A group can contain up to 24 guests plus you."
      );
      return;
    }
    const emails = attendees.map(attendee => attendee.email);
    if (new Set(emails).size !== emails.length) {
      setError("Each additional attendee must use a different email address.");
      return;
    }

    setBusy(true);
    setError(null);
    setNotice(null);
    let paidPurchaseStorageKey: string | null = null;
    try {
      if (Number(groupTicket.price) > 0) {
        const storageKey = await paidGroupPurchaseRequestStoreKey(
          ownerPublicId,
          selectedEvent.public_id,
          groupTicket,
          attendees,
          !isThirdPartyOnly
        );
        paidPurchaseStorageKey = storageKey;
        const savedRequestKey = await SecureStore.getItemAsync(storageKey);
        const requestKey = savedRequestKey || Crypto.randomUUID();
        if (!savedRequestKey) {
          await SecureStore.setItemAsync(storageKey, requestKey);
        }
        if (activeOwnerRef.current !== ownerPublicId) return;
        const purchase = await eventClient.createPaidTicketPurchase(
          selectedEvent.public_id,
          groupTicket.ticket_token,
          requestKey,
          {
            attendees,
            includeBooker: !isThirdPartyOnly,
          }
        );
        if (activeOwnerRef.current !== ownerPublicId) return;
        setPendingPaidPurchase(purchase);
        setPendingPaidTicketName(groupTicket.name);
        setPendingPaidEventName(selectedEvent.name);
        setPendingPaidPurchaseOwner(ownerPublicId);
        setPendingPaidPurchaseStorageKey(storageKey);
        setGroupTicket(null);
        setGroupRegistrationMode("group");
        setGroupAttendees([]);
        setGroupBookingId(null);
        return;
      }

      const result = await eventClient.registerFreeTicket(
        selectedEvent.public_id,
        groupTicket.ticket_token,
        {
          attendees,
          groupBookingId,
          includeBooker: isThirdPartyOnly ? false : undefined,
        }
      );
      if (activeOwnerRef.current !== ownerPublicId) return;
      const registrations = "registrations" in result ? result.registrations : [result];
      if (!registrations.length) {
        throw new Error("AFCON360 could not verify the group ticket registrations.");
      }
      const bookerIncluded = "registrations" in result ? result.booker_registered : true;
      const guestCount = bookerIncluded ? Math.max(0, registrations.length - 1) : registrations.length;
      if (isThirdPartyOnly) {
        setNotice(`The ticket for ${attendees[0].name} is confirmed. You are not registered for this event.`);
      } else {
        setNotice(bookerIncluded
          ? `Your ticket and ${guestCount} guest ticket${guestCount === 1 ? "" : "s"} are confirmed.`
          : `${guestCount} additional guest ticket${guestCount === 1 ? "" : "s"} are confirmed. Your existing ticket is unchanged.`
        );
      }
      setGroupTicket(null);
      setGroupRegistrationMode("group");
      setGroupAttendees([]);
      setGroupBookingId(null);
      await loadRegistrations();
    } catch (e) {
      const errorCode = e && typeof e === "object" && "code" in e
        ? String((e as { code?: unknown }).code ?? "")
        : "";
      if (errorCode === "purchase_closed" && paidPurchaseStorageKey) {
        try {
          await SecureStore.deleteItemAsync(paidPurchaseStorageKey);
        } catch {
          // Keep the existing key rather than risk creating duplicate
          // invoices when secure storage cannot rotate the closed request.
        }
      }
      if (activeOwnerRef.current === ownerPublicId) {
        setError(serviceErrorMessage(e, "group registration"));
      }
      // Keep the group reference and entered guests after an ordinary network
      // failure so a retry reuses the exact same free-registration intent.
    } finally {
      if (activeOwnerRef.current === ownerPublicId) setBusy(false);
    }
  };

  const register = async (ticket: NativeEventTicketType) => {
    if (!selectedEvent) return;
    if (!user?.public_id) { router.push("/login" as never); return; }
    if (!ticket.is_available_now || selectedEvent.registration.state !== "open") {
      setError("This ticket is not currently available for registration. Refresh the event details and try again.");
      return;
    }
    if (Number(ticket.price) > 0) {
      const ownerPublicId = user.public_id;
      setBusy(true);
      setError(null);
      setNotice(null);
      let paidPurchaseStorageKey: string | null = null;
      try {
        const storageKey = await paidPurchaseRequestStoreKey(
          ownerPublicId,
          selectedEvent.public_id,
          ticket
        );
        paidPurchaseStorageKey = storageKey;
        const savedKey = await SecureStore.getItemAsync(storageKey);
        const requestKey = savedKey || Crypto.randomUUID();
        if (!savedKey) await SecureStore.setItemAsync(storageKey, requestKey);
        const purchase = await eventClient.createPaidTicketPurchase(
          selectedEvent.public_id,
          ticket.ticket_token,
          requestKey,
          { includeBooker: true }
        );
        if (activeOwnerRef.current !== ownerPublicId) return;
        setPendingPaidPurchase(purchase);
        setPendingPaidTicketName(ticket.name);
        setPendingPaidEventName(selectedEvent.name);
        setPendingPaidPurchaseOwner(ownerPublicId);
        setPendingPaidPurchaseStorageKey(storageKey);
      } catch (e) {
        const errorCode = e && typeof e === "object" && "code" in e
          ? String((e as { code?: unknown }).code ?? "")
          : "";
        if (errorCode === "purchase_closed" && paidPurchaseStorageKey) {
          try {
            await SecureStore.deleteItemAsync(paidPurchaseStorageKey);
          } catch {
            // Retain the previous key if secure storage cannot safely rotate it.
          }
        }
        if (activeOwnerRef.current === ownerPublicId) {
          setError(serviceErrorMessage(e, "Wallet invoice creation"));
        }
      } finally {
        if (activeOwnerRef.current === ownerPublicId) setBusy(false);
      }
      return;
    }

    const ownerPublicId = user.public_id;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await eventClient.registerFreeTicket(
        selectedEvent.public_id,
        ticket.ticket_token
      );
      if (activeOwnerRef.current !== ownerPublicId) return;
      if ("registrations" in result) {
        setNotice(`Your group registration is confirmed. ${result.registrations.length} tickets are registered.`);
      } else {
        setNotice(`Your free ticket is confirmed. Reference: ${result.registration_reference}.`);
      }
      // Do not create a local "confirmed" ticket snapshot. Refresh from the
      // owner-scoped server record so cancellation eligibility and access-pass
      // readiness are based on the authoritative registration response.
      await loadRegistrations();
    } catch (e) {
      if (activeOwnerRef.current === ownerPublicId) {
        // A network timeout may follow a successful server-side registration.
        // Re-read history before presenting the error so the attendee is not
        // asked to repeat a registration that already exists.
        await loadRegistrations();
        setError(serviceErrorMessage(e, "Events"));
      }
    } finally {
      if (activeOwnerRef.current === ownerPublicId) setBusy(false);
    }
  };

  const resumeWalletPurchase = async (ticket: NativeEventRegistration) => {
    if (!ticket.purchase_reference || !user?.public_id || isOffline || !registrationsLive) return;
    const ownerPublicId = user.public_id;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const purchase = await eventClient.getPaidTicketPurchase(ticket.purchase_reference);
      if (activeOwnerRef.current !== ownerPublicId) return;
      setPendingPaidPurchase(purchase);
      setPendingPaidTicketName(ticket.ticket_type);
      setPendingPaidEventName(ticket.event.name ?? "Event");
      setPendingPaidPurchaseOwner(ownerPublicId);
      // A purchase resumed from history already has an Events invoice
      // reference. Its original create-request key is not needed to pay or
      // confirm it again.
      setPendingPaidPurchaseStorageKey(null);
    } catch (e) {
      if (activeOwnerRef.current === ownerPublicId) {
        setError(serviceErrorMessage(e, "Wallet invoice recovery"));
      }
    } finally {
      if (activeOwnerRef.current === ownerPublicId) setBusy(false);
    }
  };

  const groupStateOwnedByCurrentUser =
    Boolean(user?.public_id) && groupOwnerRef.current === user?.public_id;
  const ticketHistoryMatchesAccount = Boolean(user?.public_id) && registrationsOwner === user?.public_id;
  const ticketHistoryItems = registrations.filter(ticket => {
    if (ticketHistoryFilter === "all") return true;
    if (ticketHistoryFilter === "upcoming") {
      return ticket.event_phase === "upcoming" || ticket.event_phase === "in_progress";
    }
    return ticket.event_phase === "past";
  });

  const ticketHistoryPanel = user ? (
    <Panel>
      <SectionTitle>Your tickets</SectionTitle>
      {registrationDetailLoading ? <ActivityIndicator color={palette.green} /> : null}
      {registrationDetailError ? (
        <View style={{ gap: 6 }}>
          <Text style={{ color: "#9A342D", lineHeight: 20 }}>{registrationDetailError}</Text>
          <ActionButton
            label="Retry selected ticket"
            disabled={registrationDetailLoading}
            onPress={() => routeRegistrationReference && void loadRegistrationDetail(routeRegistrationReference)}
          />
        </View>
      ) : null}
      {selectedRegistrationDetail ? (
        <View style={{ borderWidth: 1, borderColor: palette.border, borderRadius: 12, padding: 12, gap: 6 }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
            <Text style={{ color: palette.ink, fontWeight: "900" }}>Selected ticket</Text>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="Close selected ticket details"
              onPress={() => setSelectedRegistrationDetail(null)}
            >
              <Text style={{ color: palette.green, fontWeight: "800" }}>Close</Text>
            </Pressable>
          </View>
          <Text style={{ color: palette.ink, fontWeight: "800" }}>
            {selectedRegistrationDetail.event.name || "Event ticket"}
          </Text>
          <Text style={{ color: palette.muted }}>
            {selectedRegistrationDetail.registration_reference} · {selectedRegistrationDetail.ticket_type}
          </Text>
          <Text style={{ color: palette.muted }}>Attendee: {selectedRegistrationDetail.attendee_name}</Text>
          <Text style={{ color: palette.muted }}>
            {selectedRegistrationDetail.event.city}, {selectedRegistrationDetail.event.country}
          </Text>
          <Text style={{ color: palette.muted }}>
            {displayDate(selectedRegistrationDetail.event.start_date, selectedRegistrationDetail.event.end_date)}
          </Text>
          <Text style={{ color: palette.ink, fontWeight: "800" }}>
            {registrationPrice(selectedRegistrationDetail)}
          </Text>
          <View style={{ flexDirection: "row", gap: 8, flexWrap: "wrap" }}>
            <StatusPill tone={selectedRegistrationDetail.status === "confirmed" ? "green" : "gold"}>
              {selectedRegistrationDetail.status}
            </StatusPill>
            <StatusPill tone={selectedRegistrationDetail.payment_status === "free" || selectedRegistrationDetail.payment_status === "paid" ? "green" : "gold"}>
              {selectedRegistrationDetail.payment_status}
            </StatusPill>
          </View>
        </View>
      ) : null}
      {registrationsOffline ? (
        <Text style={{ color: palette.muted, lineHeight: 20 }}>
          Saved ticket history · not live-verified. QR access and cancellation are disabled until you reconnect.
        </Text>
      ) : null}
      <View style={{ flexDirection: "row", gap: 8, flexWrap: "wrap" }}>
        {(["all", "upcoming", "past"] as const).map(filter => (
          <Pressable
            key={filter}
            accessibilityRole="button"
            accessibilityState={{ selected: ticketHistoryFilter === filter }}
            onPress={() => setTicketHistoryFilter(filter)}
            style={{
              borderWidth: 1,
              borderColor: ticketHistoryFilter === filter ? palette.green : palette.border,
              backgroundColor: ticketHistoryFilter === filter ? palette.greenSoft : palette.surface,
              borderRadius: 999,
              paddingHorizontal: 12,
              paddingVertical: 7,
            }}
          >
            <Text style={{ color: ticketHistoryFilter === filter ? palette.greenDark : palette.muted, fontWeight: "800", fontSize: 12 }}>
              {filter === "all" ? "All tickets" : filter === "upcoming" ? "Upcoming" : "Past"}
            </Text>
          </Pressable>
        ))}
      </View>
      {registrationsError ? <Text style={{ color: "#9A342D", lineHeight: 20 }}>{registrationsError}</Text> : null}
      {registrationsLoading || !ticketHistoryMatchesAccount ? <ActivityIndicator color={palette.green} /> : null}
      {!registrationsLoading && ticketHistoryMatchesAccount && ticketHistoryItems.length ? ticketHistoryItems.map((ticket) => (
        <View key={ticket.registration_reference} style={{ borderTopWidth: 1, borderTopColor: palette.border, paddingTop: 10, gap: 6 }}>
          {ticket.event.image_url ? (
            <Image source={{ uri: ticket.event.image_url }} style={{ width: "100%", height: 112, borderRadius: 12 }} resizeMode="cover" />
          ) : null}
          <Text style={{ color: palette.ink, fontWeight: "900" }}>{ticket.event.name || "Event ticket"}</Text>
          <Text style={{ color: palette.muted }}>{ticket.ticket_type} · {ticket.registration_reference}</Text>
          <Text style={{ color: palette.muted }}>{ticket.event.city}, {ticket.event.country}</Text>
          {ticket.event.start_date ? (
            <Text style={{ color: palette.muted }}>
              {displayDate(ticket.event.start_date, ticket.event.end_date)}
              {ticket.event.timezone_name ? ` · ${ticket.event.timezone_name}` : ""}
            </Text>
          ) : null}
          <Text style={{ color: palette.ink, fontWeight: "700" }}>{registrationPrice(ticket)}</Text>
          {ticket.status === "pending_payment" && ticket.payment_status === "pending" && ticket.purchase_reference ? (
            <ActionButton
              label={busy ? "Loading Wallet invoice…" : "Continue Wallet payment"}
              disabled={busy || !registrationsLive || isOffline}
              onPress={() => void resumeWalletPurchase(ticket)}
            />
          ) : null}
          <View style={{ flexDirection: "row", gap: 8, flexWrap: "wrap" }}>
            <StatusPill tone={ticket.status === "confirmed" ? "green" : "gold"}>{ticket.status}</StatusPill>
            <StatusPill tone={ticket.payment_status === "free" || ticket.payment_status === "paid" ? "green" : "gold"}>{ticket.payment_status}</StatusPill>
            <StatusPill tone={ticket.event_phase === "upcoming" || ticket.event_phase === "in_progress" ? "green" : "gold"}>
              {String(ticket.event_phase ?? "unknown").replace(/_/g, " ")}
            </StatusPill>
          </View>
          {ticket.status === "confirmed" && (ticket.payment_status === "free" || ticket.payment_status === "paid") ? (
            <ActionButton
              label={
                accessPassLoading && visibleTicket === ticket.registration_reference
                  ? "Verifying ticket…"
                  : accessPass?.registration_reference === ticket.registration_reference
                    ? "Hide entry QR"
                    : "Show secure entry QR"
              }
              disabled={!registrationsLive || accessPassLoading || isOffline}
              onPress={() => void showAccessPass(ticket.registration_reference)}
            />
          ) : null}
          {accessPassError && visibleTicket === ticket.registration_reference ? (
            <Text style={{ color: "#9A342D", lineHeight: 20 }}>{accessPassError}</Text>
          ) : null}
          {accessPass?.registration_reference === ticket.registration_reference ? (
            <View style={{ alignItems: "center", gap: 8, padding: 12 }}>
              <Image source={{ uri: accessPass.qr_code }} style={{ width: 220, height: 220 }} resizeMode="contain" />
              <Text style={{ color: palette.ink, fontWeight: "900" }}>{accessPass.ticket_number}</Text>
              <Text style={{ color: palette.muted, fontSize: 12 }}>
                Verified entry pass · {accessPass.event_name}
                {accessPass.timezone_name ? ` · ${accessPass.timezone_name}` : ""}
              </Text>
            </View>
          ) : null}
          {ticket.can_cancel && registrationsLive ? (
            <ActionButton
              label="Cancel free ticket"
              disabled={busy || accessPassLoading}
              onPress={() => cancelFreeRegistration(ticket)}
            />
          ) : null}
          {!ticket.can_cancel && ticket.cancellation_message ? (
            <Text style={{ color: palette.muted, fontSize: 12 }}>{ticket.cancellation_message}</Text>
          ) : null}
        </View>
      )) : registrationsError || registrationsLoading || !ticketHistoryMatchesAccount ? null : (
        <Text style={{ color: palette.muted }}>
          {registrations.length
            ? ticketHistoryFilter === "upcoming" ? "You have no upcoming event tickets."
              : ticketHistoryFilter === "past" ? "You have no past event tickets."
                : "No event registrations yet."
            : "Your confirmed event tickets will appear here."}
        </Text>
      )}
      <ActionButton
        label={registrationsLoading ? "Refreshing tickets…" : "Refresh tickets"}
        disabled={registrationsLoading || isOffline}
        onPress={() => void loadRegistrations()}
      />
      {!registrationsLoading && registrationsHasMore ? (
        <ActionButton
          label={registrationsLoadingMore ? "Loading more tickets…" : "Load more tickets"}
          disabled={registrationsLoadingMore || isOffline || !registrationsLive}
          onPress={() => void loadMoreRegistrations()}
        />
      ) : null}
    </Panel>
  ) : null;

  return (
    <AppScreen>
      <PageHeader
        eyebrow={dashboardMode ? "My events and tickets" : "Events and tickets"}
        title={dashboardMode ? "Your event dashboard." : "Be there for the moments."}
        description={dashboardMode
          ? "Review your registrations and QR tickets, then browse upcoming events."
          : "Discover published events, check ticket availability and register for tickets in AFCON360."}
      />

      <ServiceHeroAccent
        serviceKey="events"
        title={dashboardMode ? "Your tickets and events" : "Discover events"}
        subtitle={dashboardMode ? "Your registrations, QR tickets and event discovery" : "Search, register, get QR tickets"}
      />

      {dashboardMode ? ticketHistoryPanel : null}

      {error ? <Panel><Text style={{ color: "#9A342D", lineHeight: 20 }}>{error}</Text></Panel> : null}
      {notice ? <Panel><Text style={{ color: palette.green, lineHeight: 20, fontWeight: "800" }}>{notice}</Text></Panel> : null}
      {accessPassError && visibleTicket === null ? (
        <Panel><Text style={{ color: "#9A342D", lineHeight: 20 }}>{accessPassError}</Text></Panel>
      ) : null}

      <Panel>
        <SectionTitle>Find events</SectionTitle>
        <View style={{ gap: 6 }}>
          <Text style={{ color: palette.ink, fontWeight: "700", fontSize: 13 }}>Event or activity</Text>
          <TextInput
            value={query}
            onChangeText={setQuery}
            placeholder="Search football, fan zone, concert…"
            placeholderTextColor="#87938C"
            autoCapitalize="none"
            style={{ backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: palette.border, borderRadius: 13, padding: 12, color: palette.ink }}
          />
        </View>
        <View style={{ gap: 6 }}>
          <Text style={{ color: palette.ink, fontWeight: "700", fontSize: 13 }}>City (optional)</Text>
          <TextInput
            value={city}
            onChangeText={setCity}
            placeholder="Kampala, Nairobi, Dar es Salaam…"
            placeholderTextColor="#87938C"
            autoCapitalize="words"
            style={{ backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: palette.border, borderRadius: 10, padding: 12, color: palette.ink }}
          />
        </View>
        <View style={{ gap: 6 }}>
          <Text style={{ color: palette.ink, fontWeight: "700", fontSize: 13 }}>Country (optional)</Text>
          <TextInput
            value={country}
            onChangeText={setCountry}
            placeholder="Uganda, Kenya, Tanzania…"
            placeholderTextColor="#87938C"
            autoCapitalize="words"
            style={{ backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: palette.border, borderRadius: 10, padding: 12, color: palette.ink }}
          />
        </View>
        <View style={{ gap: 6 }}>
          <Text style={{ color: palette.ink, fontWeight: "700", fontSize: 13 }}>Category (optional)</Text>
          <TextInput
            value={category}
            onChangeText={setCategory}
            placeholder="Sports, music, culture…"
            placeholderTextColor="#87938C"
            autoCapitalize="words"
            style={{ backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: palette.border, borderRadius: 10, padding: 12, color: palette.ink }}
          />
        </View>
        <ActionButton
          label={loading ? "Searching events…" : "Search events"}
          disabled={loading || busy}
          onPress={() => void loadEvents(query, city, country, category, 0)}
        />
        {loading ? (
          <ActivityIndicator color={palette.green} />
        ) : events.length ? (
          events.map((event) => (
            <Pressable
              key={event.public_id}
              onPress={() => void openEvent(event)}
              disabled={busy}
              style={{ borderWidth: 1, borderColor: palette.border, borderRadius: 18, padding: 16, gap: 7, backgroundColor: palette.surface }}
            >
              {event.image_url ? (
                <Image source={{ uri: event.image_url }} style={{ width: "100%", height: 132, borderRadius: 12 }} resizeMode="cover" />
              ) : null}
              <Text style={{ color: palette.ink, fontSize: 16, fontWeight: "900" }}>{event.name}</Text>
              <Text style={{ color: palette.muted }}>{event.city}, {event.country}</Text>
              <Text style={{ color: palette.muted }}>
                {displayDate(event.start_date, event.end_date)}
                {event.timezone_name ? ` · ${event.timezone_name}` : ""}
              </Text>
              <Text style={{ color: palette.ink, fontWeight: "700" }}>{event.category}</Text>
            </Pressable>
          ))
        ) : error ? null : (
          <Text style={{ color: palette.muted }}>No published events matched that search.</Text>
        )}
        {hasMoreEvents ? (
          <ActionButton
            label={loadingMoreEvents ? "Loading more events…" : "Load more events"}
            disabled={loading || loadingMoreEvents || busy}
            onPress={loadMoreEvents}
          />
        ) : null}
      </Panel>

      {selectedEvent ? (
        <Panel>
          <SectionTitle>{selectedEvent.name}</SectionTitle>
          {selectedEvent.image_url ? (
            <Image source={{ uri: selectedEvent.image_url }} style={{ width: "100%", height: 180, borderRadius: 14 }} resizeMode="cover" />
          ) : null}
          <Text style={{ color: palette.muted, lineHeight: 20 }}>{selectedEvent.description}</Text>
          <Text style={{ color: palette.ink, fontWeight: "700" }}>{selectedEvent.venue ? `${selectedEvent.venue} · ` : ""}{selectedEvent.city}, {selectedEvent.country}</Text>
          <Text style={{ color: palette.muted }}>
            {displayDate(selectedEvent.start_date, selectedEvent.end_date)}
            {selectedEvent.timezone_name ? ` · ${selectedEvent.timezone_name}` : ""}
          </Text>
          <StatusPill tone={selectedEvent.registration.state === "open" ? "green" : "gold"}>
            {selectedEvent.registration.state}
          </StatusPill>
          <Text style={{ color: palette.muted, lineHeight: 20 }}>{selectedEvent.registration.message}</Text>
          <SectionTitle>Ticket types</SectionTitle>
          {selectedEvent.ticket_availability.length ? selectedEvent.ticket_availability.map((ticket) => {
            const isFree = Number(ticket.price) <= 0;
            const canRegister = isFree && ticket.is_available_now && selectedEvent.registration.state === "open";
            return (
              <View key={ticket.ticket_token} style={{ borderTopWidth: 1, borderTopColor: palette.border, paddingTop: 12, gap: 8 }}>
                <Text style={{ color: palette.ink, fontWeight: "900" }}>{ticket.name}</Text>
                {ticket.description ? <Text style={{ color: palette.muted }}>{ticket.description}</Text> : null}
                <Text style={{ color: palette.ink, fontWeight: "800" }}>{ticketPrice(ticket)}</Text>
                {ticket.capacity_limited ? <Text style={{ color: palette.muted }}>{ticket.remaining ?? 0} remaining</Text> : null}
                <StatusPill tone={ticket.is_available_now ? "green" : "gold"}>
                  {ticket.is_available_now ? "Available now" : "Not currently available"}
                </StatusPill>
                {canRegister ? (
                  <>
                    <ActionButton label={busy ? "Registering…" : "Register for free"} disabled={busy || Boolean(groupTicket)} onPress={() => void register(ticket)} />
                    <ActionButton label="Register someone else" disabled={busy || Boolean(groupTicket)} onPress={() => void beginThirdPartyRegistration(ticket)} />
                    <ActionButton label="Register a group" disabled={busy || Boolean(groupTicket)} onPress={() => void beginGroupRegistration(ticket)} />
                  </>
                ) : !isFree && ticket.is_available_now && selectedEvent.registration.state === "open" ? (
                  <ActionButton
                    label={busy ? "Creating Wallet invoice…" : "Continue with Wallet"}
                    disabled={busy}
                    onPress={() => void register(ticket)}
                  />
                ) : !isFree ? (
                  <Text style={{ color: palette.muted, lineHeight: 18 }}>
                    Ticket sales are not currently available.
                  </Text>
                ) : null}
              </View>
            );
          }) : (
            <Text style={{ color: palette.muted }}>No ticket types are currently published for this event.</Text>
          )}
        </Panel>
      ) : null}

      {groupTicket && selectedEvent && groupStateOwnedByCurrentUser ? (
        <Panel>
          <SectionTitle>{groupRegistrationMode === "third_party" ? "Register someone else" : "Register a group"}</SectionTitle>
          <Text style={{ color: palette.muted, lineHeight: 20 }}>
            {groupRegistrationMode === "third_party"
              ? "Register one attendee without creating a ticket for yourself. The ticket will be linked to this booking and appear in your ticket history."
              : "Your ticket is included automatically unless you already have one. If you are already registered, Wallet will invoice only the additional guests in one payment. Add up to 24 guests; each needs a name and email address. Paid tickets are issued only after Wallet confirms full payment."}
          </Text>
          <Text style={{ color: palette.ink, fontWeight: "800" }}>{groupTicket.name} · {selectedEvent.name}</Text>
          {groupAttendees.map((attendee, index) => (
            <View key={`group-attendee-${index}`} style={{ borderTopWidth: 1, borderTopColor: palette.border, paddingTop: 12, gap: 7 }}>
              <Text style={{ color: palette.ink, fontWeight: "900" }}>
                {groupRegistrationMode === "third_party" ? "Attendee details" : `Additional attendee ${index + 1}`}
              </Text>
              <TextInput
                value={attendee.name}
                onChangeText={value => updateGroupAttendee(index, "name", value)}
                placeholder="Full name"
                placeholderTextColor="#87938C"
                autoCapitalize="words"
                style={{ backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: palette.border, borderRadius: 10, padding: 12, color: palette.ink }}
              />
              <TextInput
                value={attendee.email}
                onChangeText={value => updateGroupAttendee(index, "email", value)}
                placeholder="Email address"
                placeholderTextColor="#87938C"
                keyboardType="email-address"
                autoCapitalize="none"
                autoCorrect={false}
                style={{ backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: palette.border, borderRadius: 10, padding: 12, color: palette.ink }}
              />
              <TextInput
                value={attendee.phone ?? ""}
                onChangeText={value => updateGroupAttendee(index, "phone", value)}
                placeholder="Phone (optional)"
                placeholderTextColor="#87938C"
                keyboardType="phone-pad"
                style={{ backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: palette.border, borderRadius: 10, padding: 12, color: palette.ink }}
              />
              <TextInput
                value={attendee.nationality ?? ""}
                onChangeText={value => updateGroupAttendee(index, "nationality", value)}
                placeholder="Nationality (optional)"
                placeholderTextColor="#87938C"
                autoCapitalize="words"
                style={{ backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: palette.border, borderRadius: 10, padding: 12, color: palette.ink }}
              />
              <View style={{ gap: 7, paddingTop: 4 }}>
                  <Text style={{ color: palette.ink, fontWeight: "700", fontSize: 13 }}>
                    Identification (optional)
                  </Text>
                  <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 7 }}>
                    {([
                      { value: "passport", label: "Passport" },
                      { value: "national_id", label: "National ID" },
                      { value: "drivers_license", label: "Driver's licence" },
                    ] as const).map(option => (
                      <Pressable
                        key={option.value}
                        accessibilityRole="radio"
                        accessibilityState={{ checked: attendee.id_type === option.value }}
                        onPress={() => updateGroupAttendee(index, "id_type", option.value)}
                        style={{
                          borderWidth: 1,
                          borderColor: attendee.id_type === option.value ? palette.green : palette.border,
                          backgroundColor: attendee.id_type === option.value ? palette.greenSoft : palette.surface,
                          borderRadius: 999,
                          paddingHorizontal: 11,
                          paddingVertical: 7,
                        }}
                      >
                        <Text style={{ color: attendee.id_type === option.value ? palette.greenDark : palette.muted, fontWeight: "700", fontSize: 12 }}>
                          {option.label}
                        </Text>
                      </Pressable>
                    ))}
                    <Pressable
                      accessibilityRole="button"
                      onPress={() => setGroupAttendees(current => current.map((item, currentIndex) =>
                        currentIndex === index ? { ...item, id_type: undefined, id_number: "" } : item
                      ))}
                      style={{ borderWidth: 1, borderColor: palette.border, borderRadius: 999, paddingHorizontal: 11, paddingVertical: 7 }}
                    >
                      <Text style={{ color: palette.muted, fontWeight: "700", fontSize: 12 }}>No ID</Text>
                    </Pressable>
                  </View>
                  <TextInput
                    value={attendee.id_number ?? ""}
                    onChangeText={value => updateGroupAttendee(index, "id_number", value)}
                    placeholder="ID number (optional)"
                    placeholderTextColor="#87938C"
                    autoCapitalize="characters"
                    style={{ backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: palette.border, borderRadius: 10, padding: 12, color: palette.ink }}
                  />
              </View>
              {groupRegistrationMode === "group" && groupAttendees.length > 1 ? (
                <ActionButton
                  label={`Remove attendee ${index + 1}`}
                  disabled={busy}
                  onPress={() => setGroupAttendees(current => current.filter((_, currentIndex) => currentIndex !== index))}
                />
              ) : null}
            </View>
          ))}
          {groupRegistrationMode === "group" ? (
            <ActionButton
              label="Add another attendee"
              disabled={busy || groupAttendees.length >= 24}
              onPress={() => setGroupAttendees(current => [
                ...current,
                { name: "", email: "", phone: "", nationality: "" },
              ])}
            />
          ) : null}
          <ActionButton
            label={busy
              ? groupRegistrationMode === "third_party" ? "Registering attendee…" : "Registering group…"
              : groupRegistrationMode === "third_party" ? "Confirm guest registration" : "Confirm group registration"}
            disabled={busy || !groupBookingId || groupAttendees.length < 1 ||
              (groupRegistrationMode === "third_party" && groupAttendees.length !== 1) ||
              groupAttendees.some(item => !item.name.trim() || !item.email.trim())}
            onPress={() => void submitGroupRegistration()}
          />
          <ActionButton
            label="Cancel registration setup"
            disabled={busy}
            onPress={() => {
              setGroupTicket(null);
              setGroupRegistrationMode("group");
              setGroupAttendees([]);
              setGroupBookingId(null);
            }}
          />
        </Panel>
      ) : null}

      {pendingPaidPurchase && user?.public_id &&
        pendingPaidPurchaseOwner === user.public_id ? (
        <MarketplaceInvoiceCheckout
          key={pendingPaidPurchase.wallet_invoice_id}
          invoiceId={pendingPaidPurchase.wallet_invoice_id}
          purchaseReference={pendingPaidPurchase.purchase_reference}
          eventName={pendingPaidEventName ?? "Event"}
          ticketName={pendingPaidTicketName ?? "Event ticket"}
          bookerAlreadyRegistered={pendingPaidPurchase.booker_already_registered}
          onConfirmed={async () => {
            const ownerPublicId = pendingPaidPurchaseOwner;
            if (!ownerPublicId || activeOwnerRef.current !== ownerPublicId) {
              throw new Error("Your signed-in account changed. Reopen the ticket from your account.");
            }
            const result = await eventClient.confirmPaidTicketPurchase(
              pendingPaidPurchase.purchase_reference,
              pendingPaidPurchase.wallet_invoice_id
            );
            if (activeOwnerRef.current !== ownerPublicId) return;
            if (pendingPaidPurchaseStorageKey) {
              await SecureStore.deleteItemAsync(pendingPaidPurchaseStorageKey);
            }
            setPendingPaidPurchaseStorageKey(null);
            setNotice(
              result.already_processed
                ? "Wallet payment and your Event ticket were already confirmed."
                : "Wallet confirmed full payment and Events issued your ticket."
            );
            await loadRegistrations();
          }}
          onRefundPending={async () => {
            const ownerPublicId = pendingPaidPurchaseOwner;
            if (!ownerPublicId || activeOwnerRef.current !== ownerPublicId) {
              throw new Error("Your signed-in account changed. Reopen the purchase from your account.");
            }
            try {
              await eventClient.confirmPaidTicketPurchase(
                pendingPaidPurchase.purchase_reference,
                pendingPaidPurchase.wallet_invoice_id
              );
              throw new Error("Wallet has not confirmed the refund. No ticket is issued and no payment has been requested again.");
            } catch (e) {
              const code = e && typeof e === "object" && "code" in e
                ? String((e as { code?: unknown }).code ?? "")
                : "";
              if (code !== "ticket_purchase_refunded") throw e;
              if (activeOwnerRef.current !== ownerPublicId) return;
              if (pendingPaidPurchaseStorageKey) {
                await SecureStore.deleteItemAsync(pendingPaidPurchaseStorageKey);
              }
              setPendingPaidPurchaseStorageKey(null);
              setNotice("Wallet confirmed the full refund. No Event ticket or entry QR was issued.");
              await loadRegistrations();
            }
          }}
          onClose={() => {
            setPendingPaidPurchase(null);
            setPendingPaidTicketName(null);
            setPendingPaidEventName(null);
            setPendingPaidPurchaseOwner(null);
      setPendingPaidPurchaseStorageKey(null);
          }}
        />
      ) : null}

{!dashboardMode ? ticketHistoryPanel : null}
    </AppScreen>
  );
}
