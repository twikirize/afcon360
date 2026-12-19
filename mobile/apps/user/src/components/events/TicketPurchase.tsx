import React from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { colors, spacing, radii, typography } from "../../theme/tokens";
import {
  PamojaPanel as Panel,
  PamojaSectionTitle as SectionTitle,
} from "../PamojaScreen";
import type { NativeEventTicketType, NativeEventDetail, WalletAccount } from "@afcon360/mobile-core";

type TicketPurchaseProps = {
  event: NativeEventDetail;
  ticket: NativeEventTicketType;
  selectedAccount: WalletAccount | undefined;
  busy: boolean;
  onClose: () => void;
  onPurchase: (ticket: NativeEventTicketType) => void;
  onSetBusy: (busy: boolean) => void;
};

/**
 * Paid Events checkout is deliberately fail-closed until the separate
 * Events backend prerequisite proves server-side PIN authorization,
 * payment settlement, reconciliation and confirmed ticket issuance.
 *
 * Keep this guard at the component boundary so a future screen cannot
 * accidentally restore the old Transport payment-options / unverified
 * Events purchase path by mounting this component.
 */
export function TicketPurchase({ event, ticket, onClose }: TicketPurchaseProps) {
  return (
    <Panel>
      <SectionTitle>Paid ticket purchase unavailable</SectionTitle>
      <Text style={styles.ticketName}>{ticket.name}</Text>
      <Text style={styles.eventName}>{event.name}</Text>
      <Text style={styles.price}>{ticketPrice(ticket)}</Text>

      <View style={styles.notice}>
        <Text style={styles.noticeTitle}>Secure checkout is not ready yet</Text>
        <Text style={styles.noticeText}>
          Paid ticket purchases are temporarily unavailable in the app. We will
          enable the Transaction PIN and payment steps only after Events can
          verify your PIN securely on the server and confirm payment settlement
          before issuing your ticket.
        </Text>
        <Text style={styles.noticeText}>
          No payment has been attempted and no ticket has been purchased.
        </Text>
      </View>

      <Pressable
        accessibilityRole="button"
        onPress={onClose}
        style={styles.secondaryButton}
        hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
      >
        <Text style={styles.secondaryButtonText}>Back to event</Text>
      </Pressable>
    </Panel>
  );
}

function ticketPrice(ticket: NativeEventTicketType): string {
  const amount = Number(ticket.price);
  if (Number.isFinite(amount) && amount <= 0) return "Free";
  if (!Number.isFinite(amount)) return `${ticket.price} ${ticket.currency}`;
  return `${amount.toLocaleString(undefined, { maximumFractionDigits: 2 })} ${ticket.currency}`;
}

const styles = StyleSheet.create({
  ticketName: {
    color: colors.text.ink,
    fontWeight: "900",
    fontSize: 18,
  },
  eventName: {
    color: colors.text.muted,
    fontSize: 14,
  },
  price: {
    color: colors.text.ink,
    fontWeight: "800",
    fontSize: 16,
  },
  notice: {
    gap: spacing.sm,
    marginTop: spacing.md,
    padding: spacing.md,
    borderRadius: radii.lg,
    backgroundColor: colors.surface.canvas,
  },
  noticeTitle: {
    color: colors.text.ink,
    fontWeight: "800",
    fontSize: 14,
  },
  noticeText: {
    color: colors.text.muted,
    fontSize: typography.caption.fontSize,
    lineHeight: typography.caption.lineHeight,
  },
  secondaryButton: {
    alignSelf: "center",
    marginTop: spacing.md,
    paddingVertical: spacing.sm,
    paddingHorizontal: spacing.lg,
  },
  secondaryButtonText: {
    color: colors.brand.green,
    fontSize: 13,
    fontWeight: "800",
  },
});

export default TicketPurchase;
