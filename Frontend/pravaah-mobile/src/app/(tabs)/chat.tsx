import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  View, FlatList, TextInput, Pressable, KeyboardAvoidingView, Platform,
  RefreshControl, ActivityIndicator, ScrollView, Share, Keyboard,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { useIsFocused } from "expo-router";
import * as Haptics from "expo-haptics";
import { Header, Ripples, Txt, Chip } from "../../components/ui";
import { Icon } from "../../components/icons";
import { useTheme, F } from "../../lib/theme";
import { useStore, syncNow, sendMessage, markChatSeen } from "../../lib/store";
import { clock, dayStamp, ago } from "../../lib/format";
import type { Msg } from "../../lib/sync";

const COMMANDS = [
  { label: "Pull insights", text: "Pull insights" },
  { label: "Progress check", text: "How's our overall progress so far?" },
  { label: "Render P1", text: "Create a new reel for pair 1" },
  { label: "Render P2", text: "Create a new bouncy video for pair 2" },
  { label: "Publish P1", text: "Upload the next video for pair 1" },
  { label: "Publish P2", text: "Upload the next video for pair 2" },
  { label: "Cancel all", text: "Cancel" },
];

export default function ChatScreen() {
  const t = useTheme();
  const insets = useSafeAreaInsets();
  const focused = useIsFocused();
  const messages = useStore((s) => s.messages);
  const snap = useStore((s) => s.snap);
  const syncing = useStore((s) => s.syncing);
  const sending = useStore((s) => s.sending);

  const [draft, setDraft] = useState("");
  const [kb, setKb] = useState(false);
  const listRef = useRef<FlatList<Msg>>(null);

  useEffect(() => {
    if (focused) markChatSeen();
  }, [focused, messages.length]);

  useEffect(() => {
    const a = Keyboard.addListener(Platform.OS === "ios" ? "keyboardWillShow" : "keyboardDidShow", () => setKb(true));
    const b = Keyboard.addListener(Platform.OS === "ios" ? "keyboardWillHide" : "keyboardDidHide", () => setKb(false));
    return () => { a.remove(); b.remove(); };
  }, []);

  const inverted = useMemo(() => [...messages].reverse(), [messages]);

  const activeText = useMemo(() => {
    if (!snap) return null;
    if (snap.active.busy) return snap.active.name || "Running workflow";
    const runs = [...snap.repos.pair1.active, ...snap.repos.pair2.active];
    if (runs.length) return runs[0].activity || runs[0].wf;
    if (snap.awaiting) return `Awaiting: ${snap.awaiting.label}`;
    return null;
  }, [snap]);

  const queueCount = snap?.queue.length || 0;

  const submit = (override?: string) => {
    const text = (override ?? draft).trim();
    if (!text || sending) return;
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => {});
    if (!override) setDraft("");
    sendMessage(text);
    setTimeout(() => listRef.current?.scrollToOffset({ offset: 0, animated: true }), 80);
  };

  const renderMsg = ({ item, index }: { item: Msg; index: number }) => {
    const isDk = item.role === "DK";
    const older = inverted[index + 1];
    const showDay = !older || dayStamp(older.ts) !== dayStamp(item.ts);
    return (
      <View>
        {showDay ? (
          <View style={{ alignItems: "center", marginVertical: 12 }}>
            <View style={{ paddingHorizontal: 12, paddingVertical: 4, borderRadius: 99, backgroundColor: t.card2 }}>
              <Txt w="m" size={11} color={t.sub}>{dayStamp(item.ts)}</Txt>
            </View>
          </View>
        ) : null}

        <View style={{ alignItems: isDk ? "flex-end" : "flex-start", marginBottom: 10, paddingHorizontal: 14 }}>
          <Pressable
            onLongPress={() => Share.share({ message: item.text }).catch(() => {})}
            style={{
              maxWidth: "85%",
              backgroundColor: isDk ? t.cobalt : t.card,
              borderRadius: 22,
              borderBottomRightRadius: isDk ? 6 : 22,
              borderBottomLeftRadius: isDk ? 22 : 6,
              paddingHorizontal: 15,
              paddingVertical: 11,
              borderWidth: isDk ? 0 : 1,
              borderColor: t.line,
            }}
          >
            {!isDk ? (
              <Txt w="b" size={10} color={t.yellow} style={{ letterSpacing: 1.2, marginBottom: 4 }}>PRAVAAH</Txt>
            ) : null}

            <Txt size={14.5} color={isDk ? "#FFFFFF" : t.text} style={{ lineHeight: 21 }} selectable>
              {item.text}
            </Txt>

            {item.meta ? (
              <View style={{ marginTop: 8, paddingHorizontal: 8, paddingVertical: 4, borderRadius: 10, backgroundColor: isDk ? "rgba(255,255,255,0.14)" : t.card2, alignSelf: "flex-start" }}>
                <Txt w="m" size={10.5} color={isDk ? t.yellow : t.cobalt}>{item.meta}</Txt>
              </View>
            ) : null}

            <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "flex-end", gap: 6, marginTop: 6 }}>
              <Txt size={10} color={isDk ? "rgba(255,255,255,0.68)" : t.sub}>{clock(item.ts)}</Txt>
              {item.status === "sending" ? <ActivityIndicator size="small" color={t.yellow} /> : null}
              {item.status === "failed" ? (
                <Pressable onPress={() => sendMessage(item.text, item.id)} style={{ flexDirection: "row", alignItems: "center", gap: 4 }}>
                  <Icon name="retry" size={12} color={t.yellow} />
                  <Txt w="b" size={10.5} color={t.yellow}>Retry</Txt>
                </Pressable>
              ) : null}
            </View>
          </Pressable>
        </View>
      </View>
    );
  };

  return (
    <View style={{ flex: 1, backgroundColor: t.bg, paddingTop: insets.top }}>
      <Ripples t={t} />
      <Header />

      {/* Last-refreshed worker busy / queue notice */}
      {activeText || queueCount > 0 ? (
        <View style={{ marginHorizontal: 14, marginBottom: 8, paddingHorizontal: 14, paddingVertical: 9, borderRadius: 16, backgroundColor: t.yellow, flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
          <View style={{ flex: 1 }}>
            <Txt w="b" size={12} color={t.onYellow} numberOfLines={1}>
              {activeText ? `Busy: ${activeText}` : `${queueCount} queued task(s)`}
            </Txt>
            <Txt size={10.5} color={t.onYellow} style={{ opacity: 0.78 }}>
              synced {ago(snap?.syncedAt ?? null)} · pull down to refresh
            </Txt>
          </View>
          {queueCount > 0 ? <Chip label={`${queueCount} Q`} color={t.yellow} bg={t.onYellow} /> : null}
        </View>
      ) : null}

      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : "height"} keyboardVerticalOffset={0}>
        <FlatList
          ref={listRef}
          data={inverted}
          inverted
          keyExtractor={(item) => item.id}
          renderItem={renderMsg}
          contentContainerStyle={{ paddingTop: 8, paddingBottom: 16 }}
          keyboardShouldPersistTaps="handled"
          refreshControl={
            <RefreshControl
              refreshing={syncing}
              onRefresh={() => syncNow("manual")}
              tintColor={t.yellow}
              colors={[t.cobalt]}
              progressBackgroundColor={t.card}
            />
          }
          ListEmptyComponent={
            <View style={{ padding: 28, alignItems: "center", transform: [{ scaleY: -1 }] }}>
              <Txt w="b" size={18}>Direct Line to Pravaah</Txt>
              <Txt size={13} color={t.sub} style={{ textAlign: "center", marginTop: 6, lineHeight: 19 }}>
                Send a command below or pull down to load the latest chat history from Cloudflare KV.
              </Txt>
            </View>
          }
        />

        {/* Quick Command Strip */}
        <View style={{ paddingBottom: kb ? Math.max(insets.bottom, 8) : Math.max(insets.bottom, 12) + 82 }}>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ paddingHorizontal: 14, gap: 8, paddingVertical: 6 }}>
            {COMMANDS.map((c) => (
              <Pressable
                key={c.label}
                disabled={sending}
                onPress={() => submit(c.text)}
                style={({ pressed }) => ({
                  paddingHorizontal: 13,
                  paddingVertical: 7,
                  borderRadius: 99,
                  backgroundColor: c.label === "Cancel all" ? "rgba(255,92,122,0.16)" : t.card,
                  borderWidth: 1,
                  borderColor: c.label === "Cancel all" ? t.red : t.line,
                  opacity: pressed || sending ? 0.6 : 1,
                })}
              >
                <Txt w="m" size={12} color={c.label === "Cancel all" ? t.red : t.text}>{c.label}</Txt>
              </Pressable>
            ))}
          </ScrollView>

          {/* Composer */}
          <View style={{ flexDirection: "row", alignItems: "flex-end", gap: 8, paddingHorizontal: 14, paddingTop: 4 }}>
            <TextInput
              value={draft}
              onChangeText={setDraft}
              placeholder={sending ? "Waiting for Pravaah…" : "Message Pravaah…"}
              placeholderTextColor={t.sub}
              multiline
              maxLength={2000}
              editable={!sending}
              style={{
                flex: 1,
                minHeight: 48,
                maxHeight: 120,
                backgroundColor: t.card,
                borderRadius: 24,
                paddingHorizontal: 18,
                paddingVertical: 12,
                color: t.text,
                fontFamily: F.r,
                fontSize: 15,
                borderWidth: 1,
                borderColor: t.line,
              }}
            />
            <Pressable
              onPress={() => submit()}
              disabled={sending || !draft.trim()}
              style={{
                width: 48,
                height: 48,
                borderRadius: 24,
                backgroundColor: draft.trim() && !sending ? t.yellow : t.card2,
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              {sending ? <ActivityIndicator size="small" color={t.yellow} /> : <Icon name="send" size={20} color={draft.trim() ? t.onYellow : t.sub} />}
            </Pressable>
          </View>
        </View>
      </KeyboardAvoidingView>
    </View>
  );
}
