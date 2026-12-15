import { useColorScheme } from "react-native";
import { useStore } from "./store";

const dark = {
  mode: "dark" as "dark" | "light",
  bg: "#060A1C",
  bg2: "#0A1030",
  card: "#0E1533",
  card2: "#151E45",
  line: "rgba(130,150,255,0.14)",
  text: "#EEF1FF",
  sub: "#8D96C4",
  faint: "#4A5384",
  cobalt: "#3D6BFF",
  cobaltDeep: "#1C3BC4",
  yellow: "#FFC93C",
  onYellow: "#0A1440",
  cream: "#FFF4D6",
  green: "#3DDC97",
  red: "#FF5C7A",
  pink: "#FF7EB6",
  tabBg: "rgba(14,21,51,0.92)",
};

const light: typeof dark = {
  mode: "light",
  bg: "#F3EFE3",
  bg2: "#EAE4D2",
  card: "#FFFFFF",
  card2: "#F7F3E8",
  line: "rgba(10,20,64,0.10)",
  text: "#0A1440",
  sub: "#58618A",
  faint: "#A3A8BF",
  cobalt: "#2447E0",
  cobaltDeep: "#13268A",
  yellow: "#FFC22E",
  onYellow: "#0A1440",
  cream: "#FFF4D6",
  green: "#0FA66B",
  red: "#E23A5B",
  pink: "#D94C8F",
  tabBg: "rgba(10,20,64,0.94)",
};

export type Theme = typeof dark;

export function useTheme(): Theme {
  const pref = useStore((s) => s.prefs.theme);
  const sys = useColorScheme();
  const mode = pref === "auto" ? (sys === "light" ? "light" : "dark") : pref;
  return mode === "light" ? light : dark;
}

export const F = {
  r: "SpaceGrotesk_400Regular",
  m: "SpaceGrotesk_500Medium",
  s: "SpaceGrotesk_600SemiBold",
  b: "SpaceGrotesk_700Bold",
};

export const SPLASH_BG = "#00042E";
