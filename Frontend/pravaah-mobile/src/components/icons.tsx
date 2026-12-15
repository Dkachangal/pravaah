import React from "react";
import Svg, { Path, Circle, Rect } from "react-native-svg";

type P = { name: string; size?: number; color: string; stroke?: number };

/** Hand-drawn geometric glyph set (no icon font) */
export function Icon({ name, size = 22, color, stroke = 2 }: P) {
  const s = { stroke: color, strokeWidth: stroke, fill: "none", strokeLinecap: "round" as const, strokeLinejoin: "round" as const };
  let body: React.ReactNode = null;
  switch (name) {
    case "pulse":
      body = <Path d="M2 12h4l2.4-6.5L12 18.5l2.6-6.5H22" {...s} />;
      break;
    case "stats":
      body = <><Path d="M4 20V13M10 20V6M16 20v-9M22 20H2" {...s} /><Circle cx={16} cy={6} r={2} fill={color} /></>;
      break;
    case "chat":
      body = <><Path d="M4 12a8 8 0 1 1 3.2 6.4L3.5 20l1.2-3.6A7.9 7.9 0 0 1 4 12Z" {...s} /><Circle cx={12} cy={12} r={1.4} fill={color} /></>;
      break;
    case "flow":
      body = <><Path d="M2 14c3-6 6-6 9 0s6 6 9 0" {...s} /><Circle cx={20} cy={6} r={2.2} fill={color} /></>;
      break;
    case "refresh":
      body = <><Path d="M20 11a8 8 0 1 0-2.3 5.7" {...s} /><Path d="M20 4v7h-7" {...s} /></>;
      break;
    case "gear":
      body = <><Circle cx={12} cy={12} r={3} {...s} /><Path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1" {...s} /></>;
      break;
    case "send":
      body = <Path d="M4 12 20 4l-5 16-3.5-6.5L4 12Z" {...s} fill={color} />;
      break;
    case "back":
      body = <Path d="M15 5 8 12l7 7" {...s} />;
      break;
    case "check":
      body = <Path d="m5 12.5 4.5 4.5L19 7" {...s} />;
      break;
    case "alert":
      body = <><Path d="M12 3 2 20h20L12 3Z" {...s} /><Path d="M12 10v4" {...s} /><Circle cx={12} cy={17} r={1} fill={color} /></>;
      break;
    case "clock":
      body = <><Circle cx={12} cy={12} r={9} {...s} /><Path d="M12 7v5l3 2" {...s} /></>;
      break;
    case "bolt":
      body = <Path d="M13 2 4 14h7l-1 8 9-12h-7l1-8Z" {...s} />;
      break;
    case "yt":
      body = <><Rect x={2.5} y={5.5} width={19} height={13} rx={4} {...s} /><Path d="m10 9.5 5 2.5-5 2.5v-5Z" fill={color} stroke={color} strokeWidth={1} /></>;
      break;
    case "ig":
      body = <><Rect x={3} y={3} width={18} height={18} rx={5.5} {...s} /><Circle cx={12} cy={12} r={4} {...s} /><Circle cx={17.3} cy={6.7} r={1.1} fill={color} /></>;
      break;
    case "bell":
      body = <><Path d="M6 16V11a6 6 0 1 1 12 0v5l1.5 2h-15L6 16Z" {...s} /><Path d="M10 21h4" {...s} /></>;
      break;
    case "trash":
      body = <Path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13" {...s} />;
      break;
    case "retry":
      body = <><Path d="M4 12a8 8 0 1 0 2.3-5.7" {...s} /><Path d="M4 4v5h5" {...s} /></>;
      break;
  }
  return <Svg width={size} height={size} viewBox="0 0 24 24">{body}</Svg>;
}

/** The Pravaah mark: a loop (Pair 1) forming a P, plus a bouncing ball (Pair 2). Same geometry as the app icon. */
export function Mark({ size = 40, color = "#FFC93C", ball = "#FFF4D6" }: { size?: number; color?: string; ball?: string }) {
  return (
    <Svg width={size * 0.722} height={size} viewBox="300 180 480 665">
      <Circle cx={540} cy={412} r={168} stroke={color} strokeWidth={118} fill="none" />
      <Path d="M372 412 V782" stroke={color} strokeWidth={118} strokeLinecap="round" />
      <Circle cx={700} cy={742} r={66} fill={ball} />
    </Svg>
  );
}
