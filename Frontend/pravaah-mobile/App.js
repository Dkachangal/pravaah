/**
 * Pravaah — Direct Line v2.1
 * Sleek, single-flight command & chat client for the Pravaah Dual-Repo Brain Worker.
 *
 * Endpoints:
 *   POST ${BASE_URL}/chat   { source: "app", text }   (Header: X-Pravaah-Secret)
 *   GET  ${BASE_URL}/state                            (Header: X-Pravaah-Secret)
 *
 * Dependencies (already installed):
 *   react-native, expo-status-bar, react-native-safe-area-context,
 *   @react-native-async-storage/async-storage, expo-haptics
 *
 * Optional:
 *   expo-notifications (safely ignored if not installed)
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
/*  Optional notifications (safe if not installed)                            */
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
    const last = String(texts[texts.length - 1] || "")
      .replace(/\s+/g, " ")
      .trim();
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
/*  Config & Storage Keys                                                     */
/* ────────────────────────────────────────────────────────────────────────── */

const DEFAULT_BASE_URL =
  "https://delicate-shadow-2b2d.dkaivideosautomation.workers.dev";
const DEFAULT_SECRET = "pravaah_cb_98a7f6e5d4c3b2a1";

const KEY_MESSAGES = "@pravaah_chat_messages_v1";
const KEY_LAST_READ = "@pravaah_last_read_ts_v1";
const KEY_THEME = "@pravaah_theme_pref_v1";
const KEY_CLEARED = "@pravaah_cleared_at_v1";
const KEY_INSIGHTS = "@pravaah_insights_snap_v1";
const KEY_CONFIG = "@pravaah_worker_config_v1";

const MAX_MESSAGES = 600;
const MAX_STORE_CHARS = 1500000;

// Adaptive polling & single-flight guards
const ACTIVE_POLL_MS = 120000; // 2min when a GitHub action or queued task is running
const IDLE_POLL_MS = 180000; // 3m when completely idle
const MIN_SYNC_GAP_MS = 10000; // Minimum 10s between automatic /state calls
const POST_CHAT_SETTLE_MS = 3500; // Let Worker KV writes settle after /chat
const CHAT_TIMEOUT_MS = 90000; // 90s ceiling for Gemini + GitHub dispatch
const STATE_TIMEOUT_MS = 45000;
const POLL_MS = 1200000;  // increased a 0

const MATCH_WINDOW_MS = 10 * 60 * 1000;
const GROUP_GAP_MS = 5 * 60 * 1000;
const FRESH_MS = 1500;
const DRIVE_TARGET = 5;
const AWAITING_INSIGHTS_MAX_MS = 120000;

const KEYBOARD_BEHAVIOR = "padding";

const QUICK_PROMPTS = [
  { label: "⚡ Wake check", text: "Wake check" },
  { label: "🚀 Publish next", text: "Publish next" },
  { label: "📊 Pull insights", text: "Pull insights" },
  { label: "📦 Stockpile status", text: "Stockpile status" },
  { label: "🌀 Bouncy status", text: "Bouncy status" },
  { label: "🛑 Cancel", text: "Cancel" },
];

const REACTIONS = ["❤️", "🔥", "⚡", "👍", "😂"];

/* ────────────────────────────────────────────────────────────────────────── */
/*  Themes                                                                    */
/* ────────────────────────────────────────────────────────────────────────── */

const THEMES = {
  obsidian: {
    key: "obsidian",
    label: "Obsidian",
    mode: "dark",
    bg: "#09090B",
    header: "#09090B",
    surface: "#121215",
    surfaceAlt: "#1B1B20",
    sheet: "#101013",
    border: "#222227",
    incoming: "#16161A",
    incomingText: "#ECE8E1",
    text: "#F4F1EA",
    textSecondary: "#A09C94",
    textMuted: "#68655F",
    accent: "#DFC898",
    online: "#4ADE80",
    warn: "#FBBF24",
    offline: "#6B6B73",
    danger: "#FB7185",
    inputBg: "#121215",
    inputBorder: "#25252B",
    tagBg: "rgba(255,255,255,0.07)",
    ownTagBg: "rgba(0,0,0,0.16)",
    overlay: "rgba(0,0,0,0.76)",
    own: ["#EDE0C4", "#C9B386"],
    ownText: "#15120C",
    ring: ["#EDE0C4", "#B79F6E", "#6E5E3D"],
    avatarCore: "#141418",
    avatarText: "#EDE0C4",
  },
  carbon: {
    key: "carbon",
    label: "Carbon",
    mode: "dark",
    bg: "#121316",
    header: "#121316",
    surface: "#1A1C20",
    surfaceAlt: "#24272D",
    sheet: "#16181C",
    border: "#2C3038",
    incoming: "#1E2025",
    incomingText: "#E5E7EB",
    text: "#F3F4F6",
    textSecondary: "#9CA3AF",
    textMuted: "#6B7280",
    accent: "#C9C9C9",
    online: "#34D399",
    warn: "#FBBF24",
    offline: "#6B7280",
    danger: "#F87171",
    inputBg: "#181A1E",
    inputBorder: "#2E323B",
    tagBg: "rgba(255,255,255,0.07)",
    ownTagBg: "rgba(0,0,0,0.22)",
    overlay: "rgba(5,6,8,0.78)",
    own: ["#D4D4D8", "#A1A1AA"],
    ownText: "#09090B",
    ring: ["#F4F4F5", "#A1A1AA", "#52525B"],
    avatarCore: "#181A1E",
    avatarText: "#E4E4E7",
  },
  midnight: {
    key: "midnight",
    label: "Midnight",
    mode: "dark",
    bg: "#060A12",
    header: "#060A12",
    surface: "#0D1422",
    surfaceAlt: "#152036",
    sheet: "#0B111E",
    border: "#1A263E",
    incoming: "#10192B",
    incomingText: "#E6ECF8",
    text: "#EEF2FA",
    textSecondary: "#93A1BD",
    textMuted: "#5C6B88",
    accent: "#7FA8FF",
    online: "#4ADE9B",
    warn: "#FBBF24",
    offline: "#5C6B88",
    danger: "#FF6B7D",
    inputBg: "#0B111E",
    inputBorder: "#1A263E",
    tagBg: "rgba(255,255,255,0.08)",
    ownTagBg: "rgba(255,255,255,0.16)",
    overlay: "rgba(2,5,12,0.76)",
    own: ["#2F5BEA", "#5B8CFF"],
    ownText: "#FFFFFF",
    ring: ["#9DB8FF", "#5B8CFF", "#2F5BEA"],
    avatarCore: "#0D1422",
    avatarText: "#BFD1FF",
  },
  ember: {
    key: "ember",
    label: "Ember",
    mode: "dark",
    bg: "#0E0B0A",
    header: "#0E0B0A",
    surface: "#171210",
    surfaceAlt: "#221B18",
    sheet: "#15100F",
    border: "#2A211D",
    incoming: "#1C1512",
    incomingText: "#F1E7DF",
    text: "#F4ECE5",
    textSecondary: "#A8978B",
    textMuted: "#74655B",
    accent: "#E58A5F",
    online: "#6FD28F",
    warn: "#FBBF24",
    offline: "#74655B",
    danger: "#FF6B5E",
    inputBg: "#15100F",
    inputBorder: "#2A211D",
    tagBg: "rgba(255,255,255,0.08)",
    ownTagBg: "rgba(0,0,0,0.18)",
    overlay: "rgba(8,4,2,0.76)",
    own: ["#C8553A", "#E0795A"],
    ownText: "#FFF6F0",
    ring: ["#F2B38E", "#E0795A", "#9E3B25"],
    avatarCore: "#171210",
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
    warn: "#D97706",
    offline: "#B4AE9F",
    danger: "#D6303F",
    inputBg: "#FBF9F4",
    inputBorder: "#E2DDD0",
    tagBg: "rgba(0,0,0,0.06)",
    ownTagBg: "rgba(255,255,255,0.14)",
    overlay: "rgba(20,16,8,0.44)",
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
    warn: "#D97706",
    offline: "#A9B7AE",
    danger: "#D6303F",
    inputBg: "#F9FBF8",
    inputBorder: "#D6DFD3",
    tagBg: "rgba(0,0,0,0.06)",
    ownTagBg: "rgba(255,255,255,0.16)",
    overlay: "rgba(10,20,14,0.44)",
    own: ["#2C5A44", "#3F7A5C"],
    ownText: "#F4F8F5",
    ring: ["#A8CDB6", "#3F7A5C", "#1F3E2E"],
    avatarCore: "#1F3E2E",
    avatarText: "#CFE6D8",
  },
};

const THEME_KEYS = ["obsidian", "carbon", "midnight", "ember", "ivory", "sage"];
const THEME_PREFS = ["auto", ...THEME_KEYS];

function normalizeThemePref(v) {
  if (v === "dark") return "obsidian";
  if (v === "light") return "ivory";
  return THEME_PREFS.includes(v) ? v : "auto";
}

/* ────────────────────────────────────────────────────────────────────────── */
/*  Insights & Active Task Extraction                                         */
/* ────────────────────────────────────────────────────────────────────────── */

function extractInsightsMetric(payload, fallbackText = "") {
  if (!payload && !fallbackText) return null;

  const p1 =
    payload?.latest_insights?.pair1 ||
    payload?.latest_insights ||
    payload?.insights?.pair1 ||
    payload?.insights ||
    null;

  const p2 = payload?.latest_insights?.pair2 || payload?.insights?.pair2 || null;

  const countSide = (src) => {
    if (!src || typeof src !== "object") return { yt: null, ig: null, views: null };
    const yt = Array.isArray(src?.youtube?.videos)
      ? src.youtube.videos.length
      : typeof src?.youtube_count === "number"
      ? src.youtube_count
      : null;
    const ig = Array.isArray(src?.instagram?.media)
      ? src.instagram.media.length
      : typeof src?.instagram_count === "number"
      ? src.instagram_count
      : null;
    const views =
      typeof src?.youtube?.total_views === "number"
        ? src.youtube.total_views
        : typeof src?.total_views === "number"
        ? src.total_views
        : null;
    return { yt, ig, views };
  };

  const c1 = countSide(p1);
  const c2 = countSide(p2);

  if (c1.yt != null || c1.ig != null || c2.yt != null || c2.ig != null) {
    const parts = [];
    if (c1.yt != null) parts.push(`YT ${c1.yt}`);
    if (c1.ig != null) parts.push(`IG ${c1.ig}`);
    if (c2.yt != null || c2.ig != null) {
      parts.push(`P2 ${c2.yt ?? 0}/${c2.ig ?? 0}`);
    }
    if (c1.views != null) parts.push(`${formatCompact(c1.views)} views`);
    return {
      label: parts.join(" · "),
      p1: c1,
      p2: c2,
      updatedAt: Date.now(),
    };
  }

  const text = String(payload?.reply_whatsapp || fallbackText || "");
  const ytMatch = text.match(/(\d+)\s+videos?/i);
  const igMatch = text.match(/(\d+)\s+media/i);
  if (ytMatch || igMatch) {
    const parts = [];
    if (ytMatch) parts.push(`YT ${ytMatch[1]}`);
    if (igMatch) parts.push(`IG ${igMatch[1]}`);
    return {
      label: parts.join(" · "),
      p1: {
        yt: ytMatch ? Number(ytMatch[1]) : null,
        ig: igMatch ? Number(igMatch[1]) : null,
        views: null,
      },
      p2: { yt: null, ig: null, views: null },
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

function describeActiveTask(stateSnap, awaitingInsights) {
  if (!stateSnap || typeof stateSnap !== "object") {
    return awaitingInsights ? "Pulling YouTube & Instagram insights…" : null;
  }

  const tasks = [];

  const gh1 = stateSnap?.github_actions?.pair1;
  if (gh1 && (gh1.status === "in_progress" || gh1.status === "queued")) {
    tasks.push(`Pair 1 GitHub runner: ${gh1.status.replace("_", " ")}`);
  }

  const gh2 = stateSnap?.github_actions?.pair2;
  if (gh2 && (gh2.status === "in_progress" || gh2.status === "queued")) {
    tasks.push(`Pair 2 Bouncy runner: ${gh2.status.replace("_", " ")}`);
  }

  const inflight = stateSnap?.dispatch_ledger?.inflight;
  if (inflight?.pair1 && !tasks.some((t) => t.startsWith("Pair 1"))) {
    tasks.push(`Pair 1 inflight: ${asText(inflight.pair1)}`);
  }
  if (inflight?.pair2 && !tasks.some((t) => t.startsWith("Pair 2"))) {
    tasks.push(`Pair 2 inflight: ${asText(inflight.pair2)}`);
  }

  const put = stateSnap?.pending_user_task;
  const qList = Array.isArray(put?.queue)
    ? put.queue
    : Array.isArray(put)
    ? put
    : [];
  const activeItem =
    put?.active ||
    qList.find((x) => x && x.status !== "done" && x.status !== "cancelled");
  if (activeItem) {
    const label = activeItem.label || activeItem.text || "Queued task";
    tasks.push(`Queued: ${String(label).slice(0, 44)}`);
  }

  if (awaitingInsights && !tasks.some((t) => /insight/i.test(t))) {
    tasks.push("Pulling channel insights…");
  }

  return tasks.length > 0 ? tasks.join(" · ") : null;
}

function formatCompact(n) {
  const num = Number(n);
  if (!isFinite(num)) return "0";
  if (num >= 1000000) return `${(num / 1000000).toFixed(1)}M`;
  if (num >= 1000) return `${(num / 1000).toFixed(1)}K`;
  return String(num);
}

function formatDurationShort(sec) {
  const s = Math.max(0, Math.round(Number(sec) || 0));
  if (s === 0) return "due now";
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  const remM = m % 60;
  return remM ? `${h}h ${remM}m` : `${h}h`;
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

function cleanBaseUrl(url) {
  return String(url || DEFAULT_BASE_URL)
    .trim()
    .replace(/\/+(chat|whatsapp|wake|state)?\/?$/i, "")
    .replace(/\/+$/, "");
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
    status = "failed";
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
  const ctrl =
    typeof AbortController !== "undefined" ? new AbortController() : null;
  const timer = ctrl ? setTimeout(() => ctrl.abort(), timeoutMs) : null;
  const t0 = Date.now();
  try {
    const res = await fetch(url, ctrl ? { ...init, signal: ctrl.signal } : init);
    const latencyMs = Date.now() - t0;
    let data = null;
    try {
      data = await res.json();
    } catch {
      data = null;
    }
    return { res, data, latencyMs };
  } finally {
    if (timer) clearTimeout(timer);
  }
}

/* ────────────────────────────────────────────────────────────────────────── */
/*  Visual Components                                                         */
/* ────────────────────────────────────────────────────────────────────────── */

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
          duration: 650,
          easing: Easing.inOut(Easing.quad),
          useNativeDriver: true,
        }),
        Animated.timing(scale, {
          toValue: 1,
          duration: 650,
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

function SearchIcon({ color }) {
  return (
    <View style={{ width: 17, height: 17, alignItems: "center", justifyContent: "center" }}>
      <View
        style={{
          width: 11,
          height: 11,
          borderRadius: 6,
          borderWidth: 1.6,
          borderColor: color,
          marginTop: -2,
          marginLeft: -2,
        }}
      />
      <View
        style={{
          position: "absolute",
          right: 2,
          bottom: 2,
          width: 5,
          height: 1.6,
          backgroundColor: color,
          transform: [{ rotate: "45deg" }],
        }}
      />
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
      <Text style={{ color, fontSize: 10.5, fontWeight: "800", marginTop: -0.5 }}>
        i
      </Text>
    </View>
  );
}

/* ────────────────────────────────────────────────────────────────────────── */
/*  Message Row                                                               */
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
  if (Array.isArray(item.meta?.workflows) && item.meta.workflows.length > 0) {
    for (const wf of item.meta.workflows) {
      const shortWf = String(wf).replace(/^Dkachangal\//i, "");
      tags.push(`⚡ ${shortWf}`);
    }
  } else if (item.meta?.workflow) {
    tags.push(`⚡ ${String(item.meta.workflow).replace(/^Dkachangal\//i, "")}`);
  }
  if (item.meta?.nextWake != null && item.meta.nextWake !== "") {
    tags.push(`⏱ wake ${item.meta.nextWake}m`);
  }
  if (item.meta?.latencyMs != null) {
    tags.push(`${(item.meta.latencyMs / 1000).toFixed(1)}s`);
  }

  const showMeta = !newerSame || expanded || failed;
  let metaText = formatClock(item.tsMs);
  if (failed) metaText = `${item.error || "Not sent"} · tap to retry`;
  else if (sending) metaText = "Waiting for brain…";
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
          <Text style={[styles.dayText, { color: theme.textMuted }]}>
            {dayText}
          </Text>
        </View>
      ) : null}

      {showDivider ? (
        <View style={styles.dividerWrap}>
          <View
            style={[styles.dividerLine, { backgroundColor: theme.border }]}
          />
          <Text style={[styles.dividerText, { color: theme.accent }]}>
            {dividerCount} NEW MESSAGE{dividerCount === 1 ? "" : "S"}
          </Text>
          <View
            style={[styles.dividerLine, { backgroundColor: theme.border }]}
          />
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

        <View
          style={[
            styles.column,
            { alignItems: isOwn ? "flex-end" : "flex-start" },
          ]}
        >
          <View
            style={[styles.bubbleWrap, { marginBottom: item.reaction ? 10 : 0 }]}
          >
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
                  selectable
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
                          {
                            backgroundColor: isOwn
                              ? theme.ownTagBg
                              : theme.tagBg,
                          },
                        ]}
                      >
                        <Text
                          style={[
                            styles.tagText,
                            {
                              color: isOwn
                                ? theme.ownText
                                : theme.textSecondary,
                            },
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
/*  Main Screen                                                               */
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

  const [baseUrl, setBaseUrl] = useState(DEFAULT_BASE_URL);
  const [workerSecret, setWorkerSecret] = useState(DEFAULT_SECRET);
  const [draftUrl, setDraftUrl] = useState(DEFAULT_BASE_URL);
  const [draftSecret, setDraftSecret] = useState(DEFAULT_SECRET);
  const configRef = useRef({
    baseUrl: DEFAULT_BASE_URL,
    secret: DEFAULT_SECRET,
  });

  const [ready, setReady] = useState(false);
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState("");
  const [replyTo, setReplyTo] = useState(null);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [pending, setPending] = useState(0);
  const [pendingStartedAt, setPendingStartedAt] = useState(null);
  const [syncing, setSyncing] = useState(false);
  const [connection, setConnection] = useState("unknown"); // unknown | online | offline | auth_error
  const [latencyMs, setLatencyMs] = useState(null);
  const [stateSnap, setStateSnap] = useState(null);
  const [statusOpen, setStatusOpen] = useState(false);
  const [sheetTab, setSheetTab] = useState("overview"); // overview | pipelines | memory | config
  const [actionItem, setActionItem] = useState(null);
  const [divider, setDivider] = useState(null);
  const [unreadCount, setUnreadCount] = useState(0);
  const [isAtBottom, setIsAtBottom] = useState(true);
  const [expandedId, setExpandedId] = useState(null);
  const [keyboardVisible, setKeyboardVisible] = useState(false);
  const [nowTick, setNowTick] = useState(Date.now());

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
  const lastSyncAtRef = useRef(0);
  const settleTimerRef = useRef(null);
  const pendingRef = useRef(0);
  const lastSendAtRef = useRef(0);
  const lastTapRef = useRef({ id: null, time: 0 });
  const tapTimerRef = useRef(null);
  const notifAllowedRef = useRef(false);
  const sendPop = useRef(new Animated.Value(0)).current;

  const hasText = draft.trim().length > 0;
  const canSend = hasText && pending === 0;

  const activeTaskText = useMemo(
    () => describeActiveTask(stateSnap, awaitingInsights),
    [stateSnap, awaitingInsights]
  );

  useEffect(() => {
    configRef.current = {
      baseUrl: cleanBaseUrl(baseUrl),
      secret: String(workerSecret || "").trim(),
    };
  }, [baseUrl, workerSecret]);

  useEffect(() => {
    insightsRef.current = insightsSnap;
  }, [insightsSnap]);

  useEffect(() => {
    awaitingInsightsRef.current = awaitingInsights;
  }, [awaitingInsights]);

  useEffect(() => {
    if (!awaitingInsights) return undefined;
    const t = setTimeout(
      () => setAwaitingInsights(false),
      AWAITING_INSIGHTS_MAX_MS
    );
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
    AsyncStorage.setItem(KEY_LAST_READ, new Date(latest).toISOString()).catch(
      () => {}
    );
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

  const buildAuthHeaders = useCallback((extra = {}) => {
    const sec = configRef.current.secret;
    return {
      ...extra,
      ...(sec
        ? {
            "X-Pravaah-Secret": sec,
            Authorization: `Bearer ${sec}`,
          }
        : {}),
    };
  }, []);

  const syncFromWorker = useCallback(
    async (opts = {}) => {
      if (!hydratedRef.current || syncingRef.current) return;
      // Never poll /state while a /chat request is actively waiting for Gemini
      if (!opts.manual && pendingRef.current > 0) return;
      // Enforce cooldown to prevent burst duplicate /state requests
      const now = Date.now();
      if (!opts.manual && now - lastSyncAtRef.current < MIN_SYNC_GAP_MS) {
        return;
      }

      syncingRef.current = true;
      lastSyncAtRef.current = now;
      if (opts.manual) setSyncing(true);

      try {
        const stateEndpoint = `${configRef.current.baseUrl}/state`;
        const { res, data, latencyMs: ms } = await fetchJson(
          stateEndpoint,
          {
            method: "GET",
            headers: buildAuthHeaders({ "Cache-Control": "no-cache" }),
          },
          STATE_TIMEOUT_MS
        );
        if (res.status === 401 || res.status === 403) {
          setConnection("auth_error");
          return;
        }
        if (!res.ok || !data || data.ok === false) {
          throw new Error("state");
        }
        lastSyncAtRef.current = Date.now();
        setLatencyMs(ms);
        setStateSnap(data);
        setConnection("online");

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
    [
      buildAuthHeaders,
      commit,
      markFresh,
      markRead,
      registerIncoming,
      saveInsights,
    ]
  );

  const deliver = useCallback(
    async (id, text) => {
      if (settleTimerRef.current) {
        clearTimeout(settleTimerRef.current);
        settleTimerRef.current = null;
      }

      pendingRef.current += 1;
      setPending(pendingRef.current);
      setPendingStartedAt(Date.now());
      setNowTick(Date.now());

      try {
        const chatEndpoint = `${configRef.current.baseUrl}/chat`;
        const { res, data, latencyMs: ms } = await fetchJson(
          chatEndpoint,
          {
            method: "POST",
            headers: buildAuthHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify({ source: "app", text }),
          },
          CHAT_TIMEOUT_MS
        );

        if (res.status === 401 || res.status === 403) {
          setConnection("auth_error");
          throw new Error("Unauthorized (check secret)");
        }
        if (!res.ok || (data && data.ok === false)) {
          throw new Error(
            data && data.error ? asText(data.error) : `HTTP ${res.status}`
          );
        }
        const payload = data || {};
        if (payload.skipped === "unauthorized") {
          setConnection("auth_error");
          throw new Error("Rejected: bad secret");
        }

        setLatencyMs(ms);
        setConnection("online");

        const workflows = Array.isArray(payload.dispatched_workflows)
          ? payload.dispatched_workflows.map(asText)
          : payload.dispatched_workflow
          ? [asText(payload.dispatched_workflow)]
          : [];

        const rawReply =
          payload.reply_whatsapp ?? payload.reply ?? payload.message;
        const replyText =
          typeof rawReply === "string" && rawReply.trim()
            ? rawReply.trim()
            : workflows.length > 0
            ? `Dispatched ${workflows.join(", ")}.`
            : payload.skipped
            ? `Cycle skipped (${asText(payload.skipped)}).`
            : "Synced and checked.";

        const detectedFromChat = extractInsightsMetric(payload, replyText);
        if (detectedFromChat) {
          saveInsights(detectedFromChat);
          setAwaitingInsights(false);
        } else if (
          isInsightsRequest(text) ||
          workflows.some((w) => w.toLowerCase().includes("insight"))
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
            workflows,
            workflow: workflows[0] || null,
            nextWake: payload.next_wakeup_minutes ?? null,
            latencyMs: ms,
          },
        };
        markFresh([reply]);
        const next = commit((list) =>
          list
            .map((m) =>
              m.id === id ? { ...m, status: "delivered", error: undefined } : m
            )
            .concat(reply)
        );
        registerIncoming(next, [reply], false);
        haptic("success");

        // Let KV writes settle before doing a single quiet telemetry refresh
        settleTimerRef.current = setTimeout(() => {
          settleTimerRef.current = null;
          if (
            appStateRef.current === "active" &&
            pendingRef.current === 0
          ) {
            syncFromWorker({});
          }
        }, POST_CHAT_SETTLE_MS);
      } catch (err) {
        const msg =
          err && err.name === "AbortError"
            ? "Timed out after 90s"
            : (err && err.message) || "Failed to send";
        commit((list) =>
          list.map((m) =>
            m.id === id ? { ...m, status: "failed", error: msg } : m
          )
        );
      } finally {
        pendingRef.current = Math.max(0, pendingRef.current - 1);
        setPending(pendingRef.current);
        if (pendingRef.current === 0) {
          setPendingStartedAt(null);
        }
      }
    },
    [
      buildAuthHeaders,
      commit,
      markFresh,
      registerIncoming,
      syncFromWorker,
      saveInsights,
    ]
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
          KEY_CONFIG,
        ]);
      } catch {}
      if (!alive) return;

      const store = {};
      for (const pair of entries || []) store[pair[0]] = pair[1];

      if (store[KEY_CONFIG]) {
        try {
          const cfg = JSON.parse(store[KEY_CONFIG]);
          const u = cleanBaseUrl(cfg?.baseUrl || DEFAULT_BASE_URL);
          const s =
            typeof cfg?.secret === "string" ? cfg.secret : DEFAULT_SECRET;
          setBaseUrl(u);
          setDraftUrl(u);
          setWorkerSecret(s);
          setDraftSecret(s);
          configRef.current = { baseUrl: u, secret: s };
        } catch {}
      }

      const local = [];
      try {
        const parsed = store[KEY_MESSAGES]
          ? JSON.parse(store[KEY_MESSAGES])
          : [];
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
        else firstRunRef.current = true;
      } else {
        lastReadMsRef.current = readMs;
        const unread = local.filter(
          (m) => m.role === "PRAVAAH" && m.tsMs > readMs
        );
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

  useEffect(() => {
    if (!ready) return;
    ensureNotifPermission().then((ok) => {
      notifAllowedRef.current = ok;
    });
  }, [ready]);

  /* ── adaptive foreground-only polling + app state ────────────────────── */

// Replace the polling useEffect with:
useEffect(() => {
  if (!ready) return undefined;
  const interval = setInterval(() => {
    if (appStateRef.current === "active" && pendingRef.current === 0) {
      syncFromWorker({});
    }
  }, POLL_MS);
  return () => clearInterval(interval);
}, [ready, syncFromWorker]);

  useEffect(() => {
    const sub = AppState.addEventListener("change", (next) => {
      const prev = appStateRef.current;
      appStateRef.current = next;
      if (next === "active" && prev !== "active") {
        clearDeliveredNotifications();
        setNowTick(Date.now());
        if (pendingRef.current === 0) {
          syncFromWorker({ forceDivider: true });
        }
        if (isAtBottomRef.current && unreadIdsRef.current.size > 0) {
          markRead(messagesRef.current);
        }
      }
    });
    return () => sub.remove();
  }, [syncFromWorker, markRead]);

  /* ── local 1-second timer (zero network calls) ───────────────────────── */

  useEffect(() => {
    if (!ready) return undefined;
    if (pending === 0 && !activeTaskText && !statusOpen) return undefined;
    const tick = setInterval(() => {
      if (appStateRef.current === "active") {
        setNowTick(Date.now());
      }
    }, 1000);
    return () => clearInterval(tick);
  }, [ready, pending, activeTaskText, statusOpen]);

  /* ── keyboard & cleanup ──────────────────────────────────────────────── */

  useEffect(() => {
    const showEvt =
      Platform.OS === "ios" ? "keyboardWillShow" : "keyboardDidShow";
    const hideEvt =
      Platform.OS === "ios" ? "keyboardWillHide" : "keyboardDidHide";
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
      if (settleTimerRef.current) clearTimeout(settleTimerRef.current);
    },
    []
  );

  useEffect(() => {
    Animated.spring(sendPop, {
      toValue: canSend ? 1 : 0,
      friction: 6,
      tension: 140,
      useNativeDriver: true,
    }).start();
  }, [canSend, sendPop]);

  /* ── actions ─────────────────────────────────────────────────────────── */

  function handleSend(override) {
    const rawText = (typeof override === "string" ? override : draft).trim();
    if (!rawText || !ready) return;

    // Single-flight & double-tap guard: never stack concurrent /chat calls
    const now = Date.now();
    if (pendingRef.current > 0 || now - lastSendAtRef.current < 1000) {
      return;
    }
    lastSendAtRef.current = now;

    const text =
      typeof override !== "string" && replyTo
        ? `[Re: "${replyTo.text.slice(0, 70)}${
            replyTo.text.length > 70 ? "…" : ""
          }"]\n${rawText}`
        : rawText;

    haptic("light");
    if (typeof override !== "string") {
      setDraft("");
      setReplyTo(null);
    }
    setDivider(null);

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
      if (pendingRef.current > 0) return;
      const m = messagesRef.current.find((x) => x.id === id);
      if (!m || m.role !== "DK") return;
      haptic("light");
      const now = Date.now();
      lastSendAtRef.current = now;
      commit((list) =>
        list
          .map((x) =>
            x.id === id
              ? {
                  ...x,
                  status: "sending",
                  error: undefined,
                  ts: new Date(now).toISOString(),
                  tsMs: now,
                }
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
          m.id === id
            ? { ...m, reaction: m.reaction === emoji ? undefined : emoji }
            : m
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
      const near = e.nativeEvent.contentOffset.y < 60;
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

  function saveWorkerConfig() {
    const cleanUrl = cleanBaseUrl(draftUrl);
    const cleanSec = String(draftSecret || "").trim();
    setBaseUrl(cleanUrl);
    setDraftUrl(cleanUrl);
    setWorkerSecret(cleanSec);
    setDraftSecret(cleanSec);
    configRef.current = { baseUrl: cleanUrl, secret: cleanSec };
    AsyncStorage.setItem(
      KEY_CONFIG,
      JSON.stringify({ baseUrl: cleanUrl, secret: cleanSec })
    ).catch(() => {});
    haptic("success");
    syncFromWorker({ manual: true });
  }

  function clearChat() {
    Alert.alert(
      "Clear chat history?",
      "This removes the conversation saved on this phone. Pravaah's KV memory is untouched.",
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

  /* ── derived telemetry from /state ───────────────────────────────────── */

  const pair1Store = Array.isArray(stateSnap?.store_room?.pair1)
    ? stateSnap.store_room.pair1
    : [];
  const pair2Store = Array.isArray(stateSnap?.store_room?.pair2)
    ? stateSnap.store_room.pair2
    : [];

  const readyP1 = pair1Store.filter(
    (v) => v?.status === "ready_in_drive"
  ).length;
  const readyP2 = pair2Store.filter(
    (v) => v?.status === "ready_in_drive"
  ).length;

  const queuesP1 = Array.isArray(stateSnap?.prompt_queues?.pair1)
    ? stateSnap.prompt_queues.pair1
    : [];
  const queuesP2 = Array.isArray(stateSnap?.prompt_queues?.pair2)
    ? stateSnap.prompt_queues.pair2
    : [];

  const queuedP1 = queuesP1.filter((q) => q?.status === "queued").length;
  const queuedP2 = queuesP2.filter((q) => q?.status === "queued").length;

  const ghP1 = stateSnap?.github_actions?.pair1 || null;
  const ghP2 = stateSnap?.github_actions?.pair2 || null;

  const wakeupState = stateSnap?.wakeup_state || {};
  const timerAudit = stateSnap?.timer_audit || {};
  const nextWakeUtcMs = parseTs(wakeupState?.scheduled_for_utc);
  const secsUntilWake =
    nextWakeUtcMs != null
      ? Math.max(0, Math.round((nextWakeUtcMs - nowTick) / 1000))
      : typeof timerAudit?.seconds_until_next_wakeup === "number"
      ? timerAudit.seconds_until_next_wakeup
      : null;

  const ledgerCounts = stateSnap?.dispatch_ledger?.dailyCounts || {};
  const todayKeyStr = new Date(nowTick).toISOString().slice(0, 10);
  const todayUploads =
    typeof ledgerCounts[todayKeyStr] === "number"
      ? ledgerCounts[todayKeyStr]
      : Object.values(ledgerCounts).reduce(
          (acc, v) => (typeof v === "number" ? acc + v : acc),
          0
        );

  const calendarText = asText(stateSnap?.calendar).slice(0, 6000);
  const consciousnessText = asText(stateSnap?.consciousness).slice(0, 6000);

  const elapsedWaitSec =
    pending > 0 && pendingStartedAt
      ? Math.max(0, Math.floor((nowTick - pendingStartedAt) / 1000))
      : 0;

  const filteredMessages = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return messages;
    return messages.filter((m) => m.text.toLowerCase().includes(q));
  }, [messages, searchQuery]);

  const rows = useMemo(() => {
    const n = filteredMessages.length;
    const out = new Array(n);
    let lastOwnId = null;
    for (let i = n - 1; i >= 0; i--) {
      if (filteredMessages[i].role === "DK") {
        lastOwnId = filteredMessages[i].id;
        break;
      }
    }
    const dividerCount = divider
      ? filteredMessages.filter(
          (m) => m.role === "PRAVAAH" && m.tsMs >= divider.ts
        ).length
      : 0;
    const joined = (a, b) =>
      a.role === b.role &&
      b.tsMs - a.tsMs <= GROUP_GAP_MS &&
      dayKey(a.tsMs) === dayKey(b.tsMs);

    for (let i = 0; i < n; i++) {
      const m = filteredMessages[i];
      const older = i > 0 ? filteredMessages[i - 1] : null;
      const newer = i < n - 1 ? filteredMessages[i + 1] : null;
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
  }, [filteredMessages, divider, nowTick]);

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
      ? elapsedWaitSec < 3
        ? `sending to worker… (${elapsedWaitSec}s)`
        : `waiting for Gemini & GitHub… (${elapsedWaitSec}s)`
      : syncing
      ? "syncing telemetry…"
      : activeTaskText
      ? activeTaskText
      : connection === "auth_error"
      ? "Auth error · tap i -> Config to check secret"
      : connection === "offline"
      ? "Offline · showing saved chat"
      : connection === "unknown"
      ? "connecting…"
      : [
          latencyMs != null ? `Live · ${latencyMs}ms` : "Live",
          insightsSnap?.label || null,
        ]
          .filter(Boolean)
          .join(" · ");

  const sublineColor =
    connection === "auth_error"
      ? theme.danger
      : pending > 0 || activeTaskText
      ? theme.warn
      : connection === "online" && !syncing
      ? theme.online
      : theme.textSecondary;

  const dotColor =
    pending > 0 || activeTaskText
      ? theme.warn
      : connection === "online"
      ? theme.online
      : connection === "auth_error"
      ? theme.danger
      : connection === "offline"
      ? theme.offline
      : null;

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
              setSheetTab("overview");
              syncFromWorker({ manual: true });
              setStatusOpen(true);
            }}
          >
            <Avatar
              size={42}
              theme={theme}
              gapColor={theme.header}
              pulse={pending > 0 || syncing || !!activeTaskText}
              dotColor={dotColor}
            />
            <View style={styles.contactMeta}>
              <View style={styles.nameRow}>
                <Text style={[styles.contactName, { color: theme.text }]}>
                  pravaah
                </Text>
                <View
                  style={[
                    styles.versionBadge,
                    {
                      backgroundColor: theme.surfaceAlt,
                      borderColor: theme.border,
                    },
                  ]}
                >
                  <Text
                    style={[styles.versionText, { color: theme.accent }]}
                  >
                    v2.1
                  </Text>
                </View>
                {unreadCount > 0 ? (
                  <View style={styles.newPill}>
                    <GradientFill colors={theme.own} steps={8} />
                    <Text
                      style={[styles.newPillText, { color: theme.ownText }]}
                    >
                      {unreadCount} new
                    </Text>
                  </View>
                ) : null}
              </View>
              <Text
                style={[styles.contactSub, { color: sublineColor }]}
                numberOfLines={1}
              >
                {subline}
              </Text>
            </View>
          </Pressable>

          <Pressable
            onPress={() => {
              haptic("select");
              setSearchOpen((v) => {
                if (v) setSearchQuery("");
                return !v;
              });
            }}
            hitSlop={8}
            style={({ pressed }) => [
              styles.iconBtn,
              {
                backgroundColor: searchOpen
                  ? theme.surface
                  : theme.surfaceAlt,
                borderColor: searchOpen ? theme.accent : "transparent",
                borderWidth: searchOpen ? 1 : 0,
                opacity: pressed ? 0.6 : 1,
              },
            ]}
          >
            <SearchIcon color={searchOpen ? theme.accent : theme.text} />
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
              setSheetTab("overview");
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

        {/* ── Live Dual-Repo Telemetry Strip ─────────────────────────── */}
        {stateSnap ? (
          <Pressable
            onPress={() => {
              haptic("light");
              setSheetTab("pipelines");
              setStatusOpen(true);
            }}
            style={[
              styles.telemetryBar,
              {
                backgroundColor: theme.surface,
                borderBottomColor: theme.border,
              },
            ]}
          >
            <View style={styles.telemetryItem}>
              <View
                style={[
                  styles.statusDot,
                  {
                    backgroundColor:
                      ghP1?.status === "in_progress" ||
                      ghP1?.status === "queued"
                        ? theme.warn
                        : theme.online,
                  },
                ]}
              />
              <Text
                style={[styles.telemetryText, { color: theme.textSecondary }]}
              >
                P1{" "}
                <Text style={{ color: theme.text, fontWeight: "700" }}>
                  {readyP1}/{DRIVE_TARGET}
                </Text>
                {ghP1?.status && ghP1.status !== "completed"
                  ? ` · ${ghP1.status}`
                  : ""}
              </Text>
            </View>

            <View
              style={[styles.telemetrySep, { backgroundColor: theme.border }]}
            />

            <View style={styles.telemetryItem}>
              <View
                style={[
                  styles.statusDot,
                  {
                    backgroundColor:
                      ghP2?.status === "in_progress" ||
                      ghP2?.status === "queued"
                        ? theme.warn
                        : theme.online,
                  },
                ]}
              />
              <Text
                style={[styles.telemetryText, { color: theme.textSecondary }]}
              >
                P2{" "}
                <Text style={{ color: theme.text, fontWeight: "700" }}>
                  {readyP2}/{DRIVE_TARGET}
                </Text>
                {ghP2?.status && ghP2.status !== "completed"
                  ? ` · ${ghP2.status}`
                  : ""}
              </Text>
            </View>

            <View
              style={[styles.telemetrySep, { backgroundColor: theme.border }]}
            />

            <Text
              style={[styles.telemetryText, { color: theme.accent }]}
              numberOfLines={1}
            >
              {secsUntilWake != null
                ? `⏱ ${formatDurationShort(secsUntilWake)}`
                : "⏱ timer idle"}
            </Text>
          </Pressable>
        ) : null}

        {/* ── Active Task Banner (visible whenever waiting or runner active) ─ */}
        {pending > 0 || activeTaskText ? (
          <Pressable
            onPress={() => {
              haptic("light");
              setSheetTab("pipelines");
              setStatusOpen(true);
            }}
            style={[
              styles.taskBanner,
              {
                backgroundColor: theme.surfaceAlt,
                borderBottomColor: theme.border,
              },
            ]}
          >
            <ActivityIndicator size="small" color={theme.warn} />
            <Text
              style={[styles.taskBannerText, { color: theme.text }]}
              numberOfLines={2}
            >
              {pending > 0
                ? `Brain processing (${elapsedWaitSec}s) — waiting for Gemini / GitHub response…`
                : `Active: ${activeTaskText}`}
            </Text>
          </Pressable>
        ) : null}

        {/* ── Search Bar ─────────────────────────────────────────────── */}
        {searchOpen ? (
          <View
            style={[
              styles.searchBar,
              {
                backgroundColor: theme.surface,
                borderBottomColor: theme.border,
              },
            ]}
          >
            <TextInput
              style={[styles.searchInput, { color: theme.text }]}
              placeholder="Search saved messages…"
              placeholderTextColor={theme.textMuted}
              value={searchQuery}
              onChangeText={setSearchQuery}
              autoFocus
              returnKeyType="search"
            />
            {searchQuery.length > 0 ? (
              <Pressable onPress={() => setSearchQuery("")} hitSlop={8}>
                <Text style={[styles.searchClear, { color: theme.accent }]}>
                  Clear
                </Text>
              </Pressable>
            ) : null}
          </View>
        ) : null}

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
            keyboardDismissMode={
              Platform.OS === "ios" ? "interactive" : "on-drag"
            }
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

          {filteredMessages.length === 0 ? (
            <View pointerEvents="none" style={styles.emptyWrap}>
              <Avatar size={84} theme={theme} gapColor={theme.bg} />
              <Text style={[styles.emptyTitle, { color: theme.text }]}>
                {searchQuery ? "No matching messages" : "pravaah v2.1"}
              </Text>
              <Text style={[styles.emptySub, { color: theme.textSecondary }]}>
                {searchQuery
                  ? `Nothing matched "${searchQuery}".`
                  : "Direct command line to your Dual-Repo Brain. Send a prompt or tap any quick chip below."}
              </Text>
            </View>
          ) : null}

          {(!isAtBottom || unreadCount > 0) && filteredMessages.length > 0 ? (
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
                  <Text
                    style={[styles.fabBadgeText, { color: theme.ownText }]}
                  >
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
            <Text style={[styles.typingWaitText, { color: theme.textMuted }]}>
              {elapsedWaitSec}s
            </Text>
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
                  disabled={pending > 0}
                  onPress={() => handleSend(q.text)}
                  style={({ pressed }) => [
                    styles.quickChip,
                    {
                      backgroundColor: theme.surface,
                      borderColor: theme.border,
                      opacity: pending > 0 ? 0.45 : pressed ? 0.6 : 1,
                    },
                  ]}
                >
                  <Text style={[styles.quickText, { color: theme.text }]}>
                    {q.label}
                  </Text>
                </Pressable>
              ))}
            </ScrollView>
          </View>
        ) : null}

        {/* ── Reply Preview Bar ──────────────────────────────────────── */}
        {replyTo ? (
          <View
            style={[
              styles.replyBar,
              {
                backgroundColor: theme.surface,
                borderTopColor: theme.border,
              },
            ]}
          >
            <View
              style={[styles.replyAccent, { backgroundColor: theme.accent }]}
            />
            <View style={styles.flex}>
              <Text
                style={[styles.replyWho, { color: theme.accent }]}
                numberOfLines={1}
              >
                Replying to {replyTo.role === "DK" ? "yourself" : "pravaah"}
              </Text>
              <Text
                style={[styles.replySnippet, { color: theme.textSecondary }]}
                numberOfLines={1}
              >
                {replyTo.text}
              </Text>
            </View>
            <Pressable onPress={() => setReplyTo(null)} hitSlop={8}>
              <Text style={[styles.replyClose, { color: theme.textMuted }]}>
                ✕
              </Text>
            </Pressable>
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
              {
                backgroundColor: theme.inputBg,
                borderColor: theme.inputBorder,
              },
            ]}
          >
            <TextInput
              style={[styles.input, { color: theme.text }]}
              placeholder={
                pending > 0
                  ? "Waiting for reply before next send…"
                  : "Command or message…"
              }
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
                disabled={!canSend}
                hitSlop={6}
                style={({ pressed }) => [
                  styles.sendBtn,
                  {
                    backgroundColor: canSend
                      ? "transparent"
                      : theme.surfaceAlt,
                    opacity: pressed ? 0.7 : 1,
                  },
                ]}
              >
                {canSend ? (
                  <GradientFill colors={theme.own} steps={10} />
                ) : null}
                <Text
                  style={[
                    styles.sendArrow,
                    { color: canSend ? theme.ownText : theme.textMuted },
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
        <View
          style={[
            styles.backdrop,
            { backgroundColor: theme.overlay, justifyContent: "center" },
          ]}
        >
          <Pressable
            style={StyleSheet.absoluteFill}
            onPress={() => setActionItem(null)}
          />
          {actionItem ? (
            <View style={styles.actionWrap}>
              <View
                style={[
                  styles.reactionBar,
                  {
                    backgroundColor: theme.sheet,
                    borderColor: theme.border,
                  },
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
                      actionItem.reaction === emo && {
                        backgroundColor: theme.surfaceAlt,
                      },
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
                  {
                    backgroundColor: theme.sheet,
                    borderColor: theme.border,
                  },
                ]}
              >
                <Text
                  numberOfLines={4}
                  style={[styles.actionPreview, { color: theme.textSecondary }]}
                >
                  {actionItem.text}
                </Text>
                <View
                  style={[styles.actionSep, { backgroundColor: theme.border }]}
                />
                <Pressable
                  style={styles.actionRow}
                  onPress={() => {
                    setReplyTo(actionItem);
                    setActionItem(null);
                  }}
                >
                  <Text style={[styles.actionLabel, { color: theme.accent }]}>
                    Reply / Quote
                  </Text>
                </Pressable>
                {actionItem.role === "DK" &&
                actionItem.status === "failed" &&
                pending === 0 ? (
                  <Pressable
                    style={styles.actionRow}
                    onPress={() => {
                      const id = actionItem.id;
                      setActionItem(null);
                      retryMessage(id);
                    }}
                  >
                    <Text style={[styles.actionLabel, { color: theme.accent }]}>
                      Retry send
                    </Text>
                  </Pressable>
                ) : null}
                <Pressable
                  style={styles.actionRow}
                  onPress={() => shareMessage(actionItem)}
                >
                  <Text style={[styles.actionLabel, { color: theme.text }]}>
                    Share / Copy text
                  </Text>
                </Pressable>
                <Pressable
                  style={styles.actionRow}
                  onPress={() => setActionItem(null)}
                >
                  <Text
                    style={[
                      styles.actionLabel,
                      { color: theme.textSecondary },
                    ]}
                  >
                    Close
                  </Text>
                </Pressable>
              </View>
            </View>
          ) : null}
        </View>
      </Modal>

      {/* ── Brain Command Deck Sheet ─────────────────────────────────── */}
      <Modal
        visible={statusOpen}
        transparent
        animationType="slide"
        onRequestClose={() => setStatusOpen(false)}
      >
        <View
          style={[
            styles.backdrop,
            { backgroundColor: theme.overlay, justifyContent: "flex-end" },
          ]}
        >
          <Pressable
            style={StyleSheet.absoluteFill}
            onPress={() => setStatusOpen(false)}
          />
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
              <Avatar
                size={48}
                theme={theme}
                gapColor={theme.sheet}
                dotColor={dotColor}
              />
              <View style={styles.sheetHeadMeta}>
                <Text style={[styles.sheetTitle, { color: theme.text }]}>
                  Pravaah Command Deck
                </Text>
                <Text
                  style={[styles.sheetSub, { color: sublineColor }]}
                  numberOfLines={1}
                >
                  {subline}
                </Text>
              </View>
              <Pressable onPress={() => setStatusOpen(false)} hitSlop={10}>
                <Text style={[styles.sheetDone, { color: theme.accent }]}>
                  Done
                </Text>
              </Pressable>
            </View>

            {/* ── Sheet Tabs ─────────────────────────────────────────── */}
            <View
              style={[
                styles.tabBar,
                {
                  backgroundColor: theme.surface,
                  borderColor: theme.border,
                },
              ]}
            >
              {[
                { key: "overview", label: "Overview" },
                { key: "pipelines", label: "Pipelines" },
                { key: "memory", label: "Memory" },
                { key: "config", label: "Config" },
              ].map((t) => {
                const active = sheetTab === t.key;
                return (
                  <Pressable
                    key={t.key}
                    onPress={() => {
                      haptic("select");
                      setSheetTab(t.key);
                    }}
                    style={[
                      styles.tabPill,
                      active && { backgroundColor: theme.surfaceAlt },
                    ]}
                  >
                    <Text
                      style={[
                        styles.tabText,
                        { color: active ? theme.accent : theme.textSecondary },
                      ]}
                    >
                      {t.label}
                    </Text>
                  </Pressable>
                );
              })}
            </View>

            <ScrollView
              contentContainerStyle={styles.sheetBody}
              showsVerticalScrollIndicator={false}
              keyboardShouldPersistTaps="handled"
            >
              {sheetTab === "overview" ? (
                <>
                  {/* Dual-Repo Stockpile KPIs */}
                  <View style={styles.kpiRow}>
                    <View
                      style={[
                        styles.kpiBox,
                        {
                          backgroundColor: theme.surface,
                          borderColor: theme.border,
                        },
                      ]}
                    >
                      <Text
                        style={[styles.kpiTag, { color: theme.accent }]}
                      >
                        PAIR 1 · PRAVAAH
                      </Text>
                      <Text style={[styles.kpiNum, { color: theme.text }]}>
                        {readyP1}/{DRIVE_TARGET}
                      </Text>
                      <Text
                        style={[
                          styles.kpiLbl,
                          { color: theme.textSecondary },
                        ]}
                      >
                        Drive ready · {queuedP1} queued
                      </Text>
                      <View style={styles.pipRow}>
                        {Array.from({ length: DRIVE_TARGET }, (_, i) => (
                          <View
                            key={i}
                            style={[
                              styles.pip,
                              i >= readyP1 && {
                                backgroundColor: theme.surfaceAlt,
                              },
                            ]}
                          >
                            {i < readyP1 ? (
                              <GradientFill colors={theme.own} steps={6} />
                            ) : null}
                          </View>
                        ))}
                      </View>
                    </View>

                    <View
                      style={[
                        styles.kpiBox,
                        {
                          backgroundColor: theme.surface,
                          borderColor: theme.border,
                        },
                      ]}
                    >
                      <Text
                        style={[styles.kpiTag, { color: theme.accent }]}
                      >
                        PAIR 2 · BOUNCY
                      </Text>
                      <Text style={[styles.kpiNum, { color: theme.text }]}>
                        {readyP2}/{DRIVE_TARGET}
                      </Text>
                      <Text
                        style={[
                          styles.kpiLbl,
                          { color: theme.textSecondary },
                        ]}
                      >
                        Drive ready · {queuedP2} queued
                      </Text>
                      <View style={styles.pipRow}>
                        {Array.from({ length: DRIVE_TARGET }, (_, i) => (
                          <View
                            key={i}
                            style={[
                              styles.pip,
                              i >= readyP2 && {
                                backgroundColor: theme.surfaceAlt,
                              },
                            ]}
                          >
                            {i < readyP2 ? (
                              <GradientFill colors={theme.own} steps={6} />
                            ) : null}
                          </View>
                        ))}
                      </View>
                    </View>
                  </View>

                  {/* Timer & Ledger Telemetry */}
                  <View
                    style={[
                      styles.infoCard,
                      {
                        backgroundColor: theme.surface,
                        borderColor: theme.border,
                      },
                    ]}
                  >
                    <Text
                      style={[
                        styles.infoHeading,
                        { color: theme.textMuted },
                      ]}
                    >
                      QSTASH HEARTBEAT & DAILY LEDGER
                    </Text>
                    <Text style={[styles.infoCopy, { color: theme.text }]}>
                      {secsUntilWake != null
                        ? `Next wakeup in ${formatDurationShort(
                            secsUntilWake
                          )}${
                            nextWakeUtcMs
                              ? ` (${formatClock(nextWakeUtcMs)} IST)`
                              : ""
                          }`
                        : timerAudit?.reason || "No scheduled wakeup recorded"}
                      {`\nDaily ledger dispatches: ${todayUploads}`}
                    </Text>
                  </View>

                  {/* Latest Insights */}
                  <View
                    style={[
                      styles.infoCard,
                      {
                        backgroundColor: theme.surface,
                        borderColor: theme.border,
                      },
                    ]}
                  >
                    <Text
                      style={[
                        styles.infoHeading,
                        { color: theme.textMuted },
                      ]}
                    >
                      LATEST INSIGHTS
                    </Text>
                    <Text style={[styles.infoCopy, { color: theme.text }]}>
                      {insightsSnap?.label
                        ? `${insightsSnap.label} · updated ${formatClock(
                            insightsSnap.updatedAt || Date.now()
                          )}`
                        : "No metrics pulled yet. Tap “Pull insights” in the chat."}
                    </Text>
                  </View>

                  <Pressable
                    onPress={() => syncFromWorker({ manual: true })}
                    style={({ pressed }) => [
                      styles.primaryBtn,
                      { opacity: pressed ? 0.8 : 1 },
                    ]}
                  >
                    <GradientFill colors={theme.own} steps={12} />
                    {syncing ? (
                      <ActivityIndicator color={theme.ownText} />
                    ) : (
                      <Text
                        style={[
                          styles.primaryBtnText,
                          { color: theme.ownText },
                        ]}
                      >
                        Sync telemetry now
                      </Text>
                    )}
                  </Pressable>
                </>
              ) : null}

              {sheetTab === "pipelines" ? (
                <>
                  {/* GitHub Runners */}
                  <View
                    style={[
                      styles.infoCard,
                      {
                        backgroundColor: theme.surface,
                        borderColor: theme.border,
                      },
                    ]}
                  >
                    <Text
                      style={[
                        styles.infoHeading,
                        { color: theme.textMuted },
                      ]}
                    >
                      GITHUB ACTIONS RUNNERS
                    </Text>
                    <Text style={[styles.infoCopy, { color: theme.text }]}>
                      {`Pair 1 (pravaah): ${ghP1?.status || "unknown"}${
                        ghP1?.conclusion ? ` (${ghP1.conclusion})` : ""
                      }\nPair 2 (bouncy): ${ghP2?.status || "unknown"}${
                        ghP2?.conclusion ? ` (${ghP2.conclusion})` : ""
                      }`}
                    </Text>
                  </View>

                  {/* Store Room Inventory */}
                  <View
                    style={[
                      styles.infoCard,
                      {
                        backgroundColor: theme.surface,
                        borderColor: theme.border,
                      },
                    ]}
                  >
                    <Text
                      style={[
                        styles.infoHeading,
                        { color: theme.textMuted },
                      ]}
                    >
                      STORE ROOM · READY IN DRIVE
                    </Text>
                    {pair1Store.length === 0 && pair2Store.length === 0 ? (
                      <Text
                        style={[
                          styles.infoCopy,
                          { color: theme.textSecondary },
                        ]}
                      >
                        No rendered videos in store room right now.
                      </Text>
                    ) : (
                      <Text style={[styles.infoCopy, { color: theme.text }]}>
                        {[
                          ...pair1Store.map(
                            (v, i) =>
                              `[P1 #${i + 1}] ${
                                v?.title || v?.topic || v?.id || "Video"
                              } (${v?.status || "?"})`
                          ),
                          ...pair2Store.map(
                            (v, i) =>
                              `[P2 #${i + 1}] ${
                                v?.title || v?.topic || v?.id || "Simulation"
                              } (${v?.status || "?"})`
                          ),
                        ].join("\n")}
                      </Text>
                    )}
                  </View>

                  {/* Queued Prompts */}
                  <View
                    style={[
                      styles.infoCard,
                      {
                        backgroundColor: theme.surface,
                        borderColor: theme.border,
                      },
                    ]}
                  >
                    <Text
                      style={[
                        styles.infoHeading,
                        { color: theme.textMuted },
                      ]}
                    >
                      PROMPT QUEUES ({queuedP1 + queuedP2} QUEUED)
                    </Text>
                    {queuesP1.length === 0 && queuesP2.length === 0 ? (
                      <Text
                        style={[
                          styles.infoCopy,
                          { color: theme.textSecondary },
                        ]}
                      >
                        Prompt queues are currently empty.
                      </Text>
                    ) : (
                      <Text style={[styles.infoCopy, { color: theme.text }]}>
                        {[
                          ...queuesP1
                            .slice(0, 6)
                            .map(
                              (q, i) =>
                                `[P1] ${i + 1}. ${
                                  q?.topic || q?.prompt || q?.title || "Prompt"
                                } · ${q?.status || "queued"}`
                            ),
                          ...queuesP2
                            .slice(0, 6)
                            .map(
                              (q, i) =>
                                `[P2] ${i + 1}. ${
                                  q?.topic || q?.prompt || q?.title || "Prompt"
                                } · ${q?.status || "queued"}`
                            ),
                        ].join("\n")}
                      </Text>
                    )}
                  </View>
                </>
              ) : null}

              {sheetTab === "memory" ? (
                <>
                  <View
                    style={[
                      styles.infoCard,
                      {
                        backgroundColor: theme.surface,
                        borderColor: theme.border,
                      },
                    ]}
                  >
                    <Text
                      style={[
                        styles.infoHeading,
                        { color: theme.textMuted },
                      ]}
                    >
                      CALENDAR & SCHEDULE
                    </Text>
                    <Text style={[styles.infoCopy, { color: theme.text }]}>
                      {calendarText || "No calendar data synced yet."}
                    </Text>
                  </View>

                  <View
                    style={[
                      styles.infoCard,
                      {
                        backgroundColor: theme.surface,
                        borderColor: theme.border,
                      },
                    ]}
                  >
                    <Text
                      style={[
                        styles.infoHeading,
                        { color: theme.textMuted },
                      ]}
                    >
                      CONSCIOUSNESS SNAPSHOT
                    </Text>
                    <Text style={[styles.infoCopy, { color: theme.text }]}>
                      {consciousnessText ||
                        "No consciousness snapshot synced yet."}
                    </Text>
                  </View>
                </>
              ) : null}

              {sheetTab === "config" ? (
                <>
                  {/* Endpoint & Secret */}
                  <View
                    style={[
                      styles.infoCard,
                      {
                        backgroundColor: theme.surface,
                        borderColor: theme.border,
                      },
                    ]}
                  >
                    <Text
                      style={[
                        styles.infoHeading,
                        { color: theme.textMuted },
                      ]}
                    >
                      WORKER CONNECTION
                    </Text>
                    <Text
                      style={[
                        styles.fieldLabel,
                        { color: theme.textSecondary },
                      ]}
                    >
                      Worker Base URL
                    </Text>
                    <TextInput
                      style={[
                        styles.configInput,
                        {
                          color: theme.text,
                          backgroundColor: theme.sheet,
                          borderColor: theme.border,
                        },
                      ]}
                      value={draftUrl}
                      onChangeText={setDraftUrl}
                      autoCapitalize="none"
                      autoCorrect={false}
                      placeholder="https://...workers.dev"
                      placeholderTextColor={theme.textMuted}
                    />

                    <Text
                      style={[
                        styles.fieldLabel,
                        { color: theme.textSecondary, marginTop: 6 },
                      ]}
                    >
                      X-Pravaah-Secret
                    </Text>
                    <TextInput
                      style={[
                        styles.configInput,
                        {
                          color: theme.text,
                          backgroundColor: theme.sheet,
                          borderColor: theme.border,
                        },
                      ]}
                      value={draftSecret}
                      onChangeText={setDraftSecret}
                      autoCapitalize="none"
                      autoCorrect={false}
                      secureTextEntry
                      placeholder="pravaah_cb_..."
                      placeholderTextColor={theme.textMuted}
                    />

                    <Pressable
                      onPress={saveWorkerConfig}
                      style={({ pressed }) => [
                        styles.primaryBtn,
                        { marginTop: 8, opacity: pressed ? 0.8 : 1 },
                      ]}
                    >
                      <GradientFill colors={theme.own} steps={12} />
                      <Text
                        style={[
                          styles.primaryBtnText,
                          { color: theme.ownText },
                        ]}
                      >
                        Save & test connection
                      </Text>
                    </Pressable>
                  </View>

                  {/* Appearance */}
                  <View
                    style={[
                      styles.infoCard,
                      {
                        backgroundColor: theme.surface,
                        borderColor: theme.border,
                      },
                    ]}
                  >
                    <Text
                      style={[
                        styles.infoHeading,
                        { color: theme.textMuted },
                      ]}
                    >
                      APPEARANCE
                    </Text>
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
                                <View
                                  style={[
                                    styles.swatchBase,
                                    { backgroundColor: t.bg },
                                  ]}
                                >
                                  <View
                                    style={[
                                      styles.swatchIn,
                                      { backgroundColor: t.incoming },
                                    ]}
                                  />
                                  <View
                                    style={[
                                      styles.swatchOut,
                                      { overflow: "hidden" },
                                    ]}
                                  >
                                    <GradientFill colors={t.own} steps={6} />
                                  </View>
                                </View>
                              ) : (
                                <View
                                  style={[
                                    styles.swatchBase,
                                    { flexDirection: "row", padding: 0 },
                                  ]}
                                >
                                  <View
                                    style={{
                                      flex: 1,
                                      backgroundColor: THEMES.obsidian.bg,
                                    }}
                                  />
                                  <View
                                    style={{
                                      flex: 1,
                                      backgroundColor: THEMES.ivory.bg,
                                    }}
                                  />
                                </View>
                              )}
                            </View>
                            <Text
                              style={[
                                styles.swatchLabel,
                                {
                                  color: on
                                    ? theme.text
                                    : theme.textSecondary,
                                },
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
                    onPress={clearChat}
                    style={({ pressed }) => [
                      styles.ghostBtn,
                      { borderColor: theme.danger, opacity: pressed ? 0.6 : 1 },
                    ]}
                  >
                    <Text
                      style={[styles.ghostBtnText, { color: theme.danger }]}
                    >
                      Clear chat history on this phone
                    </Text>
                  </Pressable>
                </>
              ) : null}

              <Text style={[styles.footnote, { color: theme.textMuted }]}>
                Chat history & config are stored locally on this device.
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
    gap: 8,
  },
  contactArea: { flex: 1, flexDirection: "row", alignItems: "center", gap: 11 },
  contactMeta: { flex: 1 },
  nameRow: { flexDirection: "row", alignItems: "center", gap: 7 },
  contactName: { fontSize: 17, fontWeight: "700", letterSpacing: 0.6 },
  versionBadge: {
    paddingHorizontal: 6,
    paddingVertical: 1,
    borderRadius: 6,
    borderWidth: StyleSheet.hairlineWidth,
  },
  versionText: { fontSize: 10, fontWeight: "800", letterSpacing: 0.4 },
  contactSub: {
    fontSize: 12,
    marginTop: 1.5,
    fontWeight: "500",
    letterSpacing: 0.1,
  },
  newPill: {
    paddingHorizontal: 8,
    paddingVertical: 2,
    borderRadius: 999,
    overflow: "hidden",
  },
  newPillText: { fontSize: 10.5, fontWeight: "800" },
  iconBtn: {
    width: 34,
    height: 34,
    borderRadius: 17,
    alignItems: "center",
    justifyContent: "center",
  },

  telemetryBar: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: 14,
    paddingVertical: 7,
    borderBottomWidth: StyleSheet.hairlineWidth,
  },
  telemetryItem: { flexDirection: "row", alignItems: "center", gap: 6 },
  statusDot: { width: 6, height: 6, borderRadius: 3 },
  telemetryText: { fontSize: 11.5, fontWeight: "600", letterSpacing: 0.2 },
  telemetrySep: { width: 1, height: 12 },

  taskBanner: {
    flexDirection: "row",
    alignItems: "center",
    gap: 9,
    paddingHorizontal: 14,
    paddingVertical: 8,
    borderBottomWidth: StyleSheet.hairlineWidth,
  },
  taskBannerText: {
    flex: 1,
    fontSize: 12,
    fontWeight: "600",
    lineHeight: 16,
  },

  searchBar: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 14,
    paddingVertical: 8,
    borderBottomWidth: StyleSheet.hairlineWidth,
    gap: 10,
  },
  searchInput: { flex: 1, fontSize: 14, paddingVertical: 2 },
  searchClear: { fontSize: 12.5, fontWeight: "700" },

  listContent: { paddingTop: 10, paddingBottom: 14, paddingHorizontal: 10 },

  dayWrap: { alignItems: "center", marginVertical: 14 },
  dayText: {
    fontSize: 10.5,
    fontWeight: "700",
    letterSpacing: 1.2,
    textTransform: "uppercase",
  },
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
  column: { maxWidth: "80%" },
  bubbleWrap: { position: "relative" },
  bubble: {
    overflow: "hidden",
    paddingHorizontal: 14,
    paddingVertical: 9,
  },
  msgText: { fontSize: 15.5, lineHeight: 21.5 },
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
  emptyTitle: {
    fontSize: 22,
    fontWeight: "700",
    marginTop: 8,
    letterSpacing: 0.6,
  },
  emptySub: { fontSize: 14, lineHeight: 20, textAlign: "center" },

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
    alignItems: "center",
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
  typingWaitText: { fontSize: 11, fontWeight: "600", marginLeft: 2 },
  dotsRow: { flexDirection: "row", gap: 5, alignItems: "center", height: 14 },

  quickWrap: { paddingTop: 6, paddingBottom: 2 },
  quickStrip: { paddingHorizontal: 12, gap: 8 },
  quickChip: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 13,
    paddingVertical: 7.5,
    borderRadius: 999,
    borderWidth: StyleSheet.hairlineWidth,
  },
  quickText: { fontSize: 12.5, fontWeight: "600", letterSpacing: 0.2 },

  replyBar: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 14,
    paddingVertical: 8,
    borderTopWidth: StyleSheet.hairlineWidth,
    gap: 10,
  },
  replyAccent: { width: 3, height: 28, borderRadius: 2 },
  replyWho: { fontSize: 11.5, fontWeight: "700" },
  replySnippet: { fontSize: 12.5, marginTop: 1 },
  replyClose: { fontSize: 15, fontWeight: "700", paddingHorizontal: 4 },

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
  reactionBtnEmoji: { fontSize: 24 },
  actionCard: {
    borderRadius: 20,
    borderWidth: StyleSheet.hairlineWidth,
    overflow: "hidden",
  },
  actionPreview: { fontSize: 14, lineHeight: 20, padding: 16 },
  actionSep: { height: StyleSheet.hairlineWidth },
  actionRow: { paddingVertical: 14, paddingHorizontal: 16 },
  actionLabel: { fontSize: 15.5, fontWeight: "600" },

  sheet: {
    borderTopLeftRadius: 28,
    borderTopRightRadius: 28,
    borderWidth: StyleSheet.hairlineWidth,
    maxHeight: "88%",
    paddingHorizontal: 18,
    paddingTop: 10,
  },
  grab: {
    alignSelf: "center",
    width: 40,
    height: 4,
    borderRadius: 2,
    marginBottom: 12,
  },
  sheetHead: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    marginBottom: 12,
  },
  sheetHeadMeta: { flex: 1 },
  sheetTitle: { fontSize: 18.5, fontWeight: "700", letterSpacing: 0.3 },
  sheetSub: { fontSize: 12, marginTop: 2, fontWeight: "500" },
  sheetDone: { fontSize: 16, fontWeight: "700" },

  tabBar: {
    flexDirection: "row",
    borderRadius: 14,
    borderWidth: StyleSheet.hairlineWidth,
    padding: 4,
    marginBottom: 12,
    gap: 4,
  },
  tabPill: {
    flex: 1,
    paddingVertical: 7,
    borderRadius: 10,
    alignItems: "center",
  },
  tabText: { fontSize: 12.5, fontWeight: "700", letterSpacing: 0.2 },

  sheetBody: { gap: 12, paddingBottom: 10 },

  kpiRow: { flexDirection: "row", gap: 10 },
  kpiBox: {
    flex: 1,
    borderRadius: 18,
    borderWidth: StyleSheet.hairlineWidth,
    padding: 14,
    gap: 3,
  },
  kpiTag: { fontSize: 10, fontWeight: "800", letterSpacing: 0.9 },
  kpiNum: { fontSize: 26, fontWeight: "700", marginTop: 2 },
  kpiLbl: { fontSize: 11.5, fontWeight: "600" },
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

  fieldLabel: { fontSize: 12, fontWeight: "600" },
  configInput: {
    borderRadius: 12,
    borderWidth: StyleSheet.hairlineWidth,
    paddingHorizontal: 12,
    paddingVertical: 10,
    fontSize: 13.5,
  },

  swatchGrid: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  swatchCard: {
    width: "31.5%",
    borderRadius: 14,
    padding: 8,
    gap: 7,
    alignItems: "center",
  },
  swatchPreview: {
    width: "100%",
    height: 44,
    borderRadius: 9,
    overflow: "hidden",
  },
  swatchBase: {
    flex: 1,
    padding: 6,
    justifyContent: "space-between",
  },
  swatchIn: {
    width: "55%",
    height: 9,
    borderRadius: 5,
    alignSelf: "flex-start",
  },
  swatchOut: {
    width: "55%",
    height: 9,
    borderRadius: 5,
    alignSelf: "flex-end",
  },
  swatchLabel: { fontSize: 12, fontWeight: "700", letterSpacing: 0.2 },

  primaryBtn: {
    height: 48,
    borderRadius: 15,
    overflow: "hidden",
    alignItems: "center",
    justifyContent: "center",
  },
  primaryBtnText: { fontSize: 15.5, fontWeight: "700", letterSpacing: 0.3 },
  ghostBtn: {
    height: 46,
    borderRadius: 15,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  ghostBtnText: { fontSize: 14, fontWeight: "700" },
  footnote: { fontSize: 11.5, textAlign: "center", marginTop: 2 },
});