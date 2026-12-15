import React, { useEffect, useState } from "react";
import { View } from "react-native";
import Svg, { Circle, G, Line, Path, Rect, Text as SText, Defs, LinearGradient, Stop } from "react-native-svg";
import { useTheme, F } from "../lib/theme";
import { Txt } from "./ui";
import { clock, dur } from "../lib/format";

export function useNow(ms = 1000) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), ms);
    return () => clearInterval(id);
  }, [ms]);
  return now;
}

function useWidth(initial = 300): [number, (e: any) => void] {
  const [w, setW] = useState(initial);
  return [w, (e) => setW(Math.max(100, Math.round(e.nativeEvent.layout.width)))];
}

const prog = (a: number | null, b: number | null, now: number) => (a && b && b > a ? Math.min(1, Math.max(0, (now - a) / (b - a))) : 0);

/** Twin orbit: outer = worker QStash wakeup, inner = phone background read */
export function Orbit({ wakeFrom, wakeAt, bgFrom, bgAt, paused, label }: {
  wakeFrom: number | null; wakeAt: number | null; bgFrom: number | null; bgAt: number | null; paused: boolean; label: string;
}) {
  const t = useTheme();
  const now = useNow();
  const S = 230, c = S / 2, R1 = 100, R2 = 76;
  const p1 = prog(wakeFrom, wakeAt, now);
  const p2 = prog(bgFrom, bgAt, now);
  const C1 = 2 * Math.PI * R1, C2 = 2 * Math.PI * R2;
  const pos = (r: number, p: number) => {
    const a = (p * 360 - 90) * (Math.PI / 180);
    return { x: c + r * Math.cos(a), y: c + r * Math.sin(a) };
  };
  const b1 = pos(R1, p1), b2 = pos(R2, p2);
  const left = wakeAt ? Math.round((wakeAt - now) / 1000) : null;
  const big = paused ? "PAUSED" : left == null ? "—:—" : left <= 0 ? "due" : dur(left);
  return (
    <View style={{ width: S, height: S, alignItems: "center", justifyContent: "center" }}>
      <Svg width={S} height={S} style={{ position: "absolute" }}>
        <G>
          {Array.from({ length: 60 }).map((_, i) => {
            const a = (i * 6 - 90) * (Math.PI / 180);
            const r0 = i % 5 === 0 ? 108 : 111;
            return <Line key={i} x1={c + r0 * Math.cos(a)} y1={c + r0 * Math.sin(a)} x2={c + 114 * Math.cos(a)} y2={c + 114 * Math.sin(a)} stroke={t.faint} strokeWidth={i % 5 === 0 ? 1.6 : 0.8} />;
          })}
        </G>
        <Circle cx={c} cy={c} r={R1} stroke={t.card2} strokeWidth={10} fill="none" />
        <Circle cx={c} cy={c} r={R1} stroke={t.yellow} strokeWidth={10} fill="none" strokeLinecap="round"
          strokeDasharray={`${C1} ${C1}`} strokeDashoffset={C1 * (1 - p1)} transform={`rotate(-90 ${c} ${c})`} />
        <Circle cx={c} cy={c} r={R2} stroke={t.card2} strokeWidth={6} fill="none" />
        <Circle cx={c} cy={c} r={R2} stroke={t.cobalt} strokeWidth={6} fill="none" strokeLinecap="round"
          strokeDasharray={`${C2} ${C2}`} strokeDashoffset={C2 * (1 - p2)} transform={`rotate(-90 ${c} ${c})`} />
        {wakeAt && !paused ? <Circle cx={b1.x} cy={b1.y} r={9} fill={t.cream} stroke={t.yellow} strokeWidth={3} /> : null}
        {bgAt ? <Circle cx={b2.x} cy={b2.y} r={6} fill={t.cobalt} stroke={t.bg} strokeWidth={2} /> : null}
      </Svg>
      <Txt w="s" size={10} color={t.sub} style={{ letterSpacing: 1.5 }}>NEXT WAKEUP</Txt>
      <Txt w="b" size={paused ? 26 : 34} style={{ marginVertical: 2 }}>{big}</Txt>
      <Txt w="m" size={12} color={t.yellow}>{label}</Txt>
    </View>
  );
}

export function Bars({ values, labels, height = 130, highlight }: { values: number[]; labels?: string[]; height?: number; highlight?: string }) {
  const t = useTheme();
  const [w, onLayout] = useWidth();
  const max = Math.max(1, ...values);
  const n = Math.max(1, values.length);
  const gap = n > 20 ? 3 : 6;
  const bw = Math.max(3, (w - gap * (n - 1)) / n);
  const top = values.indexOf(Math.max(...values));
  return (
    <View onLayout={onLayout}>
      <Svg width={w} height={height + 16}>
        {[0.25, 0.5, 0.75].map((g) => (
          <Line key={g} x1={0} x2={w} y1={height * g} y2={height * g} stroke={t.line} strokeDasharray="3 5" />
        ))}
        {values.map((v, i) => {
          const h = Math.max(3, (v / max) * (height - 18));
          const x = i * (bw + gap);
          return (
            <G key={i}>
              <Rect x={x} y={height - h} width={bw} height={h} rx={Math.min(6, bw / 2)} fill={i === top ? highlight || t.yellow : t.cobalt} opacity={i === top ? 1 : 0.85} />
              {i === top ? <SText x={x + bw / 2} y={height - h - 5} fill={t.text} fontSize={10} fontFamily={F.b} textAnchor="middle">{v >= 1000 ? `${(v / 1000).toFixed(1)}K` : v}</SText> : null}
            </G>
          );
        })}
        {labels && labels.length ? (
          <>
            <SText x={0} y={height + 13} fill={t.sub} fontSize={10} fontFamily={F.m}>{labels[0]}</SText>
            <SText x={w} y={height + 13} fill={t.sub} fontSize={10} fontFamily={F.m} textAnchor="end">{labels[labels.length - 1]}</SText>
          </>
        ) : null}
      </Svg>
    </View>
  );
}

export function Spark({ values, height = 56, color }: { values: number[]; height?: number; color?: string }) {
  const t = useTheme();
  const [w, onLayout] = useWidth(200);
  const col = color || t.yellow;
  if (values.length < 2) {
    return <View onLayout={onLayout} style={{ height, justifyContent: "center" }}><Txt size={11} color={t.sub}>trend builds as new insight reports arrive</Txt></View>;
  }
  const min = Math.min(...values), max = Math.max(...values);
  const span = max - min || 1;
  const pts = values.map((v, i) => [(i / (values.length - 1)) * (w - 8) + 4, height - 6 - ((v - min) / span) * (height - 14)]);
  const d = pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join(" ");
  const last = pts[pts.length - 1];
  return (
    <View onLayout={onLayout}>
      <Svg width={w} height={height}>
        <Defs>
          <LinearGradient id="sg" x1="0" y1="0" x2="0" y2="1">
            <Stop offset="0" stopColor={col} stopOpacity={0.35} />
            <Stop offset="1" stopColor={col} stopOpacity={0} />
          </LinearGradient>
        </Defs>
        <Path d={`${d} L${last[0]} ${height} L4 ${height} Z`} fill="url(#sg)" />
        <Path d={d} stroke={col} strokeWidth={2.4} fill="none" strokeLinejoin="round" />
        <Circle cx={last[0]} cy={last[1]} r={4} fill={col} />
      </Svg>
    </View>
  );
}

/** Semi-circular gauge for retention / rates */
export function Gauge({ value, max = 100, label, size = 120, color }: { value: number | null | undefined; max?: number; label: string; size?: number; color?: string }) {
  const t = useTheme();
  const v = Number(value);
  const ok = Number.isFinite(v);
  const p = ok ? Math.min(1, Math.max(0, v / max)) : 0;
  const r = size / 2 - 10, cx = size / 2, cy = size / 2;
  const arc = (frac: number) => {
    const a = Math.PI * (1 - frac);
    return `M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${cx + r * Math.cos(a)} ${cy - r * Math.sin(a)}`;
  };
  return (
    <View style={{ alignItems: "center", width: size }}>
      <Svg width={size} height={size / 2 + 8}>
        <Path d={arc(1)} stroke={t.card2} strokeWidth={10} fill="none" strokeLinecap="round" />
        {p > 0.005 ? <Path d={arc(p)} stroke={color || t.yellow} strokeWidth={10} fill="none" strokeLinecap="round" /> : null}
      </Svg>
      <Txt w="b" size={20} style={{ marginTop: -22 }}>{ok ? `${v.toFixed(v < 10 ? 1 : 0)}${max === 100 ? "%" : ""}` : "—"}</Txt>
      <Txt size={11} color={t.sub}>{label}</Txt>
    </View>
  );
}

export type TLMark = { t: number; kind: "dispatch" | "video" | "chat" | "wake" | "bg" | "insight"; label?: string };

/** 24h rail: 18h of history + 6h ahead */
export function Timeline({ marks }: { marks: TLMark[] }) {
  const t = useTheme();
  const now = useNow(30000);
  const [w, onLayout] = useWidth();
  const from = now - 18 * 3600e3, to = now + 6 * 3600e3;
  const X = (ms: number) => ((ms - from) / (to - from)) * (w - 16) + 8;
  const H = 86, mid = 44;
  const color = { dispatch: t.cobalt, video: t.yellow, chat: t.sub, wake: t.yellow, bg: t.cobalt, insight: t.green };
  const visible = marks.filter((m) => m.t >= from && m.t <= to);
  return (
    <View onLayout={onLayout}>
      <Svg width={w} height={H}>
        <Rect x={8} y={mid - 2} width={X(now) - 8} height={4} rx={2} fill={t.cobalt} opacity={0.5} />
        <Line x1={X(now)} x2={w - 8} y1={mid} y2={mid} stroke={t.faint} strokeWidth={2} strokeDasharray="2 6" strokeLinecap="round" />
        {[-18, -12, -6, 0, 6].map((h) => {
          const x = X(now + h * 3600e3);
          return (
            <G key={h}>
              <Line x1={x} x2={x} y1={mid + 10} y2={mid + 16} stroke={t.faint} />
              <SText x={x} y={mid + 30} fill={h === 0 ? t.text : t.sub} fontSize={10} fontFamily={h === 0 ? F.b : F.m} textAnchor={h === -18 ? "start" : h === 6 ? "end" : "middle"}>
                {h === 0 ? "now" : clock(now + h * 3600e3)}
              </SText>
            </G>
          );
        })}
        {visible.map((m, i) => {
          const x = X(m.t);
          if (m.kind === "wake") return <Path key={i} d={`M${x} ${mid - 9} l7 9 l-7 9 l-7 -9 Z`} fill={t.yellow} />;
          if (m.kind === "bg") return <Circle key={i} cx={x} cy={mid} r={6} stroke={t.cobalt} strokeWidth={2.5} fill={t.bg} />;
          if (m.kind === "chat") return <Circle key={i} cx={x} cy={mid - 16} r={2.2} fill={color.chat} />;
          if (m.kind === "dispatch") return <Rect key={i} x={x - 1.5} y={mid - 22} width={3} height={14} rx={1.5} fill={color.dispatch} />;
          return <Circle key={i} cx={x} cy={mid} r={5} fill={color[m.kind]} stroke={t.bg} strokeWidth={2} />;
        })}
        <Circle cx={X(now)} cy={mid} r={4} fill={t.text} />
      </Svg>
    </View>
  );
}
