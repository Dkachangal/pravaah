/**
 * Pravaah — Direct Line
 * A quiet, classy chat client for the Pravaah worker.
 *
 * Endpoints (unchanged):
 *   POST WAKE_URL   { source: "whatsapp", text }
 *   GET  STATE_URL  -> { recent_chat, store_room, prompt_queues, calendar, consciousness, latest_insights, ... }
 *
 * Dependencies already in your project:
 *   react-native, expo-status-bar, react-native-safe-area-context,
 *   @react-native-async-storage/async-storage, expo-haptics
 *
 * OPTIONAL (for the light notification bell):
 *   npx expo install expo-notifications
 *   The app runs fine without it; notifications simply stay off.
 */
import React, {
  useState,
  useEffect,
  useRef,
  useCallback,
  useMemo,
} from "react";
import {
  View,
  Text,
  TextInput,
  Pressable,
  FlatList,
  KeyboardAvoidingView,
  Platform,
  StyleSheet,
  useColorScheme,
  ActivityIndicator,
  AppState,
  Modal,
  ScrollView,
  Animated,
  Easing,
  Keyboard,
  Alert,
  Share,
} from "react-native";
import { StatusBar } from "expo-status-bar";
import {
  SafeAreaProvider,
  SafeAreaView,
  useSafeAreaInsets,
} from "react-native-safe-area-context";
import AsyncStorage from "@react-native-async-storage/async-storage";
import * as Haptics from "expo-haptics";

/* ────────────────────────────────────────────────────────────────────────── */
/*  Optional notifications (safe if the package is not installed)             */
/* ────────────────────────────────────────────────────────────────────────── */

let Notifications = null;
try {
  // eslint-disable-next-line global-require
  Notifications = require("expo-notifications");
} catch {
  Notifications = null;
}

const NOTIF_CHANNEL = "pravaah-messages";

if (Notifications && Platform.OS !== "web") {
  try {
    Notifications.setNotificationHandler({
      handleNotification: async () => ({
        // we only ever schedule while the app is in the background, so this is just a safety net
        shouldShowAlert: false,
        shouldShowBanner: false,
        shouldShowList: false,
        shouldPlaySound: false,
        shouldSetBadge: false,
      }),
    });
  } catch {}
}

async function ensureNotifPermission() {
  if (!Notifications || Platform.OS === "web") return false;
  try {
    if (Platform.OS === "android") {
      await Notifications.setNotificationChannelAsync(NOTIF_CHANNEL, {
        name: "Messages",
        importance: Notifications.AndroidImportance.DEFAULT,
        sound: "default",
        vibrationPattern: [0, 120],
        showBadge: false,
      });
    }
    const cur = await Notifications.getPermissionsAsync();
    if (cur.granted || cur.status === "granted") return true;
    if (cur.canAskAgain === false) return false;
    const req = await Notifications.requestPermissionsAsync();
    return !!(req.granted || req.status === "granted");
  } catch {
    return false;
  }
}

async function fireMessageNotification(texts) {
  if (!Notifications || Platform.OS === "web" || !texts.length) return;
  try {
    const last = String(texts[texts.length - 1] || "").replace(/\s+/g, " ").trim();
    const body = last.length > 160 ? `${last.slice(0, 157)}…` : last;
    await Notifications.scheduleNotificationAsync({
      content: {
        title: texts.length > 1 ? `pravaah · ${texts.length} new` : "pravaah",
        body,
        sound: "default",
      },
      trigger: Platform.OS === "android" ? { channelId: NOTIF_CHANNEL } : null,
    });
  } catch {}
}

async function clearDeliveredNotifications() {
  if (!Notifications || Platform.OS === "web") return;
  try {
    await Notifications.dismissAllNotificationsAsync();
    await Notifications.setBadgeCountAsync(0);
  } catch {}
}

/* ────────────────────────────────────────────────────────────────────────── */
/*  Config                                                                    */
/* ────────────────────────────────────────────────────────────────────────── */

const WAKE_URL = "https://empty-sea-870b.kachangaldivyansh8.workers.dev/wake";
const STATE_URL = "https://empty-sea-870b.kachangaldivyansh8.workers.dev/state";

// Same keys as before, so existing chat history carries over.
const KEY_MESSAGES = "@pravaah_chat_messages_v1";
const KEY_LAST_READ = "@pravaah_last_read_ts_v1";
const KEY_THEME = "@pravaah_theme_pref_v1";
const KEY_CLEARED = "@pravaah_cleared_at_v1";
const KEY_INSIGHTS = "@pravaah_insights_snap_v1";

const MAX_MESSAGES = 600;
const MAX_STORE_CHARS = 1500000; // keep well under Android's 2MB row limit
const POLL_MS = 25000;
const WAKE_TIMEOUT_MS = 60000;
const STATE_TIMEOUT_MS = 20000;
const MATCH_WINDOW_MS = 10 * 60 * 1000;
const GROUP_GAP_MS = 5 * 60 * 1000;
const FRESH_MS = 1500;
const DRIVE_TARGET = 5;
const AWAITING_INSIGHTS_MAX_MS = 90000;

// If you ever see a double gap above the keyboard on Android, change "padding" to undefined for Android.
const KEYBOARD_BEHAVIOR = "padding";

// const QUICK_PROMPTS = [
//   { label: "Wake check", text: "Wake check" },
//   { label: "Publish next", text: "Publish next" },
//   { label: "Pull insights", text: "Pull insights" },
//   { label: "Stockpile status", text: "Stockpile status" },
// ];

const QUICK_PROMPTS = [
  { icon: "", label: "🛑Cancel", text: "Cancel" },
  { icon: "", label: "🚀Publish next", text: "Publish next" },
  { icon: "", label: "⚡Wake check", text: "Wake check" },
  { icon: "", label: "📊Pull insights", text: "Pull insights" },
  { icon: "", label: "📦Stockpile status", text: "Stockpile status" },
];

const REACTIONS = ["❤️", "😂", "🔥", "👍", "😮"];

/* ── Themes ─────────────────────────────────────────────────────────────── */
// own = gradient of your outgoing bubbles / primary buttons, ring = avatar ring.

const THEMES = {
  obsidian: {
    key: "obsidian",
    label: "Obsidian",
    mode: "dark",
    bg: "#0B0B0C",
    header: "#0B0B0C",
    surface: "#141416",
    surfaceAlt: "#1D1D20",
    sheet: "#121214",
    border: "#232326",
    incoming: "#19191C",
    incomingText: "#ECE8E1",
    text: "#F2EFE9",
    textSecondary: "#A19D95",
    textMuted: "#6E6B65",
    accent: "#D9C7A0",
    online: "#5FD08A",
    offline: "#6B6B73",
    danger: "#FF6B6B",
    inputBg: "#131315",
    inputBorder: "#262629",
    tagBg: "rgba(255,255,255,0.08)",
    ownTagBg: "rgba(0,0,0,0.14)",
    overlay: "rgba(0,0,0,0.72)",
    own: ["#EADFC8", "#CDBB96"],
    ownText: "#17140E",
    ring: ["#EADFC8", "#B79F6E", "#7A6A47"],
    avatarCore: "#17171A",
    avatarText: "#EADFC8",
  },
  midnight: {
    key: "midnight",
    label: "Midnight",
    mode: "dark",
    bg: "#070B14",
    header: "#070B14",
    surface: "#0E1524",
    surfaceAlt: "#162036",
    sheet: "#0C1322",
    border: "#1B2740",
    incoming: "#111A2D",
    incomingText: "#E6ECF8",
    text: "#EEF2FA",
    textSecondary: "#93A1BD",
    textMuted: "#5C6B88",
    accent: "#7FA8FF",
    online: "#4ADE9B",
    offline: "#5C6B88",
    danger: "#FF6B7D",
    inputBg: "#0C1322",
    inputBorder: "#1B2740",
    tagBg: "rgba(255,255,255,0.08)",
    ownTagBg: "rgba(255,255,255,0.16)",
    overlay: "rgba(2,5,12,0.74)",
    own: ["#2F5BEA", "#5B8CFF"],
    ownText: "#FFFFFF",
    ring: ["#9DB8FF", "#5B8CFF", "#2F5BEA"],
    avatarCore: "#0E1524",
    avatarText: "#BFD1FF",
  },
  ember: {
    key: "ember",
    label: "Ember",
    mode: "dark",
    bg: "#0F0C0B",
    header: "#0F0C0B",
    surface: "#181311",
    surfaceAlt: "#221B18",
    sheet: "#161110",
    border: "#2A211D",
    incoming: "#1D1613",
    incomingText: "#F1E7DF",
    text: "#F4ECE5",
    textSecondary: "#A8978B",
    textMuted: "#74655B",
    accent: "#E58A5F",
    online: "#6FD28F",
    offline: "#74655B",
    danger: "#FF6B5E",
    inputBg: "#161110",
    inputBorder: "#2A211D",
    tagBg: "rgba(255,255,255,0.08)",
    ownTagBg: "rgba(0,0,0,0.18)",
    overlay: "rgba(8,4,2,0.74)",
    own: ["#C8553A", "#E0795A"],
    ownText: "#FFF6F0",
    ring: ["#F2B38E", "#E0795A", "#9E3B25"],
    avatarCore: "#181311",
    avatarText: "#F2B38E",
  },
  ivory: {
    key: "ivory",
    label: "Ivory",
    mode: "light",
    bg: "#F6F3EC",
    header: "#F6F3EC",
    surface: "#EFEBE2",
    surfaceAlt: "#E6E1D5",
    sheet: "#FBF9F4",
    border: "#E2DDD0",
    incoming: "#ECE7DB",
    incomingText: "#1D1B17",
    text: "#1D1B17",
    textSecondary: "#6F6A5E",
    textMuted: "#9E988A",
    accent: "#8A6A2F",
    online: "#2E9E5B",
    offline: "#B4AE9F",
    danger: "#D6303F",
    inputBg: "#FBF9F4",
    inputBorder: "#E2DDD0",
    tagBg: "rgba(0,0,0,0.06)",
    ownTagBg: "rgba(255,255,255,0.14)",
    overlay: "rgba(20,16,8,0.42)",
    own: ["#1F1E1B", "#34322D"],
    ownText: "#F6F3EC",
    ring: ["#BFA46A", "#8A6A2F", "#3A2F18"],
    avatarCore: "#1F1E1B",
    avatarText: "#E9DDBD",
  },
  sage: {
    key: "sage",
    label: "Sage",
    mode: "light",
    bg: "#F1F4F0",
    header: "#F1F4F0",
    surface: "#E8EDE6",
    surfaceAlt: "#DDE5DA",
    sheet: "#F9FBF8",
    border: "#D6DFD3",
    incoming: "#E5EBE2",
    incomingText: "#18231D",
    text: "#18231D",
    textSecondary: "#5B6B61",
    textMuted: "#8E9C93",
    accent: "#2F6B4F",
    online: "#2E9E5B",
    offline: "#A9B7AE",
    danger: "#D6303F",
    inputBg: "#F9FBF8",
    inputBorder: "#D6DFD3",
    tagBg: "rgba(0,0,0,0.06)",
    ownTagBg: "rgba(255,255,255,0.16)",
    overlay: "rgba(10,20,14,0.42)",
    own: ["#2C5A44", "#3F7A5C"],
    ownText: "#F4F8F5",
    ring: ["#A8CDB6", "#3F7A5C", "#1F3E2E"],
    avatarCore: "#1F3E2E",
    avatarText: "#CFE6D8",
  },
};

const THEME_KEYS = ["obsidian", "midnight", "ember", "ivory", "sage"];
const THEME_PREFS = ["auto", ...THEME_KEYS];

// Old saved preferences ("dark" / "light") keep working.
function normalizeThemePref(v) {
  if (v === "dark") return "obsidian";
  if (v === "light") return "ivory";
  return THEME_PREFS.includes(v) ? v : "auto";
}

/* ────────────────────────────────────────────────────────────────────────── */
/*  Insights helpers (live updating subline)                                  */
/* ────────────────────────────────────────────────────────────────────────── */

function extractInsightsMetric(payload, fallbackText = "") {
  if (!payload && !fallbackText) return null;

  const src =
    payload?.latest_insights?.pair1 ||
    payload?.latest_insights ||
    payload?.insights?.pair1 ||
    payload?.insights ||
    null;

  // Try explicit counts from structured insights payload first
  if (src && typeof src === "object") {
    const ytCount = Array.isArray(src?.youtube?.videos)
      ? src.youtube.videos.length
      : typeof src?.youtube_count === "number"
      ? src.youtube_count
      : null;
    const igCount = Array.isArray(src?.instagram?.media)
      ? src.instagram.media.length
      : typeof src?.instagram_count === "number"
      ? src.instagram_count
      : null;

    if (ytCount != null || igCount != null) {
      const parts = [];
      if (ytCount != null) parts.push(`YT ${ytCount}`);
      if (igCount != null) parts.push(`IG ${igCount}`);
      return {
        label: `Insights · ${parts.join(" · ")}`,
        updatedAt: Date.now(),
      };
    }
  }

  // Fallback: parse "X videos" or "Y media" if included in reply text
  const text = String(payload?.reply_whatsapp || fallbackText || "");
  const ytMatch = text.match(/(\d+)\s+videos?/i);
  const igMatch = text.match(/(\d+)\s+media/i);
  if (ytMatch || igMatch) {
    const parts = [];
    if (ytMatch) parts.push(`YT ${ytMatch[1]}`);
    if (igMatch) parts.push(`IG ${igMatch[1]}`);
    return {
      label: `Insights · ${parts.join(" · ")}`,
      updatedAt: Date.now(),
    };
  }

  return null;
}

function isInsightsRequest(text) {
  return /\b(insight|insights|analytics|metrics|views|retention)\b/i.test(
    String(text || "")
  );
}

/* ────────────────────────────────────────────────────────────────────────── */
/*  Pure helpers                                                              */
/* ────────────────────────────────────────────────────────────────────────── */

function haptic(kind = "light") {
  if (Platform.OS === "web") return;
  try {
    if (kind === "success") {
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(
        () => {}
      );
    } else if (kind === "select") {
      Haptics.selectionAsync().catch(() => {});
    } else {
      Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => {});
    }
  } catch {}
}

function hexToRgb(h) {
  const n = parseInt(h.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function sampleGradient(stops, t) {
  if (stops.length === 1) return stops[0];
  const seg = (stops.length - 1) * t;
  const i = Math.min(Math.floor(seg), stops.length - 2);
  const f = seg - i;
  const a = hexToRgb(stops[i]);
  const b = hexToRgb(stops[i + 1]);
  const c = a.map((v, k) => Math.round(v + (b[k] - v) * f));
  return `rgb(${c[0]},${c[1]},${c[2]})`;
}

// Time helpers: pure arithmetic in IST (no Intl dependency, so it is identical on every device)
const IST_MS = 330 * 60 * 1000;
const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

function istDate(ms) {
  return new Date(ms + IST_MS);
}

function formatClock(ms) {
  const d = istDate(ms);
  let h = d.getUTCHours();
  const m = d.getUTCMinutes();
  const ap = h >= 12 ? "PM" : "AM";
  h = h % 12 || 12;
  return `${h}:${String(m).padStart(2, "0")} ${ap}`;
}

function dayKey(ms) {
  const d = istDate(ms);
  return d.getUTCFullYear() * 10000 + d.getUTCMonth() * 100 + d.getUTCDate();
}

function dayLabel(ms, nowMs) {
  const k = dayKey(ms);
  if (k === dayKey(nowMs)) return "Today";
  if (k === dayKey(nowMs - 86400000)) return "Yesterday";
  const d = istDate(ms);
  const base = `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`;
  return d.getUTCFullYear() === istDate(nowMs).getUTCFullYear()
    ? base
    : `${base} ${d.getUTCFullYear()}`;
}

function parseTs(v) {
  if (typeof v === "number" && isFinite(v)) return v < 1e11 ? v * 1000 : v;
  if (typeof v === "string" && v) {
    const n = Date.parse(v);
    if (!isNaN(n)) return n;
  }
  return null;
}

function hashText(s) {
  let h = 5381;
  for (let i = 0; i < s.length; i++) {
    h = ((h << 5) + h + s.charCodeAt(i)) | 0;
  }
  return (h >>> 0).toString(36);
}

function normText(t) {
  return String(t || "")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

function makeLocalId() {
  return `m_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
}

function asText(v) {
  if (v == null) return "";
  if (typeof v === "string") return v;
  if (typeof v === "number" || typeof v === "boolean") return String(v);
  try {
    return JSON.stringify(v, null, 2);
  } catch {
    return String(v);
  }
}

function byTime(a, b) {
  if (a.tsMs !== b.tsMs) return a.tsMs - b.tsMs;
  return a.id < b.id ? -1 : a.id > b.id ? 1 : 0;
}

function sanitizeLocal(raw) {
  if (!raw || typeof raw !== "object") return null;
  const text = typeof raw.text === "string" ? raw.text.trim() : "";
  if (!text) return null;
  const role = raw.role === "DK" ? "DK" : "PRAVAAH";
  const tsMs = parseTs(raw.ts) ?? Date.now();
  let status = "delivered";
  if (role === "DK" && (raw.status === "failed" || raw.status === "sending")) {
    status = "failed"; // an interrupted send becomes retryable
  }
  return {
    id: String(raw.id || `l_${role}_${tsMs}_${hashText(text)}`),
    role,
    text,
    ts: new Date(tsMs).toISOString(),
    tsMs,
    status,
    error: status === "failed" ? raw.error || "Not sent" : undefined,
    meta: raw.meta && typeof raw.meta === "object" ? raw.meta : null,
    reaction: typeof raw.reaction === "string" ? raw.reaction : undefined,
  };
}

function normalizeServer(raw) {
  if (!raw || typeof raw !== "object") return null;
  const text = raw.text == null ? "" : String(raw.text).trim();
  if (!text) return null;
  const role = raw.role === "DK" ? "DK" : "PRAVAAH";
  let tsMs = parseTs(raw.ts);
  const noTs = tsMs == null;
  if (noTs) tsMs = Date.now();
  return {
    id: `srv_${role}_${tsMs}_${hashText(text)}`,
    role,
    text,
    ts: new Date(tsMs).toISOString(),
    tsMs,
    status: "delivered",
    meta: null,
    noTs,
  };
}

/**
 * Merge the worker's recent_chat into the local history.
 * A server message that matches a local one (same role + text, close in time)
 * is treated as the SAME message, so nothing is ever duplicated.
 */
function mergeMessages(local, serverChat, clearedAt) {
  const list = local.slice();
  const n0 = list.length;
  const keys = list.map((m) => normText(m.text));
  const used = new Set();
  const ids = new Set(list.map((m) => m.id));
  const added = [];
  let changed = false;

  const incoming = (Array.isArray(serverChat) ? serverChat : [])
    .map(normalizeServer)
    .filter(Boolean)
    .filter((m) => m.tsMs > clearedAt)
    .sort(byTime);

  for (const s of incoming) {
    const key = normText(s.text);
    let best = -1;
    let bestDiff = Infinity;
    for (let i = 0; i < n0; i++) {
      const l = list[i];
      if (used.has(l.id) || l.role !== s.role || keys[i] !== key) continue;
      const diff = s.noTs ? Date.now() - l.tsMs : Math.abs(l.tsMs - s.tsMs);
      if ((s.noTs || diff <= MATCH_WINDOW_MS) && diff < bestDiff) {
        best = i;
        bestDiff = diff;
      }
    }
    if (best >= 0) {
      const l = list[best];
      used.add(l.id);
      if (l.role === "DK" && l.status !== "delivered") {
        list[best] = { ...l, status: "delivered", error: undefined };
        changed = true;
      }
    } else {
      if (ids.has(s.id)) continue;
      ids.add(s.id);
      used.add(s.id);
      list.push(s);
      added.push(s);
      changed = true;
    }
  }
  if (added.length) list.sort(byTime);
  return { list, added, changed };
}

async function fetchJson(url, init, timeoutMs) {
  const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
  const timer = ctrl ? setTimeout(() => ctrl.abort(), timeoutMs) : null;
  try {
    const res = await fetch(url, ctrl ? { ...init, signal: ctrl.signal } : init);
    let data = null;
    try {
      data = await res.json();
    } catch {
      data = null;
    }
    return { res, data };
  } finally {
    if (timer) clearTimeout(timer);
  }
}

/* ────────────────────────────────────────────────────────────────────────── */
/*  Small visual components                                                   */
/* ────────────────────────────────────────────────────────────────────────── */

// A real colour gradient with zero native dependencies: thin colour slices clipped by the parent.
const GradientFill = React.memo(function GradientFill({ colors, steps = 12 }) {
  const bars = useMemo(
    () =>
      Array.from({ length: steps }, (_, i) =>
        sampleGradient(colors, steps === 1 ? 0 : i / (steps - 1))
      ),
    [colors, steps]
  );
  return (
    <View
      pointerEvents="none"
      style={[
        StyleSheet.absoluteFill,
        { flexDirection: "row", backgroundColor: bars[Math.floor(steps / 2)] },
      ]}
    >
      {bars.map((c, i) => (
        <View key={i} style={{ flex: 1, backgroundColor: c }} />
      ))}
    </View>
  );
});

// Monogram avatar with a fine gradient ring
const Avatar = React.memo(function Avatar({
  size = 44,
  theme,
  gapColor,
  pulse = false,
  dotColor = null,
}) {
  const scale = useRef(new Animated.Value(1)).current;

  useEffect(() => {
    if (!pulse) {
      scale.setValue(1);
      return undefined;
    }
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(scale, {
          toValue: 1.07,
          duration: 700,
          easing: Easing.inOut(Easing.quad),
          useNativeDriver: true,
        }),
        Animated.timing(scale, {
          toValue: 1,
          duration: 700,
          easing: Easing.inOut(Easing.quad),
          useNativeDriver: true,
        }),
      ])
    );
    loop.start();
    return () => {
      loop.stop();
      scale.setValue(1);
    };
  }, [pulse, scale]);

  const ring = size >= 40 ? 2.5 : 1.75;
  const gap = size >= 40 ? 2.5 : 1.5;
  const innerGap = size - ring * 2;
  const core = innerGap - gap * 2;
  const dot = Math.max(10, Math.round(size * 0.26));

  return (
    <Animated.View style={{ width: size, height: size, transform: [{ scale }] }}>
      <View
        style={{
          width: size,
          height: size,
          borderRadius: size / 2,
          overflow: "hidden",
          alignItems: "center",
          justifyContent: "center",
        }}
      >
        <GradientFill colors={theme.ring} steps={16} />
        <View
          style={{
            width: innerGap,
            height: innerGap,
            borderRadius: innerGap / 2,
            backgroundColor: gapColor,
            alignItems: "center",
            justifyContent: "center",
          }}
        >
          <View
            style={{
              width: core,
              height: core,
              borderRadius: core / 2,
              backgroundColor: theme.avatarCore,
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            <Text
              style={{
                color: theme.avatarText,
                fontWeight: "300",
                fontSize: Math.max(11, core * 0.5),
                letterSpacing: 0.5,
                marginTop: -1,
              }}
            >
              p
            </Text>
          </View>
        </View>
      </View>
      {dotColor ? (
        <View
          style={{
            position: "absolute",
            right: -1,
            bottom: -1,
            width: dot,
            height: dot,
            borderRadius: dot / 2,
            backgroundColor: dotColor,
            borderWidth: 2.5,
            borderColor: gapColor,
          }}
        />
      ) : null}
    </Animated.View>
  );
});

function TypingDots({ color }) {
  const vals = useRef([0, 1, 2].map(() => new Animated.Value(0))).current;

  useEffect(() => {
    const loops = vals.map((v, i) =>
      Animated.loop(
        Animated.sequence([
          Animated.delay(i * 150),
          Animated.timing(v, {
            toValue: 1,
            duration: 320,
            easing: Easing.inOut(Easing.quad),
            useNativeDriver: true,
          }),
          Animated.timing(v, {
            toValue: 0,
            duration: 320,
            easing: Easing.inOut(Easing.quad),
            useNativeDriver: true,
          }),
          Animated.delay((2 - i) * 150),
        ])
      )
    );
    loops.forEach((l) => l.start());
    return () => loops.forEach((l) => l.stop());
  }, [vals]);

  return (
    <View style={styles.dotsRow}>
      {vals.map((v, i) => (
        <Animated.View
          key={i}
          style={{
            width: 6,
            height: 6,
            borderRadius: 3,
            backgroundColor: color,
            opacity: v.interpolate({ inputRange: [0, 1], outputRange: [0.3, 1] }),
            transform: [
              {
                translateY: v.interpolate({
                  inputRange: [0, 1],
                  outputRange: [0, -3],
                }),
              },
            ],
          }}
        />
      ))}
    </View>
  );
}

// Tiny drawn icons (no icon font, so identical on every device)
function ThemeIcon({ color }) {
  return (
    <View
      style={{
        width: 17,
        height: 17,
        borderRadius: 9,
        borderWidth: 1.6,
        borderColor: color,
        overflow: "hidden",
        flexDirection: "row",
      }}
    >
      <View style={{ flex: 1 }} />
      <View style={{ flex: 1, backgroundColor: color }} />
    </View>
  );
}

function InfoIcon({ color }) {
  return (
    <View
      style={{
        width: 17,
        height: 17,
        borderRadius: 9,
        borderWidth: 1.6,
        borderColor: color,
        alignItems: "center",
        justifyContent: "center",
      }}
    >
      <Text style={{ color, fontSize: 10.5, fontWeight: "800", marginTop: -0.5 }}>i</Text>
    </View>
  );
}

/* ────────────────────────────────────────────────────────────────────────── */
/*  Message row                                                               */
/* ────────────────────────────────────────────────────────────────────────── */

const MessageRow = React.memo(function MessageRow({
  item,
  theme,
  olderSame,
  newerSame,
  showDay,
  dayText,
  showDivider,
  dividerCount,
  expanded,
  isLastOwn,
  animate,
  onTap,
  onLong,
}) {
  const isOwn = item.role === "DK";
  const failed = isOwn && item.status === "failed";
  const sending = isOwn && item.status === "sending";

  const anim = useRef(new Animated.Value(animate ? 0 : 1)).current;
  useEffect(() => {
    if (animate) {
      Animated.timing(anim, {
        toValue: 1,
        duration: 240,
        easing: Easing.out(Easing.cubic),
        useNativeDriver: true,
      }).start();
    }
  }, [anim, animate]);

  const R = 20;
  const r = 6;
  const radii = isOwn
    ? {
        borderTopLeftRadius: R,
        borderBottomLeftRadius: R,
        borderTopRightRadius: olderSame ? r : R,
        borderBottomRightRadius: newerSame ? r : R,
      }
    : {
        borderTopRightRadius: R,
        borderBottomRightRadius: R,
        borderTopLeftRadius: olderSame ? r : R,
        borderBottomLeftRadius: newerSame ? r : R,
      };

  const tags = [];
  if (item.meta?.workflow) tags.push(`workflow · ${item.meta.workflow}`);
  if (item.meta?.nextWake != null && item.meta.nextWake !== "") {
    tags.push(`next wake · ${item.meta.nextWake}m`);
  }

  const showMeta = !newerSame || expanded || failed;
  let metaText = formatClock(item.tsMs);
  if (failed) metaText = "Not sent · tap to retry";
  else if (sending) metaText = "Sending…";
  else if (isOwn && isLastOwn && item.status === "delivered") {
    metaText = `${metaText} · Delivered`;
  }

  return (
    <Animated.View
      style={{
        opacity: anim,
        transform: [
          {
            translateY: anim.interpolate({
              inputRange: [0, 1],
              outputRange: [10, 0],
            }),
          },
        ],
      }}
    >
      {showDay ? (
        <View style={styles.dayWrap}>
          <Text style={[styles.dayText, { color: theme.textMuted }]}>{dayText}</Text>
        </View>
      ) : null}

      {showDivider ? (
        <View style={styles.dividerWrap}>
          <View style={[styles.dividerLine, { backgroundColor: theme.border }]} />
          <Text style={[styles.dividerText, { color: theme.accent }]}>
            {dividerCount} NEW MESSAGE{dividerCount === 1 ? "" : "S"}
          </Text>
          <View style={[styles.dividerLine, { backgroundColor: theme.border }]} />
        </View>
      ) : null}

      <View
        style={[
          styles.row,
          {
            marginTop: olderSame ? 2 : 10,
            justifyContent: isOwn ? "flex-end" : "flex-start",
          },
        ]}
      >
        {!isOwn ? (
          <View
            style={[
              styles.avatarSlot,
              { marginBottom: 17 + (item.reaction ? 10 : 0) },
            ]}
          >
            {!newerSame ? (
              <Avatar size={26} theme={theme} gapColor={theme.bg} />
            ) : null}
          </View>
        ) : null}

        <View style={[styles.column, { alignItems: isOwn ? "flex-end" : "flex-start" }]}>
          <View style={[styles.bubbleWrap, { marginBottom: item.reaction ? 10 : 0 }]}>
            <Pressable
              onPress={() => onTap(item)}
              onLongPress={() => onLong(item)}
              delayLongPress={280}
            >
              <View
                style={[
                  styles.bubble,
                  radii,
                  !isOwn && {
                    backgroundColor: theme.incoming,
                    borderWidth: StyleSheet.hairlineWidth,
                    borderColor: theme.border,
                  },
                  failed && { borderWidth: 1.5, borderColor: theme.danger },
                  sending && { opacity: 0.72 },
                ]}
              >
                {isOwn ? <GradientFill colors={theme.own} steps={10} /> : null}
                <Text
                  style={[
                    styles.msgText,
                    { color: isOwn ? theme.ownText : theme.incomingText },
                  ]}
                >
                  {item.text}
                </Text>
                {tags.length > 0 ? (
                  <View style={styles.tagRow}>
                    {tags.map((t) => (
                      <View
                        key={t}
                        style={[
                          styles.tagPill,
                          { backgroundColor: isOwn ? theme.ownTagBg : theme.tagBg },
                        ]}
                      >
                        <Text
                          style={[
                            styles.tagText,
                            { color: isOwn ? theme.ownText : theme.textSecondary },
                          ]}
                        >
                          {t}
                        </Text>
                      </View>
                    ))}
                  </View>
                ) : null}
              </View>
            </Pressable>

            {item.reaction ? (
              <View
                pointerEvents="none"
                style={[
                  styles.reactionPill,
                  isOwn ? { right: 8 } : { left: 8 },
                  { backgroundColor: theme.surface, borderColor: theme.bg },
                ]}
              >
                <Text style={styles.reactionEmoji}>{item.reaction}</Text>
              </View>
            ) : null}
          </View>

          {showMeta ? (
            <Text
              style={[
                styles.metaText,
                { color: failed ? theme.danger : theme.textMuted },
              ]}
            >
              {metaText}
            </Text>
          ) : null}
        </View>
      </View>
    </Animated.View>
  );
});

/* ────────────────────────────────────────────────────────────────────────── */
/*  Main screen                                                               */
/* ────────────────────────────────────────────────────────────────────────── */

function PravaahChatScreen() {
  const insets = useSafeAreaInsets();
  const systemScheme = useColorScheme();

  const [themePref, setThemePref] = useState("auto");
  const themeKey =
    themePref === "auto"
      ? systemScheme === "light"
        ? "ivory"
        : "obsidian"
      : THEMES[themePref]
      ? themePref
      : "obsidian";
  const theme = THEMES[themeKey];

  const [ready, setReady] = useState(false);
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState(0);
  const [syncing, setSyncing] = useState(false);
  const [connection, setConnection] = useState("unknown"); // unknown | online | offline
  const [stateSnap, setStateSnap] = useState(null);
  const [statusOpen, setStatusOpen] = useState(false);
  const [actionItem, setActionItem] = useState(null);
  const [divider, setDivider] = useState(null); // { id, ts }
  const [unreadCount, setUnreadCount] = useState(0);
  const [isAtBottom, setIsAtBottom] = useState(true);
  const [expandedId, setExpandedId] = useState(null);
  const [keyboardVisible, setKeyboardVisible] = useState(false);
  const [nowTick, setNowTick] = useState(Date.now());

  // ── live insights ──
  const [insightsSnap, setInsightsSnap] = useState(null);
  const [awaitingInsights, setAwaitingInsights] = useState(false);
  const insightsRef = useRef(null);
  const awaitingInsightsRef = useRef(false);

  const listRef = useRef(null);
  const messagesRef = useRef([]);
  const lastReadMsRef = useRef(0);
  const clearedAtRef = useRef(0);
  const firstRunRef = useRef(false);
  const hydratedRef = useRef(false);
  const isAtBottomRef = useRef(true);
  const appStateRef = useRef(AppState.currentState);
  const unreadIdsRef = useRef(new Set());
  const freshIdsRef = useRef(new Set());
  const persistChainRef = useRef(Promise.resolve());
  const syncingRef = useRef(false);
  const pendingRef = useRef(0);
  const lastTapRef = useRef({ id: null, time: 0 });
  const tapTimerRef = useRef(null);
  const notifAllowedRef = useRef(false);
  const sendPop = useRef(new Animated.Value(0)).current;

  const hasText = draft.trim().length > 0;

  useEffect(() => {
    insightsRef.current = insightsSnap;
  }, [insightsSnap]);

  useEffect(() => {
    awaitingInsightsRef.current = awaitingInsights;
  }, [awaitingInsights]);

  // Never let "awaiting insights…" hang forever if a reply carried no counts.
  useEffect(() => {
    if (!awaitingInsights) return undefined;
    const t = setTimeout(() => setAwaitingInsights(false), AWAITING_INSIGHTS_MAX_MS);
    return () => clearTimeout(t);
  }, [awaitingInsights]);

  const saveInsights = useCallback((nextSnap) => {
    if (!nextSnap) return;
    insightsRef.current = nextSnap;
    setInsightsSnap(nextSnap);
    AsyncStorage.setItem(KEY_INSIGHTS, JSON.stringify(nextSnap)).catch(() => {});
  }, []);

  /* ── persistence ─────────────────────────────────────────────────────── */

  const persistMessages = useCallback((list) => {
    let arr = list.slice(-MAX_MESSAGES).map((m) => ({
      id: m.id,
      role: m.role,
      text: m.text,
      ts: m.ts,
      status: m.status,
      error: m.error,
      meta: m.meta,
      reaction: m.reaction,
    }));
    let json;
    try {
      json = JSON.stringify(arr);
      while (json.length > MAX_STORE_CHARS && arr.length > 20) {
        arr = arr.slice(Math.ceil(arr.length * 0.2));
        json = JSON.stringify(arr);
      }
    } catch {
      return;
    }
    persistChainRef.current = persistChainRef.current
      .then(() => AsyncStorage.setItem(KEY_MESSAGES, json))
      .catch(() => {});
  }, []);

  // Single place where the message list changes: ref first (always fresh), then state, then disk.
  const commit = useCallback(
    (updater) => {
      const next = updater(messagesRef.current).slice(-MAX_MESSAGES);
      messagesRef.current = next;
      setMessages(next);
      persistMessages(next);
      return next;
    },
    [persistMessages]
  );

  const markFresh = useCallback((msgs) => {
    for (const m of msgs) {
      freshIdsRef.current.add(m.id);
      setTimeout(() => freshIdsRef.current.delete(m.id), FRESH_MS);
    }
  }, []);

  /* ── read / unread ───────────────────────────────────────────────────── */

  const markRead = useCallback((list) => {
    const src = list || messagesRef.current;
    let latest = lastReadMsRef.current;
    for (const m of src) if (m.tsMs > latest) latest = m.tsMs;
    if (latest === 0) latest = Date.now();
    lastReadMsRef.current = latest;
    unreadIdsRef.current.clear();
    setUnreadCount(0);
    AsyncStorage.setItem(KEY_LAST_READ, new Date(latest).toISOString()).catch(() => {});
  }, []);

  const scrollToBottom = useCallback((animated = true) => {
    listRef.current?.scrollToOffset({ offset: 0, animated });
  }, []);

  const registerIncoming = useCallback(
    (list, fresh, forceDivider) => {
      const incoming = fresh.filter((m) => m.role === "PRAVAAH");
      if (incoming.length === 0) return;

      const inBackground = appStateRef.current !== "active";
      if (inBackground && notifAllowedRef.current) {
        fireMessageNotification(incoming.map((m) => m.text));
      }

      const viewing = isAtBottomRef.current && !inBackground;
      if (forceDivider || !viewing) {
        setDivider((cur) => cur || { id: incoming[0].id, ts: incoming[0].tsMs });
      }
      if (viewing) {
        markRead(list);
        if (!forceDivider) haptic("light");
      } else {
        for (const m of incoming) unreadIdsRef.current.add(m.id);
        setUnreadCount(unreadIdsRef.current.size);
      }
    },
    [markRead]
  );

  /* ── network ─────────────────────────────────────────────────────────── */

  const syncFromWorker = useCallback(
    async (opts = {}) => {
      if (!hydratedRef.current || syncingRef.current) return;
      syncingRef.current = true;
      if (opts.manual) setSyncing(true);
      try {
        const { res, data } = await fetchJson(
          STATE_URL,
          { method: "GET", headers: { "Cache-Control": "no-cache" } },
          STATE_TIMEOUT_MS
        );
        if (!res.ok || !data || data.ok === false) throw new Error("state");
        setStateSnap(data);
        setConnection("online");

        // live insights straight from the worker state
        const detectedFromState = extractInsightsMetric(data, "");
        if (detectedFromState) {
          saveInsights(detectedFromState);
          setAwaitingInsights(false);
        }

        const { list, added, changed } = mergeMessages(
          messagesRef.current,
          data.recent_chat,
          clearedAtRef.current
        );
        if (added.length && !opts.forceDivider) {
          markFresh(added.filter((m) => m.role === "PRAVAAH"));
        }
        if (changed) commit(() => list);

        if (firstRunRef.current) {
          firstRunRef.current = false;
          markRead(list);
        } else if (added.length) {
          registerIncoming(list, added, !!opts.forceDivider);
        }
      } catch {
        setConnection("offline");
      } finally {
        syncingRef.current = false;
        setSyncing(false);
      }
    },
    [commit, markFresh, markRead, registerIncoming, saveInsights]
  );

  const deliver = useCallback(
    async (id, text) => {
      pendingRef.current += 1;
      setPending(pendingRef.current);
      try {
        const { res, data } = await fetchJson(
          WAKE_URL,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ source: "whatsapp", text }),
          },
          WAKE_TIMEOUT_MS
        );
        if (!res.ok || (data && data.ok === false)) {
          throw new Error(data && data.error ? asText(data.error) : `HTTP ${res.status}`);
        }
        const payload = data || {};
        const rawReply = payload.reply_whatsapp;
        const replyText =
          typeof rawReply === "string" && rawReply.trim()
            ? rawReply.trim()
            : payload.dispatched_workflow
            ? `Dispatched ${asText(payload.dispatched_workflow)}.`
            : "Synced and checked.";

        // live insights straight from the wake reply
        const detectedFromWake = extractInsightsMetric(payload, replyText);
        if (detectedFromWake) {
          saveInsights(detectedFromWake);
          setAwaitingInsights(false);
        } else if (
          isInsightsRequest(text) ||
          String(payload?.dispatched_workflow || "").includes("insight")
        ) {
          setAwaitingInsights(true);
        }

        const now = Date.now();
        const reply = {
          id: makeLocalId(),
          role: "PRAVAAH",
          text: replyText,
          ts: new Date(now).toISOString(),
          tsMs: now,
          status: "delivered",
          meta: {
            workflow: payload.dispatched_workflow ? asText(payload.dispatched_workflow) : null,
            nextWake: payload.next_wakeup_minutes ?? null,
          },
        };
        markFresh([reply]);
        const next = commit((list) =>
          list
            .map((m) => (m.id === id ? { ...m, status: "delivered", error: undefined } : m))
            .concat(reply)
        );
        registerIncoming(next, [reply], false);
        haptic("success");
        syncFromWorker({});
      } catch (err) {
        const msg =
          err && err.name === "AbortError"
            ? "Timed out"
            : (err && err.message) || "Failed to send";
        commit((list) =>
          list.map((m) => (m.id === id ? { ...m, status: "failed", error: msg } : m))
        );
      } finally {
        pendingRef.current = Math.max(0, pendingRef.current - 1);
        setPending(pendingRef.current);
      }
    },
    [commit, markFresh, registerIncoming, syncFromWorker, saveInsights]
  );

  /* ── hydration ───────────────────────────────────────────────────────── */

  useEffect(() => {
    let alive = true;
    (async () => {
      let entries = [];
      try {
        entries = await AsyncStorage.multiGet([
          KEY_MESSAGES,
          KEY_LAST_READ,
          KEY_THEME,
          KEY_CLEARED,
          KEY_INSIGHTS,
        ]);
      } catch {}
      if (!alive) return;

      const store = {};
      for (const pair of entries || []) store[pair[0]] = pair[1];

      const local = [];
      try {
        const parsed = store[KEY_MESSAGES] ? JSON.parse(store[KEY_MESSAGES]) : [];
        if (Array.isArray(parsed)) {
          const seen = new Set();
          for (const raw of parsed) {
            const m = sanitizeLocal(raw);
            if (m && !seen.has(m.id)) {
              seen.add(m.id);
              local.push(m);
            }
          }
        }
      } catch {}
      local.sort(byTime);

      if (store[KEY_THEME]) setThemePref(normalizeThemePref(store[KEY_THEME]));

      if (store[KEY_INSIGHTS]) {
        try {
          const parsedIns = JSON.parse(store[KEY_INSIGHTS]);
          if (parsedIns && parsedIns.label) {
            setInsightsSnap(parsedIns);
            insightsRef.current = parsedIns;
          }
        } catch {}
      }

      const cleared = Number(store[KEY_CLEARED]);
      clearedAtRef.current = isFinite(cleared) ? cleared : 0;

      messagesRef.current = local;
      setMessages(local);

      const readMs = parseTs(store[KEY_LAST_READ]);
      if (readMs == null) {
        if (local.length > 0) markRead(local);
        else firstRunRef.current = true; // brand-new install: first sync counts as read
      } else {
        lastReadMsRef.current = readMs;
        const unread = local.filter((m) => m.role === "PRAVAAH" && m.tsMs > readMs);
        if (unread.length > 0) {
          setDivider({ id: unread[0].id, ts: unread[0].tsMs });
          markRead(local);
        }
      }

      hydratedRef.current = true;
      setReady(true);
      syncFromWorker({ forceDivider: true });
    })();
    return () => {
      alive = false;
    };
  }, [markRead, syncFromWorker]);

  // Ask for notification permission once, after the UI is up (silently skipped if the package is missing).
  useEffect(() => {
    if (!ready) return;
    ensureNotifPermission().then((ok) => {
      notifAllowedRef.current = ok;
    });
  }, [ready]);

  /* ── polling + app state ─────────────────────────────────────────────── */

  useEffect(() => {
    // Polls in the background too, so a message can ring the bell while you are away.
    const interval = setInterval(() => {
      syncFromWorker({});
    }, POLL_MS);

    const sub = AppState.addEventListener("change", (next) => {
      const prev = appStateRef.current;
      appStateRef.current = next;
      if (next === "active" && prev !== "active") {
        clearDeliveredNotifications();
        setNowTick(Date.now());
        syncFromWorker({ forceDivider: true });
        if (isAtBottomRef.current && unreadIdsRef.current.size > 0) {
          markRead(messagesRef.current);
        }
      }
    });

    return () => {
      clearInterval(interval);
      sub.remove();
    };
  }, [syncFromWorker, markRead]);

  /* ── keyboard ────────────────────────────────────────────────────────── */

  useEffect(() => {
    const showEvt = Platform.OS === "ios" ? "keyboardWillShow" : "keyboardDidShow";
    const hideEvt = Platform.OS === "ios" ? "keyboardWillHide" : "keyboardDidHide";
    const s = Keyboard.addListener(showEvt, () => setKeyboardVisible(true));
    const h = Keyboard.addListener(hideEvt, () => setKeyboardVisible(false));
    return () => {
      s.remove();
      h.remove();
    };
  }, []);

  useEffect(
    () => () => {
      if (tapTimerRef.current) clearTimeout(tapTimerRef.current);
    },
    []
  );

  useEffect(() => {
    Animated.spring(sendPop, {
      toValue: hasText ? 1 : 0,
      friction: 6,
      tension: 140,
      useNativeDriver: true,
    }).start();
  }, [hasText, sendPop]);

  /* ── actions ─────────────────────────────────────────────────────────── */

  function handleSend(override) {
    const text = (typeof override === "string" ? override : draft).trim();
    if (!text || !ready) return;

    haptic("light");
    if (typeof override !== "string") setDraft("");
    setDivider(null);

    const now = Date.now();
    const msg = {
      id: makeLocalId(),
      role: "DK",
      text,
      ts: new Date(now).toISOString(),
      tsMs: now,
      status: "sending",
    };
    markFresh([msg]);
    const next = commit((list) => [...list, msg]);
    markRead(next);
    scrollToBottom(true);
    if (isInsightsRequest(text)) {
      setAwaitingInsights(true);
    }
    deliver(msg.id, text);
  }

  const retryMessage = useCallback(
    (id) => {
      const m = messagesRef.current.find((x) => x.id === id);
      if (!m || m.role !== "DK") return;
      haptic("light");
      const now = Date.now();
      commit((list) =>
        list
          .map((x) =>
            x.id === id
              ? { ...x, status: "sending", error: undefined, ts: new Date(now).toISOString(), tsMs: now }
              : x
          )
          .sort(byTime)
      );
      scrollToBottom(true);
      if (isInsightsRequest(m.text)) setAwaitingInsights(true);
      deliver(id, m.text);
    },
    [commit, deliver, scrollToBottom]
  );

  const toggleReaction = useCallback(
    (id, emoji) => {
      commit((list) =>
        list.map((m) =>
          m.id === id ? { ...m, reaction: m.reaction === emoji ? undefined : emoji } : m
        )
      );
    },
    [commit]
  );

  const handleTap = useCallback(
    (item) => {
      if (item.role === "DK" && item.status === "failed") {
        retryMessage(item.id);
        return;
      }
      const now = Date.now();
      const last = lastTapRef.current;
      if (last.id === item.id && now - last.time < 300) {
        if (tapTimerRef.current) clearTimeout(tapTimerRef.current);
        lastTapRef.current = { id: null, time: 0 };
        toggleReaction(item.id, "❤️");
        haptic("success");
        return;
      }
      lastTapRef.current = { id: item.id, time: now };
      if (tapTimerRef.current) clearTimeout(tapTimerRef.current);
      tapTimerRef.current = setTimeout(() => {
        setExpandedId((cur) => (cur === item.id ? null : item.id));
      }, 300);
    },
    [retryMessage, toggleReaction]
  );

  const handleLong = useCallback((item) => {
    haptic("select");
    setActionItem(item);
  }, []);

  const handleScroll = useCallback(
    (e) => {
      const near = e.nativeEvent.contentOffset.y < 60; // inverted list: 0 is the bottom
      if (near !== isAtBottomRef.current) {
        isAtBottomRef.current = near;
        setIsAtBottom(near);
      }
      if (near && unreadIdsRef.current.size > 0 && appStateRef.current === "active") {
        markRead(messagesRef.current);
      }
    },
    [markRead]
  );

  function jumpToLatest() {
    haptic("light");
    scrollToBottom(true);
    markRead(messagesRef.current);
  }

  function changeTheme(pref) {
    haptic("select");
    setThemePref(pref);
    AsyncStorage.setItem(KEY_THEME, pref).catch(() => {});
  }

  function cycleTheme() {
    const i = THEME_PREFS.indexOf(themePref);
    changeTheme(THEME_PREFS[(i + 1) % THEME_PREFS.length]);
  }

  function clearChat() {
    Alert.alert(
      "Clear chat history?",
      "This removes the conversation saved on this phone. Pravaah's own memory is not touched.",
      [
        { text: "Cancel", style: "cancel" },
        {
          text: "Clear",
          style: "destructive",
          onPress: () => {
            const now = Date.now();
            clearedAtRef.current = now;
            AsyncStorage.setItem(KEY_CLEARED, String(now)).catch(() => {});
            commit(() => []);
            unreadIdsRef.current.clear();
            setUnreadCount(0);
            setDivider(null);
            setExpandedId(null);
            setStatusOpen(false);
            haptic("success");
          },
        },
      ]
    );
  }

  function shareMessage(item) {
    setActionItem(null);
    try {
      Share.share({ message: item.text }).catch(() => {});
    } catch {}
  }

  /* ── derived data ────────────────────────────────────────────────────── */

  const pair1Store = Array.isArray(stateSnap?.store_room?.pair1) ? stateSnap.store_room.pair1 : [];
  const readyCount = pair1Store.filter((v) => v?.status === "ready_in_drive").length;
  const queues = Array.isArray(stateSnap?.prompt_queues?.pair1) ? stateSnap.prompt_queues.pair1 : [];
  const queuedCount = queues.filter((q) => q?.status === "queued").length;
  const calendarText = asText(stateSnap?.calendar).slice(0, 6000);
  const consciousnessText = asText(stateSnap?.consciousness).slice(0, 6000);

  const rows = useMemo(() => {
    const n = messages.length;
    const out = new Array(n);
    let lastOwnId = null;
    for (let i = n - 1; i >= 0; i--) {
      if (messages[i].role === "DK") {
        lastOwnId = messages[i].id;
        break;
      }
    }
    const dividerCount = divider
      ? messages.filter((m) => m.role === "PRAVAAH" && m.tsMs >= divider.ts).length
      : 0;
    const joined = (a, b) =>
      a.role === b.role && b.tsMs - a.tsMs <= GROUP_GAP_MS && dayKey(a.tsMs) === dayKey(b.tsMs);

    for (let i = 0; i < n; i++) {
      const m = messages[i];
      const older = i > 0 ? messages[i - 1] : null;
      const newer = i < n - 1 ? messages[i + 1] : null;
      out[n - 1 - i] = {
        item: m,
        olderSame: !!older && joined(older, m),
        newerSame: !!newer && joined(m, newer),
        showDay: !older || dayKey(older.tsMs) !== dayKey(m.tsMs),
        dayText: dayLabel(m.tsMs, nowTick),
        showDivider: !!divider && divider.id === m.id,
        dividerCount,
        isLastOwn: m.id === lastOwnId,
      };
    }
    return out;
  }, [messages, divider, nowTick]);

  const renderItem = useCallback(
    ({ item: row }) => (
      <MessageRow
        item={row.item}
        theme={theme}
        olderSame={row.olderSame}
        newerSame={row.newerSame}
        showDay={row.showDay}
        dayText={row.dayText}
        showDivider={row.showDivider}
        dividerCount={row.dividerCount}
        expanded={expandedId === row.item.id}
        isLastOwn={row.isLastOwn}
        animate={freshIdsRef.current.has(row.item.id)}
        onTap={handleTap}
        onLong={handleLong}
      />
    ),
    [theme, expandedId, handleTap, handleLong]
  );

  const keyExtractor = useCallback((row) => row.item.id, []);

  const subline =
    pending > 0
      ? "typing…"
      : syncing
      ? "syncing…"
      : awaitingInsights
      ? "awaiting insights…"
      : connection === "offline"
      ? "Offline · showing saved chat"
      : connection === "unknown"
      ? "connecting…"
      : insightsSnap?.label
      ? `Active now · ${insightsSnap.label}`
      : "Active now · awaiting insights";
  const sublineColor =
    pending > 0 || (connection === "online" && !syncing && !awaitingInsights)
      ? theme.online
      : awaitingInsights
      ? theme.accent
      : theme.textSecondary;
  const dotColor =
    connection === "online" ? theme.online : connection === "offline" ? theme.offline : null;

  const composerBottom = keyboardVisible ? 8 : Math.max(insets.bottom, 10);

  /* ── render ──────────────────────────────────────────────────────────── */

  if (!ready) {
    return (
      <View style={[styles.splash, { backgroundColor: theme.bg }]}>
        <StatusBar style={theme.mode === "dark" ? "light" : "dark"} />
        <ActivityIndicator color={theme.textSecondary} />
      </View>
    );
  }

  return (
    <SafeAreaView
      style={[styles.flex, { backgroundColor: theme.header }]}
      edges={["top", "left", "right"]}
    >
      <StatusBar style={theme.mode === "dark" ? "light" : "dark"} />

      <KeyboardAvoidingView
        style={[styles.flex, { backgroundColor: theme.bg }]}
        behavior={KEYBOARD_BEHAVIOR}
        keyboardVerticalOffset={0}
      >
        {/* ── Header ─────────────────────────────────────────────────── */}
        <View
          style={[
            styles.header,
            { backgroundColor: theme.header, borderBottomColor: theme.border },
          ]}
        >
          <Pressable
            style={styles.contactArea}
            onPress={() => {
              haptic("light");
              syncFromWorker({ manual: true });
              setStatusOpen(true);
            }}
          >
            <Avatar
              size={44}
              theme={theme}
              gapColor={theme.header}
              pulse={pending > 0 || syncing}
              dotColor={dotColor}
            />
            <View style={styles.contactMeta}>
              <View style={styles.nameRow}>
                <Text style={[styles.contactName, { color: theme.text }]}>pravaah</Text>
                {unreadCount > 0 ? (
                  <View style={styles.newPill}>
                    <GradientFill colors={theme.own} steps={8} />
                    <Text style={[styles.newPillText, { color: theme.ownText }]}>
                      {unreadCount} new
                    </Text>
                  </View>
                ) : null}
              </View>
              <Text style={[styles.contactSub, { color: sublineColor }]} numberOfLines={1}>
                {subline}
              </Text>
            </View>
          </Pressable>

          <Pressable
            onPress={cycleTheme}
            hitSlop={8}
            style={({ pressed }) => [
              styles.iconBtn,
              { backgroundColor: theme.surfaceAlt, opacity: pressed ? 0.6 : 1 },
            ]}
          >
            <ThemeIcon color={theme.text} />
          </Pressable>
          <Pressable
            onPress={() => {
              haptic("light");
              syncFromWorker({ manual: true });
              setStatusOpen(true);
            }}
            hitSlop={8}
            style={({ pressed }) => [
              styles.iconBtn,
              { backgroundColor: theme.surfaceAlt, opacity: pressed ? 0.6 : 1 },
            ]}
          >
            <InfoIcon color={theme.text} />
          </Pressable>
        </View>

        {/* ── Conversation ───────────────────────────────────────────── */}
        <View style={styles.flex}>
          <FlatList
            ref={listRef}
            data={rows}
            inverted
            keyExtractor={keyExtractor}
            renderItem={renderItem}
            extraData={expandedId}
            contentContainerStyle={styles.listContent}
            keyboardShouldPersistTaps="handled"
            keyboardDismissMode={Platform.OS === "ios" ? "interactive" : "on-drag"}
            onScroll={handleScroll}
            scrollEventThrottle={32}
            initialNumToRender={18}
            maxToRenderPerBatch={10}
            windowSize={11}
            showsVerticalScrollIndicator={false}
            maintainVisibleContentPosition={{
              minIndexForVisible: 1,
              autoscrollToTopThreshold: 40,
            }}
          />

          {messages.length === 0 ? (
            <View pointerEvents="none" style={styles.emptyWrap}>
              <Avatar size={88} theme={theme} gapColor={theme.bg} />
              <Text style={[styles.emptyTitle, { color: theme.text }]}>pravaah</Text>
              <Text style={[styles.emptySub, { color: theme.textSecondary }]}>
                Your direct line to the brain. Messages are saved on this phone, and proactive
                updates show up here on their own.
              </Text>
              <Text style={[styles.emptyHint, { color: theme.textMuted }]}>
                Try “Wake check” below
              </Text>
            </View>
          ) : null}

          {(!isAtBottom || unreadCount > 0) && messages.length > 0 ? (
            <Pressable
              onPress={jumpToLatest}
              style={({ pressed }) => [
                styles.fab,
                {
                  backgroundColor: theme.sheet,
                  borderColor: theme.border,
                  opacity: pressed ? 0.75 : 1,
                },
              ]}
            >
              {unreadCount > 0 ? (
                <View style={styles.fabBadge}>
                  <GradientFill colors={theme.own} steps={8} />
                  <Text style={[styles.fabBadgeText, { color: theme.ownText }]}>
                    {unreadCount > 99 ? "99+" : unreadCount}
                  </Text>
                </View>
              ) : null}
              <Text style={[styles.fabArrow, { color: theme.text }]}>↓</Text>
            </Pressable>
          ) : null}
        </View>

        {/* ── Typing indicator ───────────────────────────────────────── */}
        {pending > 0 ? (
          <View style={styles.typingRow}>
            <Avatar size={26} theme={theme} gapColor={theme.bg} />
            <View
              style={[
                styles.typingBubble,
                {
                  backgroundColor: theme.incoming,
                  borderColor: theme.border,
                },
              ]}
            >
              <TypingDots color={theme.textSecondary} />
            </View>
          </View>
        ) : null}

        {/* ── Quick actions ──────────────────────────────────────────── */}
        {!keyboardVisible ? (
          <View style={[styles.quickWrap, { backgroundColor: theme.bg }]}>
            <ScrollView
              horizontal
              showsHorizontalScrollIndicator={false}
              keyboardShouldPersistTaps="handled"
              contentContainerStyle={styles.quickStrip}
            >
              {QUICK_PROMPTS.map((q) => (
                <Pressable
                  key={q.label}
                  onPress={() => handleSend(q.text)}
                  style={({ pressed }) => [
                    styles.quickChip,
                    {
                      backgroundColor: theme.surface,
                      borderColor: theme.border,
                      opacity: pressed ? 0.6 : 1,
                    },
                  ]}
                >
                  <View style={[styles.quickDot, { backgroundColor: theme.accent }]} />
                  <Text style={[styles.quickText, { color: theme.text }]}>{q.label}</Text>
                </Pressable>
              ))}
            </ScrollView>
          </View>
        ) : null}

        {/* ── Composer ───────────────────────────────────────────────── */}
        <View
          style={[
            styles.composer,
            { backgroundColor: theme.bg, paddingBottom: composerBottom },
          ]}
        >
          <View
            style={[
              styles.inputWrap,
              { backgroundColor: theme.inputBg, borderColor: theme.inputBorder },
            ]}
          >
            <TextInput
              style={[styles.input, { color: theme.text }]}
              placeholder="Message…"
              placeholderTextColor={theme.textMuted}
              value={draft}
              onChangeText={setDraft}
              multiline
              maxLength={1500}
              selectionColor={theme.accent}
              cursorColor={theme.accent}
              keyboardAppearance={theme.mode}
            />
            <Animated.View
              style={{
                transform: [
                  {
                    scale: sendPop.interpolate({
                      inputRange: [0, 1],
                      outputRange: [0.88, 1],
                    }),
                  },
                ],
              }}
            >
              <Pressable
                onPress={() => handleSend()}
                disabled={!hasText}
                hitSlop={6}
                style={({ pressed }) => [
                  styles.sendBtn,
                  {
                    backgroundColor: hasText ? "transparent" : theme.surfaceAlt,
                    opacity: pressed ? 0.7 : 1,
                  },
                ]}
              >
                {hasText ? <GradientFill colors={theme.own} steps={10} /> : null}
                <Text
                  style={[
                    styles.sendArrow,
                    { color: hasText ? theme.ownText : theme.textMuted },
                  ]}
                >
                  ↑
                </Text>
              </Pressable>
            </Animated.View>
          </View>
        </View>
      </KeyboardAvoidingView>

      {/* ── Message actions ──────────────────────────────────────────── */}
      <Modal
        visible={!!actionItem}
        transparent
        animationType="fade"
        onRequestClose={() => setActionItem(null)}
      >
        <View style={[styles.backdrop, { backgroundColor: theme.overlay, justifyContent: "center" }]}>
          <Pressable style={StyleSheet.absoluteFill} onPress={() => setActionItem(null)} />
          {actionItem ? (
            <View style={styles.actionWrap}>
              <View
                style={[
                  styles.reactionBar,
                  { backgroundColor: theme.sheet, borderColor: theme.border },
                ]}
              >
                {REACTIONS.map((emo) => (
                  <Pressable
                    key={emo}
                    onPress={() => {
                      toggleReaction(actionItem.id, emo);
                      haptic("select");
                      setActionItem(null);
                    }}
                    style={({ pressed }) => [
                      styles.reactionBtn,
                      actionItem.reaction === emo && { backgroundColor: theme.surfaceAlt },
                      { opacity: pressed ? 0.6 : 1 },
                    ]}
                  >
                    <Text style={styles.reactionBtnEmoji}>{emo}</Text>
                  </Pressable>
                ))}
              </View>

              <View
                style={[
                  styles.actionCard,
                  { backgroundColor: theme.sheet, borderColor: theme.border },
                ]}
              >
                <Text
                  numberOfLines={4}
                  style={[styles.actionPreview, { color: theme.textSecondary }]}
                >
                  {actionItem.text}
                </Text>
                <View style={[styles.actionSep, { backgroundColor: theme.border }]} />
                {actionItem.role === "DK" && actionItem.status === "failed" ? (
                  <Pressable
                    style={styles.actionRow}
                    onPress={() => {
                      const id = actionItem.id;
                      setActionItem(null);
                      retryMessage(id);
                    }}
                  >
                    <Text style={[styles.actionLabel, { color: theme.accent }]}>Retry send</Text>
                  </Pressable>
                ) : null}
                <Pressable style={styles.actionRow} onPress={() => shareMessage(actionItem)}>
                  <Text style={[styles.actionLabel, { color: theme.text }]}>Share text</Text>
                </Pressable>
                <Pressable style={styles.actionRow} onPress={() => setActionItem(null)}>
                  <Text style={[styles.actionLabel, { color: theme.textSecondary }]}>Close</Text>
                </Pressable>
              </View>
            </View>
          ) : null}
        </View>
      </Modal>

      {/* ── Brain status sheet ───────────────────────────────────────── */}
      <Modal
        visible={statusOpen}
        transparent
        animationType="slide"
        onRequestClose={() => setStatusOpen(false)}
      >
        <View style={[styles.backdrop, { backgroundColor: theme.overlay, justifyContent: "flex-end" }]}>
          <Pressable style={StyleSheet.absoluteFill} onPress={() => setStatusOpen(false)} />
          <View
            style={[
              styles.sheet,
              {
                backgroundColor: theme.sheet,
                borderColor: theme.border,
                paddingBottom: Math.max(insets.bottom, 16),
              },
            ]}
          >
            <View style={[styles.grab, { backgroundColor: theme.border }]} />

            <View style={styles.sheetHead}>
              <Avatar size={50} theme={theme} gapColor={theme.sheet} dotColor={dotColor} />
              <View style={styles.sheetHeadMeta}>
                <Text style={[styles.sheetTitle, { color: theme.text }]}>Pravaah Brain</Text>
                <Text style={[styles.sheetSub, { color: sublineColor }]} numberOfLines={1}>
                  {subline}
                </Text>
              </View>
              <Pressable onPress={() => setStatusOpen(false)} hitSlop={10}>
                <Text style={[styles.sheetDone, { color: theme.accent }]}>Done</Text>
              </Pressable>
            </View>

            <ScrollView
              contentContainerStyle={styles.sheetBody}
              showsVerticalScrollIndicator={false}
              keyboardShouldPersistTaps="handled"
            >
              <View style={styles.kpiRow}>
                <View style={[styles.kpiBox, { backgroundColor: theme.surface, borderColor: theme.border }]}>
                  <Text style={[styles.kpiNum, { color: theme.text }]}>
                    {readyCount}/{DRIVE_TARGET}
                  </Text>
                  <Text style={[styles.kpiLbl, { color: theme.textSecondary }]}>Drive stockpile</Text>
                  <View style={styles.pipRow}>
                    {Array.from({ length: DRIVE_TARGET }, (_, i) => (
                      <View
                        key={i}
                        style={[
                          styles.pip,
                          i >= readyCount && { backgroundColor: theme.surfaceAlt },
                        ]}
                      >
                        {i < readyCount ? <GradientFill colors={theme.own} steps={6} /> : null}
                      </View>
                    ))}
                  </View>
                </View>
                <View style={[styles.kpiBox, { backgroundColor: theme.surface, borderColor: theme.border }]}>
                  <Text style={[styles.kpiNum, { color: theme.text }]}>{queuedCount}</Text>
                  <Text style={[styles.kpiLbl, { color: theme.textSecondary }]}>Queued prompts</Text>
                </View>
              </View>

              <View style={[styles.infoCard, { backgroundColor: theme.surface, borderColor: theme.border }]}>
                <Text style={[styles.infoHeading, { color: theme.textMuted }]}>LATEST INSIGHTS</Text>
                <Text style={[styles.infoCopy, { color: theme.text }]}>
                  {insightsSnap?.label
                    ? `${insightsSnap.label}  ·  updated ${formatClock(insightsSnap.updatedAt || Date.now())}`
                    : "Nothing pulled yet. Tap “Pull insights” in the chat."}
                </Text>
              </View>

              {calendarText ? (
                <View style={[styles.infoCard, { backgroundColor: theme.surface, borderColor: theme.border }]}>
                  <Text style={[styles.infoHeading, { color: theme.textMuted }]}>
                    CALENDAR & NEXT WAKEUP
                  </Text>
                  <Text style={[styles.infoCopy, { color: theme.text }]}>{calendarText}</Text>
                </View>
              ) : null}

              {consciousnessText ? (
                <View style={[styles.infoCard, { backgroundColor: theme.surface, borderColor: theme.border }]}>
                  <Text style={[styles.infoHeading, { color: theme.textMuted }]}>CONSCIOUSNESS</Text>
                  <Text style={[styles.infoCopy, { color: theme.text }]}>{consciousnessText}</Text>
                </View>
              ) : null}

              <View style={[styles.infoCard, { backgroundColor: theme.surface, borderColor: theme.border }]}>
                <Text style={[styles.infoHeading, { color: theme.textMuted }]}>APPEARANCE</Text>
                <View style={styles.swatchGrid}>
                  {THEME_PREFS.map((k) => {
                    const on = themePref === k;
                    const t = k === "auto" ? null : THEMES[k];
                    return (
                      <Pressable
                        key={k}
                        onPress={() => changeTheme(k)}
                        style={({ pressed }) => [
                          styles.swatchCard,
                          {
                            borderColor: on ? theme.accent : theme.border,
                            borderWidth: on ? 1.5 : StyleSheet.hairlineWidth,
                            backgroundColor: theme.sheet,
                            opacity: pressed ? 0.7 : 1,
                          },
                        ]}
                      >
                        <View style={styles.swatchPreview}>
                          {t ? (
                            <View style={[styles.swatchBase, { backgroundColor: t.bg }]}>
                              <View style={[styles.swatchIn, { backgroundColor: t.incoming }]} />
                              <View style={[styles.swatchOut, { overflow: "hidden" }]}>
                                <GradientFill colors={t.own} steps={6} />
                              </View>
                            </View>
                          ) : (
                            <View style={[styles.swatchBase, { flexDirection: "row", padding: 0 }]}>
                              <View style={{ flex: 1, backgroundColor: THEMES.obsidian.bg }} />
                              <View style={{ flex: 1, backgroundColor: THEMES.ivory.bg }} />
                            </View>
                          )}
                        </View>
                        <Text
                          style={[
                            styles.swatchLabel,
                            { color: on ? theme.text : theme.textSecondary },
                          ]}
                        >
                          {k === "auto" ? "Auto" : THEMES[k].label}
                        </Text>
                      </Pressable>
                    );
                  })}
                </View>
              </View>

              <Pressable
                onPress={() => syncFromWorker({ manual: true })}
                style={({ pressed }) => [styles.primaryBtn, { opacity: pressed ? 0.8 : 1 }]}
              >
                <GradientFill colors={theme.own} steps={12} />
                {syncing ? (
                  <ActivityIndicator color={theme.ownText} />
                ) : (
                  <Text style={[styles.primaryBtnText, { color: theme.ownText }]}>Sync now</Text>
                )}
              </Pressable>

              <Pressable
                onPress={clearChat}
                style={({ pressed }) => [
                  styles.ghostBtn,
                  { borderColor: theme.danger, opacity: pressed ? 0.6 : 1 },
                ]}
              >
                <Text style={[styles.ghostBtnText, { color: theme.danger }]}>
                  Clear chat history on this phone
                </Text>
              </Pressable>

              <Text style={[styles.footnote, { color: theme.textMuted }]}>
                Chat history is stored on this device. Reactions stay on this phone.
              </Text>
            </ScrollView>
          </View>
        </View>
      </Modal>
    </SafeAreaView>
  );
}

export default function App() {
  return (
    <SafeAreaProvider>
      <PravaahChatScreen />
    </SafeAreaProvider>
  );
}

/* ────────────────────────────────────────────────────────────────────────── */
/*  Styles                                                                    */
/* ────────────────────────────────────────────────────────────────────────── */

const styles = StyleSheet.create({
  flex: { flex: 1 },
  splash: { flex: 1, alignItems: "center", justifyContent: "center" },

  header: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 14,
    paddingVertical: 10,
    borderBottomWidth: StyleSheet.hairlineWidth,
    gap: 10,
  },
  contactArea: { flex: 1, flexDirection: "row", alignItems: "center", gap: 12 },
  contactMeta: { flex: 1 },
  nameRow: { flexDirection: "row", alignItems: "center", gap: 8 },
  contactName: { fontSize: 17, fontWeight: "700", letterSpacing: 0.6 },
  contactSub: { fontSize: 12.5, marginTop: 1, fontWeight: "500", letterSpacing: 0.1 },
  newPill: {
    paddingHorizontal: 8,
    paddingVertical: 2,
    borderRadius: 999,
    overflow: "hidden",
  },
  newPillText: { fontSize: 10.5, fontWeight: "800" },
  iconBtn: {
    width: 36,
    height: 36,
    borderRadius: 18,
    alignItems: "center",
    justifyContent: "center",
  },

  listContent: { paddingTop: 10, paddingBottom: 14, paddingHorizontal: 10 },

  dayWrap: { alignItems: "center", marginVertical: 14 },
  dayText: { fontSize: 10.5, fontWeight: "700", letterSpacing: 1.2, textTransform: "uppercase" },
  dividerWrap: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    marginVertical: 12,
    paddingHorizontal: 8,
  },
  dividerLine: { flex: 1, height: StyleSheet.hairlineWidth },
  dividerText: { fontSize: 10.5, fontWeight: "800", letterSpacing: 0.9 },

  row: { flexDirection: "row", alignItems: "flex-end" },
  avatarSlot: { width: 32, justifyContent: "flex-end" },
  column: { maxWidth: "78%" },
  bubbleWrap: { position: "relative" },
  bubble: {
    overflow: "hidden",
    paddingHorizontal: 14,
    paddingVertical: 9,
  },
  msgText: { fontSize: 15.5, lineHeight: 21 },
  tagRow: { flexDirection: "row", flexWrap: "wrap", gap: 6, marginTop: 8 },
  tagPill: { paddingHorizontal: 8, paddingVertical: 3, borderRadius: 999 },
  tagText: { fontSize: 10.5, fontWeight: "700", letterSpacing: 0.3 },
  metaText: { fontSize: 11, marginTop: 3, marginHorizontal: 6, lineHeight: 14 },
  reactionPill: {
    position: "absolute",
    bottom: -11,
    paddingHorizontal: 5,
    paddingVertical: 1,
    borderRadius: 12,
    borderWidth: 2,
  },
  reactionEmoji: { fontSize: 13 },

  emptyWrap: {
    ...StyleSheet.absoluteFillObject,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: 36,
    gap: 10,
  },
  emptyTitle: { fontSize: 22, fontWeight: "700", marginTop: 8, letterSpacing: 0.6 },
  emptySub: { fontSize: 14, lineHeight: 20, textAlign: "center" },
  emptyHint: { fontSize: 12.5, marginTop: 6, fontWeight: "600" },

  fab: {
    position: "absolute",
    right: 14,
    bottom: 12,
    width: 42,
    height: 42,
    borderRadius: 21,
    borderWidth: StyleSheet.hairlineWidth,
    alignItems: "center",
    justifyContent: "center",
    elevation: 5,
    shadowColor: "#000",
    shadowOpacity: 0.25,
    shadowRadius: 6,
    shadowOffset: { width: 0, height: 2 },
  },
  fabArrow: { fontSize: 19, fontWeight: "700" },
  fabBadge: {
    position: "absolute",
    top: -9,
    minWidth: 20,
    height: 20,
    paddingHorizontal: 6,
    borderRadius: 10,
    overflow: "hidden",
    alignItems: "center",
    justifyContent: "center",
  },
  fabBadgeText: { fontSize: 10.5, fontWeight: "800" },

  typingRow: {
    flexDirection: "row",
    alignItems: "flex-end",
    gap: 6,
    paddingHorizontal: 10,
    paddingBottom: 6,
  },
  typingBubble: {
    paddingHorizontal: 14,
    paddingVertical: 11,
    borderRadius: 20,
    borderWidth: StyleSheet.hairlineWidth,
  },
  dotsRow: { flexDirection: "row", gap: 5, alignItems: "center", height: 14 },

  quickWrap: { paddingTop: 6, paddingBottom: 2 },
  quickStrip: { paddingHorizontal: 12, gap: 8 },
  quickChip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    paddingHorizontal: 14,
    paddingVertical: 8,
    borderRadius: 999,
    borderWidth: StyleSheet.hairlineWidth,
  },
  quickDot: { width: 5, height: 5, borderRadius: 3 },
  quickText: { fontSize: 13, fontWeight: "600", letterSpacing: 0.2 },

  composer: { paddingHorizontal: 10, paddingTop: 6 },
  inputWrap: {
    flexDirection: "row",
    alignItems: "flex-end",
    borderRadius: 26,
    borderWidth: StyleSheet.hairlineWidth,
    paddingLeft: 16,
    paddingRight: 5,
    paddingVertical: 5,
    minHeight: 48,
  },
  input: {
    flex: 1,
    fontSize: 16,
    maxHeight: 120,
    paddingTop: Platform.OS === "ios" ? 8 : 6,
    paddingBottom: Platform.OS === "ios" ? 8 : 6,
    paddingRight: 8,
    textAlignVertical: "center",
  },
  sendBtn: {
    width: 38,
    height: 38,
    borderRadius: 19,
    overflow: "hidden",
    alignItems: "center",
    justifyContent: "center",
  },
  sendArrow: { fontSize: 20, fontWeight: "800", marginTop: -1 },

  backdrop: { flex: 1 },
  actionWrap: { paddingHorizontal: 28, gap: 12 },
  reactionBar: {
    flexDirection: "row",
    alignSelf: "center",
    borderRadius: 999,
    borderWidth: StyleSheet.hairlineWidth,
    paddingHorizontal: 8,
    paddingVertical: 6,
    gap: 2,
  },
  reactionBtn: {
    width: 46,
    height: 46,
    borderRadius: 23,
    alignItems: "center",
    justifyContent: "center",
  },
  reactionBtnEmoji: { fontSize: 26 },
  actionCard: {
    borderRadius: 20,
    borderWidth: StyleSheet.hairlineWidth,
    overflow: "hidden",
  },
  actionPreview: { fontSize: 14, lineHeight: 20, padding: 16 },
  actionSep: { height: StyleSheet.hairlineWidth },
  actionRow: { paddingVertical: 15, paddingHorizontal: 16 },
  actionLabel: { fontSize: 16, fontWeight: "600" },

  sheet: {
    borderTopLeftRadius: 28,
    borderTopRightRadius: 28,
    borderWidth: StyleSheet.hairlineWidth,
    maxHeight: "86%",
    paddingHorizontal: 18,
    paddingTop: 10,
  },
  grab: { alignSelf: "center", width: 40, height: 4, borderRadius: 2, marginBottom: 14 },
  sheetHead: { flexDirection: "row", alignItems: "center", gap: 12, marginBottom: 14 },
  sheetHeadMeta: { flex: 1 },
  sheetTitle: { fontSize: 19, fontWeight: "700", letterSpacing: 0.3 },
  sheetSub: { fontSize: 12.5, marginTop: 2, fontWeight: "500" },
  sheetDone: { fontSize: 16, fontWeight: "700" },
  sheetBody: { gap: 12, paddingBottom: 8 },

  kpiRow: { flexDirection: "row", gap: 10 },
  kpiBox: {
    flex: 1,
    borderRadius: 18,
    borderWidth: StyleSheet.hairlineWidth,
    padding: 14,
    gap: 4,
  },
  kpiNum: { fontSize: 28, fontWeight: "700" },
  kpiLbl: { fontSize: 12, fontWeight: "600" },
  pipRow: { flexDirection: "row", gap: 4, marginTop: 8 },
  pip: { flex: 1, height: 6, borderRadius: 3, overflow: "hidden" },

  infoCard: {
    borderRadius: 18,
    borderWidth: StyleSheet.hairlineWidth,
    padding: 14,
    gap: 8,
  },
  infoHeading: { fontSize: 10.5, fontWeight: "800", letterSpacing: 1.1 },
  infoCopy: { fontSize: 13.5, lineHeight: 20 },

  swatchGrid: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  swatchCard: {
    width: "31.5%",
    borderRadius: 14,
    padding: 8,
    gap: 7,
    alignItems: "center",
  },
  swatchPreview: { width: "100%", height: 46, borderRadius: 9, overflow: "hidden" },
  swatchBase: {
    flex: 1,
    padding: 6,
    justifyContent: "space-between",
  },
  swatchIn: { width: "55%", height: 10, borderRadius: 5, alignSelf: "flex-start" },
  swatchOut: { width: "55%", height: 10, borderRadius: 5, alignSelf: "flex-end" },
  swatchLabel: { fontSize: 12, fontWeight: "700", letterSpacing: 0.2 },

  primaryBtn: {
    height: 50,
    borderRadius: 16,
    overflow: "hidden",
    alignItems: "center",
    justifyContent: "center",
  },
  primaryBtnText: { fontSize: 16, fontWeight: "700", letterSpacing: 0.3 },
  ghostBtn: {
    height: 48,
    borderRadius: 16,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  ghostBtnText: { fontSize: 14.5, fontWeight: "700" },
  footnote: { fontSize: 11.5, textAlign: "center", marginTop: 2 },
});
