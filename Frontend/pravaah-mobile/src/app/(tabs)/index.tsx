import React, { useMemo } from "react";
import { View, Pressable } from "react-native";
import { router } from "expo-router";
import { Screen, Card, Txt, Chip, Kicker, Section, Empty } from "../../components/ui";
import { Orbit, Timeline, TLMark, useNow } from "../../components/charts";
import { Icon } from "../../components/icons";
import { useTheme } from "../../lib/theme";
import { useStore } from "../../lib/store";
import { PAIRS, PAIR_META, calendarLines, headline } from "../../lib/derive";
import { ago, clock, compact, dayKey, dur, parseTs } from "../../lib/format";
import { BG_INTERVAL_MIN } from "../../lib/sync";

export default function PulseScreen() {
  const t = useTheme();
  const now = useNow(15000);
  const snap = useStore((s) => s.snap);
  const prefs = useStore((s) => s.prefs);
  const meta = useStore((s) => s.meta);
  const usage = useStore((s) => s.usage);
  const bgStatus = useStore((s) => s.bgStatus);

  const activeRuns = useMemo(() => {
    if (!snap) return [];
    return [...snap.repos.pair1.active, ...snap.repos.pair2.active];
  }, [snap]);

  const isBusy = Boolean(snap?.active.busy || activeRuns.length > 0 || snap?.awaiting);
  const queue = snap?.queue || [];

  const wakeAt = snap?.wakeup.scheduledFor ?? null;
  const wakeFrom = useMemo(() => {
    if (!snap || !wakeAt) return null;
    const delayMs = (snap.wakeup.delayMin || 30) * 60000;
    return snap.wakeup.lastCycleAt && snap.wakeup.lastCycleAt < wakeAt ? snap.wakeup.lastCycleAt : wakeAt - delayMs;
  }, [snap, wakeAt]);

  const bgFrom = prefs.bgSync ? (meta.lastBgAt ?? snap?.syncedAt ?? null) : null;
  const bgAt = prefs.bgSync && bgFrom ? bgFrom + BG_INTERVAL_MIN * 60000 : null;

  const marks = useMemo<TLMark[]>(() => {
    const list: TLMark[] = [];
    if (snap) {
      for (const d of snap.dispatches) if (d.t) list.push({ t: d.t, kind: "dispatch" });
      for (const v of snap.videos) {
        const ts = v.publishedAt ?? v.at;
        if (ts) list.push({ t: ts, kind: "video" });
      }
      for (const m of snap.chat) if (m.ts) list.push({ t: m.ts, kind: "chat" });
      for (const p of PAIRS) {
        const it = parseTs(snap.insights[p]?.collected_at_utc);
        if (it) list.push({ t: it, kind: "insight" });
      }
      if (wakeAt && !snap.wakeup.paused) list.push({ t: wakeAt, kind: "wake" });
    }
    if (bgAt) list.push({ t: bgAt, kind: "bg" });
    return list;
  }, [snap, wakeAt, bgAt]);

  const today = usage[dayKey(now)] || { bg: 0, manual: 0, launch: 0, chat: 0 };
  const todayTotal = today.bg + today.manual + today.launch + today.chat;
  const idlePerDay = prefs.bgSync ? Math.round((24 * 60) / BG_INTERVAL_MIN) : 0;

  const calLines = useMemo(() => calendarLines(snap?.calendar || "").slice(-5).reverse(), [snap?.calendar]);

  const wakeLabel = snap?.wakeup.paused
    ? "paused by cancel"
    : wakeAt
      ? `at ${clock(wakeAt)} IST`
      : snap?.audit.reason
        ? snap.audit.reason.slice(0, 26)
        : "tap yellow ball to sync";

  return (
    <Screen index="01" title="Heartbeat">
      {/* Live / Busy execution status (strictly from last refresh) */}
      {isBusy || queue.length > 0 ? (
        <Card tone="yellow" style={{ marginBottom: 14 }}>
          <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
            <Chip label={isBusy ? "ACTIVE ON WORKER" : "QUEUED"} color={t.yellow} bg={t.onYellow} icon="bolt" />
            <Txt w="m" size={11} color={t.onYellow} style={{ opacity: 0.75 }}>
              as of {ago(snap?.syncedAt ?? null, now)}
            </Txt>
          </View>
          {snap?.active.busy ? (
            <Txt w="b" size={18} color={t.onYellow} style={{ marginTop: 10 }}>
              {snap.active.name || "Running workflow"}
            </Txt>
          ) : null}
          {activeRuns.map((r, i) => (
            <View key={`${r.wf}-${i}`} style={{ marginTop: 8, paddingTop: 8, borderTopWidth: 1, borderTopColor: "rgba(10,20,64,0.14)" }}>
              <Txt w="s" size={13} color={t.onYellow}>{r.activity || r.wf}</Txt>
              <Txt size={12} color={t.onYellow} style={{ opacity: 0.72, marginTop: 2 }}>
                {r.wf} {r.elapsed != null ? `· ${r.elapsed}m elapsed` : ""}
              </Txt>
            </View>
          ))}
          {snap?.awaiting ? (
            <View style={{ marginTop: 8, paddingTop: 8, borderTopWidth: 1, borderTopColor: "rgba(10,20,64,0.14)" }}>
              <Txt w="s" size={13} color={t.onYellow}>Awaiting callback: {snap.awaiting.label}</Txt>
              <Txt size={11} color={t.onYellow} style={{ opacity: 0.72 }}>started {ago(snap.awaiting.at, now)}</Txt>
            </View>
          ) : null}
          {queue.length > 0 ? (
            <View style={{ marginTop: 10, padding: 12, borderRadius: 16, backgroundColor: "rgba(10,20,64,0.10)" }}>
              <Txt w="b" size={11} color={t.onYellow} style={{ letterSpacing: 1 }}>NEXT IN QUEUE ({queue.length})</Txt>
              {queue.slice(0, 3).map((q, i) => (
                <Txt key={q.id} w="m" size={13} color={t.onYellow} style={{ marginTop: 4 }} numberOfLines={1}>
                  {i + 1}. {q.label} {q.pair ? `(${q.pair})` : ""}
                </Txt>
              ))}
            </View>
          ) : null}
          <Txt size={11} color={t.onYellow} style={{ opacity: 0.72, marginTop: 10 }}>
            Pull down or tap the yellow ball to refresh — zero background spam while open.
          </Txt>
        </Card>
      ) : snap ? (
        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingHorizontal: 14, paddingVertical: 11, borderRadius: 18, backgroundColor: t.card, borderWidth: 1, borderColor: t.line, marginBottom: 14 }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
            <View style={{ width: 9, height: 9, borderRadius: 5, backgroundColor: t.green }} />
            <Txt w="s" size={13}>Both runners idle · Standing by</Txt>
          </View>
          <Txt size={11} color={t.sub}>manual sync</Txt>
        </View>
      ) : null}

      {/* Twin-Orbit Wakeup Hero */}
      <Card style={{ alignItems: "center", paddingVertical: 22 }}>
        <View style={{ width: "100%", flexDirection: "row", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
          <Kicker>DUAL ORBIT CLOCK</Kicker>
          <Chip
            label={snap?.wakeup.paused ? "Paused" : snap?.audit.valid ? "Timer OK" : snap ? "Check Timer" : "Waiting"}
            color={snap?.wakeup.paused ? t.yellow : snap?.audit.valid ? t.green : t.red}
            bg={t.card2}
          />
        </View>

        <Orbit
          wakeFrom={wakeFrom}
          wakeAt={wakeAt}
          bgFrom={bgFrom}
          bgAt={bgAt}
          paused={Boolean(snap?.wakeup.paused)}
          label={wakeLabel}
        />

        <View style={{ flexDirection: "row", gap: 10, marginTop: 14, width: "100%" }}>
          <View style={{ flex: 1, backgroundColor: t.card2, borderRadius: 16, padding: 12 }}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
              <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: t.yellow }} />
              <Txt w="s" size={11} color={t.sub}>WORKER CYCLE</Txt>
            </View>
            <Txt w="b" size={15} style={{ marginTop: 4 }}>
              {snap?.wakeup.lastCycleAt ? ago(snap.wakeup.lastCycleAt, now) : "—"}
            </Txt>
            <Txt size={11} color={t.sub} numberOfLines={1}>
              {snap?.wakeup.delayMin ? `${snap.wakeup.delayMin}m cadence` : "QStash timer"}
            </Txt>
          </View>

          <View style={{ flex: 1, backgroundColor: t.card2, borderRadius: 16, padding: 12 }}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
              <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: t.cobalt }} />
              <Txt w="s" size={11} color={t.sub}>PHONE READ</Txt>
            </View>
            <Txt w="b" size={15} style={{ marginTop: 4 }}>
              {prefs.bgSync ? (bgAt ? `in ${dur(Math.max(0, (bgAt - now) / 1000))}` : `~${BG_INTERVAL_MIN}m`) : "Off"}
            </Txt>
            <Txt size={11} color={t.sub} numberOfLines={1}>
              {meta.lastBgAt ? `last ${ago(meta.lastBgAt, now)}` : bgStatus}
            </Txt>
          </View>
        </View>

        {snap?.wakeup.timerError ? (
          <View style={{ width: "100%", marginTop: 10, padding: 10, borderRadius: 12, backgroundColor: "rgba(255,92,122,0.12)" }}>
            <Txt size={12} color={t.red}>Timer error: {snap.wakeup.timerError}</Txt>
          </View>
        ) : null}
      </Card>

      {/* Dual Channel Pulse */}
      <Section title="Channel Empire" right={<Pressable onPress={() => router.push("/stats")}><Txt w="s" size={12} color={t.cobalt}>Full dashboard →</Txt></Pressable>}>
        <View style={{ flexDirection: "row", gap: 12 }}>
          {PAIRS.map((p) => {
            const m = PAIR_META[p];
            const hl = headline(snap?.insights[p]);
            const repo = snap?.repos[p];
            const busy = Boolean(repo?.active.length);
            const readyCount = (snap?.videos || []).filter((v) => v.pair === p && v.status === "ready_in_drive").length;
            const totalViews = hl ? hl.ytViews + hl.igViews : null;
            const isP1 = p === "pair1";
            return (
              <Card
                key={p}
                tone={isP1 ? "cobalt" : "card"}
                style={{ flex: 1, padding: 16 }}
                onPress={() => router.push({ pathname: "/stats", params: { pair: p } })}
              >
                <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
                  <Txt w="b" size={11} color={isP1 ? "#DDE6FF" : t.yellow} style={{ letterSpacing: 1.2 }}>
                    {m.short} · @{m.handle}
                  </Txt>
                  <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: busy ? t.yellow : repo?.known ? t.green : t.faint }} />
                </View>

                <Txt w="b" size={30} color={isP1 ? "#FFFFFF" : t.text} style={{ marginTop: 10 }}>
                  {totalViews != null ? compact(totalViews) : "—"}
                </Txt>
                <Txt size={11} color={isP1 ? "#C7D6FF" : t.sub}>total views (YT + IG)</Txt>

                <View style={{ flexDirection: "row", gap: 10, marginTop: 12, paddingTop: 10, borderTopWidth: 1, borderTopColor: isP1 ? "rgba(255,255,255,0.16)" : t.line }}>
                  <View style={{ flex: 1 }}>
                    <Txt w="b" size={13} color={isP1 ? "#FFFFFF" : t.text}>{hl ? compact(hl.ytViews) : "—"}</Txt>
                    <Txt size={10} color={isP1 ? "#C7D6FF" : t.sub}>YT · {hl?.ytSubs ?? 0} sub</Txt>
                  </View>
                  <View style={{ flex: 1 }}>
                    <Txt w="b" size={13} color={isP1 ? "#FFFFFF" : t.text}>{hl ? (hl.igViews > 0 ? compact(hl.igViews) : `${hl.igLikes} ♥`) : "—"}</Txt>
                    <Txt size={10} color={isP1 ? "#C7D6FF" : t.sub}>IG · {hl?.igFollowers ?? 0} fol</Txt>
                  </View>
                </View>

                <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", marginTop: 10 }}>
                  <Txt w="m" size={11} color={isP1 ? t.yellow : t.cobalt}>
                    {busy ? "Running…" : `${readyCount} in Drive`}
                  </Txt>
                  <Txt size={11} color={isP1 ? "#DDE6FF" : t.sub}>→</Txt>
                </View>
              </Card>
            );
          })}
        </View>
      </Section>

      {/* 24h Activity Rail */}
      <Section title="24h Signal Rail" right={<Txt size={11} color={t.sub}>18h past · 6h ahead</Txt>}>
        <Card style={{ paddingVertical: 14 }}>
          <Timeline marks={marks} />
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 12, marginTop: 4 }}>
            {[
              { c: t.yellow, l: "Wakeup / Video" },
              { c: t.cobalt, l: "Dispatch / BG" },
              { c: t.green, l: "Insights" },
              { c: t.sub, l: "Chat" },
            ].map((k) => (
              <View key={k.l} style={{ flexDirection: "row", alignItems: "center", gap: 5 }}>
                <View style={{ width: 7, height: 7, borderRadius: 4, backgroundColor: k.c }} />
                <Txt size={11} color={t.sub}>{k.l}</Txt>
              </View>
            ))}
          </View>
        </Card>
      </Section>

      {/* Request Budget */}
      <Section title="Cloudflare Request Budget" right={<Pressable onPress={() => router.push("/settings")}><Txt w="s" size={12} color={t.cobalt}>Configure →</Txt></Pressable>}>
        <Card onPress={() => router.push("/settings")}>
          <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
            <View>
              <Txt w="b" size={26}>{idlePerDay} <Txt w="m" size={14} color={t.sub}>req / day idle</Txt></Txt>
              <Txt size={12} color={t.sub} style={{ marginTop: 2 }}>
                {prefs.bgSync ? `1 read every ${BG_INTERVAL_MIN} min · 0 foreground polling` : "Background sync off · strictly manual refresh"}
              </Txt>
            </View>
            <View style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: t.card2, alignItems: "center", justifyContent: "center" }}>
              <Icon name="bell" size={20} color={prefs.bgSync ? t.yellow : t.sub} />
            </View>
          </View>
          <View style={{ flexDirection: "row", gap: 8, marginTop: 14 }}>
            {[
              { k: "TODAY", v: todayTotal },
              { k: "BG", v: today.bg },
              { k: "REFRESH", v: today.manual + today.launch },
              { k: "CHAT", v: today.chat },
            ].map((b) => (
              <View key={b.k} style={{ flex: 1, backgroundColor: t.card2, borderRadius: 12, paddingVertical: 8, alignItems: "center" }}>
                <Txt w="b" size={15}>{b.v}</Txt>
                <Txt size={10} color={t.sub}>{b.k}</Txt>
              </View>
            ))}
          </View>
        </Card>
      </Section>

      {/* Calendar Heartbeat */}
      <Section title="Brain Heartbeat Log">
        {calLines.length ? (
          <Card>
            {calLines.map((line, i) => (
              <View key={i} style={{ flexDirection: "row", gap: 10, paddingVertical: 7, borderTopWidth: i ? 1 : 0, borderTopColor: t.line }}>
                <View style={{ width: 7, height: 7, borderRadius: 4, backgroundColor: i === 0 ? t.yellow : t.cobalt, marginTop: 6 }} />
                <Txt size={13} color={i === 0 ? t.text : t.sub} style={{ flex: 1, lineHeight: 19 }}>{line}</Txt>
              </View>
            ))}
          </Card>
        ) : (
          <Empty text="Tap the yellow refresh button above to pull live state from your Cloudflare Worker." />
        )}
      </Section>
    </Screen>
  );
}
