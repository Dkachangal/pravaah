import React, { useMemo, useState } from "react";
import { View, ScrollView, Pressable, Switch, TextInput, Alert } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { router } from "expo-router";
import * as Haptics from "expo-haptics";
import { Card, Txt, Kicker, Section } from "../components/ui";
import { Bars } from "../components/charts";
import { Icon } from "../components/icons";
import { useTheme, F } from "../lib/theme";
import { useStore, savePrefs, saveConfig, syncNow, clearChat, wipeCache, setBgStatus } from "../lib/store";
import { ensureNotifPermission, sendTestNotification, setBackgroundSync } from "../lib/background";
import { BG_INTERVAL_MIN } from "../lib/sync";
import { ago, dayKey } from "../lib/format";
import type { NotifPrefs } from "../lib/storage";

const NOTIF_ITEMS: { key: keyof NotifPrefs; title: string; desc: string }[] = [
  { key: "chat", title: "Pravaah replies & chat", desc: "New messages saved in whatsapp_log.json" },
  { key: "videos", title: "Video status changes", desc: "Rendered in Drive or published live on YT/IG" },
  { key: "insights", title: "New insights reports", desc: "Fresh Pair 1 or Pair 2 telemetry snapshot" },
  { key: "tasks", title: "Queued & active tasks", desc: "When a busy task finishes or queue pops" },
  { key: "system", title: "Timer & failure alerts", desc: "Overdue QStash timer or publish failure" },
];

export default function SettingsScreen() {
  const t = useTheme();
  const insets = useSafeAreaInsets();
  const prefs = useStore((s) => s.prefs);
  const config = useStore((s) => s.config);
  const meta = useStore((s) => s.meta);
  const usage = useStore((s) => s.usage);
  const bgStatus = useStore((s) => s.bgStatus);

  const [url, setUrl] = useState(config.baseUrl);
  const [secret, setSecret] = useState(config.secret);
  const [savedBanner, setSavedBanner] = useState("");

  const idlePerDay = prefs.bgSync ? Math.round((24 * 60) / BG_INTERVAL_MIN) : 0;
  const today = usage[dayKey()] || { bg: 0, manual: 0, launch: 0, chat: 0 };

  const weekBars = useMemo(() => {
    const keys = Object.keys(usage).sort().slice(-7);
    const vals = keys.map((k) => {
      const u = usage[k];
      return (u.bg || 0) + (u.manual || 0) + (u.launch || 0) + (u.chat || 0);
    });
    return { keys, vals };
  }, [usage]);

  const toggleBg = async (next: boolean) => {
    Haptics.selectionAsync().catch(() => {});
    if (next) await ensureNotifPermission(true);
    await savePrefs({ bgSync: next });
    const st = await setBackgroundSync(next);
    setBgStatus(st);
  };

  const toggleCat = (key: keyof NotifPrefs, val: boolean) => {
    Haptics.selectionAsync().catch(() => {});
    savePrefs({ notif: { ...prefs.notif, [key]: val } });
  };

  const onTestNotif = async () => {
    const ok = await sendTestNotification();
    Alert.alert(ok ? "Sent!" : "Permission blocked", ok ? "Check your notification shade." : "Enable notifications for Pravaah in system settings.");
  };

  const onSaveWorker = async () => {
    const clean = url.trim().replace(/\/+$/, "");
    if (!clean.startsWith("http")) {
      Alert.alert("Invalid URL", "Worker URL must start with https://");
      return;
    }
    await saveConfig({ baseUrl: clean, secret: secret.trim() });
    setSavedBanner("Saved! Testing /state…");
    await syncNow("manual");
    setSavedBanner("Saved & synced.");
    setTimeout(() => setSavedBanner(""), 3000);
  };

  return (
    <View style={{ flex: 1, backgroundColor: t.bg, paddingTop: insets.top }}>
      {/* Modal Header */}
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingHorizontal: 18, paddingVertical: 12 }}>
        <Pressable onPress={() => router.back()} hitSlop={10} style={{ width: 40, height: 40, borderRadius: 20, backgroundColor: t.card, alignItems: "center", justifyContent: "center", borderWidth: 1, borderColor: t.line }}>
          <Icon name="back" size={20} color={t.text} />
        </Pressable>
        <Txt w="b" size={18}>Settings & Budget</Txt>
        <View style={{ width: 40 }} />
      </View>

      <ScrollView contentContainerStyle={{ paddingHorizontal: 16, paddingBottom: Math.max(insets.bottom, 24) + 20 }} showsVerticalScrollIndicator={false}>
        {/* Theme Picker */}
        <Section title="Theme Mode">
          <View style={{ flexDirection: "row", backgroundColor: t.card, borderRadius: 20, padding: 4, borderWidth: 1, borderColor: t.line }}>
            {(["auto", "dark", "light"] as const).map((m) => {
              const on = prefs.theme === m;
              return (
                <Pressable
                  key={m}
                  onPress={() => { Haptics.selectionAsync().catch(() => {}); savePrefs({ theme: m }); }}
                  style={{ flex: 1, paddingVertical: 11, borderRadius: 16, backgroundColor: on ? t.yellow : "transparent", alignItems: "center" }}
                >
                  <Txt w={on ? "b" : "m"} size={13} color={on ? t.onYellow : t.sub} style={{ textTransform: "capitalize" }}>{m}</Txt>
                </Pressable>
              );
            })}
          </View>
        </Section>

        {/* Background Sync & Notifications */}
        <Section title="30-Min Background Sync & Alerts">
          <Card>
            <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 12 }}>
              <View style={{ flex: 1 }}>
                <Txt w="b" size={15}>Background Read (every 30m)</Txt>
                <Txt size={12} color={t.sub} style={{ marginTop: 2 }}>
                  Runs a single GET /state in the background & notifies you of real changes.
                </Txt>
              </View>
              <Switch value={prefs.bgSync} onValueChange={toggleBg} trackColor={{ false: t.card2, true: t.cobalt }} thumbColor={prefs.bgSync ? t.yellow : t.sub} />
            </View>

            <View style={{ marginTop: 12, padding: 12, borderRadius: 14, backgroundColor: t.card2, gap: 4 }}>
              <Txt size={12} color={t.sub}>OS Task Status: <Txt w="s" size={12} color={t.text}>{bgStatus}</Txt></Txt>
              <Txt size={12} color={t.sub}>
                Last Background Check:{" "}
                <Txt w="s" size={12} color={meta.lastBgOk === false ? t.red : t.text}>
                  {meta.lastBgAt ? `${ago(meta.lastBgAt)} (${meta.lastBgOk === false ? "failed" : "ok"})` : "not run yet"}
                </Txt>
              </Txt>
            </View>

            <View style={{ marginTop: 14 }}>
              {NOTIF_ITEMS.map((item, i) => (
                <View
                  key={item.key}
                  style={{
                    flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 10,
                    paddingVertical: 11, borderTopWidth: i ? 1 : 0, borderTopColor: t.line,
                    opacity: prefs.bgSync ? 1 : 0.45,
                  }}
                >
                  <View style={{ flex: 1 }}>
                    <Txt w="s" size={13.5}>{item.title}</Txt>
                    <Txt size={11.5} color={t.sub}>{item.desc}</Txt>
                  </View>
                  <Switch
                    disabled={!prefs.bgSync}
                    value={prefs.notif[item.key]}
                    onValueChange={(v) => toggleCat(item.key, v)}
                    trackColor={{ false: t.card2, true: t.cobalt }}
                    thumbColor={prefs.notif[item.key] ? t.yellow : t.sub}
                  />
                </View>
              ))}
            </View>

            <View style={{ flexDirection: "row", gap: 10, marginTop: 14 }}>
              <Pressable onPress={onTestNotif} style={{ flex: 1, paddingVertical: 11, borderRadius: 14, backgroundColor: t.yellow, alignItems: "center" }}>
                <Txt w="b" size={13} color={t.onYellow}>Preview Insight Alert</Txt>
              </Pressable>
              <Pressable onPress={() => syncNow("manual")} style={{ flex: 1, paddingVertical: 11, borderRadius: 14, backgroundColor: t.card2, alignItems: "center" }}>
                <Txt w="s" size={13}>Read /state Now</Txt>
              </Pressable>
            </View>
          </Card>
        </Section>

        {/* Daily Request Math */}
        <Section title="Cloudflare Request Math">
          <Card tone="cobalt">
            <Kicker color="#DDE6FF">IF YOU DO NOT OPEN APP OR CHAT</Kicker>
            <Txt w="b" size={34} color="#FFFFFF" style={{ marginTop: 6 }}>
              {idlePerDay} <Txt w="m" size={16} color={t.yellow}>requests / day</Txt>
            </Txt>
            <Txt size={12.5} color="#DDE6FF" style={{ marginTop: 4, lineHeight: 18 }}>
              {prefs.bgSync
                ? `24h × 2 reads/hr (every ${BG_INTERVAL_MIN}m) = ${idlePerDay} lightweight GET /state calls (0.05% of Cloudflare's 100,000/day free tier). Zero requests are fired while the app stays open.`
                : "Background sync is OFF → 0 automatic requests per day. Requests only fire when you pull to refresh or send a chat message."}
            </Txt>

            <View style={{ flexDirection: "row", gap: 8, marginTop: 14 }}>
              {[
                { k: "BG TODAY", v: today.bg },
                { k: "MANUAL", v: today.manual },
                { k: "LAUNCH", v: today.launch },
                { k: "CHAT", v: today.chat },
              ].map((x) => (
                <View key={x.k} style={{ flex: 1, backgroundColor: "rgba(10,20,64,0.32)", borderRadius: 12, paddingVertical: 8, alignItems: "center" }}>
                  <Txt w="b" size={16} color={t.yellow}>{x.v}</Txt>
                  <Txt size={9.5} color="#DDE6FF">{x.k}</Txt>
                </View>
              ))}
            </View>
          </Card>

          {weekBars.vals.length > 0 ? (
            <Card style={{ marginTop: 12 }}>
              <Kicker>LAST {weekBars.vals.length} DAY(S) TOTAL REQUESTS</Kicker>
              <View style={{ marginTop: 10 }}>
                <Bars values={weekBars.vals} labels={[weekBars.keys[0], weekBars.keys[weekBars.keys.length - 1]]} height={90} />
              </View>
            </Card>
          ) : null}
        </Section>

        {/* Worker Endpoint */}
        <Section title="Cloudflare Worker Connection">
          <Card>
            <Txt w="s" size={12} color={t.sub}>Worker URL</Txt>
            <TextInput
              value={url}
              onChangeText={setUrl}
              autoCapitalize="none"
              autoCorrect={false}
              placeholder="https://...workers.dev"
              placeholderTextColor={t.sub}
              style={{ marginTop: 6, marginBottom: 14, paddingHorizontal: 14, paddingVertical: 11, borderRadius: 14, backgroundColor: t.card2, color: t.text, fontFamily: F.m, fontSize: 13 }}
            />

            <Txt w="s" size={12} color={t.sub}>X-Pravaah-Secret</Txt>
            <TextInput
              value={secret}
              onChangeText={setSecret}
              autoCapitalize="none"
              autoCorrect={false}
              secureTextEntry
              placeholder="Optional APP_SECRET"
              placeholderTextColor={t.sub}
              style={{ marginTop: 6, marginBottom: 14, paddingHorizontal: 14, paddingVertical: 11, borderRadius: 14, backgroundColor: t.card2, color: t.text, fontFamily: F.m, fontSize: 13 }}
            />

            <Pressable onPress={onSaveWorker} style={{ paddingVertical: 12, borderRadius: 16, backgroundColor: t.cobalt, alignItems: "center" }}>
              <Txt w="b" size={14} color="#FFFFFF">Save & Sync Worker</Txt>
            </Pressable>
            {savedBanner ? <Txt size={12} color={t.green} style={{ textAlign: "center", marginTop: 8 }}>{savedBanner}</Txt> : null}
          </Card>
        </Section>

        {/* Local Storage */}
        <Section title="Local Storage">
          <View style={{ flexDirection: "row", gap: 10 }}>
            <Pressable
              onPress={() => Alert.alert("Clear local chat?", "Does not delete Cloudflare KV.", [
                { text: "Cancel", style: "cancel" },
                { text: "Clear", style: "destructive", onPress: () => clearChat() },
              ])}
              style={{ flex: 1, paddingVertical: 12, borderRadius: 16, backgroundColor: t.card, borderWidth: 1, borderColor: t.line, alignItems: "center" }}
            >
              <Txt w="s" size={13} color={t.red}>Clear Chat</Txt>
            </Pressable>
            <Pressable
              onPress={() => Alert.alert("Wipe cached telemetry?", "Clears saved stats & history on phone.", [
                { text: "Cancel", style: "cancel" },
                { text: "Wipe", style: "destructive", onPress: () => wipeCache() },
              ])}
              style={{ flex: 1, paddingVertical: 12, borderRadius: 16, backgroundColor: t.card, borderWidth: 1, borderColor: t.line, alignItems: "center" }}
            >
              <Txt w="s" size={13} color={t.red}>Wipe Cache</Txt>
            </Pressable>
          </View>
        </Section>
      </ScrollView>
    </View>
  );
}
