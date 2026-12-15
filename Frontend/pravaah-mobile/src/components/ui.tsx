import React, { useEffect, useState } from "react";
import {
  View, Text, Pressable, ScrollView, RefreshControl, Animated, Easing, StyleSheet,
  TextProps, ViewStyle, StyleProp,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { router } from "expo-router";
import * as Haptics from "expo-haptics";
import Svg, { Circle } from "react-native-svg";
import { useTheme, F, Theme } from "../lib/theme";
import { useStore, syncNow } from "../lib/store";
import { ago } from "../lib/format";
import { Icon } from "./icons";

export const TAB_SPACE = 118;

export function Txt({ w = "r", size = 15, color, style, ...rest }: TextProps & { w?: keyof typeof F; size?: number; color?: string }) {
  const t = useTheme();
  return <Text {...rest} style={[{ fontFamily: F[w], fontSize: size, color: color || t.text, letterSpacing: size > 26 ? -0.8 : 0 }, style]} />;
}

export function Card({ children, style, tone = "card", onPress }: { children: React.ReactNode; style?: StyleProp<ViewStyle>; tone?: "card" | "yellow" | "cobalt" | "ink"; onPress?: () => void }) {
  const t = useTheme();
  const bg = tone === "yellow" ? t.yellow : tone === "cobalt" ? t.cobalt : tone === "ink" ? t.card2 : t.card;
  const body = (
    <View style={[{ backgroundColor: bg, borderRadius: 26, padding: 18, borderWidth: tone === "card" ? StyleSheet.hairlineWidth : 0, borderColor: t.line, overflow: "hidden" }, style]}>
      {children}
    </View>
  );
  if (!onPress) return body;
  return <Pressable onPress={onPress} style={({ pressed }) => ({ transform: [{ scale: pressed ? 0.98 : 1 }] })}>{body}</Pressable>;
}

export function Chip({ label, color, bg, icon }: { label: string; color?: string; bg?: string; icon?: string }) {
  const t = useTheme();
  const c = color || t.text;
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 6, paddingHorizontal: 10, paddingVertical: 5, borderRadius: 99, backgroundColor: bg || t.card2, alignSelf: "flex-start" }}>
      {icon ? <Icon name={icon} size={13} color={c} /> : <View style={{ width: 6, height: 6, borderRadius: 3, backgroundColor: c }} />}
      <Txt w="m" size={12} color={c}>{label}</Txt>
    </View>
  );
}

export function Kicker({ children, color }: { children: React.ReactNode; color?: string }) {
  const t = useTheme();
  return <Txt w="s" size={11} color={color || t.sub} style={{ letterSpacing: 1.6, textTransform: "uppercase" }}>{children}</Txt>;
}

export function Section({ title, right, children }: { title: string; right?: React.ReactNode; children: React.ReactNode }) {
  return (
    <View style={{ marginTop: 26 }}>
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", marginBottom: 12, paddingHorizontal: 4 }}>
        <Kicker>{title}</Kicker>
        {right}
      </View>
      {children}
    </View>
  );
}

export function Empty({ text }: { text: string }) {
  const t = useTheme();
  return (
    <View style={{ padding: 18, borderRadius: 20, borderWidth: 1, borderStyle: "dashed", borderColor: t.line, alignItems: "center" }}>
      <Txt size={13} color={t.sub} style={{ textAlign: "center" }}>{text}</Txt>
    </View>
  );
}

function RefreshBall() {
  const t = useTheme();
  const syncing = useStore((s) => s.syncing);
  const [spin] = useState(() => new Animated.Value(0));
  const [bounce] = useState(() => new Animated.Value(0));
  useEffect(() => {
    if (!syncing) { spin.stopAnimation(); spin.setValue(0); return; }
    const loop = Animated.loop(Animated.timing(spin, { toValue: 1, duration: 900, easing: Easing.linear, useNativeDriver: true }));
    loop.start();
    return () => loop.stop();
  }, [syncing, spin]);
  const press = () => {
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium).catch(() => {});
    Animated.sequence([
      Animated.timing(bounce, { toValue: -8, duration: 120, useNativeDriver: true }),
      Animated.spring(bounce, { toValue: 0, friction: 3, tension: 160, useNativeDriver: true }),
    ]).start();
    syncNow("manual");
  };
  const rot = spin.interpolate({ inputRange: [0, 1], outputRange: ["0deg", "360deg"] });
  return (
    <Pressable onPress={press} hitSlop={8} accessibilityLabel="Refresh from worker">
      <Animated.View style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: t.yellow, alignItems: "center", justifyContent: "center", transform: [{ translateY: bounce }, { rotate: rot }] }}>
        <Icon name="refresh" size={20} color={t.onYellow} stroke={2.4} />
      </Animated.View>
    </Pressable>
  );
}

export function Header() {
  const t = useTheme();
  const snap = useStore((s) => s.snap);
  const err = useStore((s) => s.error);
  const syncing = useStore((s) => s.syncing);
  const sub = syncing ? "reading worker…" : err ? `offline · ${err}` : snap ? `synced ${ago(snap.syncedAt)}` : "not synced yet — tap the ball";
  return (
    <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingHorizontal: 20, paddingTop: 6, paddingBottom: 10 }}>
      <View style={{ flex: 1 }}>
        <View style={{ flexDirection: "row", alignItems: "flex-end" }}>
          <Txt w="b" size={30}>pravaah</Txt>
          <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: t.yellow, marginLeft: 3, marginBottom: 9 }} />
        </View>
        <Txt size={12} color={err && !syncing ? t.red : t.sub} numberOfLines={1}>{sub}</Txt>
      </View>
      <Pressable onPress={() => router.push("/settings")} hitSlop={8} style={{ width: 44, height: 44, borderRadius: 22, borderWidth: 1, borderColor: t.line, alignItems: "center", justifyContent: "center", marginRight: 10 }}>
        <Icon name="gear" size={20} color={t.text} />
      </Pressable>
      <RefreshBall />
    </View>
  );
}

/** Decorative ripple rings echoing the icon */
export function Ripples({ t }: { t: Theme }) {
  return (
    <View pointerEvents="none" style={StyleSheet.absoluteFill}>
      <Svg width="100%" height={420} viewBox="0 0 400 420" style={{ position: "absolute", top: -120, right: -140 }}>
        {[90, 160, 240, 330].map((r, i) => (
          <Circle key={r} cx={340} cy={160} r={r} stroke={t.cobalt} strokeOpacity={0.13 - i * 0.025} strokeWidth={2} fill="none" />
        ))}
      </Svg>
    </View>
  );
}

export function Screen({ index, title, children }: { index: string; title: string; children: React.ReactNode }) {
  const t = useTheme();
  const insets = useSafeAreaInsets();
  const syncing = useStore((s) => s.syncing);
  return (
    <View style={{ flex: 1, backgroundColor: t.bg, paddingTop: insets.top }}>
      <Ripples t={t} />
      <Header />
      <ScrollView
        contentContainerStyle={{ paddingHorizontal: 16, paddingBottom: TAB_SPACE + insets.bottom }}
        showsVerticalScrollIndicator={false}
        refreshControl={<RefreshControl refreshing={syncing} onRefresh={() => syncNow("manual")} tintColor={t.yellow} colors={[t.cobalt]} progressBackgroundColor={t.card} />}
      >
        <View style={{ flexDirection: "row", alignItems: "baseline", gap: 10, paddingHorizontal: 4, marginTop: 8, marginBottom: 14 }}>
          <Txt w="b" size={13} color={t.cobalt}>{index}</Txt>
          <Txt w="b" size={40} style={{ lineHeight: 44 }}>{title}</Txt>
        </View>
        {children}
      </ScrollView>
    </View>
  );
}
