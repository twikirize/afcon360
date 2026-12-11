import React, { useCallback, useEffect, useState } from "react";
import {
  ActivityIndicator,
  BackHandler,
  Keyboard,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { palette } from "@afcon360/mobile-ui";
import { MobileAuthError } from "@afcon360/mobile-core";
import { authClient } from "../../services/api";

/**
 * Rider rating for a completed trip.
 *
 * Same contract as the web control on /transport/rides/<reference>: the rider
 * submits stars, a required safety answer, an optional comment and an optional
 * safety-concern report. Booking, driver and rater identity come from the
 * server, never from this payload (one rating per trip; the server answers 409
 * when a trip is already rated).
 */
export type RiderRating = {
  overall_rating: number;
  felt_safe?: boolean | null;
  review_text?: string | null;
  safety_concern_reported?: boolean;
  safety_concern_details?: string | null;
  created_at?: string | null;
};

type RideRatingSheetProps = {
  bookingReference: string;
  driverName: string;
  /** The rider's existing rating for this trip, when there is one. */
  existing: RiderRating | null;
  onClose: () => void;
  /** A rating was stored; the screen adopts it and refreshes the driver score. */
  onSubmitted: (rating: RiderRating, safetyReviewRequired: boolean) => void;
  /** The server says this trip is already rated; re-read it from the booking. */
  onAlreadyRated: () => void;
};

const STAR_VALUES = [1, 2, 3, 4, 5];
const REVIEW_TEXT_MAX = 2000;
const CONCERN_TEXT_MAX = 2000;

function StarRow({ value }: { value: number }) {
  return (
    <View style={styles.starRow} accessibilityRole="text"
      accessibilityLabel={`${value} out of 5 stars`}>
      {STAR_VALUES.map(star => (
        <Text key={star} style={[styles.starGlyph, star <= value ? styles.starOn : styles.starOff]}>
          ★
        </Text>
      ))}
    </View>
  );
}

export function RideRatingSheet({
  bookingReference,
  driverName,
  existing,
  onClose,
  onSubmitted,
  onAlreadyRated
}: RideRatingSheetProps) {
  const insets = useSafeAreaInsets();
  const [selected, setSelected] = useState(existing?.overall_rating ?? 0);
  const [feltSafe, setFeltSafe] = useState<boolean | null>(
    existing?.felt_safe == null ? null : Boolean(existing.felt_safe)
  );
  const [comment, setComment] = useState(existing?.review_text ?? "");
  const [concern, setConcern] = useState(Boolean(existing?.safety_concern_reported));
  const [concernDetails, setConcernDetails] = useState(existing?.safety_concern_details ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const readOnly = existing != null;

  useEffect(() => {
    const subscription = BackHandler.addEventListener("hardwareBackPress", () => {
      onClose();
      return true;
    });
    return () => subscription.remove();
  }, [onClose]);

  const submit = useCallback(async () => {
    if (!selected || feltSafe == null) {
      setError(selected
        ? "Answer whether you felt safe before sending your rating."
        : "Choose a star rating before sending.");
      return;
    }
    Keyboard.dismiss();
    setBusy(true);
    setError(null);
    try {
      const response = await authClient.request<{
        success: boolean;
        data?: {
          rating?: RiderRating;
          safety_review_required?: boolean;
        };
      }>(
        "/api/mobile/v1/transport/rides/" + encodeURIComponent(bookingReference) + "/rating",
        {
          method: "POST",
          body: {
            overall_rating: selected,
            felt_safe: feltSafe,
            review_text: comment.trim() ? comment.trim() : null,
            safety_concern_reported: concern,
            safety_concern_details: concern && concernDetails.trim() ? concernDetails.trim() : null
          }
        }
      );
      const rating = response.data?.rating;
      if (!response.success || !rating) {
        throw new MobileAuthError("AFCON360 could not save your rating. Please try again.");
      }
      onSubmitted(rating, Boolean(response.data?.safety_review_required));
    } catch (e) {
      if (e instanceof MobileAuthError && e.code === "rating_already_submitted") {
        // The trip already carries a rating (submitted here or on the website).
        // Show the stored one instead of asking the rider to try again.
        onAlreadyRated();
        return;
      }
      setError(e instanceof Error ? e.message : "AFCON360 could not save your rating.");
    } finally {
      setBusy(false);
    }
  }, [bookingReference, comment, concern, concernDetails, feltSafe, onAlreadyRated, onSubmitted, selected]);

  return (
    <View style={styles.layer}>
      <Pressable accessibilityRole="button" accessibilityLabel="Close the rating sheet"
        onPress={onClose} style={StyleSheet.absoluteFill} />
      <KeyboardAvoidingView
        behavior={Platform.OS === "ios" ? "padding" : undefined}
        style={[styles.stack, { paddingBottom: insets.bottom + 12 }]}
      >
        <View style={styles.panel} accessibilityViewIsModal>
          <View style={styles.headerRow}>
            <Text style={styles.title}>
              {readOnly ? "Your rating" : "Rate your driver"}
            </Text>
            <Pressable accessibilityRole="button" accessibilityLabel="Close"
              onPress={onClose} hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
              style={styles.closeButton}>
              <Text style={styles.closeGlyph}>×</Text>
            </Pressable>
          </View>
          <Text style={styles.subtitle}>{driverName}</Text>

          {readOnly ? (
            <>
              <StarRow value={Number(existing?.overall_rating ?? 0)} />
              <Text style={styles.answerLine}>
                {existing?.overall_rating != null ? `${existing.overall_rating}/5 · ` : ""}
                {existing?.felt_safe == null
                  ? "No safety answer recorded"
                  : existing.felt_safe
                    ? "You felt safe"
                    : "You did not feel safe"}
              </Text>
              {existing?.review_text ? (
                <Text style={styles.reviewText}>“{existing.review_text}”</Text>
              ) : null}
              {existing?.safety_concern_reported ? (
                <Text style={styles.safetyNote}>Your safety concern was sent for review.</Text>
              ) : null}
              <Text style={styles.metaText}>
                One rating per trip, so it can’t be changed here. Use “Report an incident”
                for anything that needs a person.
              </Text>
              <Pressable accessibilityRole="button" onPress={onClose}
                style={({ pressed }) => [styles.primaryButton, pressed && styles.pressed]}>
                <Text style={styles.primaryButtonText}>Close</Text>
              </Pressable>
            </>
          ) : (
            <ScrollView style={styles.formScroll} keyboardShouldPersistTaps="handled"
              showsVerticalScrollIndicator={false}>
              <Text style={styles.fieldLabel}>Overall rating</Text>
              <View style={styles.starRow}>
                {STAR_VALUES.map(star => (
                  <Pressable key={star} accessibilityRole="button"
                    accessibilityLabel={`Rate ${star} out of 5`}
                    accessibilityState={{ selected: star === selected }}
                    onPress={() => { setSelected(star); setError(null); }}
                    hitSlop={{ top: 8, bottom: 8, left: 4, right: 4 }}
                    style={styles.starButton}>
                    <Text style={[styles.starGlyph, star <= selected ? styles.starOn : styles.starOff]}>
                      ★
                    </Text>
                  </Pressable>
                ))}
              </View>

              <Text style={styles.fieldLabel}>Did you feel safe during this trip?</Text>
              <View style={styles.choiceRow}>
                {[{ label: "Yes", value: true }, { label: "No", value: false }].map(option => {
                  const active = feltSafe === option.value;
                  return (
                    <Pressable key={option.label} accessibilityRole="button"
                      accessibilityLabel={`I ${option.value ? "did" : "did not"} feel safe`}
                      accessibilityState={{ selected: active }}
                      onPress={() => { setFeltSafe(option.value); setError(null); }}
                      style={[styles.choice, active && styles.choiceActive]}>
                      <Text style={[styles.choiceText, active && styles.choiceTextActive]}>
                        {option.label}
                      </Text>
                    </Pressable>
                  );
                })}
              </View>

              <Text style={styles.fieldLabel}>Tell us about the trip (optional)</Text>
              <TextInput style={styles.input} value={comment} onChangeText={setComment}
                multiline maxLength={REVIEW_TEXT_MAX} textAlignVertical="top"
                placeholder="How was the pickup, the drive and the drop-off?"
                placeholderTextColor="#8A968D" accessibilityLabel="Comment about this trip" />

              <Pressable accessibilityRole="checkbox"
                accessibilityState={{ checked: concern }}
                onPress={() => setConcern(value => !value)}
                style={[styles.choice, styles.checkbox, concern && styles.choiceActive]}>
                <Text style={[styles.checkboxGlyph, concern && styles.checkboxGlyphOn]}>
                  {concern ? "✓" : "○"}
                </Text>
                <Text style={[styles.choiceText, concern && styles.choiceTextActive]}>
                  Report a safety concern
                </Text>
              </Pressable>
              {concern ? (
                <>
                  <TextInput style={[styles.input, styles.inputTall]} value={concernDetails}
                    onChangeText={setConcernDetails} multiline maxLength={CONCERN_TEXT_MAX}
                    textAlignVertical="top"
                    placeholder="What happened? Include the part of the trip it affected."
                    placeholderTextColor="#8A968D"
                    accessibilityLabel="Safety concern details" />
                  <Text style={styles.metaText}>
                    Concerns go to the safety review queue. In an emergency, contact local services.
                  </Text>
                </>
              ) : null}

              {error ? (
                <Text accessibilityRole="alert" style={styles.errorText}>{error}</Text>
              ) : null}
              <Text style={styles.metaText}>
                One rating per trip. Your comment is attached to this ride record only.
              </Text>

              <Pressable accessibilityRole="button"
                accessibilityState={{ disabled: busy || !selected || feltSafe == null }}
                disabled={busy || !selected || feltSafe == null}
                onPress={() => void submit()}
                style={({ pressed }) => [
                  styles.primaryButton,
                  (busy || !selected || feltSafe == null) && styles.primaryButtonDisabled,
                  pressed && styles.pressed
                ]}>
                {busy ? (
                  <ActivityIndicator color="#FFFFFF" size="small" />
                ) : (
                  <Text style={styles.primaryButtonText}>Send rating</Text>
                )}
              </Pressable>
            </ScrollView>
          )}
        </View>
      </KeyboardAvoidingView>
    </View>
  );
}

const styles = StyleSheet.create({
  layer: {
    position: "absolute",
    top: 0,
    left: 0,
    right: 0,
    bottom: 0,
    zIndex: 20,
    backgroundColor: "rgba(9,38,22,0.38)",
  },
  stack: { flex: 1, justifyContent: "flex-end", paddingHorizontal: 12 },
  panel: {
    gap: 8,
    paddingHorizontal: 16,
    paddingTop: 14,
    paddingBottom: 14,
    borderRadius: 22,
    backgroundColor: palette.surface,
    borderWidth: 1,
    borderColor: palette.border,
    maxHeight: "86%",
  },
  headerRow: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 10 },
  title: { flexShrink: 1, color: palette.ink, fontSize: 17, fontWeight: "800" },
  closeButton: { padding: 4 },
  closeGlyph: { color: palette.muted, fontSize: 22, lineHeight: 24, fontWeight: "800" },
  subtitle: { color: palette.muted, fontSize: 13, fontWeight: "700" },
  formScroll: { flexGrow: 0 },
  fieldLabel: { color: palette.ink, fontSize: 13, fontWeight: "800", marginTop: 12 },
  starRow: { flexDirection: "row", alignItems: "center", gap: 4, marginTop: 6 },
  starButton: { width: 44, alignItems: "center", justifyContent: "center", paddingVertical: 2 },
  starGlyph: { fontSize: 28, lineHeight: 32 },
  starOn: { color: "#EA580C" },
  starOff: { color: "#CBD5E1" },
  choiceRow: { flexDirection: "row", gap: 10, marginTop: 8 },
  choice: {
    flex: 1,
    minHeight: 46,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 8,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: palette.border,
    backgroundColor: "#F7FAF8",
    paddingHorizontal: 12,
  },
  checkbox: { flex: 0, alignSelf: "flex-start", justifyContent: "flex-start", marginTop: 12, paddingHorizontal: 14 },
  checkboxGlyph: { color: palette.muted, fontSize: 15, fontWeight: "900" },
  checkboxGlyphOn: { color: palette.green },
  choiceActive: { borderColor: palette.green, backgroundColor: palette.greenSoft },
  choiceText: { color: "#334155", fontSize: 14, fontWeight: "700" },
  choiceTextActive: { color: palette.greenDark },
  answerLine: { color: palette.ink, fontSize: 13, fontWeight: "700" },
  input: {
    minHeight: 84,
    marginTop: 8,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: palette.border,
    backgroundColor: "#F7FAF8",
    paddingHorizontal: 12,
    paddingVertical: 10,
    color: palette.ink,
    fontSize: 14,
  },
  inputTall: { minHeight: 74 },
  reviewText: { color: palette.ink, fontSize: 14, lineHeight: 21 },
  safetyNote: { color: "#92400E", fontSize: 12, lineHeight: 18 },
  errorText: { color: "#B3261E", fontSize: 12, lineHeight: 18, fontWeight: "700", marginTop: 10 },
  metaText: { color: palette.muted, fontSize: 11, lineHeight: 16, marginTop: 8 },
  primaryButton: {
    minHeight: 50,
    marginTop: 14,
    alignItems: "center",
    justifyContent: "center",
    borderRadius: 15,
    backgroundColor: palette.green,
    paddingHorizontal: 16,
  },
  primaryButtonDisabled: { backgroundColor: "#9AA9A0" },
  primaryButtonText: { color: "#FFFFFF", fontSize: 15, fontWeight: "900" },
  pressed: { opacity: 0.86 },
});

export default RideRatingSheet;
