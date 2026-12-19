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
    void eventClient.getPaidTicketPaymentMethods(event.public_id, ticket.ticket_token)
      .then(value => { if (active) setMethods(value); })
      .catch(cause => { if (active) setError(message(cause)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [event.public_id, ticket.ticket_token]);

  const wallet = methods?.payment_methods.find(method => method.code === "wallet");
  const ready = wallet?.status === "ready";

  const working = (value: boolean) => {
    setBusy(value);
    onSetBusy(value);
  };

  const completeIfConfirmed = async (result: NativeEventPurchaseStatus) => {
    if (result.status !== "completed" || !result.registration_reference) return false;
    const registration = await eventClient.getRegistration(result.registration_reference);
    setPin("");
    onPurchase(registration);
    return true;
  };

  const checkStatus = async () => {
    working(true);
    try {
      const result = await eventClient.getPaidTicketPurchaseStatus(event.public_id, ticket.ticket_token, intentKey);
      setStatus(result);
      if (await completeIfConfirmed(result)) return;
      setNotice(result.message ?? (
        result.status === "pending" ? "Payment is still being finalised. Do not pay again." :
        result.status === "reconciliation_required" ? "The debit is not yet matched to a ticket. Do not pay again; contact support." :
        result.status === "failed" ? "The payment did not complete. You may retry this same request." :
        "No Wallet debit is recorded for this request. A retry uses the same reference."
      ));
    } catch (cause) {
      setError(message(cause));
    } finally {
      working(false);
    }
  };

  const purchase = async () => {
    if (!ready || pin.length < 4 || busy) return;
    working(true);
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
      setError(message(cause));
      try {
        const current = await eventClient.getPaidTicketPurchaseStatus(event.public_id, ticket.ticket_token, intentKey);
        setStatus(current);
        if (await completeIfConfirmed(current)) return;
        if (current.status === "pending" || current.status === "reconciliation_required") {
          setNotice(current.message ?? "Purchase reconciliation is in progress. Do not pay again.");
        }
      } catch {
        // Preserve the initial error; manual status lookup uses the same intent key.
      }
    } finally {
      working(false);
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
          <Text style={{ color: colors.text.muted }}>Mobile Money is unavailable for Events until its collection and ticket settlement can be reconciled safely.</Text>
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
          <Text style={{ color: colors.text.muted, fontSize: 12 }}>Events verifies the PIN on the server; it is not stored with your ticket.</Text>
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
      {status && (status.status === "pending" || status.status === "reconciliation_required") ? (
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

function message(error: unknown): string {
  return error instanceof Error && error.message ? error.message : "AFCON360 could not complete this ticket request.";
}

export default TicketPurchase;
