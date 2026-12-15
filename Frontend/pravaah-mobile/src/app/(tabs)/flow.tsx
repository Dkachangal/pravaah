import React, { useMemo, useState } from "react";
import { View, Pressable, Linking } from "react-native";
import { Screen, Card, Txt, Chip, Kicker, Section, Empty } from "../../components/ui";
import { Icon } from "../../components/icons";
import { useTheme } from "../../lib/theme";
import { useStore } from "../../lib/store";
import { PAIRS, PAIR_META, Pair } from "../../lib/derive";
import { ago, dayStamp } from "../../lib/format";

export default function FlowScreen() {
  const t = useTheme();
  const snap = useStore((s) => s.snap);
  const [vidFilter, setVidFilter] = useState<"all" | Pair>("all");
  const [openMem, setOpenMem] = useState<"none" | "p1" | "p2" | "cal">("none");

  const videos = useMemo(() => {
    const all = snap?.videos || [];
    return vidFilter === "all" ? all : all.filter((v) => v.pair === vidFilter);
  }, [snap?.videos, vidFilter]);

  const prompts = snap?.prompts.pair1 || [];
  const trendP1 = snap?.trend.pair1;

  const statusColor = (st: string) => {
    if (/publish|live|upload|success/i.test(st)) return t.green;
    if (/ready|queued|render|progress/i.test(st)) return t.yellow;
    if (/fail|error|missing|cancel/i.test(st)) return t.red;
    return t.sub;
  };

  return (
    <Screen index="04" title="Flow">
      {/* Dual-Repo GitHub Runners */}
      <Section title="GitHub Action Runners">
        {snap ? (
          <View style={{ gap: 12 }}>
            {PAIRS.map((p) => {
              const r = snap.repos[p];
              const m = PAIR_META[p];
              const busy = r.active.length > 0;
              return (
                <Card key={p}>
                  <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
                    <View style={{ flex: 1 }}>
                      <Txt w="b" size={15}>{m.short} · {m.name}</Txt>
                      <Txt size={11} color={t.sub}>{r.repo || "unconfigured"}</Txt>
                    </View>
                    <Chip
                      label={busy ? `${r.active.length} Running` : r.known ? "Idle" : "Unknown"}
                      color={busy ? t.onYellow : r.known ? t.green : t.red}
                      bg={busy ? t.yellow : t.card2}
                    />
                  </View>

                  {r.error ? (
                    <Txt size={12} color={t.red} style={{ marginTop: 8 }}>{r.error}</Txt>
                  ) : null}

                  {r.active.map((run, i) => (
                    <View key={i} style={{ marginTop: 10, padding: 12, borderRadius: 16, backgroundColor: t.cobalt }}>
                      <Txt w="b" size={13} color="#FFFFFF">{run.activity || run.name}</Txt>
                      <Txt size={11} color="#DDE6FF" style={{ marginTop: 3 }}>
                        {run.wf} {run.elapsed != null ? `· ${run.elapsed}m elapsed` : ""}
                      </Txt>
                    </View>
                  ))}

                  {r.recent.length ? (
                    <View style={{ marginTop: 12, paddingTop: 10, borderTopWidth: 1, borderTopColor: t.line, gap: 6 }}>
                      <Kicker>RECENT RUNS</Kicker>
                      {r.recent.slice(0, 4).map((rec, i) => {
                        const c = rec.conclusion === "success" ? t.green : rec.conclusion === "failure" || rec.conclusion === "cancelled" ? t.red : t.yellow;
                        return (
                          <View key={i} style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
                            <View style={{ flexDirection: "row", alignItems: "center", gap: 8, flex: 1 }}>
                              <View style={{ width: 7, height: 7, borderRadius: 4, backgroundColor: c }} />
                              <Txt size={12.5} numberOfLines={1} style={{ flex: 1 }}>{rec.wf}</Txt>
                            </View>
                            <Txt size={11} color={t.sub}>
                              {rec.conclusion || rec.status} · {ago(rec.at)}
                            </Txt>
                          </View>
                        );
                      })}
                    </View>
                  ) : null}
                </Card>
              );
            })}
          </View>
        ) : (
          <Empty text="Refresh to inspect live GitHub runner state across both repos." />
        )}
      </Section>

      {/* Video Pipeline (Store Room + Bouncy History) */}
      <Section
        title="Video Pipeline & Drive"
        right={
          <View style={{ flexDirection: "row", gap: 6 }}>
            {(["all", "pair1", "pair2"] as const).map((k) => (
              <Pressable
                key={k}
                onPress={() => setVidFilter(k)}
                style={{ paddingHorizontal: 10, paddingVertical: 5, borderRadius: 99, backgroundColor: vidFilter === k ? t.yellow : t.card2 }}
              >
                <Txt w="b" size={11} color={vidFilter === k ? t.onYellow : t.sub}>
                  {k === "all" ? "All" : PAIR_META[k].short}
                </Txt>
              </Pressable>
            ))}
          </View>
        }
      >
        {videos.length ? (
          <View style={{ gap: 10 }}>
            {videos.slice(0, 15).map((v) => {
              const col = statusColor(v.status);
              return (
                <Card key={`${v.pair}-${v.id}`} style={{ padding: 14 }}>
                  <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "flex-start", gap: 10 }}>
                    <View style={{ flex: 1 }}>
                      <Txt w="s" size={14} numberOfLines={2}>{v.title}</Txt>
                      <Txt size={11} color={t.sub} style={{ marginTop: 3 }}>
                        {PAIR_META[v.pair].short} · @{PAIR_META[v.pair].handle} · {dayStamp(v.publishedAt ?? v.at)}
                      </Txt>
                    </View>
                    <Chip label={v.status.replace(/_/g, " ")} color={col} bg={t.card2} />
                  </View>

                  {v.err ? (
                    <Txt size={11.5} color={t.red} style={{ marginTop: 8 }}>{v.err}</Txt>
                  ) : null}

                  {v.yt || v.ig ? (
                    <View style={{ flexDirection: "row", gap: 8, marginTop: 10 }}>
                      {v.yt ? (
                        <Pressable
                          onPress={() => Linking.openURL(v.yt!).catch(() => {})}
                          style={{ flexDirection: "row", alignItems: "center", gap: 6, paddingHorizontal: 10, paddingVertical: 6, borderRadius: 99, backgroundColor: t.card2 }}
                        >
                          <Icon name="yt" size={14} color={t.red} />
                          <Txt w="m" size={11.5}>Open Short</Txt>
                        </Pressable>
                      ) : null}
                      {v.ig && v.ig.startsWith("http") ? (
                        <Pressable
                          onPress={() => Linking.openURL(v.ig!).catch(() => {})}
                          style={{ flexDirection: "row", alignItems: "center", gap: 6, paddingHorizontal: 10, paddingVertical: 6, borderRadius: 99, backgroundColor: t.card2 }}
                        >
                          <Icon name="ig" size={14} color={t.pink} />
                          <Txt w="m" size={11.5}>Open Reel</Txt>
                        </Pressable>
                      ) : null}
                    </View>
                  ) : null}
                </Card>
              );
            })}
          </View>
        ) : (
          <Empty text="No videos recorded in store room or bouncy history yet." />
        )}
      </Section>

      {/* Pair 1 Prompt Queue & Trend Report */}
      <Section title="Prompts & Trend Radar">
        <View style={{ gap: 12 }}>
          {trendP1 ? (
            <Card tone="ink">
              <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
                <Kicker color={t.yellow}>LATEST TREND REPORT</Kicker>
                <Txt size={11} color={t.sub}>{ago(trendP1.at)}</Txt>
              </View>
              <Txt size={13} style={{ marginTop: 8, lineHeight: 19 }}>{trendP1.summary}</Txt>
              {trendP1.hooks.length ? (
                <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 6, marginTop: 12 }}>
                  {trendP1.hooks.map((h, i) => (
                    <View key={i} style={{ paddingHorizontal: 10, paddingVertical: 5, borderRadius: 99, backgroundColor: t.card }}>
                      <Txt w="b" size={11} color={t.yellow}>{h}</Txt>
                    </View>
                  ))}
                </View>
              ) : null}
              {trendP1.optimal ? (
                <Txt size={11.5} color={t.sub} style={{ marginTop: 10 }}>
                  Optimal loop duration: {trendP1.optimal}s
                </Txt>
              ) : null}
            </Card>
          ) : null}

          {prompts.length ? (
            <Card>
              <Kicker>PAIR 1 PROMPT QUEUE ({prompts.length})</Kicker>
              {prompts.slice(0, 8).map((pr, i) => (
                <View key={pr.id} style={{ paddingVertical: 10, borderTopWidth: i ? 1 : 0, borderTopColor: t.line, marginTop: i ? 0 : 6 }}>
                  <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                    <Txt w="s" size={13.5} style={{ flex: 1 }} numberOfLines={1}>{pr.title}</Txt>
                    <Chip label={pr.status} color={statusColor(pr.status)} bg={t.card2} />
                  </View>
                  {pr.hook ? <Txt size={11.5} color={t.cobalt} style={{ marginTop: 3 }}>Hook: {pr.hook}</Txt> : null}
                </View>
              ))}
            </Card>
          ) : (
            <Empty text="No queued prompts in trends_state.json." />
          )}
        </View>
      </Section>

      {/* Dispatch Ledger & Guard Rejections */}
      {snap && (snap.dispatches.length || snap.rejections.length) ? (
        <Section title="Dispatch Ledger">
          <Card>
            {snap.dispatches.slice(-6).reverse().map((d, i) => (
              <View key={i} style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", paddingVertical: 7, borderTopWidth: i ? 1 : 0, borderTopColor: t.line }}>
                <View style={{ flexDirection: "row", alignItems: "center", gap: 8, flex: 1 }}>
                  <View style={{ width: 7, height: 7, borderRadius: 4, backgroundColor: d.user ? t.yellow : t.cobalt }} />
                  <Txt w="m" size={12.5} numberOfLines={1} style={{ flex: 1 }}>{d.wf}</Txt>
                </View>
                <Txt size={11} color={t.sub}>{d.pair} · {ago(d.t)}</Txt>
              </View>
            ))}
            {snap.rejections.length ? (
              <View style={{ marginTop: 10, padding: 10, borderRadius: 12, backgroundColor: "rgba(255,92,122,0.12)" }}>
                <Kicker color={t.red}>RECENT GUARD BLOCKS</Kicker>
                {snap.rejections.slice(-3).map((r, i) => (
                  <Txt key={i} size={11.5} color={t.red} style={{ marginTop: 4 }}>• {r}</Txt>
                ))}
              </View>
            ) : null}
          </Card>
        </Section>
      ) : null}

      {/* Brain Memory Viewer */}
      {snap ? (
        <Section title="Brain Memory Files">
          <View style={{ flexDirection: "row", gap: 8, marginBottom: 10 }}>
            {([
              { k: "p1", l: "P1 Mind" },
              { k: "p2", l: "P2 Bouncy" },
              { k: "cal", l: "Calendar" },
            ] as const).map((tab) => {
              const on = openMem === tab.k;
              return (
                <Pressable
                  key={tab.k}
                  onPress={() => setOpenMem(on ? "none" : tab.k)}
                  style={{ flex: 1, paddingVertical: 10, borderRadius: 14, backgroundColor: on ? t.cobalt : t.card, borderWidth: 1, borderColor: t.line, alignItems: "center" }}
                >
                  <Txt w="s" size={12} color={on ? "#fff" : t.text}>{tab.l}</Txt>
                </Pressable>
              );
            })}
          </View>
          {openMem !== "none" ? (
            <Card>
              <Txt size={12.5} color={t.sub} style={{ lineHeight: 19 }} selectable>
                {openMem === "p1" ? snap.consciousness : openMem === "p2" ? snap.bouncyConsciousness : snap.calendar}
              </Txt>
            </Card>
          ) : null}
        </Section>
      ) : null}
    </Screen>
  );
}
