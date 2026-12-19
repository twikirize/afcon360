import React, { useEffect, useState } from "react";
import * as Crypto from "expo-crypto";
import { ActivityIndicator, Text, View } from "react-native";
import { colors, spacing } from "../../theme/tokens";
import {
  PamojaPanel as Panel,
  PamojaSectionTitle as SectionTitle,
  PamojaStatusPill as StatusPill,
} from "../PamojaScreen";
import { WalletButton, WalletField } from "../wallet/WalletUI";
import type { NativeEventDetail, NativeEventRegistration, NativeEventTicketType, NativeEventPurchaseStatus } from "@afcon360/mobile-core";
import { eventClient } from "../../services/api";

type Props = {
  event: NativeEventDetail;
  ticket: NativeEventTicketType;
  onClose: () => void;
  onPurchase: (registration: NativeEventRegistration) => void;
  onSetBusy: (busy: boolean) => void;
};

export function TicketPurchase({ event, ticket, onClose, onPurchase, onSetBusy }: Props) {
  const [intentKey] = useState(() => Crypto.randomUUID());
  const [pin, setPin] = useState("");
  const [methods, setMethods] = useState<Awaited<ReturnType<typeof eventClient.getPaidTicketPaymentMethods>> | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [status, setStatus] = useState<NativeEventPurchaseStatus | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    void eventClient.getPaidTicketPaymentMethods(event.public_id, ticket.ticket_token)
      .then(value => { if (active) setMethods(value); })
      .catch(cause => { if (active) setError(errorMessage(cause)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [event.public_id, ticket.ticket_token]);

  const wallet = methods?.payment_methods.find(method => method.code === "wallet");
  const ready = wallet?.status === "ready";

  const setWorking = (value: boolean) => {
    setBusy(value);
    onSetBusy(value);
  };

  const resolveCompleted = async (result: NativeEventPurchaseStatus) => {
    if (result.status !== "completed" || !result.registration_reference) return false;
    const registration = await eventClient.getRegistration(result.registration_reference);
    setPin("");
    setNotice("Your Wallet payment and ticket registration are confirmed.");
    onPurchase(registration);
    return true;
  };

  const checkStatus = async () => {
    setWorking(true);
    setError(null);
    try {
      const result = await eventClient.getPaidTicketPurchaseStatus(event.public_id, ticket.ticket_token, intentKey);
      setStatus(result);
      if (await resolveCompleted(result)) return;
      if (result.status === "pending") setNotice("Your Wallet payment is still being finalised. Do not pay again.");
      else if (result.status === "reconciliation_required") setNotice("The Wallet debit is not yet matched to a confirmed ticket. Do not start another purchase. Contact support.");
      else if (result.status === "failed" && result.refund_status === "completed") setNotice("The ticket was not issued. The failed payment has been returned to your Wallet.");
      else if (result.status === "failed") setNotice("The payment did not complete. You may retry this same purchase request.");
      else setNotice("No Wallet debit is recorded for this request. A retry will use the same purchase reference.");
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setWorking(false);
    }
  };

  const purchase = async () => {
    if (!ready || pin.length < 4 || busy) return;
    setWorking(true);
    setError(null);
    setNotice(null);
    try {
      const result = await eventClient.purchaseTicket({
        eventPublicId: event.public_id,
        ticketToken: ticket.ticket_token,
        transactionPin: pin,
        idempotencyKey: intentKey,
      });
      setPin("");
      onPurchase(result.registration);
    } catch (cause) {
      setError(errorMessage(cause));
      // A timeout can happen after the debit commits. Always resolve the same
      // intent before allowing another attempt; never create a fresh key.
      try {
        const result = await eventClient.getPaidTicketPurchaseStatus(event.public_id, ticket.ticket_token, intentKey);
        setStatus(result);
        if (await resolveCompleted(result)) return;
        if (result.status === "pending" || result.status === "reconciliation_required") {
          setNotice(result.message ?? "Purchase reconciliation is still in progress. Do not pay again.");
        } else if (result.status === "failed" && result.refund_status === "completed") {
          setNotice("The ticket was not issued. The failed payment has been returned to your Wallet.");
        }
      } catch {
        // Keep the purchase error and allow a manual status check with this key.
      }
    } finally {
      setWorking(false);
    }
  };

  return (
    <Panel>
      <SectionTitle>Purchase ticket</SectionTitle>
      <Text style={{ color: colors.text.ink, fontSize: 18, fontWeight: "900" }}>{ticket.name}</Text>
      <Text style={{ color: colors.text.muted }}>{event.name}</Text>
      <Text style={{ color: colors.text.ink, fontWeight: "800" }}>{ticketPrice(ticket)}</Text>
      {loading ? <ActivityIndicator color={colors.brand.green} /> : null}
      {wallet ? (
        <View style={{ gap: spacing.sm }}>
          <StatusPill tone={ready ? "green" : "gold"}>{ready ? "Wallet ready" : wallet.status.replace(/_/g, " ")}</StatusPill>
          <Text style={{ color: colors.text.muted }}>{wallet.status_message}</Text>
          <Text style={{ color: colors.text.muted }}>
            Mobile Money is unavailable for Events until its payment collection and settlement reconciliation is verified.
          </Text>
        </View>
      ) : !loading ? <Text style={{ color: colors.text.muted }}>Wallet payment is unavailable for this event.</Text> : null}
      {ready ? (
        <>
          <WalletField
            label="Transaction PIN"
            value={pin}
            onChangeText={value => setPin(value.replace(/\D/g, "").slice(0, 6))}
            placeholder="Enter your 4–6 digit PIN"
            secureTextEntry
            keyboardType="numeric"
          />
          <Text style={{ color: colors.text.muted, fontSize: 12 }}>
            Events verifies the PIN on the server. It is not stored with your ticket.
          </Text>
        </>
      ) : null}
      {error ? <Text style={{ color: colors.status.error }}>{error}</Text> : null}
      {notice ? <Text style={{ color: colors.text.muted }}>{notice}</Text> : null}
      {status ? <StatusPill tone={status.status === "completed" ? "green" : "gold"}>{status.status.replace(/_/g, " ")}</StatusPill> : null}
      <WalletButton
        label={busy ? "Processing…" : `Confirm and pay ${ticketPrice(ticket)}`}
        onPress={() => void purchase()}
        disabled={busy || !ready || pin.length < 4}
      />
      {status && ["pending", "reconciliation_required"].includes(status.status) ? (
        <WalletButton label={busy ? "Checking…" : "Check payment status"} onPress={() => void checkStatus()} disabled={busy} secondary />
      ) : null}
      <WalletButton label="Back to event" onPress={onClose} disabled={busy} secondary />
    </Panel>
  );
}

function ticketPrice(ticket: NativeEventTicketType): string {
  const amount = Number(ticket.price);
  if (!Number.isFinite(amount)) return `${ticket.price} ${ticket.currency}`;
  return `${amount.toLocaleString(undefined, { maximumFractionDigits: 2 })} ${ticket.currency}`;
}

function errorMessage(error: unknown): string {
  return error instanceof Error && error.message ? error.message : "AFCON360 could not complete the ticket payment request.";
}

export default TicketPurchase;
