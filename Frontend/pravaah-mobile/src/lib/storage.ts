import AsyncStorage from "@react-native-async-storage/async-storage";

export const KEYS = {
  config: "@pv2/config",
  prefs: "@pv2/prefs",
  snap: "@pv2/snap",
  messages: "@pv2/messages",
  usage: "@pv2/usage",
  meta: "@pv2/meta",
  history: "@pv2/history",
  legacyConfig: "@pravaah_worker_config_v1",
};

export type Config = { baseUrl: string; secret: string };
export const DEFAULT_CONFIG: Config = {
  baseUrl: "https://delicate-shadow-2b2d.dkaivideosautomation.workers.dev",
  secret: "pravaah_cb_98a7f6e5d4c3b2a1",
};

export type NotifPrefs = { chat: boolean; videos: boolean; insights: boolean; tasks: boolean; system: boolean };
export type Prefs = { theme: "auto" | "light" | "dark"; bgSync: boolean; notif: NotifPrefs };
export const DEFAULT_PREFS: Prefs = {
  theme: "auto",
  bgSync: false,
  notif: { chat: true, videos: true, insights: true, tasks: true, system: true },
};

export type Meta = { lastBgAt: number | null; lastBgOk: boolean | null; seenChatTs: number; lastNotifAt: number | null };
export const DEFAULT_META: Meta = { lastBgAt: null, lastBgOk: null, seenChatTs: 0, lastNotifAt: null };

/** Per-IST-day request counters: bg = background read, manual = pull/refresh, launch = auto on open, chat = POST /chat */
export type Usage = Record<string, { bg: number; manual: number; launch: number; chat: number }>;

export async function readJson<T>(key: string, fallback: T): Promise<T> {
  try {
    const raw = await AsyncStorage.getItem(key);
    if (!raw) return fallback;
    const v = JSON.parse(raw);
    return v ?? fallback;
  } catch {
    return fallback;
  }
}

export async function writeJson(key: string, value: any): Promise<void> {
  try {
    await AsyncStorage.setItem(key, JSON.stringify(value));
  } catch {}
}

export async function loadConfig(): Promise<Config> {
  const c = await readJson<Config | null>(KEYS.config, null);
  if (c && c.baseUrl) return c;
  const legacy = await readJson<any>(KEYS.legacyConfig, null);
  if (legacy && legacy.baseUrl) return { baseUrl: String(legacy.baseUrl), secret: String(legacy.secret || "") };
  return DEFAULT_CONFIG;
}

export async function loadPrefs(): Promise<Prefs> {
  const p = await readJson<Partial<Prefs>>(KEYS.prefs, {});
  return { ...DEFAULT_PREFS, ...p, bgSync: false, notif: { ...DEFAULT_PREFS.notif, ...(p.notif || {}) } };
}

export async function loadMeta(): Promise<Meta> {
  return { ...DEFAULT_META, ...(await readJson<Partial<Meta>>(KEYS.meta, {})) };
}

export async function patchMeta(patch: Partial<Meta>): Promise<Meta> {
  const m = { ...(await loadMeta()), ...patch };
  await writeJson(KEYS.meta, m);
  return m;
}
