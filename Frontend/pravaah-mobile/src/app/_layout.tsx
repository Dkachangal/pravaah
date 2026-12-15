import React, { useEffect, useState } from "react";
import { Platform, View } from "react-native";
import { Stack, router } from "expo-router";
import * as SplashScreen from "expo-splash-screen";
import * as SystemUI from "expo-system-ui";
import * as Notifications from "expo-notifications";
import { StatusBar } from "expo-status-bar";
import { SafeAreaProvider } from "react-native-safe-area-context";
import {
  useFonts,
  SpaceGrotesk_400Regular,
  SpaceGrotesk_500Medium,
  SpaceGrotesk_600SemiBold,
  SpaceGrotesk_700Bold,
} from "@expo-google-fonts/space-grotesk";
import { bootstrap, getState, setBgStatus, useStore } from "../lib/store";
import { ensureNotifPermission, setBackgroundSync } from "../lib/background";
import { useTheme } from "../lib/theme";
import { IntroSplash } from "../components/IntroSplash";

SplashScreen.preventAutoHideAsync().catch(() => {});

function Shell() {
  const t = useTheme();
  const bgSync = useStore((s) => s.prefs.bgSync);
  const ready = useStore((s) => s.ready);

  useEffect(() => {
    SystemUI.setBackgroundColorAsync(t.bg).catch(() => {});
  }, [t.bg]);

  useEffect(() => {
    if (!ready) return;
    let live = true;
    (async () => {
      if (bgSync) await ensureNotifPermission(false);
      const st = await setBackgroundSync(bgSync);
      if (live) setBgStatus(st);
    })();
    return () => { live = false; };
  }, [bgSync, ready]);

  return (
    <>
      <StatusBar style={t.mode === "dark" ? "light" : "dark"} />
      <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: t.bg } }}>
        <Stack.Screen name="(tabs)" />
        <Stack.Screen name="settings" options={{ presentation: "modal", animation: "slide_from_bottom" }} />
      </Stack>
    </>
  );
}

export default function RootLayout() {
  const [fontsLoaded] = useFonts({
    SpaceGrotesk_400Regular,
    SpaceGrotesk_500Medium,
    SpaceGrotesk_600SemiBold,
    SpaceGrotesk_700Bold,
  });
  const ready = useStore((s) => s.ready);
  const [showIntro, setShowIntro] = useState(true);

  useEffect(() => {
    bootstrap();
  }, []);

  useEffect(() => {
    if (fontsLoaded && ready) {
      SplashScreen.hideAsync().catch(() => {});
      // Request notification permission nicely once if bgSync is on
      if (getState().prefs.bgSync) ensureNotifPermission(true).catch(() => {});
    }
  }, [fontsLoaded, ready]);

  useEffect(() => {
    if (Platform.OS === "web") return;
    try {
      const sub = Notifications.addNotificationResponseReceivedListener((resp) => {
        const url = resp.notification.request.content.data?.url;
        if (typeof url === "string" && url.startsWith("/")) {
          router.push(url as any);
        }
      });
      return () => sub.remove();
    } catch {
      return undefined;
    }
  }, []);

  if (!fontsLoaded || !ready) return <View style={{ flex: 1, backgroundColor: "#00042E" }} />;

  return (
    <SafeAreaProvider>
      <Shell />
      {showIntro ? <IntroSplash onDone={() => setShowIntro(false)} /> : null}
    </SafeAreaProvider>
  );
}
