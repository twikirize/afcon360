import React, { useCallback, useState, useRef } from "react";
import {
  ActivityIndicator,
  AppState,
  Linking,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { AppScreen, PageHeader, Panel, SectionTitle, StatusPill, palette } from "@afcon360/mobile-ui";
import { useResilientRealtime } from "../../../src/hooks/useResilientRealtime";
import { authClient } from "../../../src/services/api";
import { RideRatingSheet } from "../../../src/components/ride/RideRating";
import type { RiderRating } from "../../../src/components/ride/RideRating";
import { formatTripAmount, formatTripDateTime } from "../../../src/components/ride/utils";

type VehicleData = {
  make?: string;
  model?: string;
  license_plate?: string;
  vehicle_class?: string;
} | null;

type LocationData = string | {
  address?: string;
  display_name?: string;
  name?: string;
  label?: string;
} | null;

type PickupSchedule = {
  local_datetime?: string | null;
  utc_datetime?: string | null;
  timezone_name?: string | null;
} | null;

type RequestData = {
  request_id: string;
  status: string;
  cycle?: { status: string; deadline?: string | null; terminal_reason?: string | null };
  converted?: boolean;
  booking_status?: string;
  booking_mode?: string | null;
  pickup_time?: string | null;
  pickup_schedule?: PickupSchedule;
  pickup_label?: string | null;
  destination_label?: string | null;
  service_type?: string | null;
  fare_estimate?: { amount?: number | string | null; currency?: string | null };
  payment_method?: string;
  created_at?: string | null;
  driver?: { display_name?: string; phone?: string | null; rating?: number | null } | null;
  vehicle?: VehicleData;
  payment?: { method?: string; status?: string; amount?: number | string; currency?: string };
};

type PaymentRowData = {
  payment_method?: string;
  payment_status?: string | { value?: string };
  amount?: number | string | null;
  currency?: string | null;
  created_at?: string | null;
};

type BookingDetailResponse = {
  booking?: {
    booking_reference?: string;
    status?: string;
    service_type?: string;
    service_subtype?: string | null;
    pickup_time?: string | null;
    request_received_at?: string | null;
    confirmed_at?: string | null;
    driver_assigned_at?: string | null;
    driver_en_route_at?: string | null;
    driver_arrived_at?: string | null;
    pickup_actual_time?: string | null;
    completed_at?: string | null;
    cancelled_at?: string | null;
    pickup_location?: LocationData;
    dropoff_location?: LocationData;
    passenger_count?: number | null;
    luggage_count?: number | null;
    pickup_mode?: string | null;
    booking_mode?: string | null;
    booking_metadata?: {
      booking_mode?: string;
      pickup_schedule?: PickupSchedule;
    } | null;
    payment_method?: string;
    payment_status?: string | { value?: string };
    final_price?: number | string | null;
    total_amount?: number | string | null;
    base_price?: number | string | null;
    promotion_discount?: number | string | null;
    currency?: string | null;
    created_at?: string | null;
  };
  driver_display?: {
    name?: string;
    phone?: string | null;
    rating?: number | null;
    vehicle?: VehicleData;
  } | null;
  vehicle?: VehicleData;
  payments?: PaymentRowData[];
  rating?: RiderRating | null;
};

/** The rider trip record, shaped the way the website's ride page renders it. */
type TripRecord = {
  reference: string;
  status: string;
  serviceType: string;
  serviceClass: string;
  pickup: string;
  dropoff: string;
  scheduledPickup: string | null;
  actualPickup: string | null;
  passengers: number;
  luggage: number;
  bookingMode: string | null;
  pickupSchedule: PickupSchedule;
  paymentMethod: string;
  paymentStatus: string;
  paymentTiming: string;
  payments: { method: string; status: string; amount: string; at: string | null }[];
  baseFare: string;
  discount: string | null;
  total: string;
  currency: string;
  timeline: { label: string; at: string | null; state: "done" | "active" | "skip"; tone?: "fail" }[];
  driverName: string | null;
  driverPhone: string | null;
  driverRating: number | null;
  vehicleLabel: string;
  plate: string | null;
  vehicleClass: string | null;
  rating: RiderRating | null;
  canRate: boolean;
};

/* --- templates/transport/rides/show.html parity -------------------------
   The web page owns these labels and this stage map. The app reproduces
   them so one trip reads identically on both surfaces; a change to the
   rider vocabulary must land here too. ------------------------------- */
const TRAIL_STEPS = [
  "draft", "pending_payment", "confirmed", "assigned", "driver_en_route",
  "pickup_arrived", "no_show", "in_progress", "disputed", "completed",
];
const TRAIL_LABELS: Record<string, string> = {
  draft: "Draft",
  pending_payment: "Awaiting Payment",
  confirmed: "Finding Driver",
  assigned: "Driver Assigned",
  driver_en_route: "Driver En Route",
  pickup_arrived: "Driver Arrived",
  no_show: "No-show",
  in_progress: "In Progress",
  disputed: "Disputed — under review",
  completed: "Completed",
};

/** rp_stage in the web template: four rider-facing steps. */
function riderStage(status: string): number {
  if (status === "draft" || status === "pending_payment") return 0;
  if (status === "confirmed" || status === "assigned") return 1;
  if (status === "driver_en_route" || status === "pickup_arrived" || status === "no_show") return 2;
  if (status === "in_progress" || status === "disputed" || status === "completed") return 3;
  return 0;
}

const FAIL_STATUSES = ["no_match", "cancelled", "no_show", "disputed"];

const titleCase = (value: string) =>
  value.replace(/_/g, " ").replace(/\b\w/g, character => character.toUpperCase());

/** The web badge overrides two raw states with rider language. */
function statusLabel(status: string): string {
  if (status === "confirmed") return "Finding your driver";
  if (status === "no_match") return "No match found";
  return titleCase(status);
}

function statusTone(status: string): "green" | "gold" | "neutral" {
  if (status === "completed") return "green";
  if (FAIL_STATUSES.includes(status)) return "neutral";
  return "gold";
}

function enumValue(value: string | { value?: string } | undefined, fallback: string): string {
  if (value == null) return fallback;
  if (typeof value === "object") return String(value.value ?? fallback);
  return String(value);
}

function DetailRow({ label, value }: { label: string; value: string }) {
  return (
    <View style={styles.detailRow}>
      <Text style={styles.detailLabel}>{label}</Text>
      <Text style={styles.detailValue}>{value || "—"}</Text>
    </View>
  );
}

function RiderProgress({ status }: { status: string }) {
  const stage = riderStage(status);
  const steps = [
    { label: "Booked", state: stage > 0 ? "done" : "active" },
    { label: "Driver En Route", state: stage > 1 ? "done" : stage === 1 ? "active" : "todo" },
    {
      label: status === "no_show" ? "No-show" : "Trip Started",
      state: stage > 2 ? "done" : stage === 2 ? "active" : "todo",
    },
    {
      label: status === "disputed" ? "Under Review" : "Arrived",
      state: status === "completed" ? "done" : stage === 3 ? "active" : "todo",
    },
  ] as { label: string; state: "done" | "active" | "todo" }[];

  return (
    <View style={styles.progressRow} accessibilityRole="summary"
      accessibilityLabel={`Trip progress, step ${Math.min(stage + 1, 4)} of 4`}>
      {steps.map((step, index) => (
        <View key={step.label} style={[styles.progressStep, index === steps.length - 1 && styles.progressStepLast]}>
          <View style={styles.progressNode}>
            <View style={[
              styles.progressDot,
              step.state === "done" && styles.progressDotDone,
              step.state === "active" && styles.progressDotActive,
            ]}>
              <Text style={[
                styles.progressDotText,
                (step.state === "done" || step.state === "active") && styles.progressDotTextOn,
              ]}>
                {step.state === "done" ? "✓" : String(index + 1)}
              </Text>
            </View>
            <Text style={[styles.progressLabel, step.state !== "todo" && styles.progressLabelOn]}>
              {step.label}
            </Text>
          </View>
          {index < steps.length - 1 ? (
            <View style={[styles.progressLine, stage > index && styles.progressLineDone]} />
          ) : null}
        </View>
      ))}
    </View>
  );
}

function StatusTrail({ status }: { status: string }) {
  const [open, setOpen] = useState(false);
  const current = TRAIL_STEPS.indexOf(status);
  return (
    <View style={styles.trail}>
      <Pressable accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        accessibilityLabel="Full status trail"
        onPress={() => setOpen(value => !value)}
        style={styles.trailToggle}>
        <Text style={styles.trailToggleText}>
          {open ? "Hide full status trail" : "Full status trail"}
        </Text>
      </Pressable>
      {open ? (
        <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.trailScroll}>
          <View style={styles.trailTrack}>
            {TRAIL_STEPS.map(step => {
              const index = TRAIL_STEPS.indexOf(step);
              const state = current < 0 ? "skip" : index < current ? "done" : index === current ? "active" : "skip";
              return (
                <View key={step} style={[
                  styles.trailChip,
                  state === "done" && styles.trailChipDone,
                  state === "active" && styles.trailChipActive,
                  state === "skip" && styles.trailChipSkip,
                ]}>
                  <Text style={[
                    styles.trailChipText,
                    state === "done" && styles.trailChipTextDone,
                    state === "active" && styles.trailChipTextActive,
                  ]}>
                    {TRAIL_LABELS[step]}
                  </Text>
                </View>
              );
            })}
          </View>
        </ScrollView>
      ) : null}
    </View>
  );
}

function Timeline({ entries }: { entries: TripRecord["timeline"] }) {
  return (
    <View style={styles.timeline}>
      {entries.map((entry, index) => (
        <View key={entry.label + index} style={styles.timelineRow}>
          <View style={styles.timelineRail}>
            <View style={[
              styles.timelineDot,
              entry.state === "done" && styles.timelineDotDone,
              entry.state === "active" && styles.timelineDotActive,
              entry.tone === "fail" && styles.timelineDotFail,
            ]} />
            {index < entries.length - 1 ? <View style={styles.timelineConnector} /> : null}
          </View>
          <View style={styles.timelineBody}>
            <Text style={[
              styles.timelineLabel,
              entry.state === "done" && styles.timelineLabelDone,
              entry.state === "active" && styles.timelineLabelActive,
              entry.state === "skip" && styles.timelineLabelSkip,
              entry.tone === "fail" && styles.timelineLabelFail,
            ]}>
              {entry.label}
            </Text>
            <Text style={styles.timelineTime}>{entry.at ? formatTripDateTime(entry.at) : "—"}</Text>
          </View>
        </View>
      ))}
    </View>
  );
}

export default function RideStatusScreen() {
  const params = useLocalSearchParams<{ reference: string; kind?: string }>();
  const router = useRouter();
  const reference = String(params.reference ?? "");
  const isBooking = String(params.kind ?? "request") === "booking";
  const [data, setData] = useState<RequestData | null>(null);
  const [trip, setTrip] = useState<TripRecord | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [ratingOpen, setRatingOpen] = useState(false);
  const [safetyNote, setSafetyNote] = useState<string | null>(null);

  // Resilient realtime hook - integrates Socket.IO with HTTP polling fallback.
  // Wired below, after `refresh` exists, so onPoll can trigger an immediate REST sync.
  const socketRef = useRef<any>(null);

  const refresh = useCallback(async () => {
    if (!reference) {
      setError("This ride reference is missing. Return to your activity and open the booking again.");
      setLoading(false);
      return;
    }
    try {
      if (isBooking) {
        const response = await authClient.request<{
          success: boolean;
          data: BookingDetailResponse;
        }>(
          "/api/mobile/v1/transport/bookings/" + encodeURIComponent(reference)
        );
        const bookingData = response.data?.booking;
        if (!bookingData) {
          throw new Error("AFCON360 did not return the booking details for this reference.");
        }
        const driver = response.data?.driver_display ?? null;
        const vehicle = driver?.vehicle ?? response.data?.vehicle ?? null;
        const status = String(bookingData.status ?? "pending");
        // JSONB locations arrive as a string or a dict; the web page reads
        // address, then name, then label (loc_text macro in show.html).
        const locationLabel = (value: LocationData | undefined): string => {
          if (typeof value === "string") return value;
          return value?.address ?? value?.display_name ?? value?.name ?? value?.label ?? "";
        };
        const paymentStatus = enumValue(bookingData.payment_status, "pending");
        const paymentMethod = String(bookingData.payment_method ?? "Not selected");
        const isCash = paymentMethod.toLowerCase() === "cash";
        const timing = paymentStatus === "captured"
          ? "Paid"
          : status === "completed" && isCash
            ? "Cash receipt confirmation pending"
            : status === "completed"
              ? "Awaiting payment-provider confirmation"
              : "Due at trip completion";
        const discount = Number(bookingData.promotion_discount ?? 0);
        const timeline: TripRecord["timeline"] = [
          {
            label: "Ride Request Received",
            at: bookingData.request_received_at ?? bookingData.created_at ?? null,
            state: bookingData.request_received_at || bookingData.created_at ? "done" : "skip",
          },
          { label: "Driver Accepted", at: bookingData.confirmed_at ?? null, state: bookingData.confirmed_at ? "done" : "skip" },
          { label: "Driver Assigned", at: bookingData.driver_assigned_at ?? null, state: bookingData.driver_assigned_at ? "done" : "skip" },
          { label: "Driver En Route", at: bookingData.driver_en_route_at ?? null, state: bookingData.driver_en_route_at ? "done" : "skip" },
          { label: "Driver Arrived", at: bookingData.driver_arrived_at ?? null, state: bookingData.driver_arrived_at ? "done" : "skip" },
          {
            label: "Trip Started",
            at: bookingData.pickup_actual_time ?? null,
            state: status === "in_progress" ? "active" : bookingData.completed_at ? "done" : "skip",
          },
          { label: "Completed", at: bookingData.completed_at ?? null, state: bookingData.completed_at ? "done" : "skip" },
        ];
        if (bookingData.cancelled_at) {
          timeline.push({
            label: "Cancelled",
            at: bookingData.cancelled_at,
            state: "done",
            tone: "fail",
          });
        }
        setTrip({
          reference: bookingData.booking_reference ?? reference,
          status,
          serviceType: enumValue(bookingData.service_type, "Transport"),
          serviceClass: String(bookingData.service_subtype ?? ""),
          pickup: locationLabel(bookingData.pickup_location),
          dropoff: locationLabel(bookingData.dropoff_location),
          scheduledPickup: bookingData.pickup_time ?? null,
          actualPickup: bookingData.pickup_actual_time ?? null,
          passengers: Number(bookingData.passenger_count ?? 1),
          luggage: Number(bookingData.luggage_count ?? 0),
          bookingMode: bookingData.booking_mode ?? bookingData.pickup_mode ??
            bookingData.booking_metadata?.booking_mode ?? null,
          pickupSchedule: bookingData.booking_metadata?.pickup_schedule ?? null,
          paymentMethod,
          paymentStatus,
          paymentTiming: timing,
          payments: (response.data?.payments ?? []).map(payment => ({
            method: titleCase(String(payment.payment_method ?? "Payment")),
            status: titleCase(enumValue(payment.payment_status, "pending")),
            amount: formatTripAmount(payment.amount),
            at: payment.created_at ?? null,
          })),
          baseFare: formatTripAmount(bookingData.base_price ?? 0),
          discount: Number.isFinite(discount) && discount > 0 ? formatTripAmount(discount) : null,
          total: formatTripAmount(
            bookingData.final_price ?? bookingData.total_amount ?? bookingData.base_price ?? 0
          ),
          currency: String(bookingData.currency ?? ""),
          timeline,
          driverName: driver?.name ?? null,
          driverPhone: driver?.phone ?? null,
          driverRating: driver?.rating ?? null,
          vehicleLabel: [vehicle?.make, vehicle?.model].filter(Boolean).join(" ") || "Vehicle assigned",
          plate: vehicle?.license_plate ?? null,
          vehicleClass: vehicle?.vehicle_class ?? null,
          rating: response.data?.rating ?? null,
          // The server owns eligibility; mirror its rule so the control never
          // offers a rating the endpoint would refuse (a 409 trip_not_completed).
          canRate: status === "completed" && driver != null,
        });
      } else {
        const response = await authClient.request<{
          success: boolean;
          data: RequestData;
        }>(
          "/api/mobile/v1/transport/ride-requests/" + encodeURIComponent(reference)
        );
        setData(response.data);
      }
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not refresh this ride.");
    } finally {
      setLoading(false);
    }
  }, [reference, isBooking]);

  const { isDegraded } = useResilientRealtime(socketRef, 12000, refresh);

  useFocusEffect(
    useCallback(() => {
      void refresh();

      // Poll only while this status screen is visible and the app is active.
      // Resume with a fresh server state after backgrounding the app.
      const subscription = AppState.addEventListener("change", state => {
        if (state === "active") void refresh();
      });
      const timer = setInterval(() => {
        if (AppState.currentState === "active") void refresh();
      }, 12000);

      // When socket reconnects or a live event arrives, stop polling
      // The hook manages this internally; here we just ensure the UI reflects state

      return () => {
        clearInterval(timer);
        subscription.remove();
        // The hook's cleanup runs on unmount
      };
    }, [refresh, socketRef])
  );

  const requestState = (data?.cycle?.status ?? data?.status ?? "Waiting for status")
    .replace(/_/g, " ");
  const quotedFare = data?.fare_estimate;
  const payment = data?.payment;

  const callDriver = useCallback(async () => {
    if (!trip?.driverPhone) return;
    try {
      await Linking.openURL("tel:" + trip.driverPhone);
    } catch {
      setError("This device could not open the dialler. Call " + trip.driverPhone);
    }
  }, [trip?.driverPhone]);

  const handleRated = useCallback((rating: RiderRating, safetyReviewRequired: boolean) => {
    setTrip(current => (current ? { ...current, rating } : current));
    setRatingOpen(false);
    setSafetyNote(safetyReviewRequired
      ? "Your safety concern was sent for review."
      : "Thanks — your rating is saved.");
  }, []);

  const handleAlreadyRated = useCallback(() => {
    setRatingOpen(false);
    setLoading(true);
    void refresh();
  }, [refresh]);

  /* --- booking trip record: the website's /transport/rides/<reference> --- */
  if (isBooking && trip) {
    const subtitle = `${titleCase(trip.serviceType)} · ${formatTripDateTime(trip.scheduledPickup)}`;
    return (
      <View style={styles.root}>
        <AppScreen>
          <PageHeader eyebrow="Ride booking" title={trip.reference} description={subtitle} />

          <Panel>
            <RiderProgress status={trip.status} />
            <StatusTrail status={trip.status} />
            {loading ? <ActivityIndicator color={palette.green} /> : null}
            {error ? (
              <Text accessibilityRole="alert" style={styles.errorText}>{error}</Text>
            ) : null}
          </Panel>

          <Panel>
            <View style={styles.panelHead}>
              <SectionTitle>Trip Details</SectionTitle>
              <StatusPill tone={statusTone(trip.status)}>{statusLabel(trip.status)}</StatusPill>
            </View>
            <DetailRow label="Service" value={titleCase(trip.serviceType)} />
            <DetailRow label="Class" value={trip.serviceClass ? titleCase(trip.serviceClass) : "—"} />
            <DetailRow label="Pickup" value={trip.pickup || "—"} />
            <DetailRow label="Drop-off" value={trip.dropoff || "—"} />
            <DetailRow label="Scheduled Pickup" value={formatTripDateTime(trip.scheduledPickup)} />
            <DetailRow label="Actual Pickup" value={formatTripDateTime(trip.actualPickup)} />
            <DetailRow label="Passengers" value={String(trip.passengers)} />
            <DetailRow label="Luggage" value={String(trip.luggage)} />
          </Panel>

          {trip.driverName ? (
            <Panel>
              <SectionTitle>Your Driver</SectionTitle>
              {/* Tap the driver to rate the trip. The sheet is read-only once a
                  rating exists, because the server allows one rating per trip. */}
              <Pressable
                accessibilityRole={trip.canRate ? "button" : "text"}
                accessibilityLabel={trip.canRate
                  ? (trip.rating ? "View your rating for this driver" : "Rate your driver")
                  : undefined}
                disabled={!trip.canRate}
                onPress={() => { if (trip.canRate) setRatingOpen(true); }}
                style={({ pressed }) => [styles.driverCard, trip.canRate && styles.driverCardTap, pressed && trip.canRate && styles.pressed]}
              >
                <View style={styles.driverCopy}>
                  <Text style={styles.driverName}>{trip.driverName}</Text>
                  <Text style={styles.driverSub}>{trip.driverPhone ?? "Contact via app"}</Text>
                  {trip.canRate ? (
                    <Text style={styles.rateHint}>
                      ★ {trip.rating
                        ? `You rated ${trip.rating.overall_rating}/5 · view`
                        : "Tap to rate your driver"}
                    </Text>
                  ) : null}
                </View>
                <Text style={styles.driverScore}>
                  {trip.driverRating != null ? `★ ${trip.driverRating.toFixed(1)}` : "★ —"}
                </Text>
              </Pressable>
              <View style={styles.vehicleRow}>
                <View style={styles.vehicleCopy}>
                  <Text style={styles.vehicleName}>{trip.vehicleLabel}</Text>
                  <Text style={styles.driverSub}>
                    {trip.vehicleClass ? `${titleCase(trip.vehicleClass)} · ` : ""}
                    {trip.plate ?? "Plate pending"}
                  </Text>
                </View>
                {trip.driverPhone ? (
                  <Pressable accessibilityRole="button" accessibilityLabel="Call your driver"
                    onPress={() => void callDriver()} style={styles.callButton}>
                    <Text style={styles.callButtonText}>Call</Text>
                  </Pressable>
                ) : null}
              </View>
              {safetyNote ? <Text style={styles.noteText}>{safetyNote}</Text> : null}
            </Panel>
          ) : null}

          <Panel>
            <View style={styles.panelHead}>
              <SectionTitle>Payment</SectionTitle>
              <StatusPill tone={trip.paymentStatus === "captured" ? "green" : "gold"}>
                {titleCase(trip.paymentStatus)}
              </StatusPill>
            </View>
            <DetailRow label="Selected payment method" value={titleCase(trip.paymentMethod)} />
            <DetailRow label="Payment timing" value={trip.paymentTiming} />
            {trip.payments.map((row, index) => (
              <View key={row.method + index} style={styles.paymentRow}>
                <View>
                  <Text style={styles.detailValue}>{row.method}</Text>
                  {row.at ? <Text style={styles.driverSub}>{formatTripDateTime(row.at)}</Text> : null}
                </View>
                <Text style={styles.detailValue}>{row.status}</Text>
                <Text style={styles.detailValue}>{row.amount}</Text>
              </View>
            ))}
            <DetailRow label="Base fare" value={trip.baseFare} />
            {trip.discount ? <DetailRow label="Promotion discount" value={`−${trip.discount}`} /> : null}
            <View style={styles.totalRow}>
              <Text style={styles.totalLabel}>Total</Text>
              <Text style={styles.totalValue}>
                {trip.total}{trip.currency ? ` ${trip.currency}` : ""}
              </Text>
            </View>
          </Panel>

          <Panel>
            <SectionTitle>Trip Timeline</SectionTitle>
            <Timeline entries={trip.timeline} />
          </Panel>

          <Panel>
            <SectionTitle>Actions</SectionTitle>
            <Pressable accessibilityRole="button" onPress={() => { setLoading(true); void refresh(); }}
              style={({ pressed }) => [styles.actionButton, pressed && styles.pressed]}>
              <Text style={styles.actionText}>Refresh status</Text>
            </Pressable>
            {trip.canRate ? (
              <Pressable accessibilityRole="button" onPress={() => setRatingOpen(true)}
                style={({ pressed }) => [styles.actionButton, pressed && styles.pressed]}>
                <Text style={styles.actionText}>
                  {trip.rating ? "View your rating" : "Rate your driver"}
                </Text>
              </Pressable>
            ) : null}
            <Pressable accessibilityRole="button" onPress={() => router.push({ pathname: "/(service)/ride" } as never)}
              style={({ pressed }) => [styles.actionButton, styles.actionButtonQuiet, pressed && styles.pressed]}>
              <Text style={[styles.actionText, styles.actionTextQuiet]}>Book another ride</Text>
            </Pressable>
            <Text style={styles.noteText}>
              Live driver tracking is available on the website trip page
              {" "}{trip.reference}.
            </Text>
          </Panel>
        </AppScreen>

        {trip.canRate && ratingOpen ? (
          <RideRatingSheet
            bookingReference={trip.reference}
            driverName={trip.driverName ?? "Your driver"}
            existing={trip.rating}
            onClose={() => setRatingOpen(false)}
            onSubmitted={handleRated}
            onAlreadyRated={handleAlreadyRated}
          />
        ) : null}
      </View>
    );
  }

  return (
    <AppScreen>
      <PageHeader
        eyebrow={isBooking ? "Ride booking" : "Ride tracking"}
        title={isBooking ? "Your ride booking." : "Your driver journey."}
        description={isBooking
          ? "This is your website-equivalent Transport booking record. AFCON360 reports its booking and driver-assignment status here."
          : "This reference tracks your request through matching and assignment. A ride is not driver-confirmed until Transport commits a driver and vehicle."}
      />
      {/* Subtle non-blocking banner when realtime connectivity is degraded */}
      {isDegraded && (
        <View style={styles.degradedBanner}>
          <Text style={styles.degradedBannerText}>Live update timeout — Refreshing status...</Text>
        </View>
      )}
      <Panel>
        <StatusPill tone={data?.converted ? "green" : "gold"}>
          {data?.converted ? "Driver assigned" : requestState}
        </StatusPill>
        <SectionTitle>{isBooking ? "Booking reference" : "Request reference"}</SectionTitle>
        <Text selectable style={{ color: palette.ink, fontSize: 15, fontWeight: "900" }}>
          {reference || "Reference unavailable"}
        </Text>
        {loading ? <ActivityIndicator color={palette.green} /> : null}
        {error ? (
          <Text accessibilityRole="alert" style={{ color: "#9A3A2F", fontSize: 13, lineHeight: 19 }}>
            {error}
          </Text>
        ) : null}
        <Pressable
          onPress={() => { setLoading(true); void refresh(); }}
          accessibilityRole="button"
          accessibilityLabel={isBooking ? "Refresh booking status" : "Refresh ride request status"}
          style={{ paddingVertical: 10 }}
        >
          <Text style={{ color: palette.greenDark, fontWeight: "800" }}>Refresh status</Text>
        </Pressable>
      </Panel>

      {data ? (
        <Panel>
          <SectionTitle>{isBooking ? "Booking details" : "Request details"}</SectionTitle>
          {quotedFare?.amount != null ? (
            <Text style={{ color: palette.ink, fontWeight: "800" }}>
              {isBooking ? "Booking fare: " : "Quoted fare: "}
              {quotedFare.amount} {quotedFare.currency ?? ""}
            </Text>
          ) : null}
          {data.pickup_label ? (
            <Text style={{ color: palette.muted, fontSize: 12 }}>
              Pickup: {data.pickup_label}
            </Text>
          ) : null}
          {data.destination_label ? (
            <Text style={{ color: palette.muted, fontSize: 12 }}>
              Destination: {data.destination_label}
            </Text>
          ) : null}
          {data.booking_mode ? (
            <Text style={{ color: palette.muted, fontSize: 12 }}>
              Booking time: {data.booking_mode === "scheduled" ? "Scheduled" : "Leaving now"}
            </Text>
          ) : null}
          {data.pickup_time ? (
            <Text style={{ color: palette.muted, fontSize: 12 }}>
              Pickup time: {data.pickup_time.replace("T", " ")}
              {data.pickup_schedule?.timezone_name ? ` · ${data.pickup_schedule.timezone_name}` : ""}
            </Text>
          ) : null}
          {data.service_type ? (
            <Text style={{ color: palette.muted, fontSize: 12 }}>
              Service: {data.service_type.replace(/_/g, " ")}
            </Text>
          ) : null}
          <Text style={{ color: palette.muted, fontSize: 12 }}>
            Payment choice: {data.payment_method ?? payment?.method ?? "Not available"}
          </Text>
          {payment ? (
            <Text style={{ color: palette.muted, fontSize: 12 }}>
              Payment status: {payment.status ?? "Not available"}
              {payment.amount != null ? ` · ${payment.amount} ${payment.currency ?? ""}` : ""}
            </Text>
          ) : null}
          {!data.converted ? (
            <Text style={{ color: palette.muted, fontSize: 13, lineHeight: 19 }}>
              {isBooking
                ? data.booking_mode === "scheduled"
                  ? "Your scheduled booking is saved. Transport releases it for driver matching inside the scheduled pickup window."
                  : data.payment_method === "cash"
                    ? "Your booking has been submitted to Transport matching. This screen refreshes with the latest server status."
                    : "Your booking is saved. Driver matching follows the selected payment method's settlement lifecycle."
                : `This request has not yet been converted into an assigned booking. The status above is the latest state reported by AFCON360 Transport.${data.cycle?.terminal_reason ? ` ${data.cycle.terminal_reason}` : ""}`}
            </Text>
          ) : null}
        </Panel>
      ) : null}

      {data?.converted ? (
        <Panel>
          <SectionTitle>Your assigned driver</SectionTitle>
          <Text style={{ color: palette.ink, fontWeight: "800" }}>
            {data.driver?.display_name ?? "Driver assigned"}
          </Text>
          {data.driver?.phone ? (
            <Text style={{ color: palette.ink }}>{data.driver.phone}</Text>
          ) : null}
          {data.driver?.rating != null ? (
            <Text style={{ color: palette.muted }}>Rating {data.driver.rating.toFixed(1)}</Text>
          ) : null}
          <SectionTitle>Vehicle</SectionTitle>
          <Text style={{ color: palette.ink }}>
            {[data.vehicle?.make, data.vehicle?.model].filter(Boolean).join(" ") || "Vehicle assigned"}
          </Text>
          {data.vehicle?.license_plate ? (
            <Text style={{ color: palette.ink, fontWeight: "800" }}>{data.vehicle.license_plate}</Text>
          ) : null}
          {data.booking_status ? (
            <Text style={{ color: palette.muted }}>Trip status: {data.booking_status}</Text>
          ) : null}
        </Panel>
      ) : null}
    </AppScreen>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1 },
  errorText: { color: "#9A3A2F", fontSize: 13, lineHeight: 19 },
  panelHead: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 10 },
  noteText: { color: palette.muted, fontSize: 11, lineHeight: 16 },
  degradedBanner: {
    padding: 10,
    backgroundColor: "#FFF9C4",
    borderWidth: 1,
    borderColor: "#E6E086",
    borderRadius: 8,
    margin: 10,
  },
  degradedBannerText: {
    color: "#666100",
    fontSize: 12,
    fontWeight: "600",
  },

  progressRow: { flexDirection: "row", alignItems: "flex-start" },
  progressStep: { flex: 1, flexDirection: "row", alignItems: "flex-start" },
  progressStepLast: { flex: 0 },
  progressNode: { alignItems: "center", gap: 5, minWidth: 62 },
  progressDot: {
    width: 27,
    height: 27,
    borderRadius: 14,
    alignItems: "center",
    justifyContent: "center",
    borderWidth: 2,
    borderColor: "#CBD5E1",
    backgroundColor: "#F1F5F9",
  },
  progressDotDone: { backgroundColor: palette.green, borderColor: palette.green },
  progressDotActive: { backgroundColor: palette.greenDark, borderColor: palette.greenDark },
  progressDotText: { color: palette.muted, fontSize: 12, fontWeight: "800" },
  progressDotTextOn: { color: "#FFFFFF" },
  progressLabel: { color: palette.muted, fontSize: 10, fontWeight: "700", textAlign: "center" },
  progressLabelOn: { color: palette.ink },
  progressLine: {
    flex: 1,
    height: 2,
    marginTop: 13,
    marginHorizontal: 3,
    borderRadius: 2,
    backgroundColor: "#E2E8F0",
  },
  progressLineDone: { backgroundColor: palette.green },

  trail: { gap: 6 },
  trailToggle: { paddingVertical: 4 },
  trailToggleText: { color: palette.greenDark, fontSize: 12, fontWeight: "800" },
  trailScroll: { marginBottom: 2 },
  trailTrack: { flexDirection: "row", alignItems: "center", gap: 6, paddingVertical: 2 },
  trailChip: {
    paddingHorizontal: 10,
    paddingVertical: 6,
    borderRadius: 999,
    borderWidth: 1,
    borderColor: palette.border,
    backgroundColor: palette.surface,
  },
  trailChipDone: { backgroundColor: palette.greenSoft, borderColor: "#BBE5BB" },
  trailChipActive: { backgroundColor: palette.warningSoft, borderColor: "#FCD9A6" },
  trailChipSkip: { opacity: 0.45 },
  trailChipText: { color: palette.muted, fontSize: 11, fontWeight: "700" },
  trailChipTextDone: { color: palette.greenDark },
  trailChipTextActive: { color: "#92400E" },

  detailRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "flex-start",
    gap: 14,
    paddingVertical: 8,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: palette.border,
  },
  detailLabel: { flex: 1, color: palette.muted, fontSize: 12, fontWeight: "700" },
  detailValue: { flex: 1.4, color: palette.ink, fontSize: 14, fontWeight: "700", textAlign: "right" },

  driverCard: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    padding: 12,
    borderRadius: 16,
    borderWidth: 1,
    borderColor: palette.border,
    backgroundColor: "#F7FAF8",
  },
  driverCardTap: { borderColor: "#CFE8D8" },
  driverCopy: { flex: 1, gap: 2 },
  driverName: { color: palette.ink, fontSize: 15, fontWeight: "900" },
  driverSub: { color: palette.muted, fontSize: 12, fontWeight: "600" },
  rateHint: { color: palette.greenDark, fontSize: 12, fontWeight: "800", marginTop: 4 },
  driverScore: { color: "#EA580C", fontSize: 15, fontWeight: "900" },
  vehicleRow: { flexDirection: "row", alignItems: "center", gap: 12, marginTop: 4 },
  vehicleCopy: { flex: 1, gap: 2 },
  vehicleName: { color: palette.ink, fontSize: 14, fontWeight: "800" },
  callButton: {
    minHeight: 44,
    paddingHorizontal: 16,
    borderRadius: 12,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: palette.green,
  },
  callButtonText: { color: "#FFFFFF", fontSize: 13, fontWeight: "900" },

  paymentRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 10,
    paddingVertical: 8,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: palette.border,
  },
  totalRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 10,
    marginTop: 6,
    paddingTop: 10,
    borderTopWidth: 1,
    borderTopColor: palette.border,
  },
  totalLabel: { color: palette.ink, fontSize: 14, fontWeight: "900" },
  totalValue: { color: palette.ink, fontSize: 19, fontWeight: "900" },

  timeline: { gap: 0 },
  timelineRow: { flexDirection: "row", gap: 11 },
  timelineRail: { alignItems: "center", width: 14 },
  timelineDot: {
    width: 12,
    height: 12,
    borderRadius: 6,
    marginTop: 4,
    borderWidth: 2,
    borderColor: "#CBD5E1",
    backgroundColor: palette.surface,
  },
  timelineDotDone: { backgroundColor: palette.green, borderColor: palette.green },
  timelineDotActive: { backgroundColor: "#EA580C", borderColor: "#EA580C" },
  timelineDotFail: { backgroundColor: "#B3261E", borderColor: "#B3261E" },
  timelineConnector: { flex: 1, width: 2, backgroundColor: "#E2E8F0", marginVertical: 2 },
  timelineBody: { flex: 1, paddingBottom: 14 },
  timelineLabel: { color: palette.ink, fontSize: 13, fontWeight: "800" },
  timelineLabelDone: { color: palette.greenDark },
  timelineLabelActive: { color: "#EA580C" },
  timelineLabelSkip: { color: palette.muted, fontWeight: "600" },
  timelineLabelFail: { color: "#B3261E" },
  timelineTime: { color: palette.muted, fontSize: 11, marginTop: 2 },

  actionButton: {
    minHeight: 48,
    borderRadius: 14,
    alignItems: "center",
    justifyContent: "center",
    borderWidth: 1,
    borderColor: palette.green,
    backgroundColor: palette.greenSoft,
  },
  actionButtonQuiet: { borderColor: "#D1D5DB", backgroundColor: palette.surface },
  actionText: { color: palette.greenDark, fontSize: 14, fontWeight: "900" },
  actionTextQuiet: { color: "#374151" },
  pressed: { opacity: 0.86 },
});
