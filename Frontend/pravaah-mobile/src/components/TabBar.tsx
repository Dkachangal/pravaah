import React, { useEffect, useState } from "react";
import { View, Pressable, Animated, Keyboard, Platform } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import * as Haptics from "expo-haptics";
import type { BottomTabBarProps } from "expo-router/build/layouts/Tabs";
import { useTheme } from "../lib/theme";
import { useStore } from "../lib/store";
import { Icon } from "./icons";
import { Txt } from "./ui";

const META: Record<string, { icon: string; label: string }> = {
  index: { icon: "pulse", label: "Heartbeat" },
  stats: { icon: "stats", label: "Stats" },
  chat: { icon: "chat", label: "Chat" },
  flow: { icon: "flow", label: "Flow" },
};

export function TabBar({ state, emitter, navigateToTab }: BottomTabBarProps) {
  const t = useTheme();
  const insets = useSafeAreaInsets();
  const [w, setW] = useState(0);
  const [kb, setKb] = useState(false);
  const [x] = useState(() => new Animated.Value(state.index));
  const unread = useStore((s) => s.messages.filter((m) => m.role === "PRAVAAH" && m.ts > s.meta.seenChatTs).length);

  useEffect(() => {
    Animated.spring(x, { toValue: state.index, friction: 7, tension: 90, useNativeDriver: true }).start();
  }, [state.index, x]);

  useEffect(() => {
    const a = Keyboard.addListener(Platform.OS === "ios" ? "keyboardWillShow" : "keyboardDidShow", () => setKb(true));
    const b = Keyboard.addListener(Platform.OS === "ios" ? "keyboardWillHide" : "keyboardDidHide", () => setKb(false));
    return () => { a.remove(); b.remove(); };
  }, []);

  if (kb) return null;
  const n = state.routes.length;
  const slot = w / n;

  return (
    <View pointerEvents="box-none" style={{ position: "absolute", left: 0, right: 0, bottom: Math.max(insets.bottom, 12) + 4, alignItems: "center" }}>
      <View
        onLayout={(e) => setW(e.nativeEvent.layout.width - 12)}
        style={{
          width: "92%", maxWidth: 430, height: 66, borderRadius: 33, backgroundColor: t.tabBg, padding: 6, flexDirection: "row",
          shadowColor: "#000", shadowOpacity: 0.35, shadowRadius: 18, shadowOffset: { width: 0, height: 10 }, elevation: 14,
          borderWidth: 1, borderColor: "rgba(130,150,255,0.18)",
        }}
      >
        {w > 0 ? (
          <Animated.View
            style={{
              position: "absolute", top: 6, left: 6, width: slot, height: 54, borderRadius: 27, backgroundColor: t.yellow,
              transform: [{ translateX: x.interpolate({ inputRange: [0, Math.max(1, n - 1)], outputRange: [0, slot * Math.max(1, n - 1)] }) }],
            }}
          />
        ) : null}
        {state.routes.map((route, i) => {
          const m = META[route.name] || { icon: "pulse", label: route.name };
          const focused = state.index === i;
          const onPress = () => {
            const ev = emitter.emit({ type: "tabPress", target: route.key, canPreventDefault: true });
            if (!focused && !ev.defaultPrevented) {
              Haptics.selectionAsync().catch(() => {});
              navigateToTab(route.key);
            }
          };
          return (
            <Pressable key={route.key} onPress={onPress} accessibilityRole="tab" accessibilityState={{ selected: focused }} style={{ flex: 1, height: 54, alignItems: "center", justifyContent: "center", flexDirection: "row", gap: 4, paddingHorizontal: 4 }}>
              <Icon name={m.icon} size={18} color={focused ? t.onYellow : "#C9D0F5"} stroke={focused ? 2.4 : 1.9} />
              {focused ? <Txt w="b" size={11.5} color={t.onYellow} numberOfLines={1} adjustsFontSizeToFit minimumFontScale={0.8}>{m.label}</Txt> : null}
              {route.name === "chat" && unread > 0 && !focused ? (
                <View style={{ position: "absolute", top: 10, right: slot / 2 - 18, minWidth: 16, height: 16, borderRadius: 8, backgroundColor: t.pink, alignItems: "center", justifyContent: "center", paddingHorizontal: 4 }}>
                  <Txt w="b" size={9} color="#fff">{unread > 9 ? "9+" : unread}</Txt>
                </View>
              ) : null}
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}
