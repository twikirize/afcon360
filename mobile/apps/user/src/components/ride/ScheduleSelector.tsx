import React from "react";
import { Pressable, Text, View, StyleSheet } from "react-native";
import { radii, homeDesign } from "../../theme/tokens";
import type { RideSchedule } from "./types";

const DEEP_FOREST = homeDesign.primaryGreenDark; // #064322

type ScheduleSelectorProps = {
  schedule: RideSchedule;
  onScheduleChange: (schedule: RideSchedule) => void;
  /** Opens the pickup-time editor. The editor itself is a pop-up owned by the
   *  screen, because the sheet is a fixed-height box with no scroll left in it. */
  onEditLater: () => void;
  resetCommitment: () => void;
};

export function ScheduleSelector({ schedule, onScheduleChange, onEditLater, resetCommitment }: ScheduleSelectorProps) {
  return (
    <View style={styles.segmentedContainer}>
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ selected: schedule === "now" }}
        onPress={() => { onScheduleChange("now"); resetCommitment(); }}
        style={[styles.segment, schedule === "now" && styles.segmentSelected, schedule === "now" && styles.segmentFirst]}
        hitSlop={{ top: 6, bottom: 6, left: 6, right: 6 }}
      >
        <Text style={[styles.segmentText, schedule === "now" && styles.segmentTextSelected]}>Now</Text>
      </Pressable>
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ selected: schedule === "later" }}
        accessibilityHint="Opens the pickup date and time editor"
        onPress={() => { onScheduleChange("later"); resetCommitment(); onEditLater(); }}
        style={[styles.segment, schedule === "later" && styles.segmentSelected, schedule === "later" && styles.segmentLast]}
        hitSlop={{ top: 6, bottom: 6, left: 6, right: 6 }}
      >
        <Text style={[styles.segmentText, schedule === "later" && styles.segmentTextSelected]}>Later</Text>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  segmentedContainer: {
    flexDirection: "row",
    backgroundColor: "rgba(6,67,34,0.05)",
    borderRadius: radii.xl,
    borderWidth: 1,
    borderColor: "rgba(6,67,34,0.1)",
    overflow: "hidden",
  },
  segment: {
    flex: 1,
    minHeight: 37,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: 11,
  },
  segmentFirst: { borderTopLeftRadius: radii.xl, borderBottomLeftRadius: radii.xl },
  segmentLast: { borderTopRightRadius: radii.xl, borderBottomRightRadius: radii.xl },
  segmentSelected: {
    backgroundColor: DEEP_FOREST,
    shadowColor: DEEP_FOREST,
    shadowOffset: { width: 0, height: 1 },
    shadowOpacity: 0.12,
    shadowRadius: 4,
    elevation: 2,
  },
  segmentText: {
    color: DEEP_FOREST,
    fontSize: 14,
    fontWeight: "800",
    letterSpacing: 0.2,
  },
  segmentTextSelected: {
    color: "#FFFFFF",
  },
});

export default ScheduleSelector;