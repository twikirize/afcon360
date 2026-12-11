import React, { useCallback, useEffect, useState } from "react";
import { useLocalSearchParams, useRouter } from "expo-router";
import { ActivityIndicator, Image, Pressable, Text, TextInput, View } from "react-native";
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
  NativeEventDetail,
  NativeEventRegistration,
  NativeEventSummary,
  NativeEventTicketType,
} from "@afcon360/mobile-core";
import { eventClient } from "../../src/services/api";
import { serviceErrorMessage } from "../../src/services/service-errors";
import { TicketPurchase } from "../../src/components/events/TicketPurchase";
import type { WalletAccount } from "@afcon360/mobile-core";
import { walletClient } from "../../src/services/api";
import { useAuth } from "../../src/auth/AuthProvider";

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
  const params = useLocalSearchParams<{ query?: string }>();
  const router = useRouter();
  const { user } = useAuth();
  const routeQuery = typeof params.query === "string" ? params.query : "";
  const [events, setEvents] = useState<NativeEventSummary[]>([]);
  const [selectedEvent, setSelectedEvent] = useState<NativeEventDetail | null>(null);
  const [registrations, setRegistrations] = useState<NativeEventRegistration[]>([]);
  const [visibleTicket, setVisibleTicket] = useState<string | null>(null);
  const [query, setQuery] = useState(routeQuery);
  const [city, setCity] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [registrationsLoading, setRegistrationsLoading] = useState(true);
  const [registrationsError, setRegistrationsError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [purchaseTicket, setPurchaseTicket] = useState<NativeEventTicketType | null>(null);
  const [walletAccount, setWalletAccount] = useState<WalletAccount | null>(null);

  const loadEvents = useCallback(async (search: string, destination: string) => {
    setLoading(true);
    setError(null);
    try {
      const result = await eventClient.listEvents({
        query: search.trim() || undefined,
        city: destination.trim() || undefined,
        limit: 30,
      });
      setEvents(result.items ?? []);
    } catch (e) {
      setEvents([]);
      setError(serviceErrorMessage(e, "Events"));
    } finally {
      setLoading(false);
    }
  }, []);

  const loadRegistrations = useCallback(async () => {
    // Ticket history is the signed-in reader's own record, so it is only
    // requested when there is one. The published event list above stays open.
    if (!user?.public_id) { setRegistrations([]); setRegistrationsError(null); setRegistrationsLoading(false); return; }
    setRegistrationsLoading(true);
    setRegistrationsError(null);
    try {
      const result = await eventClient.listRegistrations(30, 0);
      setRegistrations(result.items ?? []);
    } catch (e) {
      setRegistrations([]);
      setRegistrationsError(serviceErrorMessage(e, "Events"));
    } finally {
      setRegistrationsLoading(false);
    }
  }, [user?.public_id]);

  const loadWalletAccount = useCallback(async () => {
    if (!user?.public_id) { setWalletAccount(null); return; }
    try {
      const summary = await walletClient.getSummary();
      const account = summary.accounts?.[0] ?? null;
      setWalletAccount(account);
    } catch {
      setWalletAccount(null);
    }
  }, [user?.public_id]);

  useEffect(() => {
    setQuery(routeQuery);
    void loadEvents(routeQuery, "");
    void loadRegistrations();
    void loadWalletAccount();
  }, [routeQuery, loadEvents, loadRegistrations, loadWalletAccount]);

  const openEvent = async (event: NativeEventSummary) => {
    setBusy(true);
    setError(null);
    setNotice(null);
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

  const register = async (ticket: NativeEventTicketType) => {
    if (!selectedEvent) return;
    // templates/events/public/landing.html renders "Register Now" for every
    // visitor and leaves the session requirement to events.register
    // (@login_required). Reproduce that: show the action, gate the commit.
    if (!user?.public_id) { router.push("/login" as never); return; }
    if (Number(ticket.price) > 0) {
      // Paid ticket - show purchase flow (backend PR #46 required)
      setPurchaseTicket(ticket);
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await eventClient.registerFreeTicket(selectedEvent.public_id, ticket.ticket_token);
      setNotice(`Your free ticket is confirmed. Reference: ${result.registration_reference}.`);
      setVisibleTicket(result.registration_reference);
      setRegistrations((current) => [
        result,
        ...current.filter((item) => item.registration_reference !== result.registration_reference),
      ]);
    } catch (e) {
      setError(serviceErrorMessage(e, "Events"));
    } finally {
      setBusy(false);
    }
  };

  const ticketHistoryPanel = user ? (
    <Panel>
            <SectionTitle>Your tickets</SectionTitle>
            {registrationsError ? <Text style={{ color: "#9A342D", lineHeight: 20 }}>Ticket history is unavailable: {registrationsError}</Text> : null}
            {registrationsLoading ? <ActivityIndicator color={palette.green} /> : null}
            {!registrationsLoading && registrations.length ? registrations.map((ticket) => (
              <View key={ticket.registration_reference} style={{ borderTopWidth: 1, borderTopColor: palette.border, paddingTop: 10, gap: 6 }}>
                <Text style={{ color: palette.ink, fontWeight: "900" }}>{ticket.event.name || "Event ticket"}</Text>
                <Text style={{ color: palette.muted }}>{ticket.ticket_type} · {ticket.registration_reference}</Text>
                <Text style={{ color: palette.muted }}>{ticket.event.city}, {ticket.event.country}</Text>
                <Text style={{ color: palette.ink, fontWeight: "700" }}>{registrationPrice(ticket)}</Text>
                <View style={{ flexDirection: "row", gap: 8, flexWrap: "wrap" }}>
                  <StatusPill tone={ticket.status === "confirmed" ? "green" : "gold"}>{ticket.status}</StatusPill>
                  <StatusPill tone={ticket.payment_status === "free" || ticket.payment_status === "paid" ? "green" : "gold"}>{ticket.payment_status}</StatusPill>
                </View>
                <ActionButton
                  label={visibleTicket === ticket.registration_reference ? "Hide QR ticket" : "Show QR ticket"}
                  onPress={() => setVisibleTicket((current) => current === ticket.registration_reference ? null : ticket.registration_reference)}
                />
                {visibleTicket === ticket.registration_reference ? (
                  <View style={{ alignItems: "center", gap: 8, padding: 12 }}>
                    <Image source={{ uri: ticket.qr_code }} style={{ width: 220, height: 220 }} resizeMode="contain" />
                    <Text style={{ color: palette.ink, fontWeight: "900" }}>{ticket.ticket_number}</Text>
                    <Text style={{ color: palette.muted, fontSize: 12 }}>Present this QR code at the event entrance.</Text>
                  </View>
                ) : null}
              </View>
            )) : registrationsError || registrationsLoading ? null : (
              <Text style={{ color: palette.muted }}>Your confirmed event tickets will appear here.</Text>
            )}
            <ActionButton label={registrationsLoading ? "Refreshing tickets…" : "Refresh tickets"} disabled={registrationsLoading} onPress={() => void loadRegistrations()} />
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
        <ActionButton label={loading ? "Searching events…" : "Search events"} disabled={loading || busy} onPress={() => void loadEvents(query, city)} />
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
              <Text style={{ color: palette.ink, fontSize: 16, fontWeight: "900" }}>{event.name}</Text>
              <Text style={{ color: palette.muted }}>{event.city}, {event.country}</Text>
              <Text style={{ color: palette.muted }}>{displayDate(event.start_date, event.end_date)}</Text>
              <Text style={{ color: palette.ink, fontWeight: "700" }}>{event.category}</Text>
            </Pressable>
          ))
        ) : error ? null : (
          <Text style={{ color: palette.muted }}>No published events matched that search.</Text>
        )}
      </Panel>

      {selectedEvent ? (
        <Panel>
          <SectionTitle>{selectedEvent.name}</SectionTitle>
          <Text style={{ color: palette.muted, lineHeight: 20 }}>{selectedEvent.description}</Text>
          <Text style={{ color: palette.ink, fontWeight: "700" }}>{selectedEvent.venue ? `${selectedEvent.venue} · ` : ""}{selectedEvent.city}, {selectedEvent.country}</Text>
          <Text style={{ color: palette.muted }}>{displayDate(selectedEvent.start_date, selectedEvent.end_date)}</Text>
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
                  <ActionButton label={busy ? "Registering…" : "Register for free"} disabled={busy} onPress={() => void register(ticket)} />
                ) : !isFree ? (
                  <ActionButton label={busy ? "Loading…" : "Purchase ticket"} disabled={busy} onPress={() => void register(ticket)} />
                ) : null}
              </View>
            );
          }) : (
            <Text style={{ color: palette.muted }}>No ticket types are currently published for this event.</Text>
          )}
        </Panel>
      ) : null}

      {purchaseTicket && selectedEvent && (
        <TicketPurchase
          event={selectedEvent}
          ticket={purchaseTicket}
          selectedAccount={walletAccount ?? undefined}
          busy={busy}
          onClose={() => setPurchaseTicket(null)}
          onPurchase={(ticket) => {
            setPurchaseTicket(null);
            register(ticket);
          }}
          onSetBusy={setBusy}
        />
      )}

{!dashboardMode ? ticketHistoryPanel : null}
    </AppScreen>
  );
}
