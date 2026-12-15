import { derive, diff, Snapshot, NotifEvent, PAIRS, headline } from "./derive";
import { dayKey, normText, parseTs } from "./format";
import { KEYS, Config, Usage, loadConfig, readJson, writeJson } from "./storage";

export type Msg = {
  id: string; role: "DK" | "PRAVAAH"; text: string; ts: number;
  status?: "sending" | "failed"; meta?: string;
};
export type HistPoint = { t: number; yt: number; ig: number; subs: number; fol: number };
export type History = Record<string, HistPoint[]>;
export type UsageKind = "bg" | "manual" | "launch" | "chat";

export const BG_INTERVAL_MIN = 30;
export const STALE_MS = 30 * 60000;
const MAX_MSGS = 500;
const MATCH_MS = 10 * 60000;

function headers(cfg: Config, extra: Record<string, string> = {}) {
  const h: Record<string, string> = { Accept: "application/json", ...extra };
  if (cfg.secret) h["X-Pravaah-Secret"] = cfg.secret;
  return h;
}

export async function fetchJson(url: string, init: RequestInit, timeoutMs: number) {
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await fetch(url, { ...init, signal: ctrl.signal });
    const text = await res.text();
    let data: any = null;
    try { data = JSON.parse(text); } catch {}
    if (!res.ok) throw new Error(data?.error || `HTTP ${res.status}`);
    if (!data) throw new Error("Bad JSON from worker");
    return data;
  } catch (e: any) {
    throw new Error(e?.name === "AbortError" ? "Timed out" : String(e?.message || e));
  } finally {
    clearTimeout(t);
  }
}

export async function bumpUsage(kind: UsageKind): Promise<Usage> {
  const u = await readJson<Usage>(KEYS.usage, {});
  const k = dayKey();
  const prev = u[k];
  u[k] = { bg: prev?.bg ?? 0, manual: prev?.manual ?? 0, launch: prev?.launch ?? 0, chat: prev?.chat ?? 0 };
  u[k][kind] += 1;
  const keys = Object.keys(u).sort().slice(-14);
  const trimmed: Usage = {};
  keys.forEach((x) => (trimmed[x] = u[x]));
  await writeJson(KEYS.usage, trimmed);
  return trimmed;
}

export function mergeChat(local: Msg[], server: Snapshot["chat"]): { list: Msg[]; added: number } {
  const list = local.slice();
  const used = new Set<number>();
  let added = 0;
  for (const s of server) {
    const key = normText(s.text);
    const sTs = s.ts ?? Date.now();
    let hit = -1;
    for (let i = list.length - 1; i >= 0; i--) {
      const l = list[i];
      if (used.has(i) || l.role !== s.role || normText(l.text) !== key) continue;
      if (Math.abs(l.ts - sTs) <= MATCH_MS) { hit = i; break; }
    }
    if (hit >= 0) {
      used.add(hit);
      if (list[hit].status) list[hit] = { ...list[hit], status: undefined };
      continue;
    }
    list.push({ id: `s-${sTs}-${key.slice(0, 16)}`, role: s.role, text: s.text, ts: sTs });
    used.add(list.length - 1);
    added++;
  }
  list.sort((a, b) => a.ts - b.ts);
  return { list: list.slice(-MAX_MSGS), added };
}

function recordHistory(h: History, snap: Snapshot): History {
  const out = { ...h };
  for (const p of PAIRS) {
    const i = snap.insights[p];
    const t = parseTs(i?.collected_at_utc);
    const hl = headline(i);
    if (!t || !hl) continue;
    const list = (out[p] || []).slice();
    if (list.some((x) => x.t === t)) continue;
    list.push({ t, yt: hl.ytViews, ig: hl.igViews, subs: hl.ytSubs, fol: hl.igFollowers });
    list.sort((a, b) => a.t - b.t);
    out[p] = list.slice(-60);
  }
  return out;
}

/** One read: GET /state → derive → diff → persist. Shared by foreground + background task. */
export async function performSync(kind: UsageKind): Promise<{ snap: Snapshot; events: NotifEvent[]; messages: Msg[]; history: History; usage: Usage }> {
  const cfg = await loadConfig();
  const prev = await readJson<Snapshot | null>(KEYS.snap, null);
  const usage = await bumpUsage(kind);
  const raw = await fetchJson(`${cfg.baseUrl}/state`, { method: "GET", headers: headers(cfg) }, 45000);
  if (raw?.ok === false) throw new Error(raw.error || "Worker returned ok:false");
  const snap = derive(raw);
  const events = diff(prev, snap);
  const local = await readJson<Msg[]>(KEYS.messages, []);
  const { list } = mergeChat(local, snap.chat);
  const history = recordHistory(await readJson<History>(KEYS.history, {}), snap);
  await Promise.all([writeJson(KEYS.snap, snap), writeJson(KEYS.messages, list), writeJson(KEYS.history, history)]);
  return { snap, events, messages: list, history, usage };
}

export async function postChat(text: string, reqId: string) {
  const cfg = await loadConfig();
  await bumpUsage("chat");
  return fetchJson(
    `${cfg.baseUrl}/chat`,
    { method: "POST", headers: headers(cfg, { "Content-Type": "application/json", "X-Request-Id": reqId }), body: JSON.stringify({ source: "app", text, request_id: reqId }) },
    90000
  );
}
