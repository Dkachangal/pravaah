export function parseTs(v: any): number | null {
  if (v == null || v === "") return null;
  if (typeof v === "number") return Number.isFinite(v) ? v : null;
  const ms = Date.parse(String(v));
  return Number.isFinite(ms) ? ms : null;
}

export function compact(n: any): string {
  const x = Number(n);
  if (!Number.isFinite(x)) return "—";
  const a = Math.abs(x);
  if (a >= 1e6) return `${(x / 1e6).toFixed(a >= 1e7 ? 0 : 1)}M`;
  if (a >= 1e3) return `${(x / 1e3).toFixed(a >= 1e4 ? 0 : 1)}K`;
  return Number.isInteger(x) ? String(x) : x.toFixed(1);
}

export function pct(n: any, d = 1): string {
  const x = Number(n);
  return Number.isFinite(x) ? `${x.toFixed(d)}%` : "—";
}

export function ago(ms: number | null, now = Date.now()): string {
  if (ms == null) return "never";
  const s = Math.round((now - ms) / 1000);
  if (s < 0) return "in " + dur(-s);
  if (s < 45) return "just now";
  if (s < 3600) return `${Math.round(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ${Math.round((s % 3600) / 60)}m ago`;
  return `${Math.round(s / 86400)}d ago`;
}

export function dur(sec: number): string {
  const s = Math.max(0, Math.round(sec));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  if (h) return `${h}h ${String(m).padStart(2, "0")}m`;
  if (m) return `${m}m ${String(r).padStart(2, "0")}s`;
  return `${r}s`;
}

const IST = 330 * 60000;
export function clock(ms: number | null): string {
  if (ms == null) return "—";
  const d = new Date(ms + IST);
  let h = d.getUTCHours();
  const m = String(d.getUTCMinutes()).padStart(2, "0");
  const ap = h >= 12 ? "pm" : "am";
  h = h % 12 || 12;
  return `${h}:${m} ${ap}`;
}

const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export function dayStamp(ms: number | null): string {
  if (ms == null) return "—";
  const d = new Date(ms + IST);
  return `${d.getUTCDate()} ${MON[d.getUTCMonth()]}`;
}

export function dayKey(ms = Date.now()): string {
  return new Date(ms + IST).toISOString().slice(0, 10);
}

export function normText(t: string): string {
  return String(t || "").replace(/\s+/g, " ").trim().toLowerCase();
}

export function uid(): string {
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 9)}`;
}
