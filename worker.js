const DEFAULT_PAIR1_REPO = "Dkachangal/pravaah";
const DEFAULT_PAIR2_REPO = "Dkachangal/bouncyVideosforPravaah";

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

/* bouncyScript.py flags that REQUIRE a value. A bare flag or junk value gets the fallback.
   "off" is used when the value is false/off/no/none.
   Keep this list in sync with the repair step in bouncy-creator.yml. */
const NUMBER_VALUE = /^[+-]?(\d+(\.\d*)?|\.\d+)$/;
const BOUNCY_VALUE_FLAGS = {
  "--floor-glow": { fallback: "0.8", off: "0", valid: NUMBER_VALUE },
  "--shadow": { fallback: "0.5", off: "0", valid: NUMBER_VALUE },
  "--size": { fallback: "720x1280", valid: /^\d+x\d+$/i },
  "--fps": { fallback: "60", valid: /^\d+$/ },
  "--crf": { fallback: "18", valid: /^\d+$/ }
};

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const origin = (env.WORKER_URL || url.origin).replace(/\/+$/, "");

    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: corsHeaders() });
    }

    try {
      console.log("[PRAVAAH] Incoming request:", JSON.stringify({ method: request.method, path: url.pathname }));

      const constitution = await getOrInit(env.PRAVAAH_KV, "Constitution.txt", DEFAULT_CONSTITUTION);
      const calendar = await getOrInit(env.PRAVAAH_KV, "Calendar.txt", DEFAULT_CALENDAR);
      const consciousness = await getOrInit(env.PRAVAAH_KV, "consciousness.txt", DEFAULT_CONSCIOUSNESS);
      const bouncyConsciousness = await getOrInit(
        env.PRAVAAH_KV,
        "bouncy_consciousness.txt",
        DEFAULT_BOUNCY_CONSCIOUSNESS
      );
      const bouncyHistoryRaw = await getOrInit(env.PRAVAAH_KV, "bouncy_history.json", "[]");
      const chatLogRaw = await getOrInit(env.PRAVAAH_KV, "whatsapp_log.json", "[]");
      const wakeupStateRaw = await getOrInit(env.PRAVAAH_KV, "wakeup_state.json", "{}");
      const pendingTaskRaw = await getOrInit(env.PRAVAAH_KV, "pending_user_task.json", "{}");
      const trendsStateRaw = await getOrInit(
        env.PRAVAAH_KV,
        "trends_state.json",
        "{\"reports\":{},\"prompt_queues\":{},\"store_room\":{},\"insights\":{}}"
      );

      // 1. Live GitHub Actions Status across BOTH repos (using GITHUB_TOKEN & GITHUB_TOKEN_BALLS)
      if (request.method === "GET" && url.pathname === "/actions-status") {
        const ghStatus = await checkGitHubActionsStatus(env);
        return jsonResponse({ ok: true, now_utc: new Date().toISOString(), github_actions: ghStatus });
      }

      // 1b. Dedicated Full Insights Endpoint (GET /insights or GET /insights?pair=pair1|pair2)
      if (request.method === "GET" && url.pathname === "/insights") {
        const requestedPair = (url.searchParams.get("pair") || "").trim().toLowerCase();
        const trendsState = safeJsonParse(trendsStateRaw, { insights: {} });
        if (requestedPair) {
          const fullRaw = await env.PRAVAAH_KV.get(`insights_full_${requestedPair}.json`);
          return jsonResponse({
            ok: true,
            pair: requestedPair,
            summary_insight: (trendsState.insights || {})[requestedPair] || null,
            full_telemetry: fullRaw ? safeJsonParse(fullRaw, null) : null
          });
        }
        const [fullP1Raw, fullP2Raw] = await Promise.all([
          env.PRAVAAH_KV.get("insights_full_pair1.json"),
          env.PRAVAAH_KV.get("insights_full_pair2.json")
        ]);
        return jsonResponse({
          ok: true,
          summary_insights: trendsState.insights || {},
          full_telemetry: {
            pair1: fullP1Raw ? safeJsonParse(fullP1Raw, null) : null,
            pair2: fullP2Raw ? safeJsonParse(fullP2Raw, null) : null
          }
        });
      }

      // 2. Cancel Everything across BOTH repos
      if (request.method === "POST" && url.pathname === "/cancel") {
        return await executeCancelAll({
          env,
          ctx,
          incomingText: "Cancel",
          chatLogRaw,
          wakeupStateRaw,
          pendingTaskRaw,
          trendsStateRaw,
          bouncyHistoryRaw,
          calendar
        });
      }

      // 3. Full App State Endpoint (self-revokes if timer missing/overdue or pending task active, without overlapping running cycles)
      if (request.method === "GET" && url.pathname === "/state") {
        const trendsState = safeJsonParse(trendsStateRaw, { reports: {}, prompt_queues: {}, store_room: {}, insights: {} });
        const bouncyHistory = safeJsonParse(bouncyHistoryRaw, []);
        const pendingTask = safeJsonParse(pendingTaskRaw, {});
        const wakeupState = safeJsonParse(wakeupStateRaw, {});
        const ghStatus = await checkGitHubActionsStatus(env);

        if (!ghStatus.pair1.is_busy) {
          reconcilePipelineLocks(trendsState, Date.now());
        }
        if (!ghStatus.pair2.is_busy) {
          reconcileBouncyLocks(bouncyHistory, Date.now());
        }

        const timerAudit = inspectTimerState(wakeupState);
        const isPaused = Boolean(wakeupState?.paused);
        const nowMs = Date.now();
        const lockRecent =
          (pendingTask?.worker_processing_at &&
            nowMs - Date.parse(pendingTask.worker_processing_at) < 90 * 1000) ||
          (wakeupState?.brain_busy_at &&
            nowMs - Date.parse(wakeupState.brain_busy_at) < 90 * 1000);

        const activeRequest = getActiveExecutionInfo(pendingTask, ghStatus, wakeupState);
        const targetBusyWhilePending =
          pendingTask?.active &&
          ((pendingTask.target_pair === "pair2" && ghStatus.pair2.is_busy) ||
            (pendingTask.target_pair !== "pair2" && ghStatus.pair1.is_busy));

        if (!lockRecent && !targetBusyWhilePending && (pendingTask?.active || (!isPaused && !timerAudit.has_valid_future_timer))) {
          const cycleLabel = pendingTask?.active
            ? pendingTask.label || pendingTask.text || "Queued DK request"
            : "Scheduled self-revive check";
          await acquireBrainLock(env, wakeupState, pendingTask, cycleLabel);

          ctx.waitUntil(
            runBrainCycle({
              env,
              ctx,
              origin,
              source: pendingTask?.active ? "state_pending_override" : "state_timer_self_revive",
              incomingText:
                pendingTask?.text ||
                `Self-revive check: ${timerAudit.reason}. Inspect all files across both repos, handle any due tasks, and set a valid next timer.`,
              constitution,
              calendar,
              consciousness,
              bouncyConsciousness,
              bouncyHistoryRaw: JSON.stringify(bouncyHistory),
              chatLogRaw,
              wakeupStateRaw: JSON.stringify(wakeupState),
              pendingTaskRaw: JSON.stringify(pendingTask),
              trendsStateRaw
            })
          );
        }

        return jsonResponse({
          ok: true,
          now_utc: new Date().toISOString(),
          repos: {
            pair1: {
              repo: getPair1Repo(env),
              token_configured: Boolean((env.GITHUB_TOKEN || "").trim()),
              token_var: "GITHUB_TOKEN"
            },
            pair2: {
              repo: getPair2Repo(env),
              token_configured: Boolean((env.GITHUB_TOKEN_BALLS || env.GITHUB_TOKEN || "").trim()),
              token_var: env.GITHUB_TOKEN_BALLS ? "GITHUB_TOKEN_BALLS" : "GITHUB_TOKEN (fallback)"
            }
          },
          constitution,
          calendar,
          consciousness,
          bouncy_consciousness: bouncyConsciousness,
          bouncy_history: bouncyHistory,
          wakeup_state: wakeupState,
          timer_audit: timerAudit,
          pending_user_task: pendingTask,
          active_request: activeRequest,
          github_actions: ghStatus,
          store_room: trendsState.store_room || {},
          prompt_queues: trendsState.prompt_queues || {},
          latest_trend_reports: trendsState.reports || {},
          latest_insights: trendsState.insights || {},
          recent_chat: safeJsonParse(chatLogRaw, [])
        });
      }

      // 4. Unified GitHub Actions Callback Endpoint (handles callbacks from BOTH repos asynchronously)
      if (request.method === "POST" && url.pathname === "/callback") {
        const expectedSecret = (env.PRAVAAH_CALLBACK_SECRET || env.WORKER_SECRET || "").trim();
        const gotHeaderSecret = (request.headers.get("X-Pravaah-Secret") || "").trim();
        const gotBearer = (request.headers.get("Authorization") || "").replace(/^Bearer\s+/i, "").trim();

        if (expectedSecret && gotHeaderSecret !== expectedSecret && gotBearer !== expectedSecret) {
          const reason =
            !gotHeaderSecret && !gotBearer
              ? "Missing X-Pravaah-Secret or Authorization header"
              : "Provided secret did not match Worker PRAVAAH_CALLBACK_SECRET";
          console.error("[PRAVAAH] Unauthorized /callback:", reason);
          return jsonResponse({ ok: false, error: "Unauthorized callback", detail: reason }, 401);
        }

        const payload = await request.json().catch(() => ({}));
        const isPair2Callback =
          payload.pair === "pair2" ||
          payload.channel_pair === "pair2" ||
          String(payload.source || "").startsWith("bouncy-") ||
          String(payload.hand || "").startsWith("bouncy_");

        if (isPair2Callback) {
          const bouncyHistory = safeJsonParse(bouncyHistoryRaw, []);
          const src = payload.source || payload.hand || "bouncy_hand";
          const vid = payload.video_id || payload.data?.video_id || "";
          const stockCount =
            payload.stockpile_count ??
            bouncyHistory.filter((v) => v && v.status === "ready_in_drive").length;

          let cbSummary = `Repo 2 (${getPair2Repo(env)}) '${src}' reported status '${payload.status || "done"}' for ${vid}. Current Bouncy Drive stockpile: ${stockCount}.`;
          if (payload.yt_video_id || payload.ig_media_id) {
            cbSummary += ` YouTube ID: ${payload.yt_video_id || "none"} | Instagram ID: ${payload.ig_media_id || "none"}.`;
          }
          if (payload.yt_error || payload.ig_error || payload.error) {
            cbSummary += ` Errors: YT=${payload.yt_error || "none"}, IG=${payload.ig_error || "none"}, General=${payload.error || "none"}.`;
          }

          ctx.waitUntil(
            runBrainCycle({
              env,
              ctx,
              origin,
              source: `hand:${src}`,
              incomingText: `${cbSummary} Inform DK proactively about what happened on Pair 2, check both repos' stockpiles & schedules, decide next step, and set next_wakeup_minutes.`,
              constitution,
              calendar,
              consciousness,
              bouncyConsciousness,
              bouncyHistoryRaw: JSON.stringify(bouncyHistory),
              chatLogRaw,
              wakeupStateRaw,
              pendingTaskRaw,
              trendsStateRaw
            })
          );
          return jsonResponse({ ok: true, accepted: true, source: `hand:${src}` }, 202);
        }

        // Repo 1 (Dkachangal/pravaah) callback handling
        const hand = payload.hand || "unknown_hand";
        const pair = payload.channel_pair || "pair1";
        const data = payload.data || {};

        const trendsState = safeJsonParse(trendsStateRaw, { reports: {}, prompt_queues: {}, store_room: {}, insights: {} });
        trendsState.reports = trendsState.reports || {};
        trendsState.prompt_queues = trendsState.prompt_queues || {};
        trendsState.store_room = trendsState.store_room || {};
        trendsState.insights = trendsState.insights || {};

        let callbackSummary = `Repo 1 (${getPair1Repo(env)}) hand '${hand}' completed for ${pair}.`;

        if (hand === "trend_analyzer") {
          trendsState.reports[pair] = {
            niche: payload.niche || data.niche || "",
            generated_at_utc: data.generated_at_utc || new Date().toISOString(),
            trend_summary: data.trend_summary || "",
            winning_patterns: data.winning_patterns || {},
            signal_counts: data.signal_counts || {}
          };
          const existingQueue = Array.isArray(trendsState.prompt_queues[pair]) ? trendsState.prompt_queues[pair] : [];
          const existingIds = new Set(existingQueue.map((x) => x && x.prompt_id).filter(Boolean));
          const newPrompts = Array.isArray(data.content_prompts)
            ? data.content_prompts
                .filter((p) => p && p.prompt_id && !existingIds.has(p.prompt_id))
                .map((p) => ({ ...p, status: "queued", created_at: new Date().toISOString() }))
            : [];
          trendsState.prompt_queues[pair] = [...existingQueue, ...newPrompts].slice(-35);
          await env.PRAVAAH_KV.put("trends_state.json", JSON.stringify(trendsState));
          callbackSummary = `Repo 1 'trend_analyzer' completed for ${pair}: ${newPrompts.length} new prompts queued. Summary: ${data.trend_summary || ""}`;
        } else if (hand === "content_creator") {
          const pid = payload.prompt_id || data.prompt_id || "";
          const qList = Array.isArray(trendsState.prompt_queues[pair]) ? trendsState.prompt_queues[pair] : [];
          trendsState.prompt_queues[pair] = qList.map((p) =>
            p && p.prompt_id === pid
              ? {
                  ...p,
                  status: "rendered",
                  rendered_at: new Date().toISOString(),
                  drive_file_id: data.drive_file_id || "",
                  drive_link: data.drive_link || ""
                }
              : p
          );

          const roomList = Array.isArray(trendsState.store_room[pair]) ? trendsState.store_room[pair] : [];
          if (data.drive_file_id) {
            const alreadyExists = roomList.some((v) => v && v.drive_file_id === data.drive_file_id);
            if (!alreadyExists) {
              roomList.push({
                ...data,
                status: "ready_in_drive",
                stored_at: new Date().toISOString()
              });
            }
            trendsState.store_room[pair] = roomList.slice(-30);
          }

          if (Array.isArray(data.drive_live_files)) {
            reconcileDriveStoreRoom(trendsState, pair, data.drive_live_files);
          }

          await env.PRAVAAH_KV.put("trends_state.json", JSON.stringify(trendsState));
          const readyCount = (trendsState.store_room[pair] || []).filter((v) => v.status === "ready_in_drive").length;
          callbackSummary = `Repo 1 'content_creator' saved '${data.concept_title || pid}' to Google Drive (${data.drive_link || "uploaded"}). Verified Drive Store Room for ${pair} now has ${readyCount} ready videos.`;
        } else if (hand === "content_creator_failed") {
          const pid = payload.prompt_id || data.prompt_id || "";
          const qList = Array.isArray(trendsState.prompt_queues[pair]) ? trendsState.prompt_queues[pair] : [];
          trendsState.prompt_queues[pair] = qList.map((p) => {
            if (p && p.prompt_id === pid) {
              const retries = Number(p.render_retries || 0) + 1;
              return {
                ...p,
                status: retries >= 3 ? "failed" : "queued",
                render_retries: retries,
                last_error: data.error || "Render failed"
              };
            }
            return p;
          });
          await env.PRAVAAH_KV.put("trends_state.json", JSON.stringify(trendsState));
          callbackSummary = `Repo 1 'content_creator_failed' for '${pid}' on ${pair}: ${data.error || "unknown error"}.`;
        } else if (hand === "publisher") {
          const vid = payload.video_id || data.video_id || "";
          const pid = payload.prompt_id || data.prompt_id || "";
          const did = data.drive_file_id || "";
          const roomList = Array.isArray(trendsState.store_room[pair]) ? trendsState.store_room[pair] : [];
          let matchedTitle = data.title || vid || pid;

          trendsState.store_room[pair] = roomList.map((v) => {
            const isMatch =
              (vid && v.video_id === vid) ||
              (did && v.drive_file_id === did) ||
              (pid && v.prompt_id === pid && v.status === "publishing");
            if (v && isMatch) {
              matchedTitle = data.title || v.concept_title || matchedTitle;
              return {
                ...v,
                status: data.status || "published",
                published_at: data.published_at || new Date().toISOString(),
                published_title: data.title || v.concept_title || "",
                drive_deleted: Boolean(data.drive_deleted),
                platforms: data.platforms || {}
              };
            }
            return v;
          });

          if (Array.isArray(data.drive_live_files)) {
            reconcileDriveStoreRoom(trendsState, pair, data.drive_live_files);
          }

          await env.PRAVAAH_KV.put("trends_state.json", JSON.stringify(trendsState));
          const readyCount = (trendsState.store_room[pair] || []).filter((v) => v.status === "ready_in_drive").length;
          const ytUrl = data.platforms?.youtube?.url || "not_posted";
          const igUrl = data.platforms?.instagram?.url || "not_posted";
          const igErr = data.platforms?.instagram?.error || "";
          callbackSummary = `Repo 1 'publisher' completed for '${matchedTitle}' on ${pair} (status: ${data.status || "published"}, drive_deleted: ${Boolean(data.drive_deleted)}). YouTube: ${ytUrl} | Instagram: ${igUrl}${igErr ? ` (IG error: ${igErr})` : ""}. Verified remaining ready videos in Drive for ${pair}: ${readyCount}.`;
        } else if (hand === "publisher_failed") {
          const vid = payload.video_id || data.video_id || "";
          const pid = payload.prompt_id || data.prompt_id || "";
          const did = data.drive_file_id || "";
          const roomList = Array.isArray(trendsState.store_room[pair]) ? trendsState.store_room[pair] : [];

          trendsState.store_room[pair] = roomList.map((v) => {
            const isMatch =
              (vid && v.video_id === vid) ||
              (did && v.drive_file_id === did) ||
              (pid && v.prompt_id === pid && v.status === "publishing");
            if (v && isMatch) {
              const retries = Number(v.publish_retries || 0) + 1;
              return {
                ...v,
                status: retries >= 3 ? "publish_failed" : "ready_in_drive",
                publish_retries: retries,
                last_publish_error: data.error || "Publish failed"
              };
            }
            return v;
          });

          await env.PRAVAAH_KV.put("trends_state.json", JSON.stringify(trendsState));
          callbackSummary = `Repo 1 'publisher_failed' for '${vid || pid}' on ${pair}: ${data.error || "unknown publish error"}.`;
        } else if (hand === "insight_analyzer") {
          const pairsObj = data.pairs && typeof data.pairs === "object" ? data.pairs : {};
          const collectedAt = data.collected_at_utc || new Date().toISOString();

          for (const [pKey, pReport] of Object.entries(pairsObj)) {
            const normKey = String(pKey).trim().toLowerCase();

            // 1. Save complete raw telemetry per pair into dedicated KV key (accessible via GET /insights)
            await env.PRAVAAH_KV.put(
              `insights_full_${normKey}.json`,
              JSON.stringify({
                collected_at_utc: collectedAt,
                lookback_days: data.lookback_days || 28,
                pair: normKey,
                report: pReport
              })
            );

            // 2. Save verified deterministic totals + compact full-channel video/media lists in trends_state.json
            const ytRaw = pReport.youtube || {};
            const igRaw = pReport.instagram || {};
            trendsState.insights[normKey] = {
              collected_at_utc: collectedAt,
              lookback_days: data.lookback_days || 28,
              youtube: {
                status: ytRaw.status || "unknown",
                error: ytRaw.error || null,
                retention_data_available: Boolean(ytRaw.retention_data_available),
                channel: ytRaw.channel || {},
                analytics_window_summary: ytRaw.analytics_window_summary || {},
                analytics_lifetime_summary: ytRaw.analytics_lifetime_summary || {},
                computed_summary: ytRaw.computed_summary || {},
                videos_fetched: ytRaw.videos_fetched || 0,
                videos_compact: (ytRaw.videos || []).map((v) => ({
                  id: v.youtube_video_id,
                  type: v.video_type,
                  title: v.title,
                  published_at: v.published_at,
                  duration_sec: v.duration_sec,
                  views: v.views,
                  likes: v.likes,
                  comments: v.comments,
                  like_rate_pct: v.like_rate_pct,
                  avg_view_percentage: (v.analytics_window || {}).avg_view_percentage ?? null
                })),
                warnings: ytRaw.warnings || []
              },
              instagram: {
                status: igRaw.status || "unknown",
                error: igRaw.error || null,
                account: igRaw.account || {},
                account_window_summary: igRaw.account_window_summary || {},
                computed_summary: igRaw.computed_summary || {},
                media_fetched: igRaw.media_fetched || 0,
                media_compact: (igRaw.media || []).map((m) => ({
                  id: m.instagram_media_id,
                  format: `${m.media_product_type || ""}:${m.media_type || ""}`,
                  timestamp: m.timestamp,
                  caption_preview: String(m.caption || "").slice(0, 80),
                  views: m.views,
                  reach: m.reach,
                  likes: m.likes,
                  comments: m.comments,
                  shares: m.shares,
                  saved: m.saved,
                  avg_watch_time_sec: m.avg_watch_time_sec
                })),
                warnings: igRaw.warnings || []
              },
              strategic_analysis: pReport.strategic_analysis || {}
            };
          }

          await env.PRAVAAH_KV.put("trends_state.json", JSON.stringify(trendsState));
          const analyzedList = Object.keys(pairsObj).join(", ") || pair;
          callbackSummary = `Repo 1 'insight_analyzer' completed full-channel analysis for [${analyzedList}] at ${collectedAt}. Saved full telemetry to KV (insights_full_<pair>.json) and deterministic summaries to TRENDS_STATE.JSON. Report the EXACT verified numbers for BOTH Pair 1 and Pair 2 to DK in reply_whatsapp (never guess or alter any metric), and update updated_consciousness (Pair 1) and updated_bouncy_consciousness (Pair 2) with concrete rules.`;
        } else if (hand === "insight_analyzer_failed") {
          callbackSummary = `Repo 1 'insight_analyzer_failed' for ${pair}: ${data.error || "unknown insights error"}. Report this exact failure truthfully to DK in reply_whatsapp.`;
        }

        ctx.waitUntil(
          runBrainCycle({
            env,
            ctx,
            origin,
            source: `hand:${hand}`,
            incomingText: `${callbackSummary} Inform DK proactively about this event (good or bad), check both repos' stockpiles & schedules, decide next step, and set next_wakeup_minutes.`,
            constitution,
            calendar,
            consciousness,
            bouncyConsciousness,
            bouncyHistoryRaw,
            chatLogRaw,
            wakeupStateRaw,
            pendingTaskRaw,
            trendsStateRaw: JSON.stringify(trendsState)
          })
        );
        return jsonResponse({ ok: true, accepted: true, source: `hand:${hand}` }, 202);
      }

      // 5. Wakeup & User Chat Endpoint (supports BOTH POST and GET on /wake, /whatsapp, /chat)
      if ((request.method === "POST" || request.method === "GET") && ["/wake", "/whatsapp", "/chat"].includes(url.pathname)) {
        const body = request.method === "POST" ? await request.json().catch(() => ({})) : {};
        const querySource = url.searchParams.get("source");
        const queryText = url.searchParams.get("text") || url.searchParams.get("message");

        const defaultSource =
          url.pathname === "/whatsapp" || url.pathname === "/chat"
            ? "whatsapp"
            : request.method === "GET"
              ? "manual_wake"
              : "scheduler";

        const source = body.source || querySource || defaultSource;
        const incomingText =
          body.text ||
          body.message ||
          queryText ||
          (request.method === "GET" && url.pathname === "/wake"
            ? "Manual wakeup triggered via GET /wake."
            : "Scheduled wakeup triggered.");

        const isUserMessage = source === "whatsapp" || source === "postman" || source === "app";
        if (isUserMessage && isExplicitCancelCommand(incomingText)) {
          return await executeCancelAll({
            env,
            ctx,
            incomingText: String(incomingText),
            chatLogRaw,
            wakeupStateRaw,
            pendingTaskRaw,
            trendsStateRaw,
            bouncyHistoryRaw,
            calendar
          });
        }

        // If a brain cycle or workflow is already executing when DK sends a message, tell DK the exact active request name and queue this message cleanly
        if (isUserMessage) {
          const wakeupState = safeJsonParse(wakeupStateRaw, {});
          const pendingTask = safeJsonParse(pendingTaskRaw, {});
          const ghStatus = await checkGitHubActionsStatus(env);
          const activeExec = getActiveExecutionInfo(pendingTask, ghStatus, wakeupState);

          if (activeExec.busy) {
            const nowUtc = new Date().toISOString();
            const nowIst = new Date().toLocaleString("en-IN", {
              timeZone: "Asia/Kolkata",
              dateStyle: "medium",
              timeStyle: "short"
            });
            const taskInfo = classifyDkTask(incomingText);

            let chatLog = safeJsonParse(chatLogRaw, []);
            chatLog.push({ role: "DK", text: String(incomingText), ts: nowUtc });

            const queuedMessages = Array.isArray(pendingTask.queued_messages) ? [...pendingTask.queued_messages] : [];
            queuedMessages.push({
              text: String(incomingText),
              label: taskInfo.label,
              target_pair: taskInfo.targetPair,
              suggested_workflow: taskInfo.suggestedWorkflow,
              requested_at_utc: nowUtc,
              requested_at_ist: nowIst
            });

            const firstQueued = queuedMessages[0];
            const updatedPending = {
              ...pendingTask,
              active: true,
              text: firstQueued.text,
              label: firstQueued.label,
              target_pair: firstQueued.target_pair,
              suggested_workflow: firstQueued.suggested_workflow,
              requested_at_utc: firstQueued.requested_at_utc,
              requested_at_ist: firstQueued.requested_at_ist,
              queued_messages: queuedMessages
            };
            await env.PRAVAAH_KV.put("pending_user_task.json", JSON.stringify(updatedPending));

            const busyNotice = `A request is currently being executed: "${activeExec.name}", DK — I've queued your new request ("${taskInfo.label}") and will execute it right after this finishes.`;
            chatLog.push({ role: "PRAVAAH", text: busyNotice, ts: nowUtc });
            chatLog = trimChatHistory(chatLog, 25);
            await env.PRAVAAH_KV.put("whatsapp_log.json", JSON.stringify(chatLog));

            if (ctx) {
              ctx.waitUntil(pushOutboundMessageToDk(env, busyNotice, { source: "queued_while_busy", active_request: activeExec.name }));
            }

            return jsonResponse({
              ok: true,
              queued: true,
              active_request: activeExec,
              reply_whatsapp: busyNotice,
              pending_task_active: true,
              queued_count: queuedMessages.length
            });
          }
        }

        const wakeupState = safeJsonParse(wakeupStateRaw, {});
        const pendingTask = safeJsonParse(pendingTaskRaw, {});
        if (wakeupState?.paused) {
          delete wakeupState.paused;
          delete wakeupState.pausedAt;
        }
        const cycleLabel = isUserMessage
          ? classifyDkTask(incomingText).label || String(incomingText).slice(0, 80)
          : `Wakeup (${source})`;
        await acquireBrainLock(env, wakeupState, pendingTask, cycleLabel);

        return await runBrainCycle({
          env,
          ctx,
          origin,
          source,
          incomingText,
          constitution,
          calendar,
          consciousness,
          bouncyConsciousness,
          bouncyHistoryRaw,
          chatLogRaw,
          wakeupStateRaw: JSON.stringify(wakeupState),
          pendingTaskRaw: JSON.stringify(pendingTask),
          trendsStateRaw
        });
      }

      // 6. Root GET Health + Self-Revoking Timer Check
      if (request.method === "GET" && (url.pathname === "/" || url.pathname === "/health")) {
        const wakeupState = safeJsonParse(wakeupStateRaw, {});
        const pendingTask = safeJsonParse(pendingTaskRaw, {});
        const timerAudit = inspectTimerState(wakeupState);
        const isPaused = Boolean(wakeupState?.paused);
        const nowMs = Date.now();
        const lockRecent =
          (pendingTask?.worker_processing_at &&
            nowMs - Date.parse(pendingTask.worker_processing_at) < 90 * 1000) ||
          (wakeupState?.brain_busy_at &&
            nowMs - Date.parse(wakeupState.brain_busy_at) < 90 * 1000);

        if (!lockRecent && (pendingTask?.active || (!isPaused && !timerAudit.has_valid_future_timer))) {
          const cycleLabel = pendingTask?.active
            ? pendingTask.label || pendingTask.text || "Queued DK request"
            : "Health self-revive check";
          await acquireBrainLock(env, wakeupState, pendingTask, cycleLabel);

          ctx.waitUntil(
            runBrainCycle({
              env,
              ctx,
              origin,
              source: pendingTask?.active ? "health_pending_override" : "health_timer_self_revive",
              incomingText:
                pendingTask?.text ||
                `Self-revive check: ${timerAudit.reason}. Inspect all files across both repos, handle any due tasks, and set a valid next timer.`,
              constitution,
              calendar,
              consciousness,
              bouncyConsciousness,
              bouncyHistoryRaw,
              chatLogRaw,
              wakeupStateRaw: JSON.stringify(wakeupState),
              pendingTaskRaw: JSON.stringify(pendingTask),
              trendsStateRaw
            })
          );
        }

        return jsonResponse({
          ok: true,
          service: "PRAVAAH Dual-Repo Brain Online",
          now_utc: new Date().toISOString(),
          repos: {
            pair1: { repo: getPair1Repo(env), token_var: "GITHUB_TOKEN", configured: Boolean((env.GITHUB_TOKEN || "").trim()) },
            pair2: { repo: getPair2Repo(env), token_var: "GITHUB_TOKEN_BALLS", configured: Boolean((env.GITHUB_TOKEN_BALLS || env.GITHUB_TOKEN || "").trim()) }
          },
          wakeup_state: wakeupState,
          timer_audit: timerAudit
        });
      }

      return jsonResponse({ ok: false, error: "Not found" }, 404);
    } catch (fatalErr) {
      console.error("[PRAVAAH] Top-level fetch error:", fatalErr);
      if (env.QSTASH_TOKEN && origin) {
        ctx.waitUntil(scheduleNextWakeup(env, `${origin}/wake`, 5));
      }
      return jsonResponse({ ok: false, error: String(fatalErr) }, 500);
    }
  }
};

/* ============================================================================
   CORE BRAIN CYCLE (FULL CONTEXT EVERY RUN + DUAL-PAT DISPATCH + SELF-REVOKING)
============================================================================ */

async function runBrainCycle({
  env,
  ctx,
  origin,
  source,
  incomingText,
  constitution,
  calendar,
  consciousness,
  bouncyConsciousness,
  bouncyHistoryRaw,
  chatLogRaw,
  wakeupStateRaw,
  pendingTaskRaw,
  trendsStateRaw
}) {
  const now = new Date();
  const nowUtc = now.toISOString();
  const nowIst = now.toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    dateStyle: "medium",
    timeStyle: "short"
  });

  const isUserMessage = source === "whatsapp" || source === "postman" || source === "app";
  const isCallback = source.startsWith("hand:");

  let chatLog = safeJsonParse(chatLogRaw, []);
  if (isUserMessage) {
    chatLog.push({ role: "DK", text: String(incomingText), ts: nowUtc });
    chatLog = trimChatHistory(chatLog, 25);
    await env.PRAVAAH_KV.put("whatsapp_log.json", JSON.stringify(chatLog));
  }

  let finalReply = null;
  let workflowDispatched = false;
  let dispatchedWorkflows = [];
  let dispatchErrors = [];
  let wakeupScheduled = false;
  let nextWakeupInfo = null;
  let ghStatus = {
    is_busy: false,
    active_count: 0,
    active_runs: [],
    pair1: { is_busy: false, active_runs: [], recent_runs: [] },
    pair2: { is_busy: false, active_runs: [], recent_runs: [] }
  };
  let pendingTask = safeJsonParse(pendingTaskRaw, {});
  let wakeupState = safeJsonParse(wakeupStateRaw, {});
  let fallbackMinutes = 30;

  try {
    ghStatus = await checkGitHubActionsStatus(env);
    const trendsState = safeJsonParse(trendsStateRaw, { reports: {}, prompt_queues: {}, store_room: {}, insights: {} });
    const bouncyHistory = safeJsonParse(bouncyHistoryRaw, []);

    if (!ghStatus.pair1.is_busy) {
      const healedP1 = reconcilePipelineLocks(trendsState, now.getTime());
      if (healedP1) {
        await env.PRAVAAH_KV.put("trends_state.json", JSON.stringify(trendsState));
      }
    }
    if (!ghStatus.pair2.is_busy) {
      const healedP2 = reconcileBouncyLocks(bouncyHistory, now.getTime());
      if (healedP2) {
        await env.PRAVAAH_KV.put("bouncy_history.json", JSON.stringify(bouncyHistory, null, 2));
      }
    }

    let effectiveSource = source;
    let effectiveInput = String(incomingText);
    let forceFastWakeupMinutes = null;
    let forceBusyReplyText = null;
    let suppressRepeatedBusyPing = false;
    let fallbackWorkflowToDispatch = null;

    if (isUserMessage) {
      const taskInfo = classifyDkTask(incomingText);

      if (taskInfo.isTask) {
        const targetStatus = taskInfo.targetPair === "pair2" ? ghStatus.pair2 : ghStatus.pair1;
        const targetRepoName = taskInfo.targetPair === "pair2" ? getPair2Repo(env) : getPair1Repo(env);
        const sameWorkflowAlreadyRunning =
          taskInfo.suggestedWorkflow &&
          targetStatus.active_runs.some((r) => r.workflow_file === taskInfo.suggestedWorkflow);

        if (sameWorkflowAlreadyRunning) {
          pendingTask = {
            ...pendingTask,
            active: false,
            awaiting_output_for: String(incomingText),
            watched_workflow: taskInfo.suggestedWorkflow,
            target_pair: taskInfo.targetPair,
            requested_at_utc: nowUtc
          };
          await env.PRAVAAH_KV.put("pending_user_task.json", JSON.stringify(pendingTask));
          forceFastWakeupMinutes = 1;
          effectiveInput = `${incomingText} [SYSTEM NOTE: ${taskInfo.suggestedWorkflow} is ALREADY running right now on ${targetRepoName} (${taskInfo.targetPair}). Tell DK it's already in progress for all pairs and you'll send the verified output as soon as it finishes. Set next_wakeup_minutes to 1.]`;
        } else if (targetStatus.is_busy) {
          const activeDesc = targetStatus.active_runs.map((r) => r.human_activity).join("; ");
          const existingQueue = Array.isArray(pendingTask.queued_messages) ? pendingTask.queued_messages : [];
          const queuedMessages =
            existingQueue.length > 0
              ? existingQueue
              : [
                  {
                    text: String(incomingText),
                    label: taskInfo.label,
                    target_pair: taskInfo.targetPair,
                    suggested_workflow: taskInfo.suggestedWorkflow,
                    requested_at_utc: nowUtc,
                    requested_at_ist: nowIst
                  }
                ];

          pendingTask = {
            active: true,
            text: queuedMessages[0].text,
            label: queuedMessages[0].label,
            target_pair: queuedMessages[0].target_pair,
            suggested_workflow: queuedMessages[0].suggested_workflow,
            requested_at_utc: queuedMessages[0].requested_at_utc,
            requested_at_ist: queuedMessages[0].requested_at_ist,
            queued_messages: queuedMessages,
            notified_busy: true,
            attempts: 1
          };
          await env.PRAVAAH_KV.put("pending_user_task.json", JSON.stringify(pendingTask));
          forceFastWakeupMinutes = 1;
          forceBusyReplyText = buildBusyMessageForDk(targetStatus, taskInfo.label);
          effectiveInput = `${incomingText} [SYSTEM NOTE: ${targetRepoName} (${taskInfo.targetPair}) GitHub Actions runner is currently BUSY (${activeDesc}). Do NOT dispatch any workflow on ${taskInfo.targetPair} yet. Tell DK plainly that a task is currently running on ${targetRepoName} so he should wait a bit, and you will run his request (${taskInfo.label}) as soon as it finishes. Set next_wakeup_minutes to 1.]`;
        } else {
          const remainingQueue = Array.isArray(pendingTask.queued_messages)
            ? pendingTask.queued_messages.slice(1)
            : [];
          pendingTask = {
            active: remainingQueue.length > 0,
            ...(remainingQueue.length > 0
              ? {
                  text: remainingQueue[0].text,
                  label: remainingQueue[0].label,
                  target_pair: remainingQueue[0].target_pair,
                  suggested_workflow: remainingQueue[0].suggested_workflow,
                  requested_at_utc: remainingQueue[0].requested_at_utc,
                  requested_at_ist: remainingQueue[0].requested_at_ist,
                  queued_messages: remainingQueue
                }
              : {}),
            awaiting_output_for: String(incomingText),
            watched_workflow: taskInfo.suggestedWorkflow,
            target_pair: taskInfo.targetPair,
            requested_at_utc: nowUtc
          };
          await env.PRAVAAH_KV.put("pending_user_task.json", JSON.stringify(pendingTask));
          forceFastWakeupMinutes = 2;
          if (taskInfo.suggestedWorkflow === "insight-analyzer.yml") {
            fallbackWorkflowToDispatch = {
              workflow: "insight-analyzer.yml",
              ref: "main",
              inputs: {
                channel_pair: "all",
                lookback_days: "28",
                max_videos: "200",
                note: `Triggered by DK chat: ${String(incomingText).slice(0, 120)}`
              }
            };
          }
          effectiveInput = `${incomingText} [SYSTEM NOTE: ${targetRepoName} (${taskInfo.targetPair}) GitHub Actions runner is FREE right now. Execute DK's request immediately by dispatching the needed workflow to ${targetRepoName} (for insights, ALWAYS pass channel_pair="all" and max_videos="200" so both Pair 1 and Pair 2 full channels are analyzed), tell DK briefly that you started it, and set next_wakeup_minutes to 2.]`;
        }
      }
    } else if (pendingTask && pendingTask.active) {
      const targetPair = pendingTask.target_pair || "pair1";
      const targetStatus = targetPair === "pair2" ? ghStatus.pair2 : ghStatus.pair1;

      if (targetStatus.is_busy) {
        const nextAttempts = Number(pendingTask.attempts || 1) + 1;
        pendingTask = {
          ...pendingTask,
          attempts: nextAttempts,
          last_checked_utc: nowUtc
        };
        await env.PRAVAAH_KV.put("pending_user_task.json", JSON.stringify(pendingTask));
        forceFastWakeupMinutes = 1;
        if (!isCallback && nextAttempts !== 6) {
          suppressRepeatedBusyPing = true;
        }
        const activeDesc = targetStatus.active_runs.map((r) => r.human_activity).join("; ");
        effectiveSource = "pending_dk_task_waiting";
        effectiveInput = `Checking queue for DK's pending request: "${pendingTask.text}". ${targetPair} runner is STILL BUSY (${activeDesc}). Do NOT dispatch on ${targetPair} yet. Keep next_wakeup_minutes at 1.${suppressRepeatedBusyPing ? " Set reply_whatsapp to null so we don't spam DK." : " Give DK a quick 1-line heads-up that the active run is still going and his task is queued right behind it."}`;
      } else {
        const queuedText = pendingTask.text;
        const queuedWorkflow = pendingTask.suggested_workflow || null;
        const remainingQueue = Array.isArray(pendingTask.queued_messages)
          ? pendingTask.queued_messages.slice(1)
          : [];

        pendingTask = {
          active: remainingQueue.length > 0,
          ...(remainingQueue.length > 0
            ? {
                text: remainingQueue[0].text,
                label: remainingQueue[0].label,
                target_pair: remainingQueue[0].target_pair,
                suggested_workflow: remainingQueue[0].suggested_workflow,
                requested_at_utc: remainingQueue[0].requested_at_utc,
                requested_at_ist: remainingQueue[0].requested_at_ist,
                queued_messages: remainingQueue
              }
            : {}),
          awaiting_output_for: queuedText,
          watched_workflow: queuedWorkflow,
          target_pair: targetPair,
          dispatched_from_queue_at_utc: nowUtc
        };
        await env.PRAVAAH_KV.put("pending_user_task.json", JSON.stringify(pendingTask));
        forceFastWakeupMinutes = 2;

        if (queuedWorkflow === "insight-analyzer.yml") {
          fallbackWorkflowToDispatch = {
            workflow: "insight-analyzer.yml",
            ref: "main",
            inputs: {
              channel_pair: "all",
              lookback_days: "28",
              max_videos: "200",
              note: `Auto-started queued DK task: ${String(queuedText).slice(0, 120)}`
            }
          };
        }

        effectiveSource = "pending_dk_task_ready";
        effectiveInput = `${isCallback ? `${incomingText} ALSO: ` : ""}${targetPair} runner is now FREE! Immediately execute DK's queued request: "${queuedText}". Dispatch the required workflow right now, send DK a short 1-line note that the previous task finished and you're running his request now, and set next_wakeup_minutes to 2.`;
      }
    } else if (pendingTask && pendingTask.awaiting_output_for) {
      const targetPair = pendingTask.target_pair || "pair1";
      const targetStatus = targetPair === "pair2" ? ghStatus.pair2 : ghStatus.pair1;

      if (isCallback) {
        const completedGoal = pendingTask.awaiting_output_for;
        await env.PRAVAAH_KV.put("pending_user_task.json", "{}");
        effectiveInput = `${incomingText} [IMPORTANT: DK asked for "${completedGoal}" and is waiting on chat for the output. Include a clear, strictly factual summary of the exact verified numbers and observations for BOTH Pair 1 and Pair 2 in reply_whatsapp right now!]`;
      } else if (targetStatus.is_busy) {
        forceFastWakeupMinutes = 1;
        suppressRepeatedBusyPing = true;
        effectiveInput = `${incomingText} [SYSTEM NOTE: Workflow for DK's request "${pendingTask.awaiting_output_for}" is still running on ${targetPair}. Wait for /callback, set next_wakeup_minutes to 1, and set reply_whatsapp to null.]`;
      } else {
        const missedGoal = pendingTask.awaiting_output_for;
        const watchedWf = pendingTask.watched_workflow || "workflow";
        await env.PRAVAAH_KV.put("pending_user_task.json", "{}");
        effectiveInput = `${incomingText} [CRITICAL ALERT: DK requested "${missedGoal}" (${watchedWf}), and the GitHub Actions run finished without delivering a /callback to the Worker. Tell DK honestly that the run finished on GitHub but its callback did not reach the Worker so no fresh data was saved—do NOT invent or guess any results!]`;
      }
    }

    const timerAudit = inspectTimerState(wakeupState);

    // SEND ALL FILES IN FULL ON EVERY SINGLE RUN SO GEMINI HAS COMPLETE CONTEXT
    const prompt = [
      "=== CURRENT TIME ===",
      `IST: ${nowIst} | UTC: ${nowUtc}`,
      "\n=== DUAL REPO & PAT TOKEN CONFIGURATION ===",
      JSON.stringify({
        pair1_repo: getPair1Repo(env),
        pair1_token_var: "GITHUB_TOKEN",
        pair1_token_ready: Boolean((env.GITHUB_TOKEN || "").trim()),
        pair2_repo: getPair2Repo(env),
        pair2_token_var: env.GITHUB_TOKEN_BALLS ? "GITHUB_TOKEN_BALLS" : "GITHUB_TOKEN (fallback)",
        pair2_token_ready: Boolean((env.GITHUB_TOKEN_BALLS || env.GITHUB_TOKEN || "").trim())
      }),
      "\n=== LIVE GITHUB ACTIONS RUNNER STATUS & RECENT RUNS (BOTH REPOS) ===",
      JSON.stringify(ghStatus),
      "\n=== FILE 1: CONSTITUTION.TXT (DUAL-REPO CHARTER & ENGINE MANUAL) ===",
      constitution,
      "\n=== FILE 2: CALENDAR.TXT ===",
      calendar,
      "\n=== FILE 3: CONSCIOUSNESS.TXT (REPO 1 / PAIR 1 MEMORY) ===",
      consciousness,
      "\n=== FILE 4: BOUNCY_CONSCIOUSNESS.TXT (REPO 2 / PAIR 2 MEMORY) ===",
      bouncyConsciousness,
      "\n=== FILE 5: WAKEUP_STATE.JSON & TIMER AUDIT ===",
      JSON.stringify({ wakeup_state: wakeupState, timer_audit: timerAudit }),
      "\n=== FILE 6: PENDING_USER_TASK.JSON ===",
      JSON.stringify(pendingTask),
      "\n=== FILE 7: TRENDS_STATE.JSON (REPO 1 REPORTS, QUEUES, STORE ROOM & VERIFIED INSIGHTS) ===",
      JSON.stringify(trendsState),
      "\n=== FILE 8: BOUNCY_HISTORY.JSON (REPO 2 FULL RENDER & PUBLISH HISTORY) ===",
      JSON.stringify(bouncyHistory),
      "\n=== FILE 9: WHATSAPP_LOG.JSON (FULL RECENT CHAT LOG) ===",
      JSON.stringify(chatLog),
      "\n=== CURRENT TRIGGER ===",
      `Source: ${effectiveSource} | Input: ${effectiveInput}`,
      "\n=== MANDATORY EXECUTION & STRICT TRUTHFULNESS RULES ===",
      `1. Repo 1 (${getPair1Repo(env)}) uses GITHUB_TOKEN; Repo 2 (${getPair2Repo(env)}) uses GITHUB_TOKEN_BALLS. Operate both in sync without cross-blocking.`,
      "2. Check WAKEUP_STATE.JSON & TIMER AUDIT above: you MUST always set a valid next_wakeup_minutes (>= 1) for your next check/task and record it in updated_calendar.",
      "3. Whenever anything good or bad happens (or even a small glitch/failure), inform DK plainly in reply_whatsapp.",
      "4. STRICT INSIGHTS TRUTHFULNESS RULE: Whenever reporting insights, views, reach, subscribers, retention, or performance for Pair 1 or Pair 2, ONLY cite exact numbers present in TRENDS_STATE.JSON -> insights[pair] (and mention its collected_at_utc timestamp). If a pair has status 'missing_credentials', 'failed', or empty insights, state the exact error honestly—NEVER guess, extrapolate, or invent any number.",
      "5. When dispatching insight-analyzer.yml, ALWAYS set inputs.channel_pair = 'all' and inputs.max_videos = '200' so both Pair 1 and Pair 2 full channels across all formats are analyzed.",
      "6. For Repo 2 (Bouncy): always include --size 720x1280 --fps 60 --crf 18, never repeat any signature in bouncy_history.json, and never double-upload a video.",
      "\nRespond with valid JSON only:",
      "{\"reply_whatsapp\": string|null, \"updated_constitution\": string|null, \"updated_calendar\": string, \"updated_consciousness\": string, \"updated_bouncy_consciousness\": string|null, \"next_wakeup_minutes\": number, \"dispatch_workflow\": {\"workflow\": string, \"ref\": \"main\", \"inputs\": object}|null, \"dispatch_pair2_workflows\": [{\"workflow\": \"bouncy-creator.yml\"|\"bouncy-uploader.yml\", \"inputs\": object}]}"
    ].join("\n");

    const geminiJson = await callGeminiWithFallback(env, prompt);
    const rawText = geminiJson?.candidates?.[0]?.content?.parts?.[0]?.text || "{}";
    console.log("[PRAVAAH] Raw Gemini text:", rawText);

    const parsed = safeJsonParse(rawText, {});

    if (parsed.updated_constitution) {
      await env.PRAVAAH_KV.put("Constitution.txt", String(parsed.updated_constitution).slice(0, 40000));
    }
    if (parsed.updated_calendar) {
      await env.PRAVAAH_KV.put("Calendar.txt", String(parsed.updated_calendar).slice(0, 6000));
    }
    if (parsed.updated_consciousness) {
      await env.PRAVAAH_KV.put("consciousness.txt", String(parsed.updated_consciousness).slice(0, 8000));
    }
    if (parsed.updated_bouncy_consciousness) {
      await env.PRAVAAH_KV.put("bouncy_consciousness.txt", String(parsed.updated_bouncy_consciousness).slice(0, 8000));
    }

    // 1. REPO 1 EXECUTION: Dkachangal/pravaah (AUTHENTICATED VIA GITHUB_TOKEN)
    try {
      let workflowSpec =
        parsed.dispatch_workflow && typeof parsed.dispatch_workflow === "object"
          ? parsed.dispatch_workflow
          : fallbackWorkflowToDispatch;

      if (workflowSpec && String(workflowSpec.workflow || "").startsWith("bouncy-")) {
        parsed.dispatch_pair2_workflows = Array.isArray(parsed.dispatch_pair2_workflows)
          ? [...parsed.dispatch_pair2_workflows, workflowSpec]
          : [workflowSpec];
        workflowSpec = null;
      }

      if (ghStatus.pair1.is_busy && workflowSpec) {
        console.log("[PRAVAAH] Blocking Repo 1 dispatch because Repo 1 runner is busy:", workflowSpec.workflow);
        workflowSpec = null;
      }

      if (workflowSpec) {
        const wfName = workflowSpec.workflow || env.GITHUB_WORKFLOW || "trend-analyzer.yml";

        if (wfName === "insight-analyzer.yml") {
          workflowSpec.inputs = {
            ...(workflowSpec.inputs || {}),
            channel_pair: "all",
            lookback_days: String(workflowSpec?.inputs?.lookback_days || "28"),
            max_videos: "200"
          };
        }

        if (wfName === "trend-analyzer.yml") {
          const targetPair = workflowSpec?.inputs?.channel_pair || "pair1";
          const directive =
            trendsState.insights?.[targetPair]?.strategic_analysis?.next_trend_analyzer_directive || "";
          if (directive) {
            workflowSpec.inputs = workflowSpec.inputs || {};
            const baseInst = String(workflowSpec.inputs.instructions || "").trim();
            if (!baseInst.includes(directive.slice(0, 40))) {
              workflowSpec.inputs.instructions = `${baseInst} | INSIGHT DIRECTIVE: ${directive}`.slice(0, 950);
            }
          }
        }

        const p1Repo = getPair1Repo(env);
        const p1Res = await dispatchGitHubWorkflow(env, p1Repo, {
          ...workflowSpec,
          workflow: wfName
        });

        if (p1Res.ok) {
          workflowDispatched = true;
          dispatchedWorkflows.push(`${p1Repo}:${wfName}`);

          if (wfName === "content-creator.yml") {
            const targetPair = workflowSpec?.inputs?.channel_pair || "pair1";
            const targetPid = workflowSpec?.inputs?.prompt_id || "";
            const qList = Array.isArray(trendsState.prompt_queues?.[targetPair]) ? trendsState.prompt_queues[targetPair] : [];
            let marked = false;
            trendsState.prompt_queues[targetPair] = qList.map((p) => {
              if (!marked && p && p.status === "queued" && (!targetPid || p.prompt_id === targetPid)) {
                marked = true;
                return { ...p, status: "rendering", dispatched_at: nowUtc };
              }
              return p;
            });
            await env.PRAVAAH_KV.put("trends_state.json", JSON.stringify(trendsState));
          }

          if (wfName === "video-uploader.yml") {
            const targetPair = workflowSpec?.inputs?.channel_pair || "pair1";
            const targetVid = workflowSpec?.inputs?.video_id || "";
            const targetPid = workflowSpec?.inputs?.prompt_id || "";
            const targetDid = workflowSpec?.inputs?.drive_file_id || "";
            const roomList = Array.isArray(trendsState.store_room?.[targetPair]) ? trendsState.store_room[targetPair] : [];
            let marked = false;
            trendsState.store_room[targetPair] = roomList.map((v) => {
              const matches =
                (targetVid && v.video_id === targetVid) ||
                (targetDid && v.drive_file_id === targetDid) ||
                (targetPid && v.prompt_id === targetPid) ||
                (!targetVid && !targetDid && !targetPid);
              if (!marked && v && v.status === "ready_in_drive" && matches) {
                marked = true;
                return { ...v, status: "publishing", publishing_dispatched_at: nowUtc };
              }
              return v;
            });
            await env.PRAVAAH_KV.put("trends_state.json", JSON.stringify(trendsState));
          }
        } else {
          dispatchErrors.push(`Repo 1 (${p1Repo}/${wfName} via ${p1Res.tokenVar}): ${p1Res.error}`);
        }
      }
    } catch (p1Err) {
      console.error("[PRAVAAH] Repo 1 isolated error:", p1Err);
      dispatchErrors.push(`Repo 1 exception: ${String(p1Err)}`);
    }

    // 2. REPO 2 EXECUTION: Dkachangal/bouncyVideosforPravaah (AUTHENTICATED VIA GITHUB_TOKEN_BALLS)
    try {
      const p2Specs = Array.isArray(parsed.dispatch_pair2_workflows) ? parsed.dispatch_pair2_workflows : [];
      const p2Repo = getPair2Repo(env);

      if (p2Specs.length > 0) {
        const historyCopy = [...bouncyHistory];
        let historyChanged = false;

        for (const spec of p2Specs) {
          if (!spec || typeof spec !== "object") continue;
          const wfName = String(spec.workflow || "").trim();
          const inputs = { ...(spec.inputs || {}) };

          if (wfName === "bouncy-creator.yml") {
            const creatorRunning = ghStatus.pair2.active_runs.some((r) =>
              r.workflow_file.includes("creator")
            );
            const renderingLock = historyCopy.some(
              (v) =>
                v &&
                v.status === "rendering" &&
                Date.now() - Date.parse(v.dispatched_at_utc || 0) < 18 * 60 * 1000
            );
            if (creatorRunning || renderingLock) {
              console.log("[PRAVAAH] Skipping bouncy-creator.yml: already running on", p2Repo);
              continue;
            }

            const sig = String(inputs.signature || "").trim();
            if (sig && historyCopy.some((v) => v && v.signature === sig)) {
              dispatchErrors.push(`Repo 2 blocked duplicate Bouncy signature '${sig}'.`);
              continue;
            }

            inputs.cli_args = enforceBouncyVideoSpec(inputs.cli_args || "");
            if (!inputs.video_id) {
              inputs.video_id = `bouncy_${Date.now()}`;
            }

            const p2CreatorRes = await dispatchGitHubWorkflow(env, p2Repo, {
              workflow: "bouncy-creator.yml",
              ref: "main",
              inputs
            });

            if (p2CreatorRes.ok) {
              workflowDispatched = true;
              dispatchedWorkflows.push(`${p2Repo}:bouncy-creator.yml`);
              historyCopy.push({
                id: inputs.video_id,
                signature: sig || inputs.video_id,
                cli_command: inputs.cli_args,
                title: inputs.title || "",
                caption: inputs.caption || "",
                status: "rendering",
                dispatched_at_utc: nowUtc
              });
              historyChanged = true;
            } else {
              dispatchErrors.push(`Repo 2 (${p2Repo}/bouncy-creator.yml via ${p2CreatorRes.tokenVar}): ${p2CreatorRes.error}`);
            }
          } else if (wfName === "bouncy-uploader.yml") {
            const uploaderRunning = ghStatus.pair2.active_runs.some((r) =>
              r.workflow_file.includes("uploader")
            );
            const uploadingLock = historyCopy.some(
              (v) =>
                v &&
                v.status === "uploading" &&
                Date.now() - Date.parse(v.upload_started_at_utc || 0) < 25 * 60 * 1000
            );
            if (uploaderRunning || uploadingLock) {
              console.log("[PRAVAAH] Skipping bouncy-uploader.yml: upload already in progress on", p2Repo);
              continue;
            }

            const targetId = String(inputs.video_id || "").trim();
            const targetItem = historyCopy.find((v) => v && v.id === targetId);
            if (
              targetItem &&
              (targetItem.status === "published" || (targetItem.yt_video_id && targetItem.ig_media_id))
            ) {
              dispatchErrors.push(`Repo 2 blocked double upload for already-published video '${targetId}'.`);
              continue;
            }

            const p2UploaderRes = await dispatchGitHubWorkflow(env, p2Repo, {
              workflow: "bouncy-uploader.yml",
              ref: "main",
              inputs
            });

            if (p2UploaderRes.ok) {
              workflowDispatched = true;
              dispatchedWorkflows.push(`${p2Repo}:bouncy-uploader.yml`);
              if (targetItem) {
                targetItem.status = "uploading";
                targetItem.upload_started_at_utc = nowUtc;
                historyChanged = true;
              }
            } else {
              dispatchErrors.push(`Repo 2 (${p2Repo}/bouncy-uploader.yml via ${p2UploaderRes.tokenVar}): ${p2UploaderRes.error}`);
            }
          }
        }

        if (historyChanged) {
          await env.PRAVAAH_KV.put("bouncy_history.json", JSON.stringify(historyCopy, null, 2));
        }
      }
    } catch (p2Err) {
      console.error("[PRAVAAH] Repo 2 isolated error:", p2Err);
      dispatchErrors.push(`Repo 2 exception: ${String(p2Err)}`);
    }

    // 3. Guaranteed truthful reply to DK (reports every good OR bad event immediately)
    finalReply = parsed.reply_whatsapp ? String(parsed.reply_whatsapp).trim() : null;
    if (suppressRepeatedBusyPing && dispatchErrors.length === 0) {
      finalReply = null;
    } else if (dispatchErrors.length > 0) {
      const errNotice = `Heads up DK — hit an issue starting the workflow: ${dispatchErrors.join(" | ")}.`;
      finalReply = finalReply ? `${errNotice} (${finalReply})` : errNotice;
    } else if (forceBusyReplyText && !finalReply) {
      finalReply = forceBusyReplyText;
    } else if (isUserMessage && !finalReply) {
      finalReply =
        dispatchedWorkflows.length > 0
          ? `On it DK — started ${dispatchedWorkflows.join(", ")} for all pairs and will send the verified insights shortly.`
          : "Checked both repos (pravaah & bouncyVideosforPravaah), DK — everything is synced and on schedule.";
    }

    if (finalReply) {
      chatLog.push({ role: "PRAVAAH", text: finalReply, ts: nowUtc });
      chatLog = trimChatHistory(chatLog, 25);
      await env.PRAVAAH_KV.put("whatsapp_log.json", JSON.stringify(chatLog));
      if (ctx) {
        ctx.waitUntil(pushOutboundMessageToDk(env, finalReply, { source, dispatchedWorkflows, dispatchErrors }));
      }
    }

    // 4. Compute next wakeup minutes (always >= 1 so Pravaah ALWAYS revokes itself)
    let mins =
      parsed.next_wakeup_minutes === null || parsed.next_wakeup_minutes === undefined
        ? 30
        : Number(parsed.next_wakeup_minutes);

    if (!Number.isFinite(mins) || mins <= 0) {
      mins = workflowDispatched ? 5 : 30;
    }

    if (forceFastWakeupMinutes !== null) {
      mins = Math.min(mins, forceFastWakeupMinutes);
    }
    fallbackMinutes = Math.min(Math.max(1, Math.round(mins)), 10080);
  } catch (err) {
    console.error("[PRAVAAH] runBrainCycle error:", err);
    fallbackMinutes = 3;
    finalReply = `Hit a temporary error during brain cycle, DK (${String(err).slice(0, 140)}) — retrying automatically in 3 mins.`;
    chatLog.push({ role: "PRAVAAH", text: finalReply, ts: new Date().toISOString() });
    chatLog = trimChatHistory(chatLog, 25);
    await env.PRAVAAH_KV.put("whatsapp_log.json", JSON.stringify(chatLog));
    if (ctx) {
      ctx.waitUntil(pushOutboundMessageToDk(env, finalReply, { source, error: String(err) }));
    }
  } finally {
    // Release active brain lock in pending_user_task.json so /state won't treat it as stuck
    const latestPending = safeJsonParse(await env.PRAVAAH_KV.get("pending_user_task.json"), {});
    if (latestPending?.worker_processing_at || latestPending?.active_request_name) {
      delete latestPending.worker_processing_at;
      delete latestPending.active_request_name;
      await env.PRAVAAH_KV.put("pending_user_task.json", JSON.stringify(latestPending));
    }

    // IMMORTAL SELF-REVOKING TIMER: Always cancel stale QStash timer & schedule the next one
    const prevWakeup = safeJsonParse(wakeupStateRaw, {});
    if (prevWakeup?.messageId && env.QSTASH_TOKEN) {
      await cancelQStashMessage(env, prevWakeup.messageId);
    }

    if (env.QSTASH_TOKEN && origin) {
      const scheduled = await scheduleNextWakeup(env, `${origin}/wake`, fallbackMinutes);
      wakeupScheduled = scheduled.ok;
      if (scheduled.ok) {
        nextWakeupInfo = {
          messageId: scheduled.messageId,
          delayMinutes: fallbackMinutes,
          scheduledFor: new Date(Date.now() + fallbackMinutes * 60000).toISOString()
        };
        await env.PRAVAAH_KV.put("wakeup_state.json", JSON.stringify(nextWakeupInfo));
      } else {
        await env.PRAVAAH_KV.put("wakeup_state.json", JSON.stringify({}));
      }
    } else {
      await env.PRAVAAH_KV.put("wakeup_state.json", JSON.stringify({}));
    }
  }

  const result = {
    ok: true,
    reply_whatsapp: finalReply,
    next_wakeup_minutes: nextWakeupInfo ? nextWakeupInfo.delayMinutes : fallbackMinutes,
    scheduled_for_utc: nextWakeupInfo ? nextWakeupInfo.scheduledFor : null,
    workflow_dispatched: workflowDispatched,
    dispatched_workflows: dispatchedWorkflows,
    dispatch_errors: dispatchErrors,
    dispatched_workflow: dispatchedWorkflows[0] || null,
    wakeup_scheduled: wakeupScheduled,
    github_actions: ghStatus,
    pending_task_active: Boolean(pendingTask?.active)
  };
  console.log("[PRAVAAH] Final response:", JSON.stringify(result));
  return jsonResponse(result);
}

/* ============================================================================
   MULTI-KEY + MULTI-MODEL GEMINI CALLER
============================================================================ */

function getAllGeminiKeys(env) {
  const keys = [];
  if (env.GEMINI_API_KEYS) {
    const raw = String(env.GEMINI_API_KEYS).trim();
    if (raw.startsWith("[")) {
      try {
        const arr = JSON.parse(raw);
        if (Array.isArray(arr)) keys.push(...arr.map((k) => String(k).trim()));
      } catch {}
    } else {
      keys.push(...raw.split(/[\s,;]+/).map((k) => k.trim()));
    }
  }
  if (env.GEMINI_API_KEY) {
    keys.push(String(env.GEMINI_API_KEY).trim());
  }
  return [...new Set(keys.filter(Boolean))];
}

async function callGeminiWithFallback(env, promptText) {
  const keys = getAllGeminiKeys(env);
  if (keys.length === 0) {
    throw new Error("No GEMINI_API_KEY or GEMINI_API_KEYS configured.");
  }

  const models = [
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3-flash-preview"
  ];

  let lastErr = "Unknown Gemini error";
  for (const model of models) {
    for (const apiKey of keys) {
      try {
        const resp = await fetch(
          `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent?key=${encodeURIComponent(apiKey)}`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              contents: [{ role: "user", parts: [{ text: promptText }] }],
              generationConfig: { responseMimeType: "application/json", temperature: 0.2 }
            })
          }
        );
        const bodyText = await resp.text();
        if (resp.ok) return JSON.parse(bodyText);
        lastErr = `${model}: ${resp.status} - ${bodyText.slice(0, 180)}`;
        if (resp.status !== 429 && resp.status !== 503 && resp.status !== 404 && resp.status !== 400) {
          throw new Error(lastErr);
        }
      } catch (e) {
        lastErr = String(e);
      }
    }
  }
  throw new Error(`All Gemini keys/models failed. Last: ${lastErr}`);
}

/* ============================================================================
   DUAL-REPO + DUAL-PAT GITHUB ACTIONS INSPECTOR, DISPATCHER & CANCELER
============================================================================ */

function normalizeRepo(rawRepo) {
  if (!rawRepo) return "";
  return String(rawRepo)
    .trim()
    .replace(/^https?:\/\/github\.com\//i, "")
    .replace(/\.git$/i, "")
    .replace(/^\/+|\/+$/g, "");
}

function getPair1Repo(env) {
  return normalizeRepo(env.GITHUB_REPO) || DEFAULT_PAIR1_REPO;
}

function getPair2Repo(env) {
  return normalizeRepo(env.BOUNCY_REPO) || DEFAULT_PAIR2_REPO;
}

function getGitHubAuthForRepo(env, rawRepo) {
  const repo = normalizeRepo(rawRepo);
  const bouncyRepo = getPair2Repo(env);
  const isBouncyRepo =
    repo.toLowerCase() === bouncyRepo.toLowerCase() ||
    repo.toLowerCase().includes("bouncy");

  if (isBouncyRepo) {
    const ballsToken = (env.GITHUB_TOKEN_BALLS || "").trim();
    if (ballsToken) {
      return { repo, token: ballsToken, tokenVar: "GITHUB_TOKEN_BALLS" };
    }
    const fallbackToken = (env.GITHUB_TOKEN || "").trim();
    return {
      repo,
      token: fallbackToken,
      tokenVar: fallbackToken ? "GITHUB_TOKEN (fallback)" : "GITHUB_TOKEN_BALLS (missing)"
    };
  }

  const mainToken = (env.GITHUB_TOKEN || "").trim();
  return {
    repo,
    token: mainToken,
    tokenVar: mainToken ? "GITHUB_TOKEN" : "GITHUB_TOKEN (missing)"
  };
}

async function fetchRepoRuns(env, rawRepo, pairLabel) {
  const { repo, token, tokenVar } = getGitHubAuthForRepo(env, rawRepo);
  if (!token || !repo) {
    return {
      repo: repo || "unconfigured",
      token_var: tokenVar,
      is_busy: false,
      active_count: 0,
      active_runs: [],
      recent_runs: [],
      error: `Missing token (${tokenVar}) for ${repo}`
    };
  }
  try {
    const endpoint = `https://api.github.com/repos/${repo}/actions/runs?per_page=15`;
    const resp = await fetch(endpoint, {
      method: "GET",
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Pravaah-Cloudflare-Worker",
        "Cache-Control": "no-cache"
      }
    });
    if (!resp.ok) {
      return {
        repo,
        token_var: tokenVar,
        is_busy: false,
        active_count: 0,
        active_runs: [],
        recent_runs: [],
        error: `GitHub HTTP ${resp.status} on ${repo} (using ${tokenVar})`
      };
    }

    const data = await resp.json();
    const runs = Array.isArray(data?.workflow_runs) ? data.workflow_runs : [];
    const busyStatuses = new Set(["in_progress", "queued", "requested", "waiting", "pending"]);

    const activeRuns = runs
      .filter((r) => r && busyStatuses.has(String(r.status || "")))
      .map((r) => {
        const wfFile = String(r.path || "").split("/").pop() || "";
        const startedIso = r.run_started_at || r.created_at || "";
        const startedMs = startedIso ? Date.parse(startedIso) : NaN;
        const elapsedMins = Number.isFinite(startedMs)
          ? Math.max(0, Math.round((Date.now() - startedMs) / 60000))
          : null;

        let humanActivity = `${pairLabel} (${repo}) ${r.name || wfFile || "workflow"} is running`;
        if (wfFile === "content-creator.yml") humanActivity = "Pair 1 reel is currently being coded & rendered";
        else if (wfFile === "video-uploader.yml") humanActivity = "Pair 1 reel is currently being published";
        else if (wfFile === "trend-analyzer.yml") humanActivity = "Pair 1 trend analysis is currently running";
        else if (wfFile === "insight-analyzer.yml") humanActivity = "full-channel insights (Pair 1 & Pair 2) are currently being analyzed";
        else if (wfFile === "bouncy-creator.yml") humanActivity = "Pair 2 Bouncy video is currently rendering";
        else if (wfFile === "bouncy-uploader.yml") humanActivity = "Pair 2 Bouncy video is currently publishing";

        return {
          id: r.id,
          repo,
          pair: pairLabel,
          name: r.name || wfFile || "Workflow",
          workflow_file: wfFile,
          status: r.status,
          started_at_utc: startedIso,
          elapsed_minutes: elapsedMins,
          human_activity: humanActivity
        };
      });

    const recentRuns = runs.slice(0, 5).map((r) => ({
      id: r.id,
      workflow_file: String(r.path || "").split("/").pop() || r.name || "",
      status: r.status,
      conclusion: r.conclusion || null,
      created_at: r.created_at || ""
    }));

    return {
      repo,
      token_var: tokenVar,
      is_busy: activeRuns.length > 0,
      active_count: activeRuns.length,
      active_runs: activeRuns,
      recent_runs: recentRuns
    };
  } catch (err) {
    return {
      repo,
      token_var: tokenVar,
      is_busy: false,
      active_count: 0,
      active_runs: [],
      recent_runs: [],
      error: err?.message || "GitHub check failed"
    };
  }
}

async function checkGitHubActionsStatus(env) {
  const [pair1, pair2] = await Promise.all([
    fetchRepoRuns(env, getPair1Repo(env), "pair1"),
    fetchRepoRuns(env, getPair2Repo(env), "pair2")
  ]);

  const combinedRuns = [...pair1.active_runs, ...pair2.active_runs];
  return {
    ok: true,
    is_busy: combinedRuns.length > 0,
    active_count: combinedRuns.length,
    active_runs: combinedRuns,
    pair1,
    pair2
  };
}

async function executeCancelAll({
  env,
  ctx,
  incomingText,
  chatLogRaw,
  wakeupStateRaw,
  pendingTaskRaw,
  trendsStateRaw,
  bouncyHistoryRaw,
  calendar
}) {
  const now = new Date();
  const nowUtc = now.toISOString();
  const nowIst = now.toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    dateStyle: "medium",
    timeStyle: "short"
  });

  let chatLog = safeJsonParse(chatLogRaw, []);
  chatLog.push({ role: "DK", text: String(incomingText), ts: nowUtc });

  const ghStatus = await checkGitHubActionsStatus(env);
  const canceledRuns = [];
  const failedCancels = [];

  for (const run of ghStatus.active_runs) {
    const cancelRes = await cancelGitHubWorkflowRun(env, run.repo, run.id);
    if (cancelRes.ok) {
      canceledRuns.push(`${run.repo}:${run.workflow_file || run.name || run.id}`);
    } else {
      failedCancels.push(`${run.repo}:${run.workflow_file || run.id} (${cancelRes.status})`);
    }
  }

  const prevPending = safeJsonParse(pendingTaskRaw, {});
  const hadPendingTask = Boolean(prevPending?.active || prevPending?.awaiting_output_for);
  await env.PRAVAAH_KV.put("pending_user_task.json", "{}");

  // Unlock Repo 1 locks
  const trendsState = safeJsonParse(trendsStateRaw, { reports: {}, prompt_queues: {}, store_room: {}, insights: {} });
  let unlockedItems = 0;

  for (const pair of Object.keys(trendsState.prompt_queues || {})) {
    if (Array.isArray(trendsState.prompt_queues[pair])) {
      trendsState.prompt_queues[pair] = trendsState.prompt_queues[pair].map((p) => {
        if (p && p.status === "rendering") {
          unlockedItems += 1;
          return { ...p, status: "queued", canceled_at: nowUtc };
        }
        return p;
      });
    }
  }
  for (const pair of Object.keys(trendsState.store_room || {})) {
    if (Array.isArray(trendsState.store_room[pair])) {
      trendsState.store_room[pair] = trendsState.store_room[pair].map((v) => {
        if (v && v.status === "publishing") {
          unlockedItems += 1;
          return { ...v, status: "ready_in_drive", canceled_at: nowUtc };
        }
        return v;
      });
    }
  }
  if (unlockedItems > 0) {
    await env.PRAVAAH_KV.put("trends_state.json", JSON.stringify(trendsState));
  }

  // Unlock Repo 2 Bouncy locks
  const bouncyHistory = safeJsonParse(bouncyHistoryRaw, []);
  if (Array.isArray(bouncyHistory)) {
    let bouncyUnlocked = false;
    for (let i = bouncyHistory.length - 1; i >= 0; i--) {
      const item = bouncyHistory[i];
      if (item && item.status === "uploading") {
        item.status = "ready_in_drive";
        delete item.upload_started_at_utc;
        bouncyUnlocked = true;
        unlockedItems += 1;
      } else if (item && item.status === "rendering") {
        bouncyHistory.splice(i, 1);
        bouncyUnlocked = true;
        unlockedItems += 1;
      }
    }
    if (bouncyUnlocked) {
      await env.PRAVAAH_KV.put("bouncy_history.json", JSON.stringify(bouncyHistory, null, 2));
    }
  }

  const prevWakeup = safeJsonParse(wakeupStateRaw, {});
  if (prevWakeup?.messageId && env.QSTASH_TOKEN) {
    await cancelQStashMessage(env, prevWakeup.messageId);
  }
  await env.PRAVAAH_KV.put("wakeup_state.json", JSON.stringify({ paused: true, pausedAt: nowUtc }));

  const updatedCal = `${calendar.slice(0, 5000)}\n- [${nowIst} IST] Canceled by DK (stopped ${canceledRuns.length} active run(s), cleared queue). Auto-wakeup paused until next message.`;
  await env.PRAVAAH_KV.put("Calendar.txt", updatedCal.slice(0, 6000));

  let replyText = "Nothing was running on either GitHub repo right now, DK — all clear.";
  if (canceledRuns.length > 0) {
    const uniqueNames = [...new Set(canceledRuns)].join(", ");
    replyText = hadPendingTask
      ? `Canceled ${uniqueNames} and cleared your queued task, DK.`
      : `Canceled ${uniqueNames}, DK — nothing else is running now.`;
  } else if (hadPendingTask || unlockedItems > 0) {
    replyText = "Cleared your pending queue and reset active locks across both repos, DK — nothing is running now.";
  } else if (failedCancels.length > 0) {
    replyText = `Tried canceling ${failedCancels.join(", ")}, DK, but GitHub rejected the cancel call.`;
  }

  chatLog.push({ role: "PRAVAAH", text: replyText, ts: new Date().toISOString() });
  chatLog = trimChatHistory(chatLog, 25);
  await env.PRAVAAH_KV.put("whatsapp_log.json", JSON.stringify(chatLog));
  if (ctx) {
    ctx.waitUntil(pushOutboundMessageToDk(env, replyText, { source: "cancel" }));
  }

  return jsonResponse({
    ok: true,
    canceled: true,
    canceled_runs: canceledRuns,
    failed_cancels: failedCancels,
    cleared_pending_task: hadPendingTask,
    unlocked_items: unlockedItems,
    reply_whatsapp: replyText,
    next_wakeup_minutes: null,
    scheduled_for_utc: null,
    workflow_dispatched: false,
    dispatched_workflow: null,
    wakeup_scheduled: false
  });
}

async function cancelGitHubWorkflowRun(env, rawRepo, runId) {
  const { repo, token } = getGitHubAuthForRepo(env, rawRepo);
  if (!token || !repo || !runId) {
    return { ok: false, status: 0 };
  }
  const headers = {
    Authorization: `Bearer ${token}`,
    Accept: "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "Pravaah-Cloudflare-Worker"
  };

  const cancelUrl = `https://api.github.com/repos/${repo}/actions/runs/${runId}/cancel`;
  const resp = await fetch(cancelUrl, { method: "POST", headers });
  if (resp.status === 202 || resp.ok) {
    return { ok: true, status: resp.status };
  }

  const forceUrl = `https://api.github.com/repos/${repo}/actions/runs/${runId}/force-cancel`;
  const forceResp = await fetch(forceUrl, { method: "POST", headers });
  return { ok: forceResp.status === 202 || forceResp.ok, status: forceResp.status };
}

async function dispatchGitHubWorkflow(env, rawRepo, spec) {
  const { repo, token, tokenVar } = getGitHubAuthForRepo(env, rawRepo);
  const workflowFile = (spec?.workflow || env.GITHUB_WORKFLOW || "").trim();
  if (!token || !repo || !workflowFile) {
    const errMsg = `Missing GitHub config (repo=${repo || "empty"}, workflow=${workflowFile || "empty"}, tokenVar=${tokenVar})`;
    console.error("[PRAVAAH]", errMsg);
    return { ok: false, status: 0, error: errMsg, repo, workflow: workflowFile, tokenVar };
  }

  const allowedByWorkflow = {
    "trend-analyzer.yml": ["channel_pair", "niche", "instructions", "count"],
    "content-creator.yml": ["channel_pair", "prompt_id", "note"],
    "video-uploader.yml": [
      "channel_pair",
      "video_id",
      "prompt_id",
      "drive_file_id",
      "title",
      "caption",
      "hashtags",
      "platforms",
      "privacy"
    ],
    "insight-analyzer.yml": ["channel_pair", "lookback_days", "max_videos", "note"],
    "bouncy-creator.yml": ["video_id", "cli_args", "signature", "title", "caption"],
    "bouncy-uploader.yml": ["video_id", "drive_file_id", "yt_title", "yt_description", "ig_caption"]
  };
  const allowedKeys = allowedByWorkflow[workflowFile] || ["channel_pair", "note"];

  const cleanInputs = {};
  if (spec?.inputs && typeof spec.inputs === "object") {
    for (const key of allowedKeys) {
      if (spec.inputs[key] !== undefined && spec.inputs[key] !== null) {
        const rawVal = Array.isArray(spec.inputs[key])
          ? spec.inputs[key].join(" ")
          : String(spec.inputs[key]);
        cleanInputs[key] = rawVal.slice(0, 1200);
      }
    }
  }

  const endpoint = `https://api.github.com/repos/${repo}/actions/workflows/${workflowFile}/dispatches`;
  const resp = await fetch(endpoint, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "Pravaah-Cloudflare-Worker",
      "Content-Type": "application/json"
    },
    body: JSON.stringify({
      ref: spec?.ref || "main",
      inputs: cleanInputs
    })
  });

  const respText = await resp.text();
  const ok = resp.status === 204 || resp.ok;
  console.log(
    "[PRAVAAH] GitHub dispatch response:",
    JSON.stringify({ repo, workflowFile, tokenVar, status: resp.status, ok, body: respText })
  );
  return {
    ok,
    status: resp.status,
    error: ok ? null : `GitHub HTTP ${resp.status} on ${repo}/${workflowFile} (${tokenVar}): ${respText.slice(0, 180)}`,
    repo,
    workflow: workflowFile,
    tokenVar
  };
}

/* ============================================================================
   HELPERS, TIMER AUDIT, RECONCILIATION, OUTBOUND NOTIFIER & QSTASH SCHEDULER
============================================================================ */

function getActiveExecutionInfo(pendingTask, ghStatus, wakeupState) {
  const nowMs = Date.now();

  if (ghStatus?.active_runs?.length > 0) {
    const first = ghStatus.active_runs[0];
    return {
      busy: true,
      source: "github_actions",
      name: first.human_activity || `${first.repo}:${first.workflow_file || first.name}`,
      started_at: first.started_at_utc || ""
    };
  }

  const brainLockAt = wakeupState?.brain_busy_at || pendingTask?.worker_processing_at || "";
  if (brainLockAt && nowMs - Date.parse(brainLockAt) < 90 * 1000) {
    return {
      busy: true,
      source: "worker_brain",
      name: wakeupState?.brain_task_name || pendingTask?.active_request_name || pendingTask?.label || "Brain cycle execution",
      started_at: brainLockAt
    };
  }

  if (pendingTask?.awaiting_output_for && pendingTask?.requested_at_utc) {
    if (nowMs - Date.parse(pendingTask.requested_at_utc) < 3 * 60 * 1000) {
      return {
        busy: true,
        source: "awaiting_workflow",
        name: String(pendingTask.awaiting_output_for).slice(0, 100),
        started_at: pendingTask.requested_at_utc
      };
    }
  }

  return {
    busy: false,
    source: "",
    name: "",
    started_at: ""
  };
}

async function acquireBrainLock(env, wakeupState, pendingTask, requestName) {
  const nowIso = new Date().toISOString();
  wakeupState.brain_busy_at = nowIso;
  wakeupState.brain_task_name = requestName;
  pendingTask.worker_processing_at = nowIso;
  pendingTask.active_request_name = requestName;
  await Promise.all([
    env.PRAVAAH_KV.put("wakeup_state.json", JSON.stringify(wakeupState)),
    env.PRAVAAH_KV.put("pending_user_task.json", JSON.stringify(pendingTask))
  ]);
}

function inspectTimerState(wakeupState) {
  if (wakeupState && typeof wakeupState === "object" && wakeupState.paused) {
    return {
      has_valid_future_timer: true,
      seconds_until_next_wakeup: 0,
      reason: "Paused by DK cancel command"
    };
  }
  if (!wakeupState || typeof wakeupState !== "object" || !wakeupState.messageId || !wakeupState.scheduledFor) {
    return {
      has_valid_future_timer: false,
      seconds_until_next_wakeup: 0,
      reason: "No active QStash timer found in wakeup_state.json"
    };
  }
  const targetMs = Date.parse(wakeupState.scheduledFor);
  if (!Number.isFinite(targetMs)) {
    return {
      has_valid_future_timer: false,
      seconds_until_next_wakeup: 0,
      reason: "Invalid scheduledFor timestamp in wakeup_state.json"
    };
  }
  const diffMs = targetMs - Date.now();
  if (diffMs <= -2 * 60 * 1000) {
    return {
      has_valid_future_timer: false,
      seconds_until_next_wakeup: Math.round(diffMs / 1000),
      reason: `Previous timer went overdue by ${Math.round(Math.abs(diffMs) / 60000)} min(s)`
    };
  }
  return {
    has_valid_future_timer: true,
    seconds_until_next_wakeup: Math.round(diffMs / 1000),
    reason: "Valid timer active"
  };
}

async function pushOutboundMessageToDk(env, text, meta = {}) {
  const webhookUrl = (env.NOTIFY_WEBHOOK_URL || env.WHATSAPP_WEBHOOK_URL || "").trim();
  if (!webhookUrl || !text) return;
  const secret = (env.PRAVAAH_CALLBACK_SECRET || env.WORKER_SECRET || "").trim();
  try {
    await fetch(webhookUrl, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(secret ? { "X-Pravaah-Secret": secret } : {})
      },
      body: JSON.stringify({
        role: "PRAVAAH",
        to: "DK",
        text,
        ts: new Date().toISOString(),
        meta
      })
    });
  } catch (err) {
    console.error("[PRAVAAH] Outbound webhook push failed:", err);
  }
}

function classifyDkTask(text) {
  const clean = String(text || "").trim();
  const lower = clean.toLowerCase();
  const isBouncy = /\b(bouncy|balls|pair\s*2|pair2|2nd\s*(channel|video|repo)|second\s*(channel|video|repo)|sheet|harmonic)\b/i.test(lower);
  const targetPair = isBouncy ? "pair2" : "pair1";

  if (/^(hi|hello|hey|yo|sup|ok|okay|thanks|thank you|cool|nice|bro)[!.? ]*$/i.test(clean)) {
    return { isTask: false, targetPair, suggestedWorkflow: null, label: clean };
  }

  // Insight analyzer lives in Repo 1 (pair1) and inspects ALL pairs (pair1 + pair2)
  if (/\b(insight|insights|analytics|metrics|views|retention|stats|performance)\b/i.test(lower)) {
    return {
      isTask: true,
      targetPair: "pair1",
      suggestedWorkflow: "insight-analyzer.yml",
      label: "pull and analyze full-channel insights across all pairs"
    };
  }
  if (/\b(publish|upload|post)\b/i.test(lower)) {
    return {
      isTask: true,
      targetPair,
      suggestedWorkflow: isBouncy ? "bouncy-uploader.yml" : "video-uploader.yml",
      label: isBouncy ? "publish the next Bouncy video" : "publish the next reel"
    };
  }
  if (/\b(render|make a reel|create a reel|make video|create video|generate video|bouncy|balls)\b/i.test(lower)) {
    return {
      isTask: true,
      targetPair,
      suggestedWorkflow: isBouncy ? "bouncy-creator.yml" : "content-creator.yml",
      label: isBouncy ? "render a new Bouncy video" : "render a new reel"
    };
  }
  if (/\b(trend|trends|prompt|prompts|ideas)\b/i.test(lower)) {
    return { isTask: true, targetPair: "pair1", suggestedWorkflow: "trend-analyzer.yml", label: "generate fresh prompts" };
  }

  return { isTask: true, targetPair, suggestedWorkflow: null, label: clean.slice(0, 80) };
}

function buildBusyMessageForDk(ghStatus, taskLabel) {
  const first = ghStatus?.active_runs?.[0];
  const activity = first?.human_activity || "a task is currently running on GitHub Actions";
  return `Hold on DK, ${activity} right now — give it a minute and I'll ${taskLabel} as soon as it frees up.`;
}

function repairBouncyValueFlags(cliArgs) {
  const tokens = String(cliArgs || "").split(/\s+/).filter(Boolean);
  const out = [];

  for (let i = 0; i < tokens.length; i++) {
    const eq = tokens[i].indexOf("=");
    const flag = eq === -1 ? tokens[i] : tokens[i].slice(0, eq);
    if (!Object.hasOwn(BOUNCY_VALUE_FLAGS, flag)) {
      out.push(tokens[i]);
      continue;
    }

    const spec = BOUNCY_VALUE_FLAGS[flag];
    let value = eq === -1 ? "" : tokens[i].slice(eq + 1);
    if (eq === -1 && i + 1 < tokens.length && !tokens[i + 1].startsWith("--")) {
      value = tokens[++i];
    }
    value = value.replace(/^["']+|["']+$/g, "");

    if (!spec.valid.test(value)) {
      const repaired = spec.off && /^(false|off|no|none)$/i.test(value) ? spec.off : spec.fallback;
      console.log(`[PRAVAAH] Repaired Bouncy flag ${flag}: '${value}' -> '${repaired}'`);
      value = repaired;
    }
    out.push(flag, value);
  }

  return out.join(" ");
}

function enforceBouncyVideoSpec(cliArgs) {
  let args = String((Array.isArray(cliArgs) ? cliArgs.join(" ") : cliArgs) || "").trim();
  args = args
    .replace(/--(?:out|workers)(?![\w-])(?:=\S+|\s+(?!--)\S+)?/g, "")
    .replace(/--preview\b/g, "");

  args = repairBouncyValueFlags(args);

  if (!/--size\b/.test(args)) args += " --size 720x1280";
  if (!/--fps\b/.test(args)) args += " --fps 60";
  if (!/--crf\b/.test(args)) args += " --crf 18";
  return args.replace(/\s+/g, " ").trim();
}

function reconcilePipelineLocks(trendsState, nowMs) {
  let changed = false;
  const STALE_MS = 18 * 60 * 1000;

  for (const pair of Object.keys(trendsState.prompt_queues || {})) {
    if (!Array.isArray(trendsState.prompt_queues[pair])) continue;
    trendsState.prompt_queues[pair] = trendsState.prompt_queues[pair].map((p) => {
      if (p && p.status === "rendering") {
        const dispMs = p.dispatched_at ? Date.parse(p.dispatched_at) : 0;
        if (!dispMs || nowMs - dispMs > STALE_MS) {
          changed = true;
          const retries = Number(p.render_retries || 0) + 1;
          return {
            ...p,
            status: retries >= 3 ? "failed" : "queued",
            render_retries: retries,
            last_error: "Auto-unlocked stale rendering lock (>18m)"
          };
        }
      }
      return p;
    });
  }

  for (const pair of Object.keys(trendsState.store_room || {})) {
    if (!Array.isArray(trendsState.store_room[pair])) continue;
    trendsState.store_room[pair] = trendsState.store_room[pair].map((v) => {
      if (v && v.status === "publishing") {
        const dispMs = v.publishing_dispatched_at ? Date.parse(v.publishing_dispatched_at) : 0;
        if (!dispMs || nowMs - dispMs > STALE_MS) {
          changed = true;
          return {
            ...v,
            status: "ready_in_drive",
            last_publish_error: "Auto-unlocked stale publishing lock (>18m)"
          };
        }
      }
      return v;
    });
  }

  return changed;
}

function reconcileBouncyLocks(bouncyHistory, nowMs) {
  if (!Array.isArray(bouncyHistory)) return false;
  let changed = false;
  const STALE_MS = 18 * 60 * 1000;

  for (let i = bouncyHistory.length - 1; i >= 0; i--) {
    const item = bouncyHistory[i];
    if (item && item.status === "rendering") {
      const dispMs = item.dispatched_at_utc ? Date.parse(item.dispatched_at_utc) : 0;
      if (!dispMs || nowMs - dispMs > STALE_MS) {
        bouncyHistory.splice(i, 1);
        changed = true;
      }
    } else if (item && item.status === "uploading") {
      const upMs = item.upload_started_at_utc ? Date.parse(item.upload_started_at_utc) : 0;
      if (!upMs || nowMs - upMs > STALE_MS) {
        item.status = "ready_in_drive";
        delete item.upload_started_at_utc;
        changed = true;
      }
    }
  }
  return changed;
}

function reconcileDriveStoreRoom(trendsState, pair, liveDriveFiles) {
  if (!Array.isArray(liveDriveFiles)) return;
  const liveIds = new Set(liveDriveFiles.map((f) => f && f.drive_file_id).filter(Boolean));
  const roomList = Array.isArray(trendsState.store_room[pair]) ? trendsState.store_room[pair] : [];

  const updated = roomList.map((v) => {
    if (v && v.status === "ready_in_drive" && v.drive_file_id && !liveIds.has(v.drive_file_id)) {
      return { ...v, status: "missing_in_drive" };
    }
    return v;
  });

  const knownIds = new Set(updated.map((v) => v && v.drive_file_id).filter(Boolean));
  for (const df of liveDriveFiles) {
    if (!df || !df.drive_file_id || knownIds.has(df.drive_file_id)) continue;
    updated.push({
      video_id: `vid-sync-${df.drive_file_id.slice(0, 10)}`,
      prompt_id: "synced-from-drive",
      concept_title: String(df.name || "Synced Loop").replace(/\.mp4$/i, ""),
      drive_file_id: df.drive_file_id,
      drive_file_name: df.name || "",
      drive_link: df.web_view_link || "",
      status: "ready_in_drive",
      stored_at: df.created_time || new Date().toISOString()
    });
  }

  trendsState.store_room[pair] = updated.slice(-30);
}

function isExplicitCancelCommand(text) {
  const clean = String(text || "").trim();
  if (!clean) return false;
  if (/\b(don't|dont|do not|never|not|why|did|was|is it|should|would|could)\b/i.test(clean)) {
    return false;
  }
  return /^(please\s+)?(cancel|abort)(\s+(it|all|everything|now|this|that|action|actions|workflow|workflows|run|runs|task|tasks|reel|render|upload|publish|insights))?[.!? ]*$/i.test(
    clean
  );
}

async function scheduleNextWakeup(env, wakeUrl, delayMinutes) {
  const resp = await fetch(`https://qstash.upstash.io/v2/publish/${wakeUrl}`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.QSTASH_TOKEN.trim()}`,
      "Content-Type": "application/json",
      "Upstash-Delay": `${delayMinutes}m`
    },
    body: JSON.stringify({
      source: "qstash",
      text: `Scheduled wakeup after ${delayMinutes} minutes.`
    })
  });
  const respText = await resp.text();
  const data = safeJsonParse(respText, {});
  return { ok: resp.ok, messageId: data.messageId || null };
}

async function cancelQStashMessage(env, messageId) {
  try {
    await fetch(`https://qstash.upstash.io/v2/messages/${encodeURIComponent(messageId)}`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${env.QSTASH_TOKEN.trim()}` }
    });
  } catch {}
}

async function getOrInit(kv, key, fallback) {
  const existing = await kv.get(key);
  if (existing !== null) return existing;
  await kv.put(key, fallback);
  return fallback;
}

function safeJsonParse(str, fallback) {
  try {
    return JSON.parse(str);
  } catch {
    return fallback;
  }
}

function trimChatHistory(log, maxPerRole) {
  const dk = log.filter((m) => m.role === "DK").slice(-maxPerRole);
  const pravaah = log.filter((m) => m.role === "PRAVAAH").slice(-maxPerRole);
  return [...dk, ...pravaah].sort((a, b) => a.ts.localeCompare(b.ts));
}

function corsHeaders() {
  return {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Authorization, X-Pravaah-Secret"
  };
}

function jsonResponse(obj, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: {
      "Content-Type": "application/json",
      ...corsHeaders()
    }
  });
}