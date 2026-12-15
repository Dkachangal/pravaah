import { useSyncExternalStore } from "react";
import { AppState } from "react-native";
import type { Snapshot } from "./derive";
import { performSync, postChat, Msg, History } from "./sync";
import {
  KEYS, Config, Prefs, Meta, Usage, DEFAULT_CONFIG, DEFAULT_PREFS, DEFAULT_META,
  loadConfig, loadPrefs, loadMeta, patchMeta, readJson, writeJson,
} from "./storage";
import { uid } from "./format";

export type State = {
  ready: boolean;
  config: Config;
  prefs: Prefs;
  meta: Meta;
  snap: Snapshot | null;
  messages: Msg[];
  history: History;
  usage: Usage;
  syncing: boolean;
  sending: boolean;
  error: string | null;
  bgStatus: string;
};

let state: State = {
  ready: false, config: DEFAULT_CONFIG, prefs: DEFAULT_PREFS, meta: DEFAULT_META, snap: null,
  messages: [], history: {}, usage: {}, syncing: false, sending: false, error: null, bgStatus: "…",
};
const subs = new Set<() => void>();
const set = (patch: Partial<State>) => {
  state = { ...state, ...patch };
  subs.forEach((f) => f());
};
export const getState = () => state;

export function useStore<T>(sel: (s: State) => T): T {
  return useSyncExternalStore(
    (cb) => { subs.add(cb); return () => subs.delete(cb); },
    () => sel(state),
    () => sel(state)
  );
}

/** Reload everything from disk (no network). Used on start and whenever the app returns to foreground,
 *  so data written by the background task appears instantly. */
export async function hydrate() {
  const [config, prefs, meta, snap, messages, history, usage] = await Promise.all([
    loadConfig(), loadPrefs(), loadMeta(),
    readJson<Snapshot | null>(KEYS.snap, null),
    readJson<Msg[]>(KEYS.messages, []),
    readJson<History>(KEYS.history, {}),
    readJson<Usage>(KEYS.usage, {}),
  ]);
  set({ ready: true, config, prefs, meta, snap, messages, history, usage });
}

let inflight: Promise<void> | null = null;
export function syncNow(kind: "manual" | "launch" = "manual"): Promise<void> {
  if (inflight) return inflight;
  set({ syncing: true, error: null });
  inflight = performSync(kind)
    .then((r) => set({ snap: r.snap, messages: r.messages, history: r.history, usage: r.usage, syncing: false }))
    .catch((e) => set({ syncing: false, error: String(e?.message || e) }))
    .finally(() => { inflight = null; });
  return inflight;
}

export async function bootstrap() {
  await hydrate();
  const s = getState();
  // Only auto-fetch on a brand new empty cache; afterwards updates come from manual refresh or 30-min background sync
  if (!s.snap) syncNow("launch");
}

AppState.addEventListener("change", (st) => {
  if (st === "active" && state.ready) hydrate();
});

async function persistMessages(list: Msg[]) {
  set({ messages: list });
  await writeJson(KEYS.messages, list);
}

export async function sendMessage(text: string, retryId?: string) {
  const t = text.trim();
  if (!t || state.sending) return;
  const id = retryId || uid();
  let list = retryId
    ? state.messages.map((m) => (m.id === id ? { ...m, status: "sending" as const } : m))
    : [...state.messages, { id, role: "DK" as const, text: t, ts: Date.now(), status: "sending" as const }];
  await persistMessages(list);
  set({ sending: true });
  try {
    const r = await postChat(t, id);
    const usage = await readJson<Usage>(KEYS.usage, {});
    list = getState().messages.map((m) => (m.id === id ? { ...m, status: undefined } : m));
    const reply = String(r?.reply_whatsapp || "").trim();
    const wf: string[] = Array.isArray(r?.dispatched_workflows) ? r.dispatched_workflows : [];
    const bits = [
      r?.queued ? `queued · ${r.queued_count || 1} in line` : "",
      r?.already_running ? "already running" : "",
      wf.length ? `dispatched ${wf.join(", ")}` : "",
      r?.next_wakeup_minutes ? `next wake ${r.next_wakeup_minutes}m` : "",
    ].filter(Boolean);
    if (reply) list = [...list, { id: uid(), role: "PRAVAAH", text: reply, ts: Date.now(), meta: bits.join(" · ") || undefined }];
    else if (r?.deduplicated) list = [...list, { id: uid(), role: "PRAVAAH", text: "Already got that one, DK — it's being handled.", ts: Date.now(), meta: "deduplicated" }];
    await persistMessages(list);
    set({ sending: false, usage });
  } catch (e: any) {
    await persistMessages(getState().messages.map((m) => (m.id === id ? { ...m, status: "failed" as const } : m)));
    set({ sending: false, error: String(e?.message || e) });
  }
}

export async function clearChat() {
  await persistMessages([]);
}

export async function savePrefs(p: Partial<Prefs>) {
  const prefs = { ...state.prefs, ...p, notif: { ...state.prefs.notif, ...(p.notif || {}) } };
  set({ prefs });
  await writeJson(KEYS.prefs, prefs);
}

export async function saveConfig(c: Config) {
  set({ config: c });
  await writeJson(KEYS.config, c);
}

export async function markChatSeen() {
  const last = state.messages[state.messages.length - 1];
  if (!last || last.ts <= state.meta.seenChatTs) return;
  set({ meta: await patchMeta({ seenChatTs: last.ts }) });
}

export const setBgStatus = (bgStatus: string) => set({ bgStatus });

export async function wipeCache() {
  await Promise.all([KEYS.snap, KEYS.history, KEYS.usage].map((k) => writeJson(k, null)));
  set({ snap: null, history: {}, usage: {} });
}
