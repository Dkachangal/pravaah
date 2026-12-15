import React, { useMemo, useState } from "react";
import { View, Pressable, Linking } from "react-native";
import { useLocalSearchParams } from "expo-router";
import * as Haptics from "expo-haptics";
import { Screen, Card, Txt, Chip, Kicker, Section, Empty } from "../../components/ui";
import { Bars, Gauge, Spark } from "../../components/charts";
import { Icon } from "../../components/icons";
import { useTheme } from "../../lib/theme";
import { useStore } from "../../lib/store";
import { PAIRS, PAIR_META, Pair, headline } from "../../lib/derive";
import { ago, compact, dayStamp, parseTs, pct } from "../../lib/format";

type Filter = "all" | Pair;
const GOAL = 100000;

export default function StatsScreen() {
  const t = useTheme();
  const params = useLocalSearchParams<{ pair?: string }>();
  const paramFilter: Filter = params.pair === "pair1" || params.pair === "pair2" ? params.pair : "all";
  const [picked, setPicked] = useState<{ forParam?: string; value: Filter } | null>(null);
  const filter: Filter = picked && picked.forParam === params.pair ? picked.value : paramFilter;
  const [platform, setPlatform] = useState<"yt" | "ig">("yt");
  const [sortBy, setSortBy] = useState<"views" | "recent" | "low">("views");

  const snap = useStore((s) => s.snap);
  const history = useStore((s) => s.history);

  const selectedPairs = useMemo<Pair[]>(() => (filter === "all" ? PAIRS : [filter]), [filter]);
  const activeIns = filter === "all" ? null : snap?.insights[filter];

  const agg = useMemo(() => {
    let ytViews = 0, ytSubs = 0, ytVideos = 0, ytLikes = 0;
    let igViews = 0, igFollowers = 0, igPosts = 0, igReach = 0, igLikes = 0;
    let collectedAt: number | null = null;
    let ytRetention: number | null = null;
    let ytAvgDur: number | null = null;
    let igWatch: number | null = null;
    const ytWarnings: string[] = [];
    const igWarnings: string[] = [];

    for (const p of selectedPairs) {
      const i = snap?.insights[p];
      const h = headline(i);
      if (!i || !h) continue;
      ytViews += h.ytViews; ytSubs += h.ytSubs; ytVideos += h.ytVideos; ytLikes += h.ytLikes;
      igViews += h.igViews; igFollowers += h.igFollowers; igPosts += h.igPosts; igReach += h.igReach; igLikes += h.igLikes;
      const ct = parseTs(i.collected_at_utc);
      if (ct && (!collectedAt || ct > collectedAt)) collectedAt = ct;
      if (h.ytRetention != null && ytRetention == null) ytRetention = Number(h.ytRetention);
      if (h.ytAvgDur != null && ytAvgDur == null) ytAvgDur = Number(h.ytAvgDur);
      if (h.igWatch != null && Number(h.igWatch) > 0 && igWatch == null) igWatch = Number(h.igWatch);
      for (const w of i.youtube?.warnings || []) ytWarnings.push(`${PAIR_META[p].short}: ${w}`);
      for (const w of i.instagram?.warnings || []) igWarnings.push(`${PAIR_META[p].short}: ${w}`);
    }
    const ytAvg = ytVideos ? ytViews / ytVideos : 0;
    const igAvg = igPosts ? igViews / igPosts : 0;
    const ytLikeRate = ytViews ? (ytLikes / ytViews) * 100 : 0;
    return {
      ytViews, ytSubs, ytVideos, ytLikes, ytAvg, ytLikeRate, ytRetention, ytAvgDur, ytWarnings,
      igViews, igFollowers, igPosts, igReach, igLikes, igAvg, igWatch, igWarnings,
      total: ytViews + igViews, collectedAt,
    };
  }, [snap, selectedPairs]);

  const sparkValues = useMemo(() => {
    if (filter !== "all") return (history[filter] || []).map((x) => x.yt + x.ig);
    const byT = new Map<number, number>();
    for (const p of PAIRS) for (const pt of history[p] || []) byT.set(pt.t, (byT.get(pt.t) || 0) + pt.yt + pt.ig);
    return [...byT.entries()].sort((a, b) => a[0] - b[0]).map((x) => x[1]);
  }, [history, filter]);

  const mediaRows = useMemo(() => {
    const out: {
      id: string; pair: Pair; title: string; views: number; likes: number; metric: string; ts: number; url: string;
    }[] = [];
    for (const p of selectedPairs) {
      const i = snap?.insights[p];
      if (!i) continue;
      if (platform === "yt") {
        for (const v of i.youtube?.videos || []) {
          out.push({
            id: String(v.id), pair: p, title: String(v.title || v.id),
            views: Number(v.views || 0), likes: Number(v.likes || 0),
            metric: v.avg_view_percentage != null ? `${Number(v.avg_view_percentage).toFixed(0)}% ret` : `${Number(v.like_rate_pct || 0).toFixed(1)}% ♥`,
            ts: parseTs(v.published_at) || 0,
            url: `https://www.youtube.com/shorts/${v.id}`,
          });
        }
      } else {
        for (const m of i.instagram?.media || []) {
          const cap = String(m.caption_preview || "").split("\n")[0].trim() || `Reel ${m.id}`;
          out.push({
            id: String(m.id), pair: p, title: cap,
            views: Number(m.views || 0), likes: Number(m.likes || 0),
            metric: Number(m.avg_watch_time_sec || 0) > 0 ? `${Number(m.avg_watch_time_sec).toFixed(1)}s watch` : `${Number(m.likes || 0)} likes`,
            ts: parseTs(m.timestamp) || 0,
            url: `https://www.instagram.com/${PAIR_META[p].handle}/`,
          });
        }
      }
    }
    const metricVal = (x: typeof out[number]) => (platform === "ig" && agg.igViews === 0 ? x.likes : x.views);
    if (sortBy === "views") out.sort((a, b) => metricVal(b) - metricVal(a));
    else if (sortBy === "low") out.sort((a, b) => metricVal(a) - metricVal(b));
    else out.sort((a, b) => b.ts - a.ts);
    return out;
  }, [snap, selectedPairs, platform, sortBy, agg.igViews]);

  const barSeries = useMemo(() => {
    const chrono = mediaRows.slice().sort((a, b) => a.ts - b.ts).slice(-18);
    const useLikes = platform === "ig" && agg.igViews === 0;
    return {
      useLikes,
      values: chrono.map((x) => (useLikes ? x.likes : x.views)),
      labels: chrono.length ? [dayStamp(chrono[0].ts), dayStamp(chrono[chrono.length - 1].ts)] : [],
    };
  }, [mediaRows, platform, agg.igViews]);

  const targetTotal = filter === "all" ? GOAL * 4 : GOAL * 2;
  const goalPct = Math.min(100, (agg.total / targetTotal) * 100);
  const ytShare = agg.total > 0 ? (agg.ytViews / agg.total) * 100 : 50;

  const analysisList = useMemo(() => {
    return selectedPairs
      .map((p) => ({ pair: p, a: snap?.insights[p]?.analysis }))
      .filter((x) => x.a && (x.a.executive_diagnosis || x.a.winning_formulas?.length));
  }, [snap, selectedPairs]);

  const switchFilter = (f: Filter) => {
    Haptics.selectionAsync().catch(() => {});
    setPicked({ forParam: params.pair, value: f });
  };

  return (
    <Screen index="02" title="Stats">
      {/* Pair Filter Pill */}
      <View style={{ flexDirection: "row", backgroundColor: t.card, borderRadius: 20, padding: 4, borderWidth: 1, borderColor: t.line, marginBottom: 14 }}>
        {([
          { k: "all", l: "All 4" },
          { k: "pair1", l: "P1 · loop.smooth" },
          { k: "pair2", l: "P2 · balls.bouncy" },
        ] as { k: Filter; l: string }[]).map((tab) => {
          const on = filter === tab.k;
          return (
            <Pressable
              key={tab.k}
              onPress={() => switchFilter(tab.k)}
              style={{ flex: 1, paddingVertical: 10, borderRadius: 16, backgroundColor: on ? t.yellow : "transparent", alignItems: "center" }}
            >
              <Txt w={on ? "b" : "m"} size={12} color={on ? t.onYellow : t.sub} numberOfLines={1}>{tab.l}</Txt>
            </Pressable>
          );
        })}
      </View>

      {!snap || (!snap.insights.pair1 && !snap.insights.pair2) ? (
        <Empty text="No saved insights yet. Refresh to pull the latest saved Pair 1 & Pair 2 insights from Cloudflare KV." />
      ) : (
        <>
          {/* Hero Combined Card */}
          <Card tone="cobalt" style={{ padding: 20 }}>
            <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
              <Kicker color="#C7D6FF">
                {filter === "all" ? "EMPIRE TOTAL VIEWS" : `@${PAIR_META[filter].handle} VIEWS`}
              </Kicker>
              <Txt size={11} color="#C7D6FF">
                {agg.collectedAt ? `pulled ${ago(agg.collectedAt)}` : ""}
              </Txt>
            </View>

            <View style={{ flexDirection: "row", alignItems: "baseline", gap: 10, marginTop: 8 }}>
              <Txt w="b" size={46} color="#FFFFFF" style={{ lineHeight: 50 }}>{compact(agg.total)}</Txt>
              <Txt w="s" size={14} color={t.yellow}>
                {agg.ytVideos + agg.igPosts} posts
              </Txt>
            </View>

            {/* YT vs IG split bar */}
            <View style={{ height: 8, borderRadius: 4, backgroundColor: "rgba(255,255,255,0.18)", overflow: "hidden", flexDirection: "row", marginTop: 14 }}>
              <View style={{ width: `${ytShare}%`, backgroundColor: t.yellow }} />
              <View style={{ flex: 1, backgroundColor: t.pink }} />
            </View>
            <View style={{ flexDirection: "row", justifyContent: "space-between", marginTop: 6 }}>
              <Txt w="m" size={12} color={t.yellow}>YT {compact(agg.ytViews)} ({ytShare.toFixed(0)}%)</Txt>
              <Txt w="m" size={12} color="#FFD1E8">IG {compact(agg.igViews)} ({(100 - ytShare).toFixed(0)}%)</Txt>
            </View>

            {/* 100K per channel target */}
            <View style={{ marginTop: 14, paddingTop: 12, borderTopWidth: 1, borderTopColor: "rgba(255,255,255,0.16)" }}>
              <View style={{ flexDirection: "row", justifyContent: "space-between", marginBottom: 6 }}>
                <Txt size={11} color="#DDE6FF">100K/ch target ({compact(targetTotal)} total)</Txt>
                <Txt w="b" size={11} color={t.yellow}>{goalPct.toFixed(1)}%</Txt>
              </View>
              <View style={{ height: 6, borderRadius: 3, backgroundColor: "rgba(10,20,64,0.35)", overflow: "hidden" }}>
                <View style={{ width: `${Math.max(2, goalPct)}%`, height: "100%", backgroundColor: t.yellow, borderRadius: 3 }} />
              </View>
            </View>

            {sparkValues.length >= 2 ? (
              <View style={{ marginTop: 12 }}>
                <Spark values={sparkValues} color={t.yellow} height={46} />
              </View>
            ) : null}
          </Card>

          {/* YouTube & Instagram Cards */}
          <Section title="Platform Telemetry">
            <View style={{ gap: 12 }}>
              {/* YouTube */}
              <Card>
                <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
                  <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
                    <View style={{ width: 32, height: 32, borderRadius: 10, backgroundColor: "rgba(255,92,122,0.15)", alignItems: "center", justifyContent: "center" }}>
                      <Icon name="yt" size={18} color={t.red} />
                    </View>
                    <View>
                      <Txt w="b" size={16}>YouTube Shorts</Txt>
                      <Txt size={11} color={t.sub}>{agg.ytVideos} shorts · {agg.ytSubs} subscribers</Txt>
                    </View>
                  </View>
                  <Txt w="b" size={24}>{compact(agg.ytViews)}</Txt>
                </View>

                <View style={{ flexDirection: "row", gap: 8, marginTop: 14 }}>
                  {[
                    { k: "AVG / VID", v: compact(agg.ytAvg) },
                    { k: "LIKES", v: compact(agg.ytLikes) },
                    { k: "LIKE RATE", v: pct(agg.ytLikeRate, 2) },
                  ].map((m) => (
                    <View key={m.k} style={{ flex: 1, backgroundColor: t.card2, borderRadius: 14, padding: 10 }}>
                      <Txt w="b" size={15}>{m.v}</Txt>
                      <Txt size={10} color={t.sub}>{m.k}</Txt>
                    </View>
                  ))}
                </View>

                {agg.ytRetention != null || agg.ytAvgDur != null ? (
                  <View style={{ flexDirection: "row", justifyContent: "space-around", marginTop: 16 }}>
                    <Gauge value={agg.ytRetention} max={100} label="Avg Retention" color={t.yellow} />
                    <Gauge value={agg.ytAvgDur} max={25} label="Avg Sec Watched" color={t.cobalt} />
                  </View>
                ) : null}

                {agg.ytWarnings.length ? (
                  <View style={{ marginTop: 12, padding: 10, borderRadius: 12, backgroundColor: t.card2 }}>
                    <Txt size={11} color={t.yellow}>{agg.ytWarnings.join(" · ")}</Txt>
                  </View>
                ) : null}
              </Card>

              {/* Instagram */}
              <Card>
                <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
                  <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
                    <View style={{ width: 32, height: 32, borderRadius: 10, backgroundColor: "rgba(255,126,182,0.16)", alignItems: "center", justifyContent: "center" }}>
                      <Icon name="ig" size={18} color={t.pink} />
                    </View>
                    <View>
                      <Txt w="b" size={16}>Instagram Reels</Txt>
                      <Txt size={11} color={t.sub}>{agg.igPosts} reels · {agg.igFollowers} followers</Txt>
                    </View>
                  </View>
                  <Txt w="b" size={24}>{agg.igViews > 0 ? compact(agg.igViews) : `${agg.igLikes} ♥`}</Txt>
                </View>

                <View style={{ flexDirection: "row", gap: 8, marginTop: 14 }}>
                  {[
                    { k: "REACH", v: agg.igReach > 0 ? compact(agg.igReach) : "—" },
                    { k: "LIKES", v: compact(agg.igLikes) },
                    { k: "AVG WATCH", v: agg.igWatch ? `${agg.igWatch.toFixed(1)}s` : "—" },
                  ].map((m) => (
                    <View key={m.k} style={{ flex: 1, backgroundColor: t.card2, borderRadius: 14, padding: 10 }}>
                      <Txt w="b" size={15}>{m.v}</Txt>
                      <Txt size={10} color={t.sub}>{m.k}</Txt>
                    </View>
                  ))}
                </View>

                {agg.igWatch != null ? (
                  <View style={{ flexDirection: "row", justifyContent: "space-around", marginTop: 16 }}>
                    <Gauge value={agg.igWatch} max={20} label="Watch Time (s)" color={t.pink} />
                    <Gauge
                      value={activeIns?.instagram?.accountWindow?.accounts_engaged ?? (agg.igLikes + agg.igFollowers)}
                      max={Math.max(100, (activeIns?.instagram?.accountWindow?.accounts_engaged ?? 0) * 1.4)}
                      label="Engaged"
                      color={t.cobalt}
                    />
                  </View>
                ) : null}

                {agg.igWarnings.length ? (
                  <View style={{ marginTop: 12, padding: 10, borderRadius: 12, backgroundColor: t.card2 }}>
                    <Txt size={11} color={t.yellow}>{agg.igWarnings.join(" · ")}</Txt>
                  </View>
                ) : null}
              </Card>
            </View>
          </Section>

          {/* Views Bar Chart + Video Leaderboard */}
          <Section
            title="Video Velocity"
            right={
              <View style={{ flexDirection: "row", gap: 6 }}>
                {(["yt", "ig"] as const).map((k) => (
                  <Pressable
                    key={k}
                    onPress={() => setPlatform(k)}
                    style={{ paddingHorizontal: 10, paddingVertical: 5, borderRadius: 99, backgroundColor: platform === k ? t.cobalt : t.card2 }}
                  >
                    <Txt w="b" size={11} color={platform === k ? "#fff" : t.sub}>{k.toUpperCase()}</Txt>
                  </Pressable>
                ))}
              </View>
            }
          >
            <Card>
              <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
                <Txt w="s" size={13}>
                  {barSeries.useLikes ? "Likes per Reel (chronological)" : `Views per ${platform === "yt" ? "Short" : "Reel"} (chronological)`}
                </Txt>
                <Txt size={11} color={t.sub}>{barSeries.values.length} items</Txt>
              </View>
              {barSeries.values.length ? (
                <Bars values={barSeries.values} labels={barSeries.labels} highlight={t.yellow} />
              ) : (
                <Empty text="No media data in this view." />
              )}

              {/* Sort pills */}
              <View style={{ flexDirection: "row", gap: 8, marginTop: 16, marginBottom: 8 }}>
                {([
                  { k: "views", l: "Top" },
                  { k: "recent", l: "Recent" },
                  { k: "low", l: "Stalled" },
                ] as const).map((s) => (
                  <Pressable
                    key={s.k}
                    onPress={() => setSortBy(s.k)}
                    style={{ paddingHorizontal: 12, paddingVertical: 6, borderRadius: 99, backgroundColor: sortBy === s.k ? t.yellow : t.card2 }}
                  >
                    <Txt w="b" size={11} color={sortBy === s.k ? t.onYellow : t.sub}>{s.l}</Txt>
                  </Pressable>
                ))}
              </View>

              {mediaRows.slice(0, 12).map((row, idx) => (
                <Pressable
                  key={`${row.pair}-${row.id}-${idx}`}
                  onPress={() => Linking.openURL(row.url).catch(() => {})}
                  style={{ flexDirection: "row", alignItems: "center", gap: 10, paddingVertical: 10, borderTopWidth: idx ? 1 : 0, borderTopColor: t.line }}
                >
                  <View style={{ width: 26, height: 26, borderRadius: 13, backgroundColor: idx === 0 && sortBy === "views" ? t.yellow : t.card2, alignItems: "center", justifyContent: "center" }}>
                    <Txt w="b" size={11} color={idx === 0 && sortBy === "views" ? t.onYellow : t.sub}>{idx + 1}</Txt>
                  </View>
                  <View style={{ flex: 1 }}>
                    <Txt w="m" size={13} numberOfLines={1}>{row.title}</Txt>
                    <Txt size={11} color={t.sub}>
                      {PAIR_META[row.pair].short} · {dayStamp(row.ts)} · {row.metric}
                    </Txt>
                  </View>
                  <View style={{ alignItems: "flex-end" }}>
                    <Txt w="b" size={14} color={row.views >= 1000 ? t.yellow : t.text}>
                      {barSeries.useLikes ? `${row.likes} ♥` : compact(row.views)}
                    </Txt>
                    {!barSeries.useLikes ? <Txt size={10} color={t.sub}>{row.likes} ♥</Txt> : null}
                  </View>
                </Pressable>
              ))}
            </Card>
          </Section>

          {/* AI Strategic Diagnosis */}
          {analysisList.length ? (
            <Section title="AI Strategy & Autopsies">
              <View style={{ gap: 12 }}>
                {analysisList.map(({ pair, a }) => (
                  <Card key={pair}>
                    <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
                      <Chip label={`${PAIR_META[pair].short} · @${PAIR_META[pair].handle}`} color={t.yellow} bg={t.card2} />
                    </View>
                    {a.executive_diagnosis ? (
                      <Txt size={13} style={{ lineHeight: 20 }}>{a.executive_diagnosis}</Txt>
                    ) : null}

                    {Array.isArray(a.winning_formulas) && a.winning_formulas.length ? (
                      <View style={{ marginTop: 14 }}>
                        <Kicker color={t.green}>WINNING FORMULAS</Kicker>
                        {a.winning_formulas.map((w: string, i: number) => (
                          <Txt key={i} size={13} color={t.sub} style={{ marginTop: 5, lineHeight: 19 }}>• {w}</Txt>
                        ))}
                      </View>
                    ) : null}

                    {Array.isArray(a.kill_list) && a.kill_list.length ? (
                      <View style={{ marginTop: 14 }}>
                        <Kicker color={t.red}>KILL LIST</Kicker>
                        {a.kill_list.map((w: string, i: number) => (
                          <Txt key={i} size={13} color={t.sub} style={{ marginTop: 5, lineHeight: 19 }}>• {w}</Txt>
                        ))}
                      </View>
                    ) : null}

                    {Array.isArray(a.per_video_autopsies) && a.per_video_autopsies.length ? (
                      <View style={{ marginTop: 14, gap: 8 }}>
                        <Kicker>VIDEO AUTOPSIES</Kicker>
                        {a.per_video_autopsies.slice(0, 4).map((au: any, i: number) => {
                          const v = String(au.verdict || "").toLowerCase();
                          const vc = v === "winner" ? t.green : v === "promising" ? t.yellow : t.red;
                          return (
                            <View key={i} style={{ backgroundColor: t.card2, borderRadius: 16, padding: 12 }}>
                              <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                                <Txt w="s" size={13} style={{ flex: 1 }} numberOfLines={1}>{au.title_or_id}</Txt>
                                <Chip label={v || "note"} color={vc} bg={t.card} />
                              </View>
                              <Txt size={12} color={t.sub} style={{ marginTop: 6, lineHeight: 17 }}>{au.root_cause}</Txt>
                              {au.actionable_fix ? (
                                <Txt w="m" size={12} color={t.cobalt} style={{ marginTop: 5, lineHeight: 17 }}>Fix: {au.actionable_fix}</Txt>
                              ) : null}
                            </View>
                          );
                        })}
                      </View>
                    ) : null}

                    {a.next_trend_analyzer_directive ? (
                      <View style={{ marginTop: 14, padding: 12, borderRadius: 16, backgroundColor: t.cobalt }}>
                        <Kicker color="#DDE6FF">NEXT DIRECTIVE</Kicker>
                        <Txt w="m" size={13} color="#FFFFFF" style={{ marginTop: 4, lineHeight: 19 }}>
                          {a.next_trend_analyzer_directive}
                        </Txt>
                      </View>
                    ) : null}
                  </Card>
                ))}
              </View>
            </Section>
          ) : null}
        </>
      )}
    </Screen>
  );
}
