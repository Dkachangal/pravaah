import { parseTs, compact } from "./format";

export type Pair = "pair1" | "pair2";
export const PAIRS: Pair[] = ["pair1", "pair2"];
export const PAIR_META: Record<Pair, { handle: string; name: string; short: string }> = {
  pair1: { handle: "loop.smooth", name: "Loop Smooth", short: "P1" },
  pair2: { handle: "balls.bouncy", name: "Balls Bouncy", short: "P2" },
};

export type Run = { name: string; wf: string; activity: string; startedAt: number | null; elapsed: number | null };
export type RecentRun = { wf: string; status: string; conclusion: string | null; at: number | null };
export type RepoState = { repo: string; known: boolean; error: string | null; active: Run[]; recent: RecentRun[] };
export type QueueItem = { id: string; label: string; text: string; pair: string; atUtc: number | null; atIst: string };
export type VideoItem = {
  id: string; pair: Pair; title: string; status: string; at: number | null; publishedAt: number | null;
  yt: string | null; ig: string | null; err: string | null; views: number | null;
};
export type PromptItem = { id: string; title: string; status: string; hook: string; at: number | null };
export type ChatLine = { role: "DK" | "PRAVAAH"; text: string; ts: number | null };

export type Snapshot = {
  syncedAt: number;
  serverNow: number | null;
  wakeup: {
    scheduledFor: number | null; delayMin: number | null; paused: boolean; lastCycleAt: number | null;
    lastGeminiAt: number | null; brainTask: string; timerError: string;
  };
  audit: { valid: boolean; secs: number; reason: string };
  active: { busy: boolean; source: string; name: string; startedAt: number | null };
  queue: QueueItem[];
  awaiting: { label: string; at: number | null } | null;
  repos: Record<Pair, RepoState>;
  dispatches: { t: number | null; pair: string; wf: string; user: boolean }[];
  rejections: string[];
  prompts: Record<Pair, PromptItem[]>;
  videos: VideoItem[];
  trend: Record<string, { niche: string; at: number | null; summary: string; hooks: string[]; mechanics: string[]; audio: string[]; optimal: number | null }>;
  insights: Partial<Record<Pair, any>>;
  calendar: string;
  consciousness: string;
  bouncyConsciousness: string;
  chat: ChatLine[];
};

const arr = (x: any) => (Array.isArray(x) ? x : []);
const str = (x: any) => (x == null ? "" : String(x));
const lastLine = (t: string) => t.split(/\r?\n/).filter(Boolean);

function repo(r: any): RepoState {
  return {
    repo: str(r?.repo),
    known: Boolean(r?.status_known),
    error: r?.error ? str(r.error) : null,
    active: arr(r?.active_runs).map((x: any) => ({
      name: str(x.name), wf: str(x.workflow_file), activity: str(x.human_activity),
      startedAt: parseTs(x.started_at_utc), elapsed: x.elapsed_minutes ?? null,
    })),
    recent: arr(r?.recent_runs).map((x: any) => ({
      wf: str(x.workflow_file), status: str(x.status), conclusion: x.conclusion ?? null, at: parseTs(x.created_at),
    })),
  };
}

function trimInsight(i: any) {
  if (!i) return null;
  const yt = i.youtube || {};
  const ig = i.instagram || {};
  return {
    collected_at_utc: i.collected_at_utc,
    lookback_days: i.lookback_days,
    youtube: {
      status: yt.status, error: yt.error, channel: yt.channel || {},
      retentionAvailable: Boolean(yt.retention_data_available),
      window: yt.analytics_window_summary || {},
      lifetime: yt.analytics_lifetime_summary || {},
      computed: yt.computed_summary ? { ...yt.computed_summary, top_5_by_views: undefined, bottom_5_by_views: undefined } : {},
      videos: arr(yt.videos_compact).slice(0, 40),
      warnings: arr(yt.warnings).map(str),
    },
    instagram: {
      status: ig.status, error: ig.error, account: ig.account || {},
      accountWindow: ig.account_window_summary || {},
      computed: ig.computed_summary ? { ...ig.computed_summary, top_5_by_views: undefined, bottom_5_by_views: undefined } : {},
      media: arr(ig.media_compact).slice(0, 40),
      warnings: arr(ig.warnings).map(str),
    },
    analysis: i.strategic_analysis || {},
  };
}

export function derive(s: any): Snapshot {
  const w = s?.wakeup_state || {};
  const a = s?.timer_audit || {};
  const ar = s?.active_request || {};
  const put = s?.pending_user_task || {};
  const gh = s?.github_actions || {};
  const led = s?.dispatch_ledger || {};
  const pq = s?.prompt_queues || {};
  const room = s?.store_room || {};
  const reps = s?.latest_trend_reports || {};
  const ins = s?.latest_insights || {};

  const videos: VideoItem[] = [];
  for (const p of ["pair1", "pair2"] as Pair[]) {
    for (const v of arr(room[p])) {
      if (!v) continue;
      const pl = v.platforms || {};
      videos.push({
        id: str(v.video_id || v.drive_file_id), pair: p, title: str(v.published_title || v.concept_title || v.video_id),
        status: str(v.status), at: parseTs(v.stored_at || v.created_at), publishedAt: parseTs(v.published_at),
        yt: pl.youtube?.url || null, ig: pl.instagram?.url || null,
        err: v.last_publish_error || pl.instagram?.error || null, views: null,
      });
    }
  }
  for (const v of arr(s?.bouncy_history)) {
    if (!v) continue;
    videos.push({
      id: str(v.id), pair: "pair2", title: str(v.title || v.id), status: str(v.status),
      at: parseTs(v.created_at_utc), publishedAt: parseTs(v.published_at_utc || v.uploaded_at_utc),
      yt: v.yt_video_id ? `https://youtube.com/shorts/${v.yt_video_id}` : null,
      ig: v.ig_media_id ? str(v.ig_media_id) : null, err: v.error || v.yt_error || v.ig_error || null,
      views: Number.isFinite(Number(v.total_views)) ? Number(v.total_views) : null,
    });
  }
  videos.sort((x, y) => (y.publishedAt ?? y.at ?? 0) - (x.publishedAt ?? x.at ?? 0));

  const prompts = {} as Record<Pair, PromptItem[]>;
  for (const p of ["pair1", "pair2"] as Pair[]) {
    prompts[p] = arr(pq[p]).filter(Boolean).map((x: any) => ({
      id: str(x.prompt_id), title: str(x.concept_title || x.prompt_id), status: str(x.status),
      hook: str(x.on_screen_hook), at: parseTs(x.rendered_at || x.dispatched_at || x.created_at),
    })).reverse();
  }

  const trend: Snapshot["trend"] = {};
  for (const [k, r] of Object.entries<any>(reps)) {
    const wp = r?.winning_patterns || {};
    trend[k] = {
      niche: str(r?.niche), at: parseTs(r?.generated_at_utc), summary: str(r?.trend_summary),
      hooks: arr(wp.hooks).map(str), mechanics: arr(wp.visual_mechanics).map(str), audio: arr(wp.audio_triggers).map(str),
      optimal: wp.optimal_duration_sec ?? null,
    };
  }

  return {
    syncedAt: Date.now(),
    serverNow: parseTs(s?.now_utc),
    wakeup: {
      scheduledFor: parseTs(w.scheduledFor), delayMin: w.delayMinutes ?? null, paused: Boolean(w.paused),
      lastCycleAt: parseTs(w.last_cycle_at), lastGeminiAt: parseTs(w.last_gemini_at),
      brainTask: str(w.brain_task_name), timerError: str(w.timer_error),
    },
    audit: { valid: Boolean(a.has_valid_future_timer), secs: Number(a.seconds_until_next_wakeup) || 0, reason: str(a.reason) },
    active: { busy: Boolean(ar.busy), source: str(ar.source), name: str(ar.name), startedAt: parseTs(ar.started_at) },
    queue: arr(put.queue).map((q: any) => ({
      id: str(q.id || q.req_id || q.text), label: str(q.label || q.text), text: str(q.text), pair: str(q.target_pair),
      atUtc: parseTs(q.at_utc), atIst: str(q.at_ist),
    })),
    awaiting: put.awaiting ? { label: str(put.awaiting.label || put.awaiting.text), at: parseTs(put.awaiting.at) } : null,
    repos: { pair1: repo(gh.pair1), pair2: repo(gh.pair2) },
    dispatches: arr(led.recent_events).map((e: any) => ({ t: parseTs(e.t), pair: str(e.pair), wf: str(e.wf), user: Boolean(e.user) })),
    rejections: arr(led.last_rejections).map((r: any) => (typeof r === "string" ? r : str(r?.reason || r?.why || JSON.stringify(r)))),
    prompts,
    videos: videos.slice(0, 60),
    trend,
    insights: { pair1: trimInsight(ins.pair1), pair2: trimInsight(ins.pair2) },
    calendar: str(s?.calendar).slice(-6000),
    consciousness: str(s?.consciousness).slice(0, 5000),
    bouncyConsciousness: str(s?.bouncy_consciousness).slice(0, 5000),
    chat: arr(s?.recent_chat).filter((m: any) => m && m.text).map((m: any) => ({
      role: m.role === "DK" ? "DK" : "PRAVAAH", text: str(m.text).trim(), ts: parseTs(m.ts),
    })),
  };
}

export function calendarLines(t: string): string[] {
  return lastLine(t).map((l) => l.replace(/^[-•\s]+/, "").trim()).filter(Boolean);
}

/* ─── headline numbers per pair ─── */
export function headline(i: any) {
  if (!i) return null;
  const yt = i.youtube || {};
  const ig = i.instagram || {};
  return {
    ytViews: Number(yt.computed?.total_views_sum ?? yt.channel?.total_channel_views ?? 0),
    ytSubs: Number(yt.channel?.subscribers ?? 0),
    ytVideos: Number(yt.channel?.total_channel_videos ?? yt.computed?.total_videos_analyzed ?? 0),
    ytAvg: Number(yt.computed?.avg_views_per_video ?? 0),
    ytLikeRate: yt.computed?.overall_like_rate_pct,
    ytRetention: yt.window?.averageViewPercentage,
    ytAvgDur: yt.window?.averageViewDuration,
    ytMinutes: yt.window?.estimatedMinutesWatched,
    igViews: Number(ig.computed?.total_views_sum ?? 0),
    igFollowers: Number(ig.account?.followers ?? 0),
    igPosts: Number(ig.account?.total_media_count ?? ig.computed?.total_media_analyzed ?? 0),
    igReach: Number(ig.computed?.total_reach_sum ?? 0),
    igLikes: Number(ig.computed?.total_likes_sum ?? 0),
    igWatch: ig.computed?.overall_avg_watch_time_sec,
    igAvg: Number(ig.computed?.avg_views_per_post ?? 0),
    ytLikes: Number(yt.computed?.total_likes_sum ?? 0),
  };
}

/* ─── diff → rich notification events ─── */
export type NotifEvent = {
  cat: "chat" | "videos" | "insights" | "tasks" | "system";
  title: string;
  subtitle?: string;
  body: string;
  url: string;
};

const LIVE = new Set(["published", "published_partial", "uploaded", "posted", "live"]);
const FAIL = /fail|error|missing/i;

function topVideoLine(ins: any): string | null {
  const ytVids = arr(ins?.youtube?.videos);
  const igVids = arr(ins?.instagram?.media);
  const topYt = ytVids.slice().sort((a: any, b: any) => Number(b?.views || 0) - Number(a?.views || 0))[0];
  const topIg = igVids.slice().sort((a: any, b: any) => Number(b?.views || 0) - Number(a?.views || 0))[0];
  if (topYt && Number(topYt.views) >= Number(topIg?.views || 0) && Number(topYt.views) > 0) {
    const title = str(topYt.title).split("|")[0].trim().slice(0, 44);
    const ret = topYt.avg_view_percentage != null ? ` · ${Number(topYt.avg_view_percentage).toFixed(0)}% ret` : "";
    return `Top Short "${title}" → ${compact(topYt.views)} views${ret}`;
  }
  if (topIg && Number(topIg.views) > 0) {
    const title = str(topIg.caption_preview).split("\n")[0].split("|")[0].trim().slice(0, 44);
    const wt = Number(topIg.avg_watch_time_sec) > 0 ? ` · ${Number(topIg.avg_watch_time_sec).toFixed(1)}s watch` : "";
    return `Top Reel "${title}" → ${compact(topIg.views)} views${wt}`;
  }
  return null;
}

/** Pulls an engaging, real insight highlight from the cached snapshot (used for test/preview & digests). */
export function buildSpotlight(snap: Snapshot | null): NotifEvent {
  if (snap) {
    const picks: NotifEvent[] = [];
    for (const p of PAIRS) {
      const ins = snap.insights[p];
      const h = headline(ins);
      if (!ins || !h) continue;
      const handle = `@${PAIR_META[p].handle}`;
      const top = topVideoLine(ins);
      const formula = arr(ins.analysis?.winning_formulas)[0];
      if (top) {
        picks.push({
          cat: "insights",
          title: `🔥 ${handle} Spotlight`,
          subtitle: "Channel Insights",
          body: `${top}. Empire: YT ${compact(h.ytViews)} · IG ${h.igViews > 0 ? compact(h.igViews) : `${h.igLikes} ♥`}.`,
          url: `/stats?pair=${p}`,
        });
      }
      if (formula) {
        picks.push({
          cat: "insights",
          title: `⚡ Winning Formula · ${handle}`,
          subtitle: "AI Strategy",
          body: str(formula).slice(0, 165),
          url: `/stats?pair=${p}`,
        });
      }
    }
    const hook = snap.trend.pair1?.hooks?.[0];
    if (hook) {
      picks.push({
        cat: "insights",
        title: `🧭 Trend Radar · "${hook}"`,
        subtitle: "Viral Hook",
        body: str(snap.trend.pair1.summary).slice(0, 165),
        url: "/flow",
      });
    }
    if (picks.length) return picks[Math.floor(Date.now() / 1000) % picks.length];
  }
  return {
    cat: "insights",
    title: "⚡ Pravaah Signal Live",
    subtitle: "Heartbeat Active",
    body: "Background checks run every ~30m (read-only). Pull to refresh anytime to load live channel insights!",
    url: "/",
  };
}

export function diff(prev: Snapshot | null, next: Snapshot): NotifEvent[] {
  if (!prev) return [];
  const out: NotifEvent[] = [];

  // 1. Pravaah chat replies
  const prevMax = Math.max(0, ...prev.chat.map((m) => m.ts || 0));
  const fresh = next.chat.filter((m) => m.role === "PRAVAAH" && (m.ts || 0) > prevMax);
  if (fresh.length) {
    const last = fresh[fresh.length - 1].text.replace(/\s+/g, " ");
    out.push({
      cat: "chat",
      title: fresh.length > 1 ? `💬 Pravaah · ${fresh.length} new messages` : "💬 Pravaah",
      subtitle: "Direct Line",
      body: last.slice(0, 180),
      url: "/chat",
    });
  }

  // 2. Video pipeline events
  const before = new Map(prev.videos.map((v) => [v.id, v]));
  for (const v of next.videos) {
    const pv = before.get(v.id);
    const old = pv?.status;
    const gotLink = Boolean(v.yt && pv && !pv.yt);
    if (old === v.status && !gotLink) continue;
    const h = `@${PAIR_META[v.pair].handle}`;
    if ((LIVE.has(v.status) && !LIVE.has(old || "")) || gotLink) {
      out.push({
        cat: "videos",
        title: `🎬 Just dropped on ${h}`,
        subtitle: "Video Published",
        body: `"${v.title}" is now live! Tap to inspect performance.`,
        url: "/flow",
      });
    } else if (FAIL.test(v.status) && old !== undefined) {
      out.push({
        cat: "system",
        title: `⚠️ Pipeline hiccup · ${h}`,
        subtitle: "Needs Attention",
        body: `"${v.title}" hit ${v.status.replace(/_/g, " ")}${v.err ? ` — ${v.err.slice(0, 80)}` : ""}.`,
        url: "/flow",
      });
    } else if (v.status === "ready_in_drive" && old === undefined) {
      out.push({
        cat: "videos",
        title: `⚡ Fresh render · ${h}`,
        subtitle: "Ready in Drive",
        body: `"${v.title}" finished rendering and is stocked for upload.`,
        url: "/flow",
      });
    }
  }

  // 3. Rich insights updates & view-jump callouts
  for (const p of PAIRS) {
    const prevIns = prev.insights[p];
    const nextIns = next.insights[p];
    const a = prevIns?.collected_at_utc;
    const b = nextIns?.collected_at_utc;
    if (!b || a === b) continue;
    const prevH = headline(prevIns);
    const nextH = headline(nextIns);
    const handle = `@${PAIR_META[p].handle}`;
    if (!nextH) {
      out.push({ cat: "insights", title: `📊 Fresh insights · ${handle}`, subtitle: "Channel Telemetry", body: "New analytics snapshot saved.", url: `/stats?pair=${p}` });
      continue;
    }
    const deltaViews = prevH ? (nextH.ytViews + nextH.igViews) - (prevH.ytViews + prevH.igViews) : 0;
    const deltaStr = deltaViews > 0 ? ` (+${compact(deltaViews)} views)` : "";
    const top = topVideoLine(nextIns);
    const formula = arr(nextIns.analysis?.winning_formulas)[0];
    const detail = top
      ? `${top} · Total YT ${compact(nextH.ytViews)} / IG ${nextH.igViews > 0 ? compact(nextH.igViews) : `${nextH.igLikes} ♥`}`
      : formula
        ? str(formula).slice(0, 150)
        : `YT ${compact(nextH.ytViews)} views (${nextH.ytSubs} subs) · IG ${nextH.igViews > 0 ? compact(nextH.igViews) : `${nextH.igLikes} ♥`} (${nextH.igFollowers} fol)`;
    out.push({
      cat: "insights",
      title: deltaViews >= 100 ? `🔥 ${handle} surging${deltaStr}` : `📊 New Insights · ${handle}${deltaStr}`,
      subtitle: "YT & IG Telemetry",
      body: detail.slice(0, 190),
      url: `/stats?pair=${p}`,
    });
  }

  // 4. Fresh Trend Radar report
  if (next.trend.pair1?.at && prev.trend.pair1?.at !== next.trend.pair1.at) {
    const hook = next.trend.pair1.hooks[0];
    out.push({
      cat: "insights",
      title: hook ? `🧭 Trend Radar: "${hook}"` : "🧭 Fresh Trend Radar",
      subtitle: "Pair 1 Strategy",
      body: next.trend.pair1.summary.slice(0, 170) || "New viral hooks & prompts queued.",
      url: "/flow",
    });
  }

  // 5. Tasks & queue progress
  const nextIds = new Set(next.queue.map((q) => q.id));
  for (const q of prev.queue) {
    if (!nextIds.has(q.id)) {
      out.push({ cat: "tasks", title: "🚀 Queue moving", subtitle: "Pravaah Runner", body: `Picked up "${q.label}" right after the runner cleared.`, url: "/" });
    }
  }
  if (prev.active.busy && prev.active.name && (!next.active.busy || next.active.name !== prev.active.name)) {
    out.push({ cat: "tasks", title: "✅ Task finished", subtitle: "Pravaah Runner", body: `${prev.active.name} wrapped up — tap to inspect.`, url: "/" });
  }

  // 6. System & timer health
  if (prev.audit.valid && !next.audit.valid && !next.wakeup.paused) {
    out.push({ cat: "system", title: "⏰ Worker timer missing", subtitle: "Watchdog Alert", body: next.audit.reason || "No future QStash wakeup scheduled.", url: "/" });
  }
  if (next.wakeup.timerError && next.wakeup.timerError !== prev.wakeup.timerError) {
    out.push({ cat: "system", title: "⚠️ Wakeup error", subtitle: "QStash Alert", body: next.wakeup.timerError.slice(0, 160), url: "/" });
  }
  return out;
}
