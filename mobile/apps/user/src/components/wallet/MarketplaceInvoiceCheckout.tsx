import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, Text, View } from "react-native";
import * as SecureStore from "expo-secure-store";
import type {
  WalletMarketplaceInvoice,
  WalletMarketplaceMethod,
  WalletPinStatus,
} from "@afcon360/mobile-core";
import { colors, spacing } from "../../theme/tokens";
import {
  PamojaPanel as Panel,
  PamojaSectionTitle as SectionTitle,
  PamojaStatusPill as StatusPill,
} from "../PamojaScreen";
import { walletClient } from "../../services/api";
import { WalletPin } from "./WalletPin";
import { WalletButton, WalletField } from "./WalletUI";
import { newIdempotencyKey } from "./types";

type Props = {
  invoiceId: string;
  purchaseReference: string;
  eventName: string;
  ticketName: string;
  bookerAlreadyRegistered?: boolean;
  onConfirmed: () => Promise<void>;
  onRefundPending?: () => Promise<void>;
  onClose: () => void;
};

export function MarketplaceInvoiceCheckout({
  invoiceId,
  purchaseReference,
  eventName,
  ticketName,
  bookerAlreadyRegistered = false,
  onConfirmed,
  onRefundPending,
  onClose,
}: Props) {
  const [invoice, setInvoice] = useState<WalletMarketplaceInvoice | null>(null);
  const [methods, setMethods] = useState<WalletMarketplaceMethod[]>([]);
  const [pinStatus, setPinStatus] = useState<WalletPinStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [optionsLoading, setOptionsLoading] = useState(false);
  const [pinStatusError, setPinStatusError] = useState<string | null>(null);
  const [requestKeyError, setRequestKeyError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [paymentPin, setPaymentPin] = useState("");
  const [newPin, setNewPin] = useState("");
  const [confirmPin, setConfirmPin] = useState("");
  const [currentPin, setCurrentPin] = useState("");
  const [accountPassword, setAccountPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [requestKey, setRequestKey] = useState<string | null>(null);
  const requestKeyStoreKey = `afcon360.user.events.wallet-attempt.${invoiceId}`;

  const loadCheckout = useCallback(async () => {
    setLoading(true);
    setOptionsLoading(false);
    setError(null);
    setPinStatusError(null);
    setRequestKeyError(null);
    setMethods([]);
    setPinStatus(null);
    setRequestKey(null);
    try {
      const invoiceResult = await walletClient.getMarketplaceInvoice(invoiceId);
      setInvoice(invoiceResult);
      // The invoice is the authoritative record. Render it immediately; optional
      // payment setup requests must never hide a paid or otherwise valid invoice.
      setLoading(false);

      const invoiceStatus = String(invoiceResult.status).toLowerCase();
      const terminalStatus = ["cancelled", "failed", "refunded", "partially_refunded", "refund_pending"].includes(
        invoiceStatus
      );
      const fullyPaid = invoiceStatus === "paid" && Number(invoiceResult.outstanding_amount) <= 0;
      if (terminalStatus || fullyPaid || Number(invoiceResult.outstanding_amount) <= 0) {
        return;
      }

      setOptionsLoading(true);
      const [methodsResult, savedAttemptKeyResult] = await Promise.allSettled([
        walletClient.getMarketplaceInvoiceMethods(invoiceId),
        SecureStore.getItemAsync(requestKeyStoreKey).then(async savedAttemptKey => {
          const activeAttemptKey = savedAttemptKey || ("event-invoice-" + invoiceId).slice(0, 120);
          if (!savedAttemptKey) {
            await SecureStore.setItemAsync(requestKeyStoreKey, activeAttemptKey);
          }
          return activeAttemptKey;
        }),
      ]);

      const optionErrors: string[] = [];
      let walletMethodAvailable = false;
      if (methodsResult.status === "fulfilled") {
        const loadedMethods = methodsResult.value.methods ?? [];
        setMethods(loadedMethods);
        walletMethodAvailable = loadedMethods.some(method => method.code === "wallet");
      } else {
        setMethods([]);
        optionErrors.push(
          methodsResult.reason instanceof Error
            ? methodsResult.reason.message
            : "Wallet payment methods could not be loaded."
        );
      }

      if (savedAttemptKeyResult.status === "fulfilled") {
        setRequestKey(savedAttemptKeyResult.value);
      } else {
        setRequestKey(null);
        const message = "Secure storage could not prepare a safe payment retry key. Refresh the invoice before paying.";
        setRequestKeyError(message);
        optionErrors.push(message);
      }

      // PIN status is relevant only when Wallet actually offers its Wallet
      // collection method. Never call it for a paid, closed or non-payable invoice.
      if (walletMethodAvailable) {
        try {
          const pinResult = await walletClient.getPinStatus();
          setPinStatus(pinResult);
        } catch (e) {
          const message = e instanceof Error
            ? e.message
            : "Wallet transaction PIN status could not be checked.";
          setPinStatusError(message);
          optionErrors.push("Wallet PIN status could not be checked: " + message);
        }
      }

      if (optionErrors.length) setError(optionErrors.join(" "));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Wallet could not load this invoice.");
    } finally {
      setLoading(false);
      setOptionsLoading(false);
    }
  }, [invoiceId]);

  useEffect(() => {
    void loadCheckout();
  }, [loadCheckout]);

  const walletMethod = methods.find(method => method.code === "wallet") ?? null;
  const isFullyPaid = Boolean(
    invoice &&
    String(invoice.status).toLowerCase() === "paid" &&
    Number(invoice.outstanding_amount) <= 0
  );
  const isRefundPending = Boolean(
    invoice && String(invoice.status).toLowerCase() === "refund_pending"
  );
  const isClosed = Boolean(
    invoice && ["cancelled", "failed", "refunded", "partially_refunded"].includes(
      String(invoice.status).toLowerCase()
    )
  );

  const confirmEventsTicket = useCallback(async () => {
    if (!isFullyPaid || confirmed || busy) return;
    setBusy(true);
    setError(null);
    try {
      await onConfirmed();
      await SecureStore.deleteItemAsync(requestKeyStoreKey);
      setConfirmed(true);
      setNotice("Wallet confirmed full payment and Events has issued your ticket. Your entry QR is available in ticket history.");
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : "Wallet payment is recorded. Events has not yet confirmed ticket entitlement; do not pay again."
      );
      setNotice("Payment is not requested again. Retry verification after Wallet has completed reconciliation.");
    } finally {
      setBusy(false);
    }
  }, [isFullyPaid, confirmed, busy, onConfirmed]);

  const retryRefundVerification = useCallback(async () => {
    if (!isRefundPending || !onRefundPending || busy) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await onRefundPending();
      setNotice("Wallet has reconciled the refund. No Event ticket was issued.");
      await loadCheckout();
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : "Wallet has not confirmed the refund yet. Do not pay again; retry verification later."
      );
    } finally {
      setBusy(false);
    }
  }, [isRefundPending, onRefundPending, busy, loadCheckout]);

  const rotateAttemptKey = useCallback(async () => {
    const nextKey = newIdempotencyKey();
    await SecureStore.setItemAsync(requestKeyStoreKey, nextKey);
    setRequestKey(nextKey);
  }, [requestKeyStoreKey]);

  const pay = useCallback(async () => {
    if (!walletMethod || !pinStatus?.pin_set || pinStatus.locked || !paymentPin.trim() || !requestKey) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await walletClient.payMarketplaceInvoice({
        invoiceId,
        pin: paymentPin,
        idempotencyKey: requestKey,
      });
      setPaymentPin("");
      const latest = await walletClient.getMarketplaceInvoice(invoiceId);
      setInvoice(latest);
      if (String(latest.status).toLowerCase() === "paid" && Number(latest.outstanding_amount) <= 0) {
        await onConfirmed();
        await SecureStore.deleteItemAsync(requestKeyStoreKey);
        setConfirmed(true);
        setNotice("Wallet confirmed full payment and Events has issued your ticket. Your entry QR is available in ticket history.");
      } else {
        setNotice(
          result.status === "paid"
            ? "Wallet recorded payment. Events is waiting for fully reconciled settlement before issuing the ticket."
            : `Wallet invoice status: ${latest.status}. No Event ticket has been issued yet.`
        );
      }
    } catch (e) {
      const code = e && typeof e === "object" && "code" in e
        ? String((e as { code?: unknown }).code ?? "")
        : "";
      setError(
        e instanceof Error
          ? e.message
          : "Wallet could not confirm this payment. Refresh the invoice before trying again."
      );
      // A definitive rejected attempt is terminal in Wallet. Rotate only for
      // these known errors; retain the same key for uncertain network outcomes.
      if ([
        "transaction_pin_invalid",
        "insufficient_funds",
        "wallet_account_missing",
        "wallet_account_unavailable",
        "attempt_not_retriable",
      ].includes(code)) {
        try {
          await rotateAttemptKey();
        } catch {
          setError("Wallet rejected the previous attempt. Secure storage could not prepare a new request key, so payment remains disabled until the app can safely save it.");
          setRequestKey(null);
        }
      }
      try {
        const latest = await walletClient.getMarketplaceInvoice(invoiceId);
        setInvoice(latest);
        if (String(latest.status).toLowerCase() === "paid" && Number(latest.outstanding_amount) <= 0) {
          setNotice("Wallet shows full payment. Verify the Event ticket; do not pay again.");
        }
      } catch {
        // The next explicit refresh resolves the authoritative invoice state.
      }
    } finally {
      setPaymentPin("");
      setBusy(false);
    }
  }, [walletMethod, pinStatus, paymentPin, invoiceId, requestKey, onConfirmed, rotateAttemptKey]);

  const updatePin = useCallback(async () => {
    if (!newPin.trim() || newPin !== confirmPin) {
      setError("Enter matching new transaction PINs.");
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await walletClient.setPin({
        pin: newPin,
        confirm_pin: confirmPin,
        ...(pinStatus?.pin_set
          ? { current_pin: currentPin }
          : { password: accountPassword }),
      });
      setNewPin("");
      setConfirmPin("");
      setCurrentPin("");
      setAccountPassword("");
      const status = await walletClient.getPinStatus();
      setPinStatus(status);
      setNotice("Wallet transaction PIN saved. Continue with payment below.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Wallet could not update your transaction PIN.");
    } finally {
      setBusy(false);
    }
  }, [newPin, confirmPin, pinStatus, currentPin, accountPassword]);

  return (
    <Panel>
      <SectionTitle>Wallet checkout</SectionTitle>
      <Text style={{ color: colors.text.muted, lineHeight: 20 }}>
        {eventName} · {ticketName}
      </Text>
      <Text style={{ color: colors.text.muted, fontSize: 12 }}>
        Event purchase reference: {purchaseReference}
      </Text>
      {bookerAlreadyRegistered ? (
        <Text style={{ color: colors.brand.green, lineHeight: 18 }}>
          Your own ticket is already registered. This Wallet invoice covers only the additional guest tickets.
        </Text>
      ) : null}
      {loading ? (
        <ActivityIndicator color={colors.brand.green} />
      ) : !invoice ? (
        <View style={{ gap: spacing.sm }}>
          {error ? <Text style={{ color: "#9A342D" }}>{error}</Text> : null}
          <WalletButton label="Retry Wallet invoice" onPress={() => void loadCheckout()} />
        </View>
      ) : (
        <View style={{ gap: spacing.md }}>
          <View style={{ gap: 4 }}>
            <Text style={{ color: colors.text.muted, fontSize: 12 }}>Invoice amount</Text>
            <Text style={{ color: colors.text.ink, fontWeight: "900", fontSize: 23 }}>
              {invoice.amount} {invoice.currency}
            </Text>
            <Text style={{ color: colors.text.muted }}>
              Outstanding: {invoice.outstanding_amount} {invoice.currency}
            </Text>
            <StatusPill tone={isFullyPaid ? "green" : "gold"}>{invoice.status}</StatusPill>
          </View>

          {isRefundPending ? (
            <View style={{ gap: spacing.sm }}>
              <Text style={{ color: "#9A342D", lineHeight: 20 }}>
                Wallet has already started a refund for this Event purchase. No further payment can be made. Verify the same refund request with Wallet; do not create another purchase.
              </Text>
              <WalletButton
                label={busy ? "Checking Wallet refund…" : "Retry refund verification"}
                onPress={() => void retryRefundVerification()}
                disabled={busy || !onRefundPending}
              />
              <WalletButton
                label="Refresh invoice"
                onPress={() => void loadCheckout()}
                secondary
                disabled={busy}
              />
            </View>
          ) : optionsLoading ? (
            <View style={{ gap: spacing.sm }}>
              <ActivityIndicator color={colors.brand.green} />
              <Text style={{ color: colors.text.muted, lineHeight: 20 }}>
                Loading Wallet-approved payment options. Your invoice is already available above.
              </Text>
            </View>
          ) : isClosed ? (
            <View style={{ gap: spacing.sm }}>
              <Text style={{ color: "#9A342D", lineHeight: 20 }}>
                {String(invoice?.status).toLowerCase() === "refunded"
                  ? "Wallet confirmed a full refund for this Event purchase. No ticket or entry QR was issued. Refresh ticket history for the final Event status."
                  : "This Wallet invoice is closed and cannot be paid again. Refresh your Event ticket history to see whether Events cancelled the pending purchase."}
              </Text>
              <WalletButton label="Refresh invoice" onPress={() => void loadCheckout()} secondary disabled={busy} />
            </View>
          ) : isFullyPaid ? (
            <View style={{ gap: spacing.sm }}>
              <Text style={{ color: colors.text.ink, lineHeight: 20 }}>
                Wallet shows the full invoice as paid. Events must still verify the reconciled invoice and confirm ticket entitlement.
              </Text>
              <WalletButton
                label={busy ? "Verifying Event ticket…" : confirmed ? "Ticket confirmed" : "Verify and issue Event ticket"}
                onPress={() => void confirmEventsTicket()}
                disabled={busy || confirmed}
              />
              <WalletButton label="Refresh invoice" secondary onPress={() => void loadCheckout()} disabled={busy} />
            </View>
          ) : !walletMethod ? (
            <View style={{ gap: spacing.sm }}>
              <Text style={{ color: colors.text.muted, lineHeight: 20 }}>
                Wallet has not confirmed an available collection method for this invoice. No payment has been attempted. External providers are not offered unless Wallet has implemented and enabled them.
              </Text>
              <WalletButton label="Refresh available methods" onPress={() => void loadCheckout()} disabled={busy} />
            </View>
          ) : pinStatusError ? (
            <View style={{ gap: spacing.sm }}>
              <Text style={{ color: "#9A342D", lineHeight: 20 }}>
                Wallet could not verify your transaction PIN status. No PIN setup or payment was attempted.
              </Text>
              <WalletButton label="Retry Wallet checks" onPress={() => void loadCheckout()} secondary disabled={busy} />
            </View>
          ) : pinStatus?.locked ? (
            <Text style={{ color: "#9A342D", lineHeight: 20 }}>
              Your Wallet transaction PIN is locked. No payment was attempted. Follow Wallet account recovery before continuing.
            </Text>
          ) : !pinStatus?.pin_set ? (
            <WalletPin
              pinStatus={pinStatus}
              newPin={newPin}
              confirmPin={confirmPin}
              currentPin={currentPin}
              accountPassword={accountPassword}
              busy={busy}
              error={error}
              notice={notice}
              onNewPinChange={setNewPin}
              onConfirmPinChange={setConfirmPin}
              onCurrentPinChange={setCurrentPin}
              onAccountPasswordChange={setAccountPassword}
              onUpdatePin={() => void updatePin()}
            />
          ) : (
            <View style={{ gap: spacing.sm }}>
              <View style={{ gap: 4 }}>
                <Text style={{ color: colors.text.ink, fontWeight: "800" }}>{walletMethod.label}</Text>
                <Text style={{ color: colors.text.muted, lineHeight: 18 }}>{walletMethod.description}</Text>
              </View>
              {requestKeyError ? (
                <Text style={{ color: "#9A342D", lineHeight: 19 }}>{requestKeyError}</Text>
              ) : null}
              <WalletField
                label="Wallet transaction PIN"
                value={paymentPin}
                onChangeText={setPaymentPin}
                placeholder="Enter your Wallet PIN"
                secureTextEntry
                keyboardType="numeric"
              />
              <WalletButton
                label={busy ? "Authorizing Wallet payment…" : `Pay ${invoice.outstanding_amount} ${invoice.currency}`}
                onPress={() => void pay()}
                disabled={busy || !paymentPin.trim() || !requestKey}
              />
              <WalletButton label="Refresh invoice" onPress={() => void loadCheckout()} secondary disabled={busy} />
            </View>
          )}

          {notice ? <Text style={{ color: colors.brand.green, lineHeight: 19 }}>{notice}</Text> : null}
          {error ? <Text style={{ color: "#9A342D", lineHeight: 19 }}>{error}</Text> : null}
          <Text style={{ color: colors.text.muted, fontSize: 11, lineHeight: 16 }}>
            The PIN is sent only to Wallet. Events receives the reconciled invoice outcome, never your PIN or payment credentials.
          </Text>
        </View>
      )}
      <WalletButton label="Back to event" secondary onPress={onClose} disabled={busy} />
    </Panel>
  );
}

export default MarketplaceInvoiceCheckout;
