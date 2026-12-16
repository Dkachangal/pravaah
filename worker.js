/* ============================================================================
   PRAVAAH WORKER v2.4 (single file, paste into Cloudflare Worker)

   Required / Standard Bindings:
     PRAVAAH_KV (KV), QSTASH_TOKEN, GEMINI_API_KEY / GEMINI_API_KEYS,
     GITHUB_TOKEN (repo 1), GITHUB_TOKEN_BALLS (repo 2),
     PRAVAAH_CALLBACK_SECRET or WORKER_SECRET,
     WORKER_URL (optional), NOTIFY_WEBHOOK_URL / WHATSAPP_WEBHOOK_URL (optional),
     GITHUB_REPO, BOUNCY_REPO, APP_SECRET (optional), GEMINI_MODELS (optional)
============================================================================ */

const DEFAULT_PAIR1_REPO = "Dkachangal/pravaah";
const DEFAULT_PAIR2_REPO = "Dkachangal/bouncyVideosforPravaah";
const DEFAULT_GEMINI_MODELS = ["gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3-flash-preview",];

const DEFAULT_CONSTITUTION = `IDENTITY: You are Pravaah, autonomous viral growth engine for DK's dual-channel media empire.
- Repo 1 (${DEFAULT_PAIR1_REPO}, auth: GITHUB_TOKEN): Pair 1 procedural physics/geometry ASMR loops, trend mining, Pair 1 publishing, and cross-channel insights (Pair 1 + Pair 2).
- Repo 2 (${DEFAULT_PAIR2_REPO}, auth: GITHUB_TOKEN_BALLS): Pair 2 Bouncy 3D harmonic particle-sheet wave & polyphonic ASMR loops and Pair 2 publishing.
Always call him DK, speak like a chill grounded human, report every good or bad event proactively to DK, keep both repos running in sync without cross-blocking, check live GitHub Actions status first, and ALWAYS verify/set next_wakeup_minutes (>= 1) on every single run.`;

const DEFAULT_CALENDAR = `SCHEDULE & HEARTBEAT:
- Operating Pair 1 (${DEFAULT_PAIR1_REPO}) and Pair 2 Bouncy (${DEFAULT_PAIR2_REPO}) in sync.
- Next Scheduled Wakeup: Pending initial check.`;

const DEFAULT_CONSCIOUSNESS = `PAIR 1 STATE (${DEFAULT_PAIR1_REPO}):
Autonomous procedural satisfaction & physics ASMR loop engine active.`;

const DEFAULT_BOUNCY_CONSCIOUSNESS = `PAIR 2 BOUNCY STATE (${DEFAULT_PAIR2_REPO}):
720x1280 60fps harmonic wave & polyphonic ASMR generator active. Zero repeat signatures.`;

const K = {
  constitution: "Constitution.txt",
  calendar: "Calendar.txt",
  consciousness: "consciousness.txt",
  bouncyConsciousness: "bouncy_consciousness.txt",
  bouncyHistory: "bouncy_history.json",
  chat: "whatsapp_log.json",
  wakeup: "wakeup_state.json",
  pending: "pending_user_task.json",
  trends: "trends_state.json",
  ledger: "dispatch_ledger.json",
  inbox: "event_inbox.json"
};

const DEFAULTS = {
  [K.constitution]: DEFAULT_CONSTITUTION,
  [K.calendar]: DEFAULT_CALENDAR,
  [K.consciousness]: DEFAULT_CONSCIOUSNESS,
  [K.bouncyConsciousness]: DEFAULT_BOUNCY_CONSCIOUSNESS
};

const SKIP = Symbol("skip");
const P1_WF = new Set(["trend-analyzer.yml", "content-creator.yml", "video-uploader.yml", "insight-analyzer.yml"]);
const USER_SOURCES = new Set(["whatsapp", "postman", "app"]);
const ghMem = { at: 0, data: null };

const NUMBER_VALUE = /^[+-]?(\d+(\.\d*)?|\.\d+)$/;
const BOUNCY_VALUE_FLAGS = {
  "--floor-glow": { fallback: "0.8", off: "0", valid: NUMBER_VALUE },
  "--shadow": { fallback: "0.5", off: "0", valid: NUMBER_VALUE },
  "--size": { fallback: "720x1280", valid: /^\d+x\d+$/i },
  "--fps": { fallback: "60", valid: /^\d+$/ },
  "--crf": { fallback: "18", valid: /^\d+$/ }
};

/* ============================================================================
   ENTRY + ROUTER
============================================================================ */

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const origin = (env.WORKER_URL || url.origin).replace(/\/+$/, "");
    const path = url.pathname.replace(/\/+$/, "") || "/";
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: corsHeaders() });
    try {
      if (!env.PRAVAAH_KV) return jsonResponse({ ok: false, error: "PRAVAAH_KV binding missing" }, 500);
      return await route(request, env, ctx, url, origin, path);
    } catch (err) {
      console.error("[PRAVAAH] fatal:", (err && err.stack) || err);
      return jsonResponse({ ok: false, error: String(err).slice(0, 300) }, path === "/wake" ? 200 : 500);
    }
  }
};

async function route(request, env, ctx, url, origin, path) {
  const m = request.method;

  if (m === "GET" && (path === "/" || path === "/health")) return await handleHealth(env, origin);
  if (m === "POST" && path === "/callback") return await handleCallback(request, env, ctx, origin);

  if ((m === "GET" || m === "POST") && path === "/wake") {
    return await handleWake(request, env, url, origin, path);
  }

  if (!appAuthorized(request, env, url)) return jsonResponse({ ok: false, error: "Unauthorized" }, 401);

  if (m === "GET" && path === "/state") return await handleState(env);
  if (m === "GET" && path === "/actions-status") {
    const gh = await checkGitHub(env, false);
    return jsonResponse({ ok: true, now_utc: nowIso(), github_actions: gh });
  }
  if (m === "GET" && path === "/insights") return await handleInsights(env, url);
  if (m === "POST" && path === "/cancel") return await executeCancelAll(env, origin, "Cancel");
  if ((m === "GET" || m === "POST") && (path === "/whatsapp" || path === "/chat")) {
    return await handleWake(request, env, url, origin, path);
  }
  return jsonResponse({ ok: false, error: "Not found" }, 404);
}

function secretFromRequest(request, url) {
  const h = (request.headers.get("X-Pravaah-Secret") || "").trim();
  const b = (request.headers.get("Authorization") || "").replace(/^Bearer\s+/i, "").trim();
  const q = (url && url.searchParams.get("k")) || "";
  return [h, b, q].filter(Boolean);
}

function appAuthorized(request, env, url) {
  const secret = String(env.APP_SECRET || "").trim();
  if (!secret) return true;
  return secretFromRequest(request, url).includes(secret);
}

function wakeSecret(env) {
  return String(env.PRAVAAH_CALLBACK_SECRET || env.WORKER_SECRET || "").trim();
}

/* ============================================================================
   READ-ONLY ENDPOINTS
============================================================================ */

async function handleHealth(env, origin) {
  const C = cfg(env);
  const st = normWakeup(safeJson(await env.PRAVAAH_KV.get(K.wakeup), null));
  const audit = timerAudit(st, C);
  const healed = await watchdog(env, origin, st, C);
  return jsonResponse({
    ok: true,
    service: "PRAVAAH Dual-Repo Brain v2.4 Online",
    now_utc: nowIso(),
    repos: repoInfo(env),
    timer_audit: audit,
    watchdog_rescheduled: healed
  });
}

function repoInfo(env) {
  return {
    pair1: { repo: getPair1Repo(env), token_var: "GITHUB_TOKEN", token_configured: Boolean((env.GITHUB_TOKEN || "").trim()) },
    pair2: {
      repo: getPair2Repo(env),
      token_var: env.GITHUB_TOKEN_BALLS ? "GITHUB_TOKEN_BALLS" : "GITHUB_TOKEN (fallback)",
      token_configured: Boolean((env.GITHUB_TOKEN_BALLS || env.GITHUB_TOKEN || "").trim())
    }
  };
}

async function handleState(env) {
  const C = cfg(env);
  const keys = [K.constitution, K.calendar, K.consciousness, K.bouncyConsciousness, K.bouncyHistory, K.chat, K.wakeup, K.pending, K.trends, K.ledger];
  const [raw, gh] = await Promise.all([loadAll(env, keys), checkGitHub(env, false)]);
  const wakeup = normWakeup(safeJson(raw[K.wakeup], null));
  const pending = normPending(safeJson(raw[K.pending], null));
  const trends = normTrends(safeJson(raw[K.trends], null));
  const L = normLedger(safeJson(raw[K.ledger], null));
  const audit = timerAudit(wakeup, C);
  return jsonResponse({
    ok: true,
    now_utc: nowIso(),
    repos: repoInfo(env),
    constitution: raw[K.constitution],
    calendar: raw[K.calendar],
    consciousness: raw[K.consciousness],
    bouncy_consciousness: raw[K.bouncyConsciousness],
    bouncy_history: normArr(safeJson(raw[K.bouncyHistory], null)),
    wakeup_state: wakeup,
    timer_audit: audit,
    pending_user_task: pending,
    active_request: getActiveExecutionInfo(pending, gh, wakeup, C),
    github_actions: gh,
    dispatch_ledger: { inflight: L.inflight, recent_events: L.events.slice(-12), last_rejections: L.rejections.slice(-5) },
    store_room: trends.store_room,
    prompt_queues: trends.prompt_queues,
    latest_trend_reports: trends.reports,
    latest_insights: trends.insights,
    recent_chat: normArr(safeJson(raw[K.chat], null))
  });
}

async function handleInsights(env, url) {
  const pair = (url.searchParams.get("pair") || "").trim().toLowerCase();
  const trends = normTrends(safeJson(await env.PRAVAAH_KV.get(K.trends), null));
  if (pair) {
    const full = await env.PRAVAAH_KV.get(`insights_full_${pair}.json`);
    return jsonResponse({ ok: true, pair, summary_insight: trends.insights[pair] || null, full_telemetry: full ? safeJson(full, null) : null });
  }
  const [a, b] = await Promise.all([env.PRAVAAH_KV.get("insights_full_pair1.json"), env.PRAVAAH_KV.get("insights_full_pair2.json")]);
  return jsonResponse({
    ok: true,
    summary_insights: trends.insights,
    full_telemetry: { pair1: a ? safeJson(a, null) : null, pair2: b ? safeJson(b, null) : null }
  });
}

/* ============================================================================
   /wake  /whatsapp  /chat
============================================================================ */

async function handleWake(request, env, url, origin, path) {
  const C = cfg(env);
  const isWakePath = path === "/wake";
  const body = request.method === "POST" ? await request.json().catch(() => ({})) : {};
  const defaultSource = !isWakePath ? "whatsapp" : request.method === "GET" ? "manual_wake" : "scheduler";
  const source = String(body.source || url.searchParams.get("source") || defaultSource);
  const text = String(body.text || body.message || url.searchParams.get("text") || url.searchParams.get("message") || "").trim();
  const reqId = String(request.headers.get("X-Request-Id") || body.request_id || url.searchParams.get("request_id") || "").trim();
  const isUser = USER_SOURCES.has(source);

  if (isWakePath) {
    const secret = wakeSecret(env);
    const app = String(env.APP_SECRET || "").trim();
    if (secret || app) {
      const got = secretFromRequest(request, url);
      if (!got.includes(secret) && !(app && got.includes(app))) {
        console.warn("[PRAVAAH] /wake rejected: bad secret");
        return jsonResponse({ ok: false, skipped: "unauthorized" }, 200);
      }
    }
  }

  if (isUser) {
    if (!text) return jsonResponse({ ok: false, error: "Empty message" }, 400);
    if (isExplicitCancelCommand(text)) return await executeCancelAll(env, origin, text);
    return await handleUserMessage(env, origin, source, text, reqId);
  }

  const st = normWakeup(safeJson(await env.PRAVAAH_KV.get(K.wakeup), null));
  if (st.paused) return jsonResponse({ ok: true, skipped: "paused" });
  const incomingId = (request.headers.get("Upstash-Message-Id") || "").trim();
  if (incomingId) {
    if (st.last_message_id === incomingId) {
      return jsonResponse({ ok: true, skipped: "duplicate_qstash_delivery" });
    }
    if (st.messageId && incomingId !== st.messageId && Date.parse(String(st.scheduledFor || "")) > Date.now() + C.wakeCooldownSec * 1000) {
      return jsonResponse({ ok: true, skipped: "stale_timer" });
    }
  }

  const result = await executeCycle(env, origin, {
    kind: "wake",
    source,
    text,
    messageId: incomingId,
    label: `Wakeup (${source})`
  });
  return jsonResponse(result);
}

async function handleUserMessage(env, origin, source, text, reqId) {
  const C = cfg(env);
  const nowU = nowIso();
  const nowMs = Date.now();
  const dedupMs = C.dedupWindowSec * 1000;

  const [rawW, rawP, rawC, rawL, gh] = await Promise.all([
    env.PRAVAAH_KV.get(K.wakeup),
    env.PRAVAAH_KV.get(K.pending),
    env.PRAVAAH_KV.get(K.chat),
    env.PRAVAAH_KV.get(K.ledger),
    checkGitHub(env, true)
  ]);

  const wk = normWakeup(safeJson(rawW, null));
  const pend = normPending(safeJson(rawP, null));
  const chatLog = normArr(safeJson(rawC, null));
  const L = normLedger(safeJson(rawL, null));
  const info = classifyDkTask(text);

  // User messages only respect a fresh brain lock (<15s) so a crashed invocation never deadlocks DK
  const userLockBusy = isLockHeld(wk, C, 15);
  const blocked = info.isTask ? (pairBlocked(gh, L, info.targetPair, C) || userLockBusy) : userLockBusy;

  if (reqId) {
    if (wk.last_user_req_id === reqId || pend.queue.some((q) => q.req_id === reqId) || chatLog.some((m) => m.req_id === reqId)) {
      return jsonResponse({ ok: true, deduplicated: true, queued: false, reply_whatsapp: null });
    }
  } else if (blocked) {
    const recentSameDk = chatLog.slice(-6).some(
      (m) => m && m.role === "DK" && String(m.text || "").trim() === text && Number.isFinite(Date.parse(String(m.ts || ""))) && nowMs - Date.parse(String(m.ts || "")) < dedupMs
    );
    const alreadyQueued = pend.queue.some((q) => q && String(q.text || "").trim() === text && nowMs - Date.parse(String(q.at_utc || "")) < dedupMs);
    if (recentSameDk || alreadyQueued) {
      return jsonResponse({ ok: true, deduplicated: true, queued: alreadyQueued, reply_whatsapp: null });
    }
  }

  const dkEntry = { role: "DK", text, ts: nowU, ...(reqId ? { req_id: reqId } : {}) };

  if (reqId) {
    await mutateJson(env, K.wakeup, normWakeup, (w) => {
      w.last_user_req_id = reqId;
    }, { verify: false });
  }

  if (info.isTask) {
    const tgt = info.targetPair === "pair2" ? gh.pair2 : gh.pair1;
    const sameRunning = info.suggestedWorkflow && tgt.active_runs.some((r) => r.workflow_file === info.suggestedWorkflow);
    if (sameRunning) {
      await mutateJson(env, K.pending, normPending, (P) => {
        P.awaiting = { text, label: info.label, workflow: info.suggestedWorkflow, pair: info.targetPair, at: nowU };
      });
      const reply = `That's already running right now, DK (${info.label}) — I'll post the verified output here as soon as it finishes.`;
      await appendChat(env, [dkEntry, { role: "PRAVAAH", text: reply, ts: nowIso() }]);
      await requestSoonWake(env, origin, C.busyPollMin);
      return jsonResponse({ ok: true, accepted: true, queued: false, already_running: true, reply_whatsapp: reply });
    }

    if (blocked) {
      return await queueUserMessage(env, origin, C, info, text, dkEntry, reqId, gh, wk, L);
    }
  } else if (userLockBusy) {
    return await queueUserMessage(env, origin, C, info, text, dkEntry, reqId, null, wk, L);
  }

  // Runner is free: flush any stale duplicate queued item for this same text so it executes immediately
  if (pend.queue.some((q) => q && String(q.text || "").trim() === text)) {
    await mutateJson(env, K.pending, normPending, (P) => {
      P.queue = P.queue.filter((q) => !q || String(q.text || "").trim() !== text);
    }, { verify: false });
  }

  await appendChat(env, [dkEntry]);

  const res = await executeCycle(env, origin, {
    kind: "user",
    source,
    text,
    task: info.isTask ? { ...info, text } : null,
    logUser: false,
    reqId,
    label: info.label || text.slice(0, 80)
  });

  if (res && res.skipped === "busy") {
    return await enqueueFallbackTask(env, origin, C, info, text, reqId);
  }

  return jsonResponse(res || { ok: true, accepted: true });
}

async function queueUserMessage(env, origin, C, info, text, dkEntry, reqId, gh, wk, L) {
  const nowU = dkEntry.ts;
  const nowI = istString();
  let activity = "I'm finishing an active brain cycle";
  if (gh) {
    const tgt = info.targetPair === "pair2" ? gh.pair2 : gh.pair1;
    if (tgt.active_runs[0]) activity = tgt.active_runs[0].human_activity;
    else if (!tgt.status_known) activity = "I couldn't verify the GitHub runner status just now";
    else if (isLockHeld(wk, C, 15)) activity = `I'm still processing "${wk.brain_task_name || "the previous message"}"`;
    else if (L && L.inflight && L.inflight[info.targetPair]) activity = `I just dispatched ${L.inflight[info.targetPair].wf} seconds ago`;
  } else if (wk && wk.brain_task_name) {
    activity = `I'm busy with "${wk.brain_task_name}"`;
  }
  const label = info.label || text.slice(0, 80);
  const item = {
    id: crypto.randomUUID(),
    ...(reqId ? { req_id: reqId } : {}),
    text,
    label,
    target_pair: info.targetPair,
    workflow: info.suggestedWorkflow || null,
    at_utc: nowU,
    at_ist: nowI
  };
  let qlen = 1;
  await mutateJson(env, K.pending, normPending, (P) => {
    P.queue.push(item);
    P.queue = P.queue.slice(-10);
    qlen = P.queue.length;
  });
  const reply = `Hold on DK — ${activity} right now. I've queued "${label}" and will run it right after (${qlen} in queue).`;
  await appendChat(env, [dkEntry, { role: "PRAVAAH", text: reply, ts: nowIso() }]);
  await requestSoonWake(env, origin, C.busyPollMin);
  return jsonResponse({ ok: true, accepted: true, queued: true, queued_count: qlen, reply_whatsapp: reply, pending_task_active: true });
}

async function enqueueFallbackTask(env, origin, C, info, text, reqId) {
  const label = info.label || text.slice(0, 80);
  let qlen = 1;
  await mutateJson(env, K.pending, normPending, (P) => {
    P.queue.push({
      id: crypto.randomUUID(),
      ...(reqId ? { req_id: reqId } : {}),
      text,
      label,
      target_pair: info.targetPair,
      workflow: info.suggestedWorkflow || null,
      at_utc: nowIso(),
      at_ist: istString()
    });
    P.queue = P.queue.slice(-10);
    qlen = P.queue.length;
  });
  const reply = `Queued "${label}" (${qlen} in queue) — running right after the current cycle finishes.`;
  await appendChat(env, [{ role: "PRAVAAH", text: reply, ts: nowIso() }]);
  await requestSoonWake(env, origin, C.busyPollMin);
  return jsonResponse({ ok: true, accepted: true, queued: true, queued_count: qlen, reply_whatsapp: reply, pending_task_active: true });
}

/* ============================================================================
   /callback  (GitHub Actions -> Worker)
============================================================================ */

async function handleCallback(request, env, ctx, origin) {
  const C = cfg(env);
  const expected = wakeSecret(env);
  if (expected) {
    const got = secretFromRequest(request, null);
    if (!got.includes(expected)) {
      console.error("[PRAVAAH] Unauthorized /callback");
      return jsonResponse({ ok: false, error: "Unauthorized callback" }, 401);
    }
  }
  const payload = await request.json().catch(() => ({}));
  const isPair2 =
    payload.pair === "pair2" ||
    payload.channel_pair === "pair2" ||
    String(payload.source || "").startsWith("bouncy-") ||
    String(payload.hand || "").startsWith("bouncy_");

  const ev = isPair2 ? await applyPair2Callback(env, payload) : await applyPair1Callback(env, payload);
  if (ev && ev !== SKIP) {
    const t = nowIso();
    await mutateJson(env, K.inbox, normInbox, (box) => {
      box.events.push({ id: crypto.randomUUID(), t, kind: ev.kind, hand: ev.hand, pair: ev.pair, text: ev.summary });
      box.events = box.events.slice(-20);
    });
  }

  const scheduled = await requestSoonWake(env, origin, C.callbackWakeMin);

  if (!scheduled && ctx && typeof ctx.waitUntil === "function") {
    const wk = normWakeup(safeJson(await env.PRAVAAH_KV.get(K.wakeup), null));
    if (!wk.paused && !isLockHeld(wk, C)) {
      ctx.waitUntil(executeCycle(env, origin, { kind: "wake", source: "callback_followup", text: "", label: "Callback follow-up" }));
    }
  }

  return jsonResponse({ ok: true, accepted: true, source: `hand:${ev && ev !== SKIP ? ev.hand : "ignored"}` }, 202);
}

async function applyPair2Callback(env, payload) {
  const src = String(payload.source || payload.hand || "bouncy_hand");
  const vid = String(payload.video_id || (payload.data && payload.data.video_id) || "");
  const isUpload = /upload/i.test(src);
  const posted = Boolean(payload.yt_video_id || payload.ig_media_id);
  const failed = !posted && Boolean(payload.yt_error || payload.ig_error || payload.error || /fail|error/i.test(String(payload.status || "")));
  const key = `pair2:${vid}`;

  await mutateLedger(env, (L) => {
    L.inflight.pair2 = null;
    if (isUpload && vid) {
      if (failed) {
        delete L.uploadedIds[key];
        L.failCounts[key] = (L.failCounts[key] || 0) + 1;
      } else {
        L.uploadedIds[key] = { at: (L.uploadedIds[key] && L.uploadedIds[key].at) || nowIso(), confirmed: true };
      }
    }
  });

  let summary = `Repo 2 (${getPair2Repo(env)}) '${src}' reported status '${payload.status || "done"}' for ${vid || "unknown video"}.`;
  if (payload.stockpile_count !== undefined) summary += ` Bouncy Drive stockpile: ${payload.stockpile_count}.`;
  if (payload.yt_video_id || payload.ig_media_id) {
    summary += ` YouTube ID: ${payload.yt_video_id || "none"} | Instagram ID: ${payload.ig_media_id || "none"}.`;
  }
  if (payload.yt_error || payload.ig_error || payload.error) {
    summary += ` Errors: YT=${payload.yt_error || "none"}, IG=${payload.ig_error || "none"}, General=${payload.error || "none"}.`;
  }
  if (isUpload && posted && (payload.yt_error || payload.ig_error)) {
    summary += " PARTIAL publish: marked as done, will NOT be auto-retried (to avoid duplicates) — tell DK.";
  }
  return { kind: "pair2", hand: src, pair: "pair2", summary };
}

async function applyPair1Callback(env, payload) {
  const C = cfg(env);
  const hand = String(payload.hand || "unknown_hand");
  const pair = String(payload.channel_pair || "pair1");
  const data = payload.data && typeof payload.data === "object" ? payload.data : {};
  let summary = `Repo 1 (${getPair1Repo(env)}) hand '${hand}' completed for ${pair}.`;
  const fulls = [];
  let excludeIds = new Set();
  if (C.adoptDrive) {
    excludeIds = pair2DriveIds(normArr(safeJson(await env.PRAVAAH_KV.get(K.bouncyHistory), null)));
  }
  const vid = String(payload.video_id || data.video_id || "");
  const pid = String(payload.prompt_id || data.prompt_id || "");
  const did = String(data.drive_file_id || "");
  let ledgerAction = null;
  let ignored = false;

  await mutateJson(env, K.trends, normTrends, (T) => {
    if (hand === "trend_analyzer") {
      T.reports[pair] = {
        niche: payload.niche || data.niche || "",
        generated_at_utc: data.generated_at_utc || nowIso(),
        trend_summary: data.trend_summary || "",
        winning_patterns: data.winning_patterns || {},
        signal_counts: data.signal_counts || {}
      };
      const existing = Array.isArray(T.prompt_queues[pair]) ? T.prompt_queues[pair] : [];
      const ids = new Set(existing.map((x) => x && x.prompt_id).filter(Boolean));
      const fresh = Array.isArray(data.content_prompts)
        ? data.content_prompts.filter((p) => p && p.prompt_id && !ids.has(p.prompt_id)).map((p) => ({ ...p, status: "queued", created_at: nowIso() }))
        : [];
      T.prompt_queues[pair] = [...existing, ...fresh].slice(-35);
      summary = `Repo 1 'trend_analyzer' completed for ${pair}: ${fresh.length} new prompts queued. Summary: ${clip(data.trend_summary || "", 400)}`;
    } else if (hand === "content_creator") {
      const q = Array.isArray(T.prompt_queues[pair]) ? T.prompt_queues[pair] : [];
      T.prompt_queues[pair] = q.map((p) =>
        p && p.prompt_id === pid
          ? { ...p, status: "rendered", rendered_at: nowIso(), drive_file_id: data.drive_file_id || "", drive_link: data.drive_link || "" }
          : p
      );
      const room = Array.isArray(T.store_room[pair]) ? T.store_room[pair] : [];
      if (data.drive_file_id && !room.some((v) => v && v.drive_file_id === data.drive_file_id)) {
        room.push({ ...data, status: "ready_in_drive", stored_at: nowIso() });
      }
      T.store_room[pair] = room.slice(-30);
      if (Array.isArray(data.drive_live_files)) reconcileDriveStoreRoom(T, pair, data.drive_live_files, C, excludeIds);
      const ready = T.store_room[pair].filter((v) => v.status === "ready_in_drive").length;
      summary = `Repo 1 'content_creator' saved '${data.concept_title || pid}' to Drive (${data.drive_link || "uploaded"}). ${pair} now has ${ready} ready videos.`;
    } else if (hand === "content_creator_failed") {
      const q = Array.isArray(T.prompt_queues[pair]) ? T.prompt_queues[pair] : [];
      T.prompt_queues[pair] = q.map((p) => {
        if (p && p.prompt_id === pid) {
          const retries = Number(p.render_retries || 0) + 1;
          return { ...p, status: retries >= 3 ? "failed" : "queued", render_retries: retries, last_error: data.error || "Render failed" };
        }
        return p;
      });
      summary = `Repo 1 'content_creator_failed' for '${pid}' on ${pair}: ${data.error || "unknown error"}.`;
    } else if (hand === "publisher") {
      const room = Array.isArray(T.store_room[pair]) ? T.store_room[pair] : [];
      let title = data.title || vid || pid;
      T.store_room[pair] = room.map((v) => {
        const match = v && ((vid && v.video_id === vid) || (did && v.drive_file_id === did) || (pid && v.prompt_id === pid && v.status === "publishing"));
        if (!match) return v;
        title = data.title || v.concept_title || title;
        return {
          ...v,
          status: data.status || "published",
          published_at: data.published_at || nowIso(),
          published_title: data.title || v.concept_title || "",
          drive_deleted: Boolean(data.drive_deleted),
          platforms: data.platforms || {}
        };
      });
      if (Array.isArray(data.drive_live_files)) reconcileDriveStoreRoom(T, pair, data.drive_live_files, C, excludeIds);
      const ready = T.store_room[pair].filter((v) => v.status === "ready_in_drive").length;
      const yt = (data.platforms && data.platforms.youtube && data.platforms.youtube.url) || "not_posted";
      const ig = (data.platforms && data.platforms.instagram && data.platforms.instagram.url) || "not_posted";
      const igErr = (data.platforms && data.platforms.instagram && data.platforms.instagram.error) || "";
      summary = `Repo 1 'publisher' completed '${title}' on ${pair} (status: ${data.status || "published"}). YouTube: ${yt} | Instagram: ${ig}${igErr ? ` (IG error: ${igErr})` : ""}. Remaining ready in Drive for ${pair}: ${ready}.`;
      ledgerAction = "confirm";
    } else if (hand === "publisher_failed") {
      const plats = data.platforms || {};
      const anyPosted = Object.values(plats).some((p) => p && (p.url || p.id));
      const room = Array.isArray(T.store_room[pair]) ? T.store_room[pair] : [];
      T.store_room[pair] = room.map((v) => {
        const match = v && ((vid && v.video_id === vid) || (did && v.drive_file_id === did) || (pid && v.prompt_id === pid && v.status === "publishing"));
        if (!match) return v;
        const retries = Number(v.publish_retries || 0) + 1;
        return {
          ...v,
          status: anyPosted ? "published_partial" : retries >= 3 ? "publish_failed" : "ready_in_drive",
          publish_retries: retries,
          last_publish_error: data.error || "Publish failed"
        };
      });
      summary = `Repo 1 'publisher_failed' for '${vid || pid}' on ${pair}: ${data.error || "unknown publish error"}.${anyPosted ? " Some platform already posted: NOT auto-retrying." : ""}`;
      ledgerAction = anyPosted ? "confirm" : "fail";
    } else if (hand === "insight_analyzer") {
      const pairsObj = data.pairs && typeof data.pairs === "object" ? data.pairs : {};
      const collectedAt = data.collected_at_utc || nowIso();
      for (const [pKey, rep] of Object.entries(pairsObj)) {
        const nk = String(pKey).trim().toLowerCase();
        fulls.push([nk, { collected_at_utc: collectedAt, lookback_days: data.lookback_days || 28, pair: nk, report: rep }]);
        const yt = (rep && rep.youtube) || {};
        const ig = (rep && rep.instagram) || {};
        T.insights[nk] = {
          collected_at_utc: collectedAt,
          lookback_days: data.lookback_days || 28,
          youtube: {
            status: yt.status || "unknown",
            error: yt.error || null,
            retention_data_available: Boolean(yt.retention_data_available),
            channel: yt.channel || {},
            analytics_window_summary: yt.analytics_window_summary || {},
            analytics_lifetime_summary: yt.analytics_lifetime_summary || {},
            computed_summary: yt.computed_summary || {},
            videos_fetched: yt.videos_fetched || 0,
            videos_compact: (yt.videos || []).map((v) => ({
              id: v.youtube_video_id, type: v.video_type, title: v.title, published_at: v.published_at, duration_sec: v.duration_sec,
              views: v.views, likes: v.likes, comments: v.comments, like_rate_pct: v.like_rate_pct,
              avg_view_percentage: ((v.analytics_window || {}).avg_view_percentage) ?? null
            })),
            warnings: yt.warnings || []
          },
          instagram: {
            status: ig.status || "unknown",
            error: ig.error || null,
            account: ig.account || {},
            account_window_summary: ig.account_window_summary || {},
            computed_summary: ig.computed_summary || {},
            media_fetched: ig.media_fetched || 0,
            media_compact: (ig.media || []).map((m) => ({
              id: m.instagram_media_id, format: `${m.media_product_type || ""}:${m.media_type || ""}`, timestamp: m.timestamp,
              caption_preview: String(m.caption || "").slice(0, 80), views: m.views, reach: m.reach, likes: m.likes,
              comments: m.comments, shares: m.shares, saved: m.saved, avg_watch_time_sec: m.avg_watch_time_sec
            })),
            warnings: ig.warnings || []
          },
          strategic_analysis: (rep && rep.strategic_analysis) || {}
        };
      }
      const list = Object.keys(pairsObj).join(", ") || pair;
      summary = `Repo 1 'insight_analyzer' completed full-channel analysis for [${list}] at ${collectedAt}. Report the EXACT verified numbers for BOTH Pair 1 and Pair 2 to DK (never guess or alter a metric) and update updated_consciousness (Pair 1) and updated_bouncy_consciousness (Pair 2) with concrete rules.`;
    } else if (hand === "insight_analyzer_failed") {
      summary = `Repo 1 'insight_analyzer_failed' for ${pair}: ${data.error || "unknown insights error"}. Report this exact failure truthfully to DK.`;
    } else {
      ignored = true;
      return SKIP;
    }
  });

  for (const [nk, obj] of fulls) await env.PRAVAAH_KV.put(`insights_full_${nk}.json`, JSON.stringify(obj));

  await mutateLedger(env, (L) => {
    L.inflight.pair1 = null;
    const keys = [vid, did].filter(Boolean).map((x) => `pair1:${x}`);
    for (const key of keys) {
      if (ledgerAction === "confirm") L.uploadedIds[key] = { at: (L.uploadedIds[key] && L.uploadedIds[key].at) || nowIso(), confirmed: true };
      if (ledgerAction === "fail") {
        delete L.uploadedIds[key];
        L.failCounts[key] = (L.failCounts[key] || 0) + 1;
      }
    }
  });

  if (ignored) return SKIP;
  return { kind: hand.startsWith("insight") ? "insight" : "pair1", hand, pair, summary };
}

function pair2DriveIds(history) {
  const s = new Set();
  for (const v of history) if (v) for (const k of ["drive_file_id", "drive_id"]) if (v[k]) s.add(v[k]);
  return s;
}

function reconcileDriveStoreRoom(T, pair, live, C, excludeIds) {
  if (!Array.isArray(live)) return;
  const liveIds = new Set(live.map((f) => f && f.drive_file_id).filter(Boolean));
  const room = Array.isArray(T.store_room[pair]) ? T.store_room[pair] : [];
  const updated = room.map((v) => (v && v.status === "ready_in_drive" && v.drive_file_id && !liveIds.has(v.drive_file_id) ? { ...v, status: "missing_in_drive" } : v));
  if (C.adoptDrive) {
    const known = new Set(updated.map((v) => v && v.drive_file_id).filter(Boolean));
    for (const df of live) {
      if (!df || !df.drive_file_id || known.has(df.drive_file_id)) continue;
      if (excludeIds.has(df.drive_file_id) || /bounc|pair2|harmonic/i.test(String(df.name || ""))) continue;
      updated.push({
        video_id: `vid-sync-${df.drive_file_id.slice(0, 10)}`,
        prompt_id: "synced-from-drive",
        concept_title: String(df.name || "Synced Loop").replace(/\.mp4$/i, ""),
        drive_file_id: df.drive_file_id,
        drive_file_name: df.name || "",
        drive_link: df.web_view_link || "",
        status: "ready_in_drive",
        stored_at: df.created_time || nowIso()
      });
    }
  }
  T.store_room[pair] = updated.slice(-30);
}

/* ============================================================================
   BRAIN CYCLE
============================================================================ */

async function executeCycle(env, origin, trig) {
  const C = cfg(env);
  const isUser = trig.kind === "user";
  const owner = crypto.randomUUID();

  let lock;
  try {
    lock = await acquireLock(env, owner, trig.label || trig.source, { user: isUser, messageId: trig.messageId }, C);
  } catch (e) {
    console.error("[PRAVAAH] lock error:", e);
    return { ok: false, skipped: "lock_error", error: String(e).slice(0, 200) };
  }
  if (!lock.ok) return { ok: true, skipped: lock.reason || "busy", busy_with: lock.name || "" };

  const st = lock.state;
  const res = { ok: true, source: trig.source, reply_whatsapp: null, dispatched_workflows: [], dispatch_errors: [], guard_rejections: [] };
  const consumedIds = new Set();
  let minsRaw = null;
  let waitingFlag = false;
  let usedGemini = false;

  try {
    const now = new Date();
    const nowU = now.toISOString();
    const keys = [K.constitution, K.calendar, K.pending, K.ledger, K.trends, K.bouncyHistory, K.consciousness, K.bouncyConsciousness, K.inbox];
    if (isUser || trig.kind === "wake") keys.push(K.chat);
    const raw = await loadAll(env, keys);
    let trends = normTrends(safeJson(raw[K.trends], null));
    const bouncy = normArr(safeJson(raw[K.bouncyHistory], null));
    const pending = normPending(safeJson(raw[K.pending], null));
    const L = normLedger(safeJson(raw[K.ledger], null));
    const inbox = normInbox(safeJson(raw[K.inbox], null));
    const chatLog = normArr(safeJson(raw[K.chat], null));
    const gh = await checkGitHub(env, true);

    if (reconcileLocks(trends, gh, now.getTime(), C)) {
      trends = await mutateJson(env, K.trends, normTrends, (T) => { reconcileLocks(T, gh, Date.now(), C); });
    }

    const events = inbox.events.slice(0, 12);
    events.forEach((e) => { if (e.id) consumedIds.add(e.id); });
    const extraMessages = [];
    let userTask = trig.task || null;
    let effectiveInput = trig.text || "";
    let effectiveSource = trig.source;
    let treatAsUser = isUser;
    let poppedId = null;
    let clearAwaiting = false;
    let autoFollowupQueueItem = null;

    const aw = pending.awaiting;
    if (aw) {
      const matched = events.some((e) => e.pair === aw.pair || (aw.workflow === "insight-analyzer.yml" && e.kind === "insight"));
      if (matched) {
        clearAwaiting = true;
        effectiveInput += ` [IMPORTANT: DK asked for "${aw.text}" and is waiting for the output. Include a strictly factual summary of exact verified numbers/observations (both pairs where relevant) in reply_whatsapp now.]`;
      } else if (!isUser && Date.now() - Date.parse(String(aw.at || "")) > C.awaitingTimeoutMin * 60000 && !pairBlocked(gh, L, aw.pair, C)) {
        clearAwaiting = true;
        extraMessages.push(`DK — the run for "${aw.label || aw.text}" finished on GitHub but no callback reached me, so no fresh data was saved. I won't guess any results.`);
      }
    }

    if (pending.queue.length) {
      const head = pending.queue[0];
      if (!isUser && !pairBlocked(gh, L, head.target_pair, C)) {
        userTask = { isTask: true, label: head.label, targetPair: head.target_pair, suggestedWorkflow: head.workflow, text: head.text };
        effectiveInput = head.text;
        effectiveSource = "queued_dk_task";
        treatAsUser = true;
        poppedId = head.id;
      } else if (isUser && (!userTask || !userTask.isTask) && !pairBlocked(gh, L, head.target_pair, C)) {
        // Drain a previously queued DK task if DK sends a follow-up check/ping while the runner is free
        userTask = { isTask: true, label: head.label, targetPair: head.target_pair, suggestedWorkflow: head.workflow, text: head.text };
        effectiveInput = `${effectiveInput} (also executing queued task: ${head.text})`;
        poppedId = head.id;
      }
    }

    const anyBusy = gh.is_busy || !gh.pair1.status_known || !gh.pair2.status_known;
    const stillQueued = pending.queue.length - (poppedId ? 1 : 0) > 0;
    const recentBrain = st.last_gemini_at && Date.now() - Date.parse(st.last_gemini_at) < C.idleMin * 60000;

    if (trig.kind === "wake" && !events.length && !userTask && !stillQueued && anyBusy && recentBrain) {
      minsRaw = C.busyPollMin;
      waitingFlag = true;
      res.note = "polling: run in progress, no Gemini call";
      if (extraMessages.length) res.reply_whatsapp = extraMessages.join(" ");
      if (res.reply_whatsapp) await deliverReply(env, res.reply_whatsapp, trig, false, C);
      await finishPending(env, { poppedId, clearAwaiting, awaiting: undefined });
      return res;
    }

    const rt = { C, gh, trends, bouncy, L, user: treatAsUser, p1: getPair1Repo(env), p2: getPair2Repo(env) };
    const dispatchLog = [];
    const used = { pair1: false, pair2: false };
    let newAwaiting;
    let note = "";

    if (userTask && userTask.isTask) {
      const tgtPair = userTask.targetPair;
      const repoName = tgtPair === "pair2" ? rt.p2 : rt.p1;

      if (userTask.suggestedWorkflow === "insight-analyzer.yml") {
        const r = await attemptDispatch(env, rt, "insight-analyzer.yml", {
          channel_pair: "all",
          lookback_days: "28",
          max_videos: "200",
          note: `Triggered by DK: ${String(userTask.text).slice(0, 100)}`
        });
        used.pair1 = true;
        recordAttempt(res, r, dispatchLog);
        if (r.ok) {
          newAwaiting = { text: userTask.text, label: userTask.label, workflow: "insight-analyzer.yml", pair: "pair1", at: nowU };
          note = `[SYSTEM NOTE: The Worker ALREADY started insight-analyzer.yml on ${repoName} (all pairs). Do NOT dispatch it again. Tell DK briefly it's started and you'll send verified numbers when it finishes. Set next_wakeup_minutes to ${C.busyPollMin}.]`;
        } else {
          note = `[SYSTEM NOTE: Starting insights failed: ${r.error || r.reject}. Tell DK honestly.]`;
        }
      } else if (userTask.suggestedWorkflow === "content-creator.yml") {
        const queuedP1 = (trends.prompt_queues.pair1 || []).filter((p) => p && p.status === "queued" && p.prompt_id);
        if (!queuedP1.length) {
          const r = await attemptDispatch(env, rt, "trend-analyzer.yml", {
            channel_pair: "pair1",
            instructions: `Triggered by DK's Pair 1 video request: ${String(userTask.text).slice(0, 160)}`
          });
          used.pair1 = true;
          recordAttempt(res, r, dispatchLog);
          if (r.ok) {
            autoFollowupQueueItem = {
              id: crypto.randomUUID(),
              text: userTask.text,
              label: userTask.label || "render a new Pair 1 reel",
              target_pair: "pair1",
              workflow: "content-creator.yml",
              at_utc: nowU,
              at_ist: istString()
            };
            note = `[SYSTEM NOTE: Pair 1 prompt_queues was empty, so the Worker ALREADY dispatched trend-analyzer.yml first and queued DK's content-creator.yml render to run immediately after. Do NOT dispatch anything else for Pair 1 now. Tell DK clearly that trend-analyzer started first to generate a fresh prompt and the Pair 1 render is queued right behind it. Set next_wakeup_minutes to ${C.busyPollMin}.]`;
          } else {
            note = `[SYSTEM NOTE: Pair 1 prompt_queues was empty and starting trend-analyzer.yml failed (${r.error || r.reject}). Tell DK honestly.]`;
          }
        } else {
          note = `[SYSTEM NOTE: ${repoName} (${tgtPair}) runner is FREE and has ${queuedP1.length} queued prompt(s). Execute DK's request now by dispatching content-creator.yml with an EXPLICIT prompt_id from prompt_queues.pair1. Tell DK briefly it's started. Set next_wakeup_minutes to ${C.busyPollMin}.]`;
        }
      } else {
        note = `[SYSTEM NOTE: ${repoName} (${tgtPair}) runner is FREE. Execute DK's request now by dispatching the needed workflow with EXPLICIT ids (video_id/drive_file_id/prompt_id taken from the data below). Tell DK briefly it's started. Set next_wakeup_minutes to ${C.busyPollMin}.]`;
      }
      effectiveInput += ` ${note}`;
    }

    const profile = pickProfile(trig, events, isUser || treatAsUser);
    const prompt = buildPrompt(env, C, {
      nowIst: istString(now), nowUtc: nowU, profile, raw, trends, bouncy, gh, L, st, pending, chatLog, events,
      source: effectiveSource, input: effectiveInput
    });

    let parsed = {};
    let geminiFailed = null;
    try {
      const text = await callGemini(env, prompt, C);
      usedGemini = true;
      parsed = extractJson(text) || {};
      if (!Object.keys(parsed).length) geminiFailed = "Gemini returned unreadable output";
    } catch (e) {
      geminiFailed = String(e).slice(0, 160);
      console.error("[PRAVAAH] Gemini failure:", geminiFailed);
    }

    const specs = [];
    if (parsed.dispatch_workflow && typeof parsed.dispatch_workflow === "object") specs.push(parsed.dispatch_workflow);
    if (Array.isArray(parsed.dispatch_pair2_workflows)) specs.push(...parsed.dispatch_pair2_workflows);
    for (const spec of specs.slice(0, 3)) {
      if (!spec || typeof spec !== "object") continue;
      const wf = String(spec.workflow || "").trim();
      const pair = pairOfWorkflow(wf);
      if (!pair) { res.guard_rejections.push(`unknown workflow '${wf}'`); continue; }
      if (used[pair]) { res.guard_rejections.push(`${wf}: only one workflow per repo per cycle`); continue; }
      used[pair] = true;
      const r = await attemptDispatch(env, rt, wf, spec.inputs || {});
      recordAttempt(res, r, dispatchLog);
      if (r.ok && userTask && userTask.suggestedWorkflow && !newAwaiting) {
        const sameKind = userTask.suggestedWorkflow === wf || pair === userTask.targetPair;
        if (sameKind) newAwaiting = { text: userTask.text, label: userTask.label, workflow: wf, pair, at: nowU };
      }
    }

    if (res.guard_rejections.length) {
      await mutateLedger(env, (LL) => {
        LL.rejections = [...LL.rejections, ...res.guard_rejections.map((r) => ({ t: nowIso(), r }))].slice(-10);
      });
    }

    await applyMemoryUpdates(env, raw, parsed, res.dispatched_workflows);

    let reply = parsed.reply_whatsapp ? String(parsed.reply_whatsapp).trim() : null;
    const dispatchedNames = res.dispatched_workflows;
    if (geminiFailed) {
      const bit = dispatchedNames.length ? ` Started: ${dispatchedNames.join(", ")}.` : "";
      reply = treatAsUser || events.length ? `DK, my Gemini brain hit an error (${geminiFailed}); retrying automatically.${bit}` : null;
      minsRaw = C.minIdleMin;
    }
    if (res.dispatch_errors.length) {
      const e = `Heads up DK — hit an issue starting a workflow: ${res.dispatch_errors.join(" | ")}.`;
      reply = reply ? `${e} (${reply})` : e;
    }
    if (treatAsUser && !dispatchedNames.length && res.guard_rejections.length) {
      reply = `Couldn't start that, DK — ${res.guard_rejections.join("; ")}.`;
    }
    if (treatAsUser && !reply) {
      reply = dispatchedNames.length
        ? `On it DK — started ${dispatchedNames.join(", ")}.`
        : "Checked both repos, DK — everything is synced and on schedule.";
    }
    if (!treatAsUser && !events.length && !dispatchedNames.length && !res.dispatch_errors.length && !extraMessages.length) reply = null;
    if (extraMessages.length) reply = [...extraMessages, reply].filter(Boolean).join(" ");
    res.reply_whatsapp = reply;

    const chatEntries = [];
    if (trig.logUser) chatEntries.push({ role: "DK", text: String(trig.text), ts: nowU, ...(trig.reqId ? { req_id: trig.reqId } : {}) });
    if (reply) chatEntries.push({ role: "PRAVAAH", text: reply, ts: nowIso() });
    if (chatEntries.length) await appendChat(env, chatEntries);

    await finishPending(env, { poppedId, clearAwaiting, awaiting: newAwaiting, enqueueItem: autoFollowupQueueItem });
    if (reply) await deliverReply(env, reply, trig, true, C, { dispatchedNames, errors: res.dispatch_errors });

    let mins = Number(parsed.next_wakeup_minutes);
    if (!Number.isFinite(mins) || mins <= 0) mins = dispatchedNames.length ? C.busyPollMin : C.idleMin;
    minsRaw = minsRaw === null ? mins : Math.min(minsRaw, mins);
    waitingFlag = Boolean(dispatchedNames.length || stillQueued || autoFollowupQueueItem || (pending.awaiting && !clearAwaiting) || newAwaiting || anyBusy);
  } catch (err) {
    console.error("[PRAVAAH] runCycle error:", (err && err.stack) || err);
    res.ok = false;
    res.error = String(err).slice(0, 200);
    minsRaw = C.busyPollMin;
    if (isUser) {
      const errReply = `Hit a temporary error, DK (${String(err).slice(0, 100)}) — retrying automatically soon.`;
      res.reply_whatsapp = errReply;
      await appendChat(env, [{ role: "PRAVAAH", text: errReply, ts: nowIso() }]);
    }
  } finally {
    try {
      let remaining = 0;
      if (consumedIds.size > 0) {
        const updatedInbox = await mutateJson(env, K.inbox, normInbox, (box) => {
          box.events = box.events.filter((e) => !consumedIds.has(e.id));
        });
        remaining = updatedInbox.events.length;
      } else {
        remaining = normInbox(safeJson(await env.PRAVAAH_KV.get(K.inbox), null)).events.length;
      }

      const pendNow = normPending(safeJson(await env.PRAVAAH_KV.get(K.pending), null));
      let mins = minsRaw === null ? C.idleMin : minsRaw;
      mins = Math.min(Math.max(mins, C.minIdleMin), C.maxWakeMin);
      if (waitingFlag || pendNow.queue.length || pendNow.awaiting) mins = Math.min(mins, C.busyPollMin);
      if (remaining > 0) mins = C.callbackWakeMin;
      else if (pendNow.queue.length && !res.dispatched_workflows.length) mins = Math.min(mins, C.busyPollMin);
      mins = Math.max(1, Math.round(mins));

      const fresh = normWakeup(safeJson(await env.PRAVAAH_KV.get(K.wakeup), null));
      const next = { ...fresh };
      delete next.brain_busy_at;
      delete next.brain_owner;
      delete next.brain_task_name;
      next.last_cycle_at = st.last_cycle_at;
      if (trig.messageId) next.last_message_id = trig.messageId;
      if (usedGemini) next.last_gemini_at = nowIso();

      if (fresh.paused) {
        await env.PRAVAAH_KV.put(K.wakeup, JSON.stringify(next));
      } else {
        const audit = timerAudit(fresh, C);
        const targetDiffSec = Math.abs(audit.seconds_until_next_wakeup - mins * 60);
        if (!audit.has_valid_future_timer || targetDiffSec > C.busyPollMin * 60) {
          const sched = await scheduleWake(env, origin, mins, fresh, C);
          if (sched.ok) {
            Object.assign(next, sched.timer);
            delete next.timer_error;
          } else {
            delete next.messageId;
            delete next.scheduledFor;
            next.timer_error = sched.error;
          }
        }
        res.next_wakeup_minutes = mins;
        res.scheduled_for_utc = next.scheduledFor || null;
        await env.PRAVAAH_KV.put(K.wakeup, JSON.stringify(next));
      }
    } catch (e) {
      console.error("[PRAVAAH] finalize error:", e);
    }
  }

  console.log("[PRAVAAH] cycle:", JSON.stringify({ src: res.source, ok: res.ok, d: res.dispatched_workflows, rej: res.guard_rejections.length, next: res.next_wakeup_minutes }));
  return res;
}

function recordAttempt(res, r, log) {
  if (r.ok) {
    res.dispatched_workflows.push(r.label);
    log.push(r.label);
  } else if (r.reject) {
    res.guard_rejections.push(r.reject);
  } else if (r.error) {
    res.dispatch_errors.push(r.error);
  }
}

async function finishPending(env, { poppedId = null, clearAwaiting = false, awaiting = undefined, enqueueItem = null } = {}) {
  if (!poppedId && !clearAwaiting && awaiting === undefined && !enqueueItem) return;
  await mutateJson(env, K.pending, normPending, (P) => {
    if (poppedId) P.queue = P.queue.filter((q) => q.id !== poppedId);
    if (enqueueItem) {
      P.queue.push(enqueueItem);
      P.queue = P.queue.slice(-10);
    }
    if (clearAwaiting) P.awaiting = null;
    if (awaiting) P.awaiting = awaiting;
  });
}

async function deliverReply(env, text, trig, logged, C, meta = {}) {
  if (!logged) await appendChat(env, [{ role: "PRAVAAH", text, ts: nowIso() }]);
  await pushOutboundMessageToDk(env, text, C, { source: trig.source, ...meta });
}

function pickProfile(trig, events, userish) {
  if (userish) return "full";
  if (trig.kind !== "wake") return "full";
  if (events.length) {
    const kinds = new Set(events.map((e) => e.kind));
    if (kinds.size === 1) return [...kinds][0];
  }
  return "full";
}

async function applyMemoryUpdates(env, raw, parsed, dispatchedWorkflows) {
  const nothingDispatched = !Array.isArray(dispatchedWorkflows) || dispatchedWorkflows.length === 0;
  const put = async (key, val, max, guardShrink, blockFakeDispatch) => {
    if (typeof val !== "string") return;
    const v = val.trim();
    if (!v || v === "null" || v === "undefined") return;
    if (blockFakeDispatch && nothingDispatched && /\bdispatched\b/i.test(v)) {
      console.warn("[PRAVAAH] Blocked unverified dispatch claim in", key);
      return;
    }
    const cur = raw[key] || "";
    const next = v.slice(0, max);
    if (next === cur) return;
    if (guardShrink && cur.length > 500 && next.length < cur.length * 0.5) {
      console.warn("[PRAVAAH] Ignored suspicious shrink of", key);
      return;
    }
    await env.PRAVAAH_KV.put(key, next);
  };
  await put(K.constitution, parsed.updated_constitution, 40000, true, false);
  await put(K.calendar, parsed.updated_calendar, 6000, false, false);
  await put(K.consciousness, parsed.updated_consciousness, 8000, true, true);
  await put(K.bouncyConsciousness, parsed.updated_bouncy_consciousness, 8000, true, true);
}

/* ============================================================================
   PROMPT BUILDER
============================================================================ */

function buildPrompt(env, C, x) {
  const p = x.profile;
  const insightsMode = p === "insight" ? "full" : "lite";
  const parts = [
    "=== CURRENT TIME ===",
    `IST: ${x.nowIst} | UTC: ${x.nowUtc}`,
    "\n=== REPOS ===",
    JSON.stringify({ pair1_repo: getPair1Repo(env), pair2_repo: getPair2Repo(env) }),
    "\n=== LIVE GITHUB ACTIONS (BOTH REPOS) ===",
    JSON.stringify(compactGh(x.gh)),
    "\n=== FILE: CONSTITUTION.TXT ===",
    x.raw[K.constitution],
    "\n=== FILE: CALENDAR.TXT ===",
    x.raw[K.calendar]
  ];
  if (p !== "pair2") parts.push("\n=== FILE: CONSCIOUSNESS.TXT (PAIR 1 MEMORY) ===", x.raw[K.consciousness]);
  if (p !== "pair1") parts.push("\n=== FILE: BOUNCY_CONSCIOUSNESS.TXT (PAIR 2 MEMORY) ===", x.raw[K.bouncyConsciousness]);
  parts.push(
    "\n=== TIMER / PENDING ===",
    JSON.stringify({ timer_audit: timerAudit(x.st, C), pending_user_task: x.pending, inflight: x.L.inflight, recent_guard_rejections: x.L.rejections.slice(-4) }),
    "\n=== FILE: TRENDS_STATE.JSON (compact) ===",
    JSON.stringify(compactTrends(x.trends, insightsMode, p === "pair2"))
  );
  if (p !== "insight" && p !== "pair1") parts.push("\n=== FILE: BOUNCY_HISTORY.JSON (compact) ===", JSON.stringify(compactBouncy(x.bouncy)));
  if (p === "pair1" || p === "insight") parts.push("\n=== BOUNCY STOCK ===", JSON.stringify(compactBouncy(x.bouncy, true)));
  if (p === "full") parts.push("\n=== RECENT CHAT ===", JSON.stringify(x.chatLog.slice(-12)));
  if (x.events.length) parts.push("\n=== EVENTS SINCE LAST CYCLE (callbacks from GitHub Actions) ===", x.events.map((e) => `- [${e.t}] ${e.text}`).join("\n"));
  parts.push(
    "\n=== CURRENT TRIGGER ===",
    `Source: ${x.source} | Input: ${x.input || "(scheduled wakeup)"}`,
    "\n=== RULES ===",
    `1. Repo 1 (${getPair1Repo(env)}) = Pair 1 only; Repo 2 (${getPair2Repo(env)}) = Pair 2 only. NEVER mix pairs: video-uploader.yml only publishes Pair 1 store_room videos, bouncy-uploader.yml only Pair 2 videos.`,
    "2. The Worker validates every dispatch in code and may reject it: one workflow per repo per cycle, a video can be published only once, min gaps and daily caps apply, runners must be idle. Always give EXPLICIT video_id / drive_file_id / prompt_id taken from the data above.",
    "3. Do not dispatch when a runner is busy. Do not re-dispatch something listed in 'inflight'. Never claim a workflow was dispatched in consciousness files unless you actually emitted a valid dispatch_workflow or saw a confirmed callback.",
    `4. ALWAYS set next_wakeup_minutes (>= 1). Idle default ~${C.idleMin}. While waiting for a run use ${C.busyPollMin}.`,
    "5. reply_whatsapp: tell DK plainly about any event (good or bad). If nothing notable happened on a scheduled wake, set it to null.",
    "6. INSIGHTS TRUTHFULNESS: only cite exact numbers present in TRENDS_STATE.JSON insights (mention collected_at_utc). If a pair has missing/failed data, say so—never guess.",
    "7. insight-analyzer.yml inputs: channel_pair='all', max_videos='200'.",
    "8. Repo 2: cli_args must include --size 720x1280 --fps 60 --crf 18; never repeat a signature in bouncy history; never double-upload.",
    "\nRespond with valid JSON only:",
    "{\"reply_whatsapp\": string|null, \"updated_constitution\": string|null, \"updated_calendar\": string, \"updated_consciousness\": string, \"updated_bouncy_consciousness\": string|null, \"next_wakeup_minutes\": number, \"dispatch_workflow\": {\"workflow\": string, \"ref\": \"main\", \"inputs\": object}|null, \"dispatch_pair2_workflows\": [{\"workflow\": \"bouncy-creator.yml\"|\"bouncy-uploader.yml\", \"inputs\": object}]}"
  );
  return parts.join("\n");
}

function compactGh(gh) {
  const side = (s) => ({
    repo: s.repo, status_known: s.status_known, is_busy: s.is_busy, error: s.error || undefined,
    active: s.active_runs.map((r) => ({ wf: r.workflow_file, activity: r.human_activity, elapsed_min: r.elapsed_minutes })),
    recent: (s.recent_runs || []).slice(0, 4).map((r) => ({ wf: r.workflow_file, status: r.status, conclusion: r.conclusion, at: r.created_at }))
  });
  return { pair1: side(gh.pair1), pair2: side(gh.pair2) };
}

function countBy(arr, key) {
  const o = {};
  for (const x of arr) { const k = (x && x[key]) || "unknown"; o[k] = (o[k] || 0) + 1; }
  return o;
}

function topBy(arr, key, n) {
  return [...(arr || [])].sort((a, b) => (Number(b && b[key]) || 0) - (Number(a && a[key]) || 0)).slice(0, n);
}

function compactTrends(T, insightsMode, skipPair1Detail) {
  const out = { reports: {}, prompt_queues: {}, store_room: {}, insights: {} };
  for (const [p, r] of Object.entries(T.reports)) {
    out.reports[p] = { niche: r.niche, generated_at_utc: r.generated_at_utc, trend_summary: clip(r.trend_summary, 700), winning_patterns: clip(r.winning_patterns, 200) };
  }
  if (!skipPair1Detail) {
    for (const [p, q] of Object.entries(T.prompt_queues)) {
      const arr = Array.isArray(q) ? q : [];
      out.prompt_queues[p] = { counts: countBy(arr, "status"), open: arr.filter((x) => x && (x.status === "queued" || x.status === "rendering")).slice(0, 12).map((x) => clip(x, 140)) };
    }
    for (const [p, r] of Object.entries(T.store_room)) {
      const arr = Array.isArray(r) ? r : [];
      out.store_room[p] = {
        counts: countBy(arr, "status"),
        items: arr.slice(-15).map((v) => clip({
          video_id: v.video_id, prompt_id: v.prompt_id, drive_file_id: v.drive_file_id, concept_title: v.concept_title,
          status: v.status, published_at: v.published_at, publish_retries: v.publish_retries
        }, 100))
      };
    }
  }
  for (const [p, ins] of Object.entries(T.insights)) {
    if (!ins) continue;
    if (insightsMode === "full") {
      out.insights[p] = {
        ...ins,
        youtube: { ...(ins.youtube || {}), videos_compact: topBy((ins.youtube || {}).videos_compact, "views", 40) },
        instagram: { ...(ins.instagram || {}), media_compact: topBy((ins.instagram || {}).media_compact, "views", 40) }
      };
    } else {
      const yt = ins.youtube || {}, ig = ins.instagram || {};
      out.insights[p] = {
        collected_at_utc: ins.collected_at_utc,
        youtube: { status: yt.status, error: yt.error, channel: yt.channel, computed_summary: yt.computed_summary },
        instagram: { status: ig.status, error: ig.error, account: ig.account, computed_summary: ig.computed_summary },
        strategic_analysis: ins.strategic_analysis
      };
    }
  }
  return out;
}

function compactBouncy(h, small) {
  const ready = h.filter((v) => v && v.status === "ready_in_drive" && !v.yt_video_id && !v.ig_media_id);
  const base = { counts: countBy(h, "status"), ready_ids: ready.map((v) => v.id).slice(0, 20) };
  if (small) return base;
  return {
    ...base,
    recent: h.slice(-15).map((v) => clip({
      id: v.id, signature: v.signature, title: v.title, status: v.status, yt: Boolean(v.yt_video_id), ig: Boolean(v.ig_media_id), cli_command: v.cli_command
    }, 160)),
    used_signatures: h.map((v) => v && v.signature).filter(Boolean).slice(-60)
  };
}

function clip(v, n = 160, depth = 0) {
  if (typeof v === "string") return v.length > n ? v.slice(0, n) + "…" : v;
  if (Array.isArray(v)) return depth > 3 ? [] : v.slice(0, 20).map((x) => clip(x, n, depth + 1));
  if (v && typeof v === "object") {
    if (depth > 4) return {};
    const o = {};
    for (const [k, x] of Object.entries(v)) o[k] = clip(x, n, depth + 1);
    return o;
  }
  return v;
}

/* ============================================================================
   DISPATCH ENGINE
============================================================================ */

function pairOfWorkflow(wf) {
  if (wf.startsWith("bouncy-") && (wf === "bouncy-creator.yml" || wf === "bouncy-uploader.yml")) return "pair2";
  return P1_WF.has(wf) ? "pair1" : null;
}

function pairBlocked(gh, L, pair, C) {
  const s = pair === "pair2" ? gh.pair2 : gh.pair1;
  if (!s.status_known || s.is_busy) return true;
  const inf = L.inflight[pair];
  // GitHub confirmed runner is idle; only respect inflight for 30s while GitHub registers a brand-new dispatch
  return Boolean(inf && Date.now() - Date.parse(inf.at) < 30 * 1000);
}

function limitReason(L, pair, wf, gapMin, cap, user) {
  if (user) return null;
  const evs = L.events.filter((e) => e.pair === pair && e.wf === wf);
  const last = evs.length ? Date.parse(evs[evs.length - 1].t) : 0;
  if (gapMin && last && Date.now() - last < gapMin * 60000) return `${wf} ran ${Math.round((Date.now() - last) / 60000)}m ago (min gap ${gapMin}m)`;
  const day = evs.filter((e) => Date.now() - Date.parse(e.t) < 864e5).length;
  if (cap && day >= cap) return `${wf} daily cap (${cap}) reached`;
  return null;
}

function planDispatch(wf, inputsIn, rt) {
  const { C, gh, trends, bouncy, L, user } = rt;
  const pair = pairOfWorkflow(wf);
  if (!pair) return { reject: `unknown workflow '${wf}'` };
  const s = pair === "pair2" ? gh.pair2 : gh.pair1;
  if (!s.status_known) return { reject: `${pair} GitHub status unknown (${s.error || "error"}) — not dispatching blind` };
  if (s.is_busy) return { reject: `${pair} runner is busy` };
  const inf = L.inflight[pair];
  if (inf && Date.now() - Date.parse(inf.at) < 30 * 1000) return { reject: `${pair} just dispatched ${inf.wf}` };

  const inputs = { ...(inputsIn || {}) };
  const plan = { wf, pair, repo: pair === "pair2" ? rt.p2 : rt.p1, inputs, keys: [], sig: "", item: null };
  let lim;

  if (wf === "insight-analyzer.yml") {
    if ((lim = limitReason(L, pair, wf, C.insightGapMin, C.maxInsightsPerDay, user))) return { reject: lim };
    plan.inputs = { channel_pair: "all", lookback_days: String(inputs.lookback_days || "28"), max_videos: "200", note: String(inputs.note || "").slice(0, 200) };
    return plan;
  }

  if (wf === "trend-analyzer.yml") {
    if ((lim = limitReason(L, pair, wf, C.trendGapMin, C.maxTrendsPerDay, user))) return { reject: lim };
    plan.inputs = { ...inputs, channel_pair: "pair1" };
    const directive = ((trends.insights.pair1 || {}).strategic_analysis || {}).next_trend_analyzer_directive || "";
    if (directive) {
      const base = String(plan.inputs.instructions || "").trim();
      if (!base.includes(directive.slice(0, 40))) plan.inputs.instructions = `${base} | INSIGHT DIRECTIVE: ${directive}`.slice(0, 950);
    }
    return plan;
  }

  if (wf === "content-creator.yml") {
    const ready = (trends.store_room.pair1 || []).filter((v) => v && v.status === "ready_in_drive").length;
    if (!user && ready >= C.maxReadyStock) return { reject: `pair1 stock is full (${ready} ready)` };
    if ((lim = limitReason(L, pair, wf, C.renderGapMin, C.maxRendersPerDay, user))) return { reject: lim };
    const queued = (trends.prompt_queues.pair1 || []).filter((p) => p && p.status === "queued" && p.prompt_id);
    const pick = queued.find((p) => p.prompt_id === inputs.prompt_id) || queued[0];
    if (!pick) return { reject: "no queued Pair 1 prompts to render" };
    plan.inputs = { channel_pair: "pair1", prompt_id: pick.prompt_id, note: String(inputs.note || "").slice(0, 200) };
    return plan;
  }

  if (wf === "video-uploader.yml") {
    if ((lim = limitReason(L, pair, wf, C.publishGapMin, C.maxPublishPerDay, user))) return { reject: lim };
    const p2ids = pair2DriveIds(bouncy);
    const keyOf = (v) => `pair1:${v.video_id || v.drive_file_id}`;
    const eligible = (v) =>
      v && v.status === "ready_in_drive" && v.drive_file_id && !p2ids.has(v.drive_file_id) &&
      !/bounc/i.test(String(v.drive_file_name || "")) && !L.uploadedIds[keyOf(v)] && (L.failCounts[keyOf(v)] || 0) < 3;
    const room = trends.store_room.pair1 || [];
    const wanted = room.find((v) => v && ((inputs.video_id && v.video_id === inputs.video_id) || (inputs.drive_file_id && v.drive_file_id === inputs.drive_file_id) || (inputs.prompt_id && v.prompt_id === inputs.prompt_id)));
    if (wanted && !eligible(wanted)) return { reject: `requested Pair 1 video is not publishable (status ${wanted.status}, or already dispatched)` };
    const item = wanted || room.find(eligible);
    if (!item) return { reject: "no publishable Pair 1 video in store room" };
    const out = { channel_pair: "pair1", video_id: item.video_id || "", prompt_id: item.prompt_id || "", drive_file_id: item.drive_file_id || "" };
    for (const k of ["title", "caption", "hashtags", "platforms", "privacy"]) if (inputs[k] !== undefined && inputs[k] !== null && inputs[k] !== "") out[k] = inputs[k];
    plan.inputs = out;
    plan.keys = [item.video_id, item.drive_file_id].filter(Boolean).map((x) => `pair1:${x}`);
    plan.item = { video_id: item.video_id, drive_file_id: item.drive_file_id };
    return plan;
  }

  if (wf === "bouncy-creator.yml") {
    const ready = bouncy.filter((v) => v && v.status === "ready_in_drive" && !v.yt_video_id && !v.ig_media_id).length;
    if (!user && ready >= C.maxReadyStock) return { reject: `pair2 stock is full (${ready} ready)` };
    if ((lim = limitReason(L, pair, wf, C.renderGapMin, C.maxRendersPerDay, user))) return { reject: lim };
    const args = enforceBouncyVideoSpec(inputs.cli_args || "");
    const norm = (a) => String(a || "").toLowerCase().replace(/\s+/g, " ").trim();
    const sig = String(inputs.signature || "").trim() || norm(args).slice(0, 200);
    if (bouncy.some((v) => v && ((v.signature && v.signature === sig) || (v.cli_command && norm(v.cli_command) === norm(args)))) || L.signatures[sig]) {
      return { reject: `duplicate Bouncy signature/command blocked ('${sig.slice(0, 60)}')` };
    }
    let id = String(inputs.video_id || "").trim() || `bouncy_${Date.now()}`;
    if (bouncy.some((v) => v && v.id === id)) id = `bouncy_${Date.now()}`;
    plan.inputs = { ...inputs, cli_args: args, video_id: id, signature: sig };
    plan.sig = sig;
    return plan;
  }

  if (wf === "bouncy-uploader.yml") {
    if ((lim = limitReason(L, pair, wf, C.publishGapMin, C.maxPublishPerDay, user))) return { reject: lim };
    const keyOf = (v) => `pair2:${v.id}`;
    const eligible = (v) =>
      v && v.id && v.status === "ready_in_drive" && !v.yt_video_id && !v.ig_media_id && !L.uploadedIds[keyOf(v)] && (L.failCounts[keyOf(v)] || 0) < 3;
    const wantedId = String(inputs.video_id || "").trim();
    const wanted = wantedId ? bouncy.find((v) => v && v.id === wantedId) : null;
    if (wanted && !eligible(wanted)) return { reject: `Bouncy video '${wantedId}' already published/dispatched or not ready` };
    const item = wanted || bouncy.find(eligible);
    if (!item) return { reject: "no publishable Bouncy video in history" };
    const out = { video_id: item.id };
    const did = item.drive_file_id || inputs.drive_file_id;
    if (did) out.drive_file_id = did;
    const yt = inputs.yt_title || item.title; if (yt) out.yt_title = yt;
    const yd = inputs.yt_description || item.yt_description || item.caption; if (yd) out.yt_description = yd;
    const ig = inputs.ig_caption || item.caption; if (ig) out.ig_caption = ig;
    plan.inputs = out;
    plan.keys = [`pair2:${item.id}`];
    return plan;
  }
  return { reject: `unsupported workflow '${wf}'` };
}

async function attemptDispatch(env, rt, wf, inputs) {
  const { C } = rt;
  const plan = planDispatch(wf, inputs, rt);
  if (plan.reject) return { ok: false, reject: `${wf}: ${plan.reject}` };
  const token = nowIso();
  let blocked = null;
  await mutateLedger(env, (L) => {
    const inf = L.inflight[plan.pair];
    if (inf && Date.now() - Date.parse(inf.at) < 30 * 1000) { blocked = `${plan.pair} just dispatched ${inf.wf}`; return SKIP; }
    for (const k of plan.keys) if (L.uploadedIds[k]) { blocked = `${k} was already dispatched`; return SKIP; }
    L.inflight[plan.pair] = { wf, at: token, vid: plan.keys[0] || "" };
    L.events.push({ t: token, pair: plan.pair, wf, vid: plan.keys[0] || "", user: rt.user });
    for (const k of plan.keys) L.uploadedIds[k] = { at: token, confirmed: false };
    if (plan.sig) L.signatures[plan.sig] = token;
  });
  if (blocked) return { ok: false, reject: `${wf}: ${blocked}` };

  let r = await dispatchGitHubWorkflow(env, plan.repo, { workflow: wf, ref: "main", inputs: plan.inputs }, C);
  let suffix = "";
  if (!r.ok && r.ambiguous) {
    const seen = await recentRunExists(env, plan.repo, wf, C);
    r = { ...r, ok: true, ambiguous: false, error: null };
    suffix = seen ? "" : " (dispatched, unconfirmed due to network timeout)";
  }
  if (!r.ok) {
    if (!r.ambiguous) {
      await mutateLedger(env, (L) => {
        if (L.inflight[plan.pair] && L.inflight[plan.pair].at === token) L.inflight[plan.pair] = null;
        for (let i = L.events.length - 1; i >= 0; i--) if (L.events[i].t === token) { L.events.splice(i, 1); break; }
        for (const k of plan.keys) if (L.uploadedIds[k] && L.uploadedIds[k].at === token && !L.uploadedIds[k].confirmed) delete L.uploadedIds[k];
        if (plan.sig && L.signatures[plan.sig] === token) delete L.signatures[plan.sig];
      });
    }
    return { ok: false, error: `${plan.repo}/${wf} via ${r.tokenVar}: ${r.error}` };
  }

  rt.L.inflight[plan.pair] = { wf, at: token, vid: plan.keys[0] || "" };
  for (const k of plan.keys) rt.L.uploadedIds[k] = { at: token, confirmed: false };
  if (plan.sig) rt.L.signatures[plan.sig] = token;

  if (wf === "content-creator.yml") {
    await mutateJson(env, K.trends, normTrends, (T) => {
      T.prompt_queues.pair1 = (T.prompt_queues.pair1 || []).map((p) => (p && p.prompt_id === plan.inputs.prompt_id ? { ...p, status: "rendering", dispatched_at: nowIso() } : p));
    });
  } else if (wf === "video-uploader.yml" && plan.item) {
    const item = plan.item;
    await mutateJson(env, K.trends, normTrends, (T) => {
      T.store_room.pair1 = (T.store_room.pair1 || []).map((v) =>
        v && v.status === "ready_in_drive" && ((item.video_id && v.video_id === item.video_id) || (item.drive_file_id && v.drive_file_id === item.drive_file_id))
          ? { ...v, status: "publishing", publishing_dispatched_at: nowIso() }
          : v
      );
    });
  }
  return { ok: true, label: `${plan.repo}:${wf}${suffix}` };
}

/* ============================================================================
   GITHUB
============================================================================ */

function normalizeRepo(raw) {
  if (!raw) return "";
  return String(raw).trim().replace(/^https?:\/\/github\.com\//i, "").replace(/\.git$/i, "").replace(/^\/+|\/+$/g, "");
}

function getPair1Repo(env) { return normalizeRepo(env.GITHUB_REPO) || DEFAULT_PAIR1_REPO; }
function getPair2Repo(env) { return normalizeRepo(env.BOUNCY_REPO) || DEFAULT_PAIR2_REPO; }

function getGitHubAuthForRepo(env, rawRepo) {
  const repo = normalizeRepo(rawRepo);
  const bouncy = getPair2Repo(env);
  const isBouncy = repo.toLowerCase() === bouncy.toLowerCase() || repo.toLowerCase().includes("bouncy");
  if (isBouncy) {
    const balls = (env.GITHUB_TOKEN_BALLS || "").trim();
    if (balls) return { repo, token: balls, tokenVar: "GITHUB_TOKEN_BALLS" };
    const fb = (env.GITHUB_TOKEN || "").trim();
    return { repo, token: fb, tokenVar: fb ? "GITHUB_TOKEN (fallback)" : "GITHUB_TOKEN_BALLS (missing)" };
  }
  const main = (env.GITHUB_TOKEN || "").trim();
  return { repo, token: main, tokenVar: main ? "GITHUB_TOKEN" : "GITHUB_TOKEN (missing)" };
}

function ghHeaders(token, extra = {}) {
  return {
    Authorization: `Bearer ${token}`,
    Accept: "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "Pravaah-Cloudflare-Worker",
    ...extra
  };
}

async function fetchRepoRuns(env, rawRepo, pairLabel, C) {
  const { repo, token, tokenVar } = getGitHubAuthForRepo(env, rawRepo);
  const base = { repo: repo || "unconfigured", token_var: tokenVar, is_busy: false, active_count: 0, active_runs: [], recent_runs: [], status_known: false };
  if (!token || !repo) return { ...base, error: `Missing token (${tokenVar}) for ${repo}` };
  try {
    const resp = await fetch(`https://api.github.com/repos/${repo}/actions/runs?per_page=15`, {
      headers: ghHeaders(token, { "Cache-Control": "no-cache" }),
      signal: AbortSignal.timeout(C.githubTimeoutSec * 1000)
    });
    if (!resp.ok) return { ...base, error: `GitHub HTTP ${resp.status} on ${repo} (using ${tokenVar})` };
    const data = await resp.json();
    const runs = Array.isArray(data && data.workflow_runs) ? data.workflow_runs : [];
    const busy = new Set(["in_progress", "queued", "requested", "waiting", "pending"]);
    const active = runs.filter((r) => r && busy.has(String(r.status || ""))).map((r) => {
      const wf = String(r.path || "").split("/").pop() || "";
      const startedIso = r.run_started_at || r.created_at || "";
      const ms = startedIso ? Date.parse(startedIso) : NaN;
      let act = `${pairLabel} (${repo}) ${r.name || wf || "workflow"} is running`;
      if (wf === "content-creator.yml") act = "Pair 1 reel is currently being coded & rendered";
      else if (wf === "video-uploader.yml") act = "Pair 1 reel is currently being published";
      else if (wf === "trend-analyzer.yml") act = "Pair 1 trend analysis is currently running";
      else if (wf === "insight-analyzer.yml") act = "full-channel insights (Pair 1 & Pair 2) are currently being analyzed";
      else if (wf === "bouncy-creator.yml") act = "Pair 2 Bouncy video is currently rendering";
      else if (wf === "bouncy-uploader.yml") act = "Pair 2 Bouncy video is currently publishing";
      return {
        id: r.id, repo, pair: pairLabel, name: r.name || wf || "Workflow", workflow_file: wf, status: r.status,
        started_at_utc: startedIso, elapsed_minutes: Number.isFinite(ms) ? Math.max(0, Math.round((Date.now() - ms) / 60000)) : null,
        human_activity: act
      };
    });
    return {
      repo, token_var: tokenVar, status_known: true, is_busy: active.length > 0, active_count: active.length, active_runs: active,
      recent_runs: runs.slice(0, 5).map((r) => ({
        id: r.id, workflow_file: String(r.path || "").split("/").pop() || r.name || "", status: r.status, conclusion: r.conclusion || null, created_at: r.created_at || ""
      }))
    };
  } catch (err) {
    return { ...base, error: (err && err.message) || "GitHub check failed" };
  }
}

async function checkGitHub(env, fresh) {
  const C = cfg(env);
  if (!fresh && ghMem.data && Date.now() - ghMem.at < C.ghCacheSec * 1000) return ghMem.data;
  const [pair1, pair2] = await Promise.all([
    fetchRepoRuns(env, getPair1Repo(env), "pair1", C),
    fetchRepoRuns(env, getPair2Repo(env), "pair2", C)
  ]);
  const active = [...pair1.active_runs, ...pair2.active_runs];
  const data = { ok: true, is_busy: active.length > 0, active_count: active.length, active_runs: active, pair1, pair2 };
  ghMem.at = Date.now();
  ghMem.data = data;
  return data;
}

async function dispatchGitHubWorkflow(env, rawRepo, spec, C) {
  const { repo, token, tokenVar } = getGitHubAuthForRepo(env, rawRepo);
  const wf = String(spec.workflow || "").trim();
  if (!token || !repo || !wf) {
    return { ok: false, status: 0, error: `Missing GitHub config (repo=${repo || "empty"}, workflow=${wf || "empty"}, tokenVar=${tokenVar})`, tokenVar };
  }
  const allowed = {
    "trend-analyzer.yml": ["channel_pair", "niche", "instructions", "count"],
    "content-creator.yml": ["channel_pair", "prompt_id", "note"],
    "video-uploader.yml": ["channel_pair", "video_id", "prompt_id", "drive_file_id", "title", "caption", "hashtags", "platforms", "privacy"],
    "insight-analyzer.yml": ["channel_pair", "lookback_days", "max_videos", "note"],
    "bouncy-creator.yml": ["video_id", "cli_args", "signature", "title", "caption"],
    "bouncy-uploader.yml": ["video_id", "drive_file_id", "yt_title", "yt_description", "ig_caption"]
  }[wf] || ["channel_pair", "note"];
  const clean = {};
  for (const key of allowed) {
    const v = spec.inputs && spec.inputs[key];
    if (v !== undefined && v !== null && v !== "") clean[key] = (Array.isArray(v) ? v.join(" ") : String(v)).slice(0, 1200);
  }
  try {
    const resp = await fetch(`https://api.github.com/repos/${repo}/actions/workflows/${wf}/dispatches`, {
      method: "POST",
      headers: ghHeaders(token, { "Content-Type": "application/json" }),
      body: JSON.stringify({ ref: spec.ref || "main", inputs: clean }),
      signal: AbortSignal.timeout(C.githubTimeoutSec * 1000)
    });
    const text = await resp.text();
    const ok = resp.status === 204 || resp.ok;
    console.log("[PRAVAAH] dispatch:", JSON.stringify({ repo, wf, tokenVar, status: resp.status }));
    return { ok, status: resp.status, tokenVar, error: ok ? null : `GitHub HTTP ${resp.status}: ${text.slice(0, 160)}` };
  } catch (err) {
    return { ok: false, ambiguous: true, status: 0, tokenVar, error: `no confirmation from GitHub (${String(err).slice(0, 80)}) — it may have started; I will NOT retry automatically` };
  }
}

async function recentRunExists(env, rawRepo, wf, C) {
  const { repo, token } = getGitHubAuthForRepo(env, rawRepo);
  if (!token || !repo) return false;
  try {
    const r = await fetch(`https://api.github.com/repos/${repo}/actions/workflows/${wf}/runs?per_page=1`, {
      headers: ghHeaders(token, { "Cache-Control": "no-cache" }),
      signal: AbortSignal.timeout(C.githubTimeoutSec * 1000)
    });
    if (!r.ok) return false;
    const run = ((await r.json()).workflow_runs || [])[0];
    return Boolean(run && Date.now() - Date.parse(run.created_at) < 30 * 1000);
  } catch {
    return false;
  }
}

async function cancelGitHubWorkflowRun(env, rawRepo, runId, C) {
  const { repo, token } = getGitHubAuthForRepo(env, rawRepo);
  if (!token || !repo || !runId) return { ok: false, status: 0 };
  try {
    const r = await fetch(`https://api.github.com/repos/${repo}/actions/runs/${runId}/cancel`, {
      method: "POST",
      headers: ghHeaders(token),
      signal: AbortSignal.timeout(C.githubTimeoutSec * 1000)
    });
    if (r.ok || r.status === 202) return { ok: true, status: r.status };
    const f = await fetch(`https://api.github.com/repos/${repo}/actions/runs/${runId}/force-cancel`, {
      method: "POST",
      headers: ghHeaders(token),
      signal: AbortSignal.timeout(C.githubTimeoutSec * 1000)
    });
    return { ok: f.ok || f.status === 202, status: f.status };
  } catch {
    return { ok: false, status: 0 };
  }
}

/* ============================================================================
   CANCEL
============================================================================ */

async function executeCancelAll(env, origin, incomingText) {
  const C = cfg(env);
  const nowU = nowIso();
  const gh = await checkGitHub(env, true);
  const canceled = [];
  const failed = [];
  for (const run of gh.active_runs) {
    const r = await cancelGitHubWorkflowRun(env, run.repo, run.id, C);
    if (r.ok) canceled.push(`${run.repo}:${run.workflow_file || run.id}`);
    else failed.push(`${run.repo}:${run.workflow_file || run.id} (${r.status})`);
  }

  const prevPending = normPending(safeJson(await env.PRAVAAH_KV.get(K.pending), null));
  const hadPending = Boolean(prevPending.queue.length || prevPending.awaiting);
  await env.PRAVAAH_KV.put(K.pending, JSON.stringify({ queue: [], awaiting: null }));

  let unlocked = 0;
  await mutateLedger(env, (LL) => {
    for (const pair of ["pair1", "pair2"]) {
      const inf = LL.inflight[pair];
      if (inf) {
        unlocked++;
        if (inf.vid && LL.uploadedIds[inf.vid] && !LL.uploadedIds[inf.vid].confirmed) delete LL.uploadedIds[inf.vid];
        LL.inflight[pair] = null;
      }
    }
  });
  await mutateJson(env, K.trends, normTrends, (T) => {
    let ch = false;
    for (const pair of Object.keys(T.prompt_queues)) {
      if (Array.isArray(T.prompt_queues[pair])) T.prompt_queues[pair] = T.prompt_queues[pair].map((p) => (p && p.status === "rendering" ? (ch = true, { ...p, status: "queued", canceled_at: nowU }) : p));
    }
    for (const pair of Object.keys(T.store_room)) {
      if (Array.isArray(T.store_room[pair])) T.store_room[pair] = T.store_room[pair].map((v) => (v && v.status === "publishing" ? (ch = true, { ...v, status: "ready_in_drive", canceled_at: nowU }) : v));
    }
    if (!ch) return SKIP;
  });

  const wk = normWakeup(safeJson(await env.PRAVAAH_KV.get(K.wakeup), null));
  if (wk.messageId && env.QSTASH_TOKEN) await cancelQStashMessage(env, wk.messageId, C);
  await env.PRAVAAH_KV.put(K.wakeup, JSON.stringify({ paused: true, pausedAt: nowU }));

  const cal = (await env.PRAVAAH_KV.get(K.calendar)) || DEFAULT_CALENDAR;
  await env.PRAVAAH_KV.put(K.calendar, `${cal.slice(0, 5000)}\n- [${istString()} IST] Canceled by DK (stopped ${canceled.length} run(s), cleared queue). Auto-wakeup paused until next message.`.slice(0, 6000));

  let reply = "Nothing was running on either GitHub repo right now, DK — all clear.";
  if (canceled.length) {
    const names = [...new Set(canceled)].join(", ");
    reply = hadPending ? `Canceled ${names} and cleared your queued task, DK.` : `Canceled ${names}, DK — nothing else is running now.`;
  } else if (hadPending || unlocked) {
    reply = "Cleared your pending queue and reset active locks across both repos, DK — nothing is running now.";
  } else if (failed.length) {
    reply = `Tried canceling ${failed.join(", ")}, DK, but GitHub rejected the cancel call.`;
  }
  await appendChat(env, [{ role: "DK", text: String(incomingText), ts: nowU }, { role: "PRAVAAH", text: reply, ts: nowIso() }]);
  await pushOutboundMessageToDk(env, reply, C, { source: "cancel" });
  return jsonResponse({ ok: true, canceled: true, canceled_runs: canceled, failed_cancels: failed, cleared_pending_task: hadPending, reply_whatsapp: reply, next_wakeup_minutes: null, wakeup_scheduled: false, workflow_dispatched: false });
}

/* ============================================================================
   TIMER (single tracked QStash message, retries disabled)
============================================================================ */

function timerAudit(st, C) {
  if (st && st.paused) return { has_valid_future_timer: true, seconds_until_next_wakeup: 0, reason: "Paused by DK cancel command" };
  if (!st || !st.messageId || !st.scheduledFor) return { has_valid_future_timer: false, seconds_until_next_wakeup: 0, reason: "No active QStash timer in wakeup_state.json" };
  const target = Date.parse(st.scheduledFor);
  if (!Number.isFinite(target)) return { has_valid_future_timer: false, seconds_until_next_wakeup: 0, reason: "Invalid scheduledFor" };
  const diff = target - Date.now();
  const graceMs = C.busyPollMin * 60000;
  if (diff <= -graceMs) return { has_valid_future_timer: false, seconds_until_next_wakeup: Math.round(diff / 1000), reason: `Previous timer overdue by ${Math.round(Math.abs(diff) / 60000)} min(s)` };
  return { has_valid_future_timer: true, seconds_until_next_wakeup: Math.round(diff / 1000), reason: "Valid timer active" };
}

async function scheduleWake(env, origin, mins, st, C) {
  if (!env.QSTASH_TOKEN || !origin) return { ok: false, error: "QSTASH_TOKEN or origin missing" };
  const secs = Math.max(60, Math.round(mins * 60));
  const target = Date.now() + secs * 1000;
  if (st && st.messageId && st.scheduledFor && Date.parse(st.scheduledFor) > Date.now()) {
    await cancelQStashMessage(env, st.messageId, C);
  }
  const secret = wakeSecret(env);
  try {
    const resp = await fetch(`https://qstash.upstash.io/v2/publish/${origin}/wake`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.QSTASH_TOKEN.trim()}`,
        "Content-Type": "application/json",
        "Upstash-Delay": `${secs}s`,
        "Upstash-Retries": "0",
        ...(secret ? { "Upstash-Forward-X-Pravaah-Secret": secret } : {})
      },
      body: JSON.stringify({ source: "qstash", text: `Scheduled wakeup after ${mins} minutes.` }),
      signal: AbortSignal.timeout(C.qstashTimeoutSec * 1000)
    });
    const rawText = await resp.text();
    const data = safeJson(rawText, {});
    if (!resp.ok || !data.messageId) {
      return { ok: false, error: `QStash HTTP ${resp.status}: ${rawText.slice(0, 140)}` };
    }
    return {
      ok: true,
      timer: { messageId: data.messageId, scheduledFor: new Date(target).toISOString(), delayMinutes: mins }
    };
  } catch (e) {
    console.error("[PRAVAAH] QStash publish failed:", e);
    return { ok: false, error: `QStash error: ${String(e).slice(0, 140)}` };
  }
}

async function cancelQStashMessage(env, messageId, C) {
  try {
    await fetch(`https://qstash.upstash.io/v2/messages/${encodeURIComponent(messageId)}`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${env.QSTASH_TOKEN.trim()}` },
      signal: AbortSignal.timeout(C.qstashTimeoutSec * 1000)
    });
  } catch {}
}

async function requestSoonWake(env, origin, mins) {
  const C = cfg(env);
  if (!env.QSTASH_TOKEN) return false;
  let scheduled = false;
  try {
    await mutateJson(env, K.wakeup, normWakeup, async (w) => {
      if (w.paused && !(mins <= C.callbackWakeMin)) return SKIP;
      if (isLockHeld(w, C)) {
        scheduled = true;
        return SKIP;
      }
      const a = timerAudit(w, C);
      if (a.has_valid_future_timer && !w.paused && a.seconds_until_next_wakeup <= mins * 60 + C.wakeCooldownSec) {
        scheduled = true;
        return SKIP;
      }
      if (w.paused) return SKIP;
      const s = await scheduleWake(env, origin, mins, w, C);
      if (!s.ok) {
        w.timer_error = s.error;
        return;
      }
      Object.assign(w, s.timer);
      delete w.timer_error;
      scheduled = true;
    }, { verify: false });
  } catch (e) {
    console.error("[PRAVAAH] requestSoonWake failed:", e);
  }
  return scheduled;
}

async function watchdog(env, origin, st, C) {
  if (!env.QSTASH_TOKEN || st.paused || isLockHeld(st, C)) return false;
  if (timerAudit(st, C).has_valid_future_timer) return false;
  if (st.watchdog_at && Date.now() - Date.parse(st.watchdog_at) < C.watchdogCooldownMin * 60000) return false;
  let did = false;
  try {
    await mutateJson(env, K.wakeup, normWakeup, async (w) => {
      if (w.paused || isLockHeld(w, C) || timerAudit(w, C).has_valid_future_timer) return SKIP;
      w.watchdog_at = nowIso();
      const s = await scheduleWake(env, origin, C.callbackWakeMin, w, C);
      if (s.ok) {
        Object.assign(w, s.timer);
        delete w.timer_error;
        did = true;
      } else {
        w.timer_error = s.error;
      }
    }, { verify: false });
  } catch (e) {
    console.error("[PRAVAAH] watchdog failed:", e);
  }
  return did;
}

/* ============================================================================
   LOCK
============================================================================ */

function isLockHeld(st, C, maxAgeSec = C.lockTtlSec) {
  return Boolean(st && st.brain_busy_at && Date.now() - Date.parse(st.brain_busy_at) < maxAgeSec * 1000);
}

async function acquireLock(env, owner, name, opts, C) {
  const st = normWakeup(safeJson(await env.PRAVAAH_KV.get(K.wakeup), null));
  const t = Date.now();
  const maxAge = opts.user ? 15 : C.lockTtlSec;
  if (isLockHeld(st, C, maxAge) && st.brain_owner !== owner) return { ok: false, reason: "busy", name: st.brain_task_name || "brain cycle" };
  if (!opts.user && st.last_cycle_at && t - Date.parse(st.last_cycle_at) < C.wakeCooldownSec * 1000) {
    return { ok: false, reason: "cooldown", name: "recent cycle" };
  }
  if (opts.user) {
    delete st.paused;
    delete st.pausedAt;
  }
  const iso = new Date(t).toISOString();
  st.brain_busy_at = iso;
  st.brain_owner = owner;
  st.brain_task_name = String(name || "cycle").slice(0, 120);
  st.last_cycle_at = iso;
  if (opts.messageId) st.last_message_id = opts.messageId;
  await env.PRAVAAH_KV.put(K.wakeup, JSON.stringify(st));
  const check = normWakeup(safeJson(await env.PRAVAAH_KV.get(K.wakeup), null));
  if (check.brain_owner !== owner) return { ok: false, reason: "busy", name: check.brain_task_name || "brain cycle" };
  return { ok: true, state: st };
}

function getActiveExecutionInfo(pending, gh, wk, C) {
  if (gh && gh.active_runs && gh.active_runs.length) {
    const f = gh.active_runs[0];
    return { busy: true, source: "github_actions", name: f.human_activity || `${f.repo}:${f.workflow_file}`, started_at: f.started_at_utc || "" };
  }
  if (isLockHeld(wk, C, 15)) return { busy: true, source: "worker_brain", name: wk.brain_task_name || "Brain cycle", started_at: wk.brain_busy_at };
  if (pending && pending.awaiting) return { busy: true, source: "awaiting_workflow", name: String(pending.awaiting.label || pending.awaiting.text || "").slice(0, 100), started_at: pending.awaiting.at };
  return { busy: false, source: "", name: "", started_at: "" };
}

/* ============================================================================
   GEMINI (Immediately skips 404 models instead of burning attempts across keys)
============================================================================ */

function getAllGeminiKeys(env) {
  const keys = [];
  if (env.GEMINI_API_KEYS) {
    const raw = String(env.GEMINI_API_KEYS).trim();
    if (raw.startsWith("[")) {
      try { const a = JSON.parse(raw); if (Array.isArray(a)) keys.push(...a.map((k) => String(k).trim())); } catch {}
    } else keys.push(...raw.split(/[\s,;]+/).map((k) => k.trim()));
  }
  if (env.GEMINI_API_KEY) keys.push(String(env.GEMINI_API_KEY).trim());
  return [...new Set(keys.filter(Boolean))];
}

async function callGemini(env, promptText, C) {
  const keys = getAllGeminiKeys(env);
  if (!keys.length) throw new Error("No GEMINI_API_KEY or GEMINI_API_KEYS configured");
  const configured = env.GEMINI_MODELS
    ? String(env.GEMINI_MODELS).split(/[\s,;]+/).filter(Boolean)
    : [];
  const models = [...new Set([...configured, ...DEFAULT_GEMINI_MODELS])];
  let lastErr = "unknown";
  let attempts = 0;

  for (const model of models) {
    for (const key of keys) {
      if (attempts++ >= C.maxGeminiAttempts) throw new Error(`All Gemini attempts failed. Last: ${lastErr}`);
      try {
        const resp = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent?key=${encodeURIComponent(key)}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            contents: [{ role: "user", parts: [{ text: promptText }] }],
            generationConfig: { responseMimeType: "application/json", temperature: 0.2 }
          }),
          signal: AbortSignal.timeout(C.geminiTimeoutSec * 1000)
        });
        const body = await resp.text();
        if (resp.ok) {
          const j = safeJson(body, null);
          const t = j && j.candidates && j.candidates[0] && j.candidates[0].content && j.candidates[0].content.parts && j.candidates[0].content.parts[0] && j.candidates[0].content.parts[0].text;
          if (t) return t;
          lastErr = `${model}: empty candidate`;
        } else {
          lastErr = `${model}: ${resp.status} ${body.slice(0, 120)}`;
          if (resp.status === 404) break;
        }
      } catch (e) {
        lastErr = `${model}: ${String(e).slice(0, 100)}`;
      }
    }
  }
  throw new Error(`All Gemini keys/models failed. Last: ${lastErr}`);
}

function extractJson(text) {
  if (!text) return null;
  const t = String(text).trim().replace(/^```(?:json)?/i, "").replace(/```$/i, "").trim();
  const direct = safeJson(t, undefined);
  if (direct && typeof direct === "object" && !Array.isArray(direct)) return direct;
  const a = t.indexOf("{"), b = t.lastIndexOf("}");
  if (a >= 0 && b > a) {
    const sub = safeJson(t.slice(a, b + 1), undefined);
    if (sub && typeof sub === "object") return sub;
  }
  return null;
}

/* ============================================================================
   STATE HELPERS & CENTRAL CONFIG
============================================================================ */

function cfg(env) {
  const n = (v, d) => {
    const x = Number(v);
    return v !== undefined && v !== "" && Number.isFinite(x) && x >= 0 ? x : d;
  };
  return {
    idleMin: Math.max(1, n(env.IDLE_WAKE_MIN, 30)),
    minIdleMin: Math.max(1, n(env.MIN_IDLE_WAKE_MIN, 10)),
    busyPollMin: Math.max(1, n(env.BUSY_POLL_MIN, 5)),
    maxWakeMin: Math.max(5, n(env.MAX_WAKE_MIN, 180)),
    callbackWakeMin: Math.max(1, n(env.CALLBACK_WAKE_MIN, 1)),
    publishGapMin: n(env.PUBLISH_MIN_GAP_MIN, 120),
    maxPublishPerDay: n(env.MAX_PUBLISH_PER_DAY, 6),
    renderGapMin: n(env.RENDER_MIN_GAP_MIN, 15),
    maxRendersPerDay: n(env.MAX_RENDERS_PER_DAY, 12),
    insightGapMin: n(env.INSIGHT_MIN_GAP_MIN, 360),
    maxInsightsPerDay: n(env.MAX_INSIGHTS_PER_DAY, 4),
    trendGapMin: n(env.TREND_MIN_GAP_MIN, 180),
    maxTrendsPerDay: n(env.MAX_TRENDS_PER_DAY, 6),
    maxReadyStock: n(env.MAX_READY_STOCK, 8),
    lockTtlSec: Math.max(20, n(env.LOCK_TTL_SEC, 45)),
    inflightTtlSec: Math.max(60, n(env.INFLIGHT_TTL_SEC, 360)),
    staleLockMin: Math.max(5, n(env.STALE_LOCK_MIN, 18)),
    wakeCooldownSec: Math.max(5, n(env.WAKE_COOLDOWN_SEC, 45)),
    dedupWindowSec: Math.max(5, n(env.DEDUP_WINDOW_SEC, 30)),
    ghCacheSec: Math.max(5, n(env.GH_CACHE_SEC, 20)),
    watchdogCooldownMin: Math.max(1, n(env.WATCHDOG_COOLDOWN_MIN, 15)),
    awaitingTimeoutMin: Math.max(1, n(env.AWAITING_TIMEOUT_MIN, 5)),
    geminiTimeoutSec: Math.max(5, n(env.GEMINI_TIMEOUT_SEC, 12)),
    githubTimeoutSec: Math.max(5, n(env.GITHUB_TIMEOUT_SEC, 12)),
    qstashTimeoutSec: Math.max(3, n(env.QSTASH_TIMEOUT_SEC, 8)),
    webhookTimeoutSec: Math.max(3, n(env.WEBHOOK_TIMEOUT_SEC, 8)),
    maxGeminiAttempts: Math.max(1, n(env.MAX_GEMINI_ATTEMPTS, 6)),
    adoptDrive: String(env.ADOPT_DRIVE_FILES || "") === "1"
  };
}

function nowIso() { return new Date().toISOString(); }
function istString(d = new Date()) { return d.toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" }); }
function safeJson(str, fallback) { try { return JSON.parse(str); } catch { return fallback; } }
function normArr(x) { return Array.isArray(x) ? x : []; }
function isObj(x) { return x && typeof x === "object" && !Array.isArray(x); }

function normWakeup(x) { return isObj(x) ? x : {}; }
function normTrends(x) {
  const t = isObj(x) ? x : {};
  for (const k of ["reports", "prompt_queues", "store_room", "insights"]) if (!isObj(t[k])) t[k] = {};
  return t;
}
function normPending(x) {
  const p = isObj(x) ? x : {};
  return { queue: Array.isArray(p.queue) ? p.queue : [], awaiting: isObj(p.awaiting) ? p.awaiting : null };
}
function normInbox(x) { const i = isObj(x) ? x : {}; return { events: Array.isArray(i.events) ? i.events : [] }; }
function normLedger(x) {
  const l = isObj(x) ? x : {};
  const out = {
    events: Array.isArray(l.events) ? l.events : [],
    uploadedIds: isObj(l.uploadedIds) ? l.uploadedIds : {},
    failCounts: isObj(l.failCounts) ? l.failCounts : {},
    signatures: isObj(l.signatures) ? l.signatures : {},
    inflight: isObj(l.inflight) ? { pair1: l.inflight.pair1 || null, pair2: l.inflight.pair2 || null } : { pair1: null, pair2: null },
    rejections: Array.isArray(l.rejections) ? l.rejections : []
  };
  const cut = Date.now() - 72 * 3600 * 1000;
  out.events = out.events.filter((e) => e && Date.parse(e.t) > cut).slice(-200);
  const trimObj = (o, max) => { const ks = Object.keys(o); if (ks.length > max) for (const k of ks.slice(0, ks.length - max)) delete o[k]; };
  trimObj(out.uploadedIds, 400); trimObj(out.signatures, 300); trimObj(out.failCounts, 200);
  return out;
}

async function loadAll(env, keys) {
  const vals = await Promise.all(keys.map((k) => env.PRAVAAH_KV.get(k)));
  const o = {};
  keys.forEach((k, i) => { o[k] = vals[i] !== null && vals[i] !== undefined ? vals[i] : DEFAULTS[k] !== undefined ? DEFAULTS[k] : null; });
  return o;
}

async function mutateJson(env, key, norm, fn, opts = {}) {
  const tries = opts.verify === false ? 1 : 2;
  let cur;
  for (let i = 0; i < tries; i++) {
    cur = norm(safeJson(await env.PRAVAAH_KV.get(key), null));
    const out = await fn(cur);
    if (out === SKIP) return cur;
    const next = out === undefined ? cur : out;
    const s = JSON.stringify(next);
    await env.PRAVAAH_KV.put(key, s);
    return next;
  }
  return cur;
}

function mutateLedger(env, fn) { return mutateJson(env, K.ledger, normLedger, fn); }

async function appendChat(env, entries) {
  await mutateJson(env, K.chat, normArr, (log) => {
    const all = [...log, ...entries];
    const dk = all.filter((m) => m.role === "DK").slice(-25);
    const pv = all.filter((m) => m.role === "PRAVAAH").slice(-25);
    return [...dk, ...pv].sort((a, b) => String(a.ts).localeCompare(String(b.ts)));
  });
}

function reconcileLocks(T, gh, nowMs, C) {
  let changed = false;
  const staleMs = C.staleLockMin * 60000;
  const idle = (pair) => { const s = pair === "pair2" ? gh.pair2 : gh.pair1; return s.status_known && !s.is_busy; };
  for (const pair of Object.keys(T.prompt_queues)) {
    if (!Array.isArray(T.prompt_queues[pair]) || !idle(pair)) continue;
    T.prompt_queues[pair] = T.prompt_queues[pair].map((p) => {
      if (p && p.status === "rendering" && (!p.dispatched_at || nowMs - Date.parse(p.dispatched_at) > staleMs)) {
        changed = true;
        const retries = Number(p.render_retries || 0) + 1;
        return { ...p, status: retries >= 3 ? "failed" : "queued", render_retries: retries, last_error: `Auto-unlocked stale rendering lock (>${C.staleLockMin}m)` };
      }
      return p;
    });
  }
  for (const pair of Object.keys(T.store_room)) {
    if (!Array.isArray(T.store_room[pair]) || !idle(pair)) continue;
    T.store_room[pair] = T.store_room[pair].map((v) => {
      if (v && v.status === "publishing" && (!v.publishing_dispatched_at || nowMs - Date.parse(v.publishing_dispatched_at) > staleMs)) {
        changed = true;
        return { ...v, status: "publish_unconfirmed", last_publish_error: `No callback after run finished (>${C.staleLockMin}m). Check the channels manually before retrying.` };
      }
      return v;
    });
  }
  return changed;
}

async function pushOutboundMessageToDk(env, text, C, meta = {}) {
  const url = (env.NOTIFY_WEBHOOK_URL || env.WHATSAPP_WEBHOOK_URL || "").trim();
  if (!url || !text) return;
  const secret = wakeSecret(env);
  try {
    await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...(secret ? { "X-Pravaah-Secret": secret } : {}) },
      body: JSON.stringify({ role: "PRAVAAH", to: "DK", text, ts: nowIso(), meta }),
      signal: AbortSignal.timeout(C.webhookTimeoutSec * 1000)
    });
  } catch (err) {
    console.error("[PRAVAAH] outbound push failed:", err);
  }
}

/* ============================================================================
   TASK CLASSIFIER + BOUNCY ARG REPAIR
============================================================================ */

function classifyDkTask(text) {
  const clean = String(text || "").trim();
  const lower = clean.toLowerCase();
  const isBouncy = /\b(bouncy|balls|pair\s*2|pair2|2nd\s*(channel|video|repo)|second\s*(channel|video|repo)|sheet|harmonic)\b/i.test(lower);
  const targetPair = isBouncy ? "pair2" : "pair1";

  if (/^(hi|hii+|hello|hey|yo|sup|ok|okay|thanks|thank you|cool|nice|bro)[!.? ]*$/i.test(clean)) {
    return { isTask: false, targetPair, suggestedWorkflow: null, label: clean };
  }
  if (/\b(insight|insights|analytics|metrics|views|retention|stats|performance)\b/i.test(lower)) {
    return { isTask: true, targetPair: "pair1", suggestedWorkflow: "insight-analyzer.yml", label: "pull and analyze full-channel insights across all pairs" };
  }
  if (/\b(publish|upload|post)\b/i.test(lower)) {
    return { isTask: true, targetPair, suggestedWorkflow: isBouncy ? "bouncy-uploader.yml" : "video-uploader.yml", label: isBouncy ? "publish the next Bouncy video" : "publish the next reel" };
  }
  if (/\b(render|(make|create|generate)\s+(a\s+|new\s+|another\s+)?(reel|video|vid|loop|short)|bouncy|balls)\b/i.test(lower)) {
    return { isTask: true, targetPair, suggestedWorkflow: isBouncy ? "bouncy-creator.yml" : "content-creator.yml", label: isBouncy ? "render a new Bouncy video" : "render a new reel" };
  }
  if (/\b(trend|trends|prompt|prompts|ideas)\b/i.test(lower)) {
    return { isTask: true, targetPair: "pair1", suggestedWorkflow: "trend-analyzer.yml", label: "generate fresh prompts" };
  }
  return { isTask: true, targetPair, suggestedWorkflow: null, label: clean.slice(0, 80) };
}

function isExplicitCancelCommand(text) {
  const clean = String(text || "").trim();
  if (!clean) return false;
  if (/\b(don't|dont|do not|never|not|why|did|was|is it|should|would|could)\b/i.test(clean)) return false;
  return /^(please\s+)?(cancel|abort)(\s+(it|all|everything|now|this|that|action|actions|workflow|workflows|run|runs|task|tasks|reel|render|upload|publish|insights))?[.!? ]*$/i.test(clean);
}

function repairBouncyValueFlags(cliArgs) {
  const tokens = String(cliArgs || "").split(/\s+/).filter(Boolean);
  const out = [];
  for (let i = 0; i < tokens.length; i++) {
    const eq = tokens[i].indexOf("=");
    const flag = eq === -1 ? tokens[i] : tokens[i].slice(0, eq);
    if (!Object.hasOwn(BOUNCY_VALUE_FLAGS, flag)) { out.push(tokens[i]); continue; }
    const spec = BOUNCY_VALUE_FLAGS[flag];
    let value = eq === -1 ? "" : tokens[i].slice(eq + 1);
    if (eq === -1 && i + 1 < tokens.length && !tokens[i + 1].startsWith("--")) value = tokens[++i];
    value = value.replace(/^["']+|["']+$/g, "");
    if (!spec.valid.test(value)) value = spec.off && /^(false|off|no|none)$/i.test(value) ? spec.off : spec.fallback;
    out.push(flag, value);
  }
  return out.join(" ");
}

function enforceBouncyVideoSpec(cliArgs) {
  let args = String((Array.isArray(cliArgs) ? cliArgs.join(" ") : cliArgs) || "").trim();
  args = args.replace(/--(?:out|workers)(?![\w-])(?:=\S+|\s+(?!--)\S+)?/g, "").replace(/--preview\b/g, "");
  args = repairBouncyValueFlags(args);
  if (!/--size\b/.test(args)) args += " --size 720x1280";
  if (!/--fps\b/.test(args)) args += " --fps 60";
  if (!/--crf\b/.test(args)) args += " --crf 18";
  return args.replace(/\s+/g, " ").trim();
}

/* ============================================================================
   HTTP HELPERS
============================================================================ */

function corsHeaders() {
  return {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Authorization, X-Pravaah-Secret, X-Request-Id"
  };
}

function jsonResponse(obj, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store", ...corsHeaders() }
  });
}