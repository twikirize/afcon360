import React from "react";
import type { ComponentRef, ReactNode, RefObject } from "react";
import { StyleSheet, View } from "react-native";
import type { StyleProp, ViewStyle } from "react-native";
import { BlurView } from "expo-blur";
import { LinearGradient } from "expo-linear-gradient";

type GlassViewProps = {
  children: ReactNode;
  style?: StyleProp<ViewStyle>;
  contentStyle?: StyleProp<ViewStyle>;
  radius?: number;
  dark?: boolean;
  blurAmount?: number;
  blurTarget?: RefObject<ComponentRef<typeof View>>;
  /** Overrides the base wash. Panels that carry small text over a map use a
   *  stronger tint so the copy stays legible on devices without native blur. */
  tint?: string;
};

/**
 * Reusable frosted surface. The tint and sheen remain visible as a fallback
 * on platforms where native backdrop blur is unavailable.
 */
export function GlassView({
  children,
  style,
  contentStyle,
  radius = 24,
  dark = false,
  blurAmount = 22,
  blurTarget,
  tint: tintOverride,
}: GlassViewProps) {
  const tint = tintOverride ?? (dark ? "rgba(10,16,26,0.45)" : "rgba(255,255,255,0.52)");
  const sheen: [string, string] = dark
    ? ["rgba(255,255,255,0.18)", "rgba(255,255,255,0.02)"]
    : ["rgba(255,255,255,0.70)", "rgba(255,255,255,0.08)"];
  const edge = dark ? "rgba(255,255,255,0.18)" : "rgba(255,255,255,0.86)";

  return (
    <View style={[styles.shadow, { borderRadius: radius }, style]}>
      <View style={[styles.clip, { borderRadius: radius }]}>
        <View pointerEvents="none" style={[StyleSheet.absoluteFill, { backgroundColor: tint }]} />
        <BlurView
          pointerEvents="none"
          style={StyleSheet.absoluteFill}
          tint={dark ? "dark" : "light"}
          intensity={blurAmount}
          blurTarget={blurTarget}
          blurMethod="dimezisBlurViewSdk31Plus"
          blurReductionFactor={2}
        />
        <LinearGradient
          pointerEvents="none"
          colors={sheen}
          start={{ x: 0, y: 0 }}
          end={{ x: 1, y: 1 }}
          style={StyleSheet.absoluteFill}
        />
        <View pointerEvents="none" style={styles.topHighlight} />
        <View
          pointerEvents="none"
          style={[
            StyleSheet.absoluteFill,
            { borderRadius: radius, borderWidth: 1, borderColor: edge },
          ]}
        />
        <View style={[styles.content, contentStyle]}>{children}</View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  shadow: {
    shadowColor: "#10291C",
    shadowOpacity: 0.14,
    shadowRadius: 22,
    shadowOffset: { width: 0, height: 9 },
    elevation: 7,
  },
  clip: { flex: 1, overflow: "hidden" },
  content: { flex: 1 },
  topHighlight: {
    position: "absolute",
    top: 0,
    left: 1,
    right: 1,
    height: 1.5,
    backgroundColor: "rgba(255,255,255,0.94)",
  },
});

export default GlassView;
