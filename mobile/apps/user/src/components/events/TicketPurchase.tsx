import React from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { colors, spacing, radii, typography } from "../../theme/tokens";
import {
  PamojaPanel as Panel,
  PamojaSectionTitle as SectionTitle,
} from "../PamojaScreen";
import type { NativeEventTicketType, NativeEventDetail } from "@afcon360/mobile-core";

type Props = {
  event: NativeEventDetail;
  ticket: NativeEventTicketType;
  onClose: () => void;
};

/**
 * Paid Events checkout deliberately remains unavailable in the native User
 * app until the separate Events backend payment prerequisite is reviewed,
 * merged and proven. Never collect a PIN in this placeholder or imply that a
 * local PIN entry authorises a Wallet debit.
 */
export function TicketPurchase({ event, ticket, onClose }: Props) {
  return (
    <Panel>
      <SectionTitle>Paid ticket purchase unavailable</SectionTitle>
      <Text style={styles.ticketName}>{ticket.name}</Text>
      <Text style={styles.eventName}>{event.name}</Text>
      <Text style={styles.price}>{ticketPrice(ticket)}</Text>
      <View style={styles.notice}>
        <Text style={styles.noticeTitle}>Secure checkout is not ready yet</Text>
        <Text style={styles.noticeText}>
          Paid ticket purchases are temporarily unavailable in the app. Events
          checkout will be enabled only after server-side Transaction PIN
          authorization, payment settlement, retries and reconciliation have
          passed their separate backend review.
        </Text>
        <Text style={styles.noticeText}>
          No PIN was requested, no payment was attempted and no ticket was purchased.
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
