"""Satisfy Lab spec toolkit (Pair 1).

A *spec* is a JSON document authored by Gemini describing a physics-sandbox satisfying video.
This module normalises / clamps whatever Gemini wrote into a safe, fully-populated spec and expands
generative layouts (peg lattices, bins, funnels, rings ...) into plain geometry.  Nothing in here decides
*what* the video is - it only makes any reasonable spec runnable.
"""
from __future__ import annotations

import colorsys
import copy
import hashlib
import json
import math
import random
import re
from typing import Any

FPS = 60
WIDTH = 720
HEIGHT = 1280

MAX_BODIES_HARD = 900
MAX_PARTS_SHAPES = 2600

# --------------------------------------------------------------------------------------------- music theory capability tables
SCALES: dict[str, list[int]] = {
    "major": [0, 2, 4, 5, 7, 9, 11],
    "minor": [0, 2, 3, 5, 7, 8, 10],
    "pentatonic": [0, 2, 4, 7, 9],
    "minor_pentatonic": [0, 3, 5, 7, 10],
    "hirajoshi": [0, 2, 3, 7, 8],
    "insen": [0, 1, 5, 7, 10],
    "dorian": [0, 2, 3, 5, 7, 9, 10],
    "lydian": [0, 2, 4, 6, 7, 9, 11],
    "mixolydian": [0, 2, 4, 5, 7, 9, 10],
    "phrygian": [0, 1, 3, 5, 7, 8, 10],
    "whole_tone": [0, 2, 4, 6, 8, 10],
    "blues": [0, 3, 5, 6, 7, 10],
    "harmonic_minor": [0, 2, 3, 5, 7, 8, 11],
    "chromatic": list(range(12)),
    "arabic": [0, 1, 4, 5, 7, 8, 11],
    "kumoi": [0, 2, 3, 7, 9],
}
NOTE_INDEX = {"C": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3, "E": 4, "F": 5, "F#": 6, "GB": 6, "G": 7, "G#": 8, "AB": 8, "A": 9, "A#": 10, "BB": 10, "B": 11}


def note_to_midi(name: Any, default: int = 60) -> float:
    if isinstance(name, (int, float)):
        return float(name)
    m = re.match(r"^\s*([A-Ga-g][#bB]?)(-?\d)?\s*$", str(name or ""))
    if not m:
        return float(default)
    n = NOTE_INDEX.get(m.group(1).upper().replace("♯", "#"), 0)
    octv = int(m.group(2)) if m.group(2) is not None else 4
    return float(12 * (octv + 1) + n)


def midi_to_hz(m: float) -> float:
    return 440.0 * 2.0 ** ((m - 69.0) / 12.0)


def scale_midi(scale_name: str, custom: list | None, root: Any, degree: int, octave_span: int = 3) -> float:
    steps = [int(x) for x in custom] if custom else SCALES.get(str(scale_name or "pentatonic").lower(), SCALES["pentatonic"])
    steps = sorted(set(int(s) % 12 for s in steps)) or [0, 2, 4, 7, 9]
    n = len(steps)
    octv, idx = divmod(int(degree), n)
    return note_to_midi(root) + steps[idx] + 12 * octv


# --------------------------------------------------------------------------------------------- colors
def clamp(x: float, lo: float, hi: float) -> float:
    return lo if x < lo else hi if x > hi else x


def num(v: Any, default: float = 0.0, lo: float = -1e9, hi: float = 1e9) -> float:
    try:
        f = float(v)
        if math.isnan(f) or math.isinf(f):
            return default
        return clamp(f, lo, hi)
    except Exception:
        return default


def parse_color(c: Any, default: str = "#ffffff") -> tuple[int, int, int]:
    if isinstance(c, (list, tuple)) and len(c) >= 3:
        try:
            return tuple(int(clamp(float(x), 0, 255)) for x in c[:3])  # type: ignore
        except Exception:
            pass
    s = str(c or "").strip()
    m = re.match(r"^#?([0-9a-fA-F]{6})$", s)
    if m:
        h = m.group(1)
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    m = re.match(r"^#?([0-9a-fA-F]{3})$", s)
    if m:
        h = m.group(1)
        return int(h[0] * 2, 16), int(h[1] * 2, 16), int(h[2] * 2, 16)
    m = re.match(r"^hsla?\(\s*([\d.\-]+)\s*,\s*([\d.]+)%?\s*,\s*([\d.]+)%?", s)
    if m:
        h, sat, lig = float(m.group(1)) % 360, clamp(float(m.group(2)) / 100, 0, 1), clamp(float(m.group(3)) / 100, 0, 1)
        r, g, b = colorsys.hls_to_rgb(h / 360.0, lig, sat)
        return int(r * 255), int(g * 255), int(b * 255)
    return parse_color(default, "#ffffff") if s != default else (255, 255, 255)


def hex_color(rgb: tuple[int, int, int]) -> str:
    return "#%02x%02x%02x" % tuple(int(clamp(v, 0, 255)) for v in rgb)


def hsl_rgb(h: float, s: float, l: float) -> tuple[int, int, int]:
    r, g, b = colorsys.hls_to_rgb((h % 360) / 360.0, clamp(l, 0, 1), clamp(s, 0, 1))
    return int(r * 255), int(g * 255), int(b * 255)


def lerp_color(a: tuple[int, int, int], b: tuple[int, int, int], u: float) -> tuple[int, int, int]:
    u = clamp(u, 0, 1)
    return tuple(int(a[i] + (b[i] - a[i]) * u) for i in range(3))  # type: ignore


def palette_sample(pal: list[tuple[int, int, int]], u: float) -> tuple[int, int, int]:
    """continuous gradient through palette, u in [0,1]"""
    if len(pal) == 1:
        return pal[0]
    u = clamp(u, 0, 0.999999) * (len(pal) - 1)
    i = int(u)
    return lerp_color(pal[i], pal[i + 1], u - i)


# --------------------------------------------------------------------------------------------- spec normalisation
def _vec(v: Any, default=(0.0, 0.0)) -> list[float]:
    if isinstance(v, (list, tuple)) and len(v) >= 2:
        return [num(v[0], default[0]), num(v[1], default[1])]
    return [float(default[0]), float(default[1])]


def _range(v: Any, default: tuple[float, float]) -> list[float]:
    if isinstance(v, (list, tuple)) and len(v) >= 2:
        a, b = num(v[0], default[0]), num(v[1], default[1])
        return [min(a, b), max(a, b)]
    if isinstance(v, (int, float)):
        return [float(v), float(v)]
    return [float(default[0]), float(default[1])]


def spec_hash(spec: dict) -> str:
    return hashlib.sha1(json.dumps(spec, sort_keys=True, default=str).encode()).hexdigest()[:12]


def normalize_spec(raw: dict, log=print) -> dict:
    """Return a safe fully-populated copy of `raw`. Never raises for sloppy-but-parseable input."""
    s = copy.deepcopy(raw) if isinstance(raw, dict) else {}
    notes: list[str] = []

    s["duration"] = num(s.get("duration", s.get("duration_sec", 24)), 24, 12, 40)
    s["preroll"] = num(s.get("preroll", 2.0), 2.0, 0, 30)
    s["seed"] = int(num(s.get("seed", 1), 1, 0, 2**31 - 1))

    world = s.get("world") if isinstance(s.get("world"), dict) else {}
    s["world"] = {"w": num(world.get("w", WIDTH), WIDTH, 360, 2400), "h": num(world.get("h", HEIGHT), HEIGHT, 640, 6000)}

    ph = s.get("physics") if isinstance(s.get("physics"), dict) else {}
    g = _vec(ph.get("gravity"), (0, 1500))
    g[0], g[1] = clamp(g[0], -6000, 6000), clamp(g[1], -6000, 6000)
    s["physics"] = {
        "gravity": g,
        "damping": num(ph.get("damping", 0.999), 0.999, 0.9, 1.0),
        "elasticity": num(ph.get("elasticity", ph.get("default_elasticity", 0.55)), 0.55, 0.0, 1.05),
        "friction": num(ph.get("friction", ph.get("default_friction", 0.35)), 0.35, 0.0, 2.0),
        "max_speed": num(ph.get("max_speed", 2600), 2600, 400, 6000),
        "substeps": int(num(ph.get("substeps", 4), 4, 2, 10)),
        "gravity_events": [],
    }
    for ev in ph.get("gravity_events") or []:
        if isinstance(ev, dict):
            gv = _vec(ev.get("g", ev.get("gravity")), tuple(g))
            s["physics"]["gravity_events"].append({"t": num(ev.get("t", 0), 0, 0, 120), "g": [clamp(gv[0], -6000, 6000), clamp(gv[1], -6000, 6000)], "ramp": num(ev.get("ramp", 0.4), 0.4, 0.0, 10)})
    s["physics"]["gravity_events"].sort(key=lambda e: e["t"])

    # palette
    pal_in = s.get("palette")
    pal = [hex_color(parse_color(c)) for c in pal_in] if isinstance(pal_in, list) and pal_in else []
    if len(pal) < 2:
        pal = ["#ff5d8f", "#ffb86b", "#fff275", "#7bffb0", "#5ad1ff", "#a78bfa"]
        notes.append("palette defaulted")
    s["palette"] = pal[:12]

    # style
    st = s.get("style") if isinstance(s.get("style"), dict) else {}
    bg = st.get("bg") if isinstance(st.get("bg"), dict) else {}
    stops = [hex_color(parse_color(c)) for c in (bg.get("stops") or [])] if isinstance(bg.get("stops"), list) else []
    if len(stops) < 2:
        stops = ["#0a0f24", "#1a1246"]
    decor = str(bg.get("decor", "none")).lower()
    if decor not in ("none", "stars", "bokeh", "grid", "rings", "dots", "waves", "aurora"):
        decor = "none"
    static_st = st.get("static") if isinstance(st.get("static"), dict) else {}
    ball_st = st.get("ball") if isinstance(st.get("ball"), dict) else {}
    trail = st.get("trail") if isinstance(st.get("trail"), dict) else {}
    ssty = str(static_st.get("style", "neon")).lower()
    if ssty not in ("neon", "solid", "glass", "wood", "metal", "pastel", "chalk"):
        ssty = "neon"
    bsty = str(ball_st.get("style", "gloss")).lower()
    if bsty not in ("gloss", "neon", "glass", "pearl", "metal", "matte", "gem", "candy", "bubble"):
        bsty = "gloss"
    s["style"] = {
        "bg": {"stops": stops[:4], "angle": num(bg.get("angle", 90), 90, -360, 360), "decor": decor, "decor_density": num(bg.get("decor_density", 0.5), 0.5, 0, 1),
               "decor_color": hex_color(parse_color(bg.get("decor_color", "#ffffff")))},
        "static": {"style": ssty, "color": hex_color(parse_color(static_st.get("color", "#9fe8ff"))), "glow": num(static_st.get("glow", 0.55), 0.55, 0, 1.5),
                   "thickness": num(static_st.get("thickness", 10), 10, 3, 40)},
        "ball": {"style": bsty, "specular": num(ball_st.get("specular", 0.8), 0.8, 0, 1.2), "outline": num(ball_st.get("outline", 0.0), 0.0, 0, 1),
                 "glow": num(ball_st.get("glow", 0.35), 0.35, 0, 1.5)},
        "trail": {"length": num(trail.get("length", 0.0), 0.0, 0, 1.4), "alpha": num(trail.get("alpha", 0.45), 0.45, 0, 1), "max_bodies": int(num(trail.get("max_bodies", 120), 120, 0, 300))},
        "bloom": num(st.get("bloom", 0.45), 0.45, 0, 1.2),
        "shadow": num(st.get("shadow", 0.25), 0.25, 0, 1),
        "vignette": num(st.get("vignette", 0.35), 0.35, 0, 0.9),
        "ripples": bool(st.get("ripples", True)),
        "sparks": bool(st.get("sparks", True)),
        "flash_parts": bool(st.get("flash_parts", True)),
    }

    # camera
    cam = s.get("camera") if isinstance(s.get("camera"), dict) else {}
    mode = str(cam.get("mode", "fixed")).lower()
    if mode not in ("fixed", "zoom", "follow_lead", "follow_centroid", "follow_lowest", "keyframes"):
        mode = "fixed"
    keys = []
    for k in cam.get("keys") or []:
        if isinstance(k, dict):
            c = _vec(k.get("center"), (s["world"]["w"] / 2, s["world"]["h"] / 2))
            keys.append({"t": num(k.get("t", 0), 0, 0, 120), "center": c, "zoom": num(k.get("zoom", 1), 1, 0.3, 4)})
    keys.sort(key=lambda k: k["t"])
    s["camera"] = {
        "mode": mode, "zoom": num(cam.get("zoom", 1.0), 1.0, 0.3, 4.0), "zoom_to": num(cam.get("zoom_to", cam.get("zoom", 1.0)), 1.0, 0.3, 4.0),
        "center": _vec(cam.get("center"), (s["world"]["w"] / 2, s["world"]["h"] / 2)), "smooth": num(cam.get("smooth", 0.08), 0.08, 0.005, 1.0),
        "lead": num(cam.get("lead", 0.0), 0.0, -400, 400), "keys": keys,
    }

    # parts
    parts = []
    for i, p in enumerate(s.get("parts") or []):
        if isinstance(p, dict) and str(p.get("type", "")).lower():
            q = dict(p)
            q["type"] = str(p["type"]).lower()
            q.setdefault("id", f"p{i}")
            q["id"] = re.sub(r"[^A-Za-z0-9_\-]", "_", str(q["id"]))[:40] or f"p{i}"
            q["tag"] = re.sub(r"[^A-Za-z0-9_\-]", "_", str(q.get("tag", q["type"])))[:30] or q["type"]
            parts.append(q)
    s["parts"] = parts[:140]

    # emitters
    ems = []
    for i, e in enumerate(s.get("emitters") or []):
        if not isinstance(e, dict):
            continue
        q = dict(e)
        q.setdefault("id", f"e{i}")
        q["at"] = num(q.get("at", 0), 0, 0, 120)
        q["until"] = num(q.get("until", s["duration"] + s["preroll"]), s["duration"] + s["preroll"], 0, 200)
        q["rate"] = num(q.get("rate", 0), 0, 0, 90)
        q["count"] = int(num(q.get("count", 0), 0, 0, MAX_BODIES_HARD))
        q["pos"] = _vec(q.get("pos"), (s["world"]["w"] / 2, 120))
        q["spread"] = num(q.get("spread", 0), 0, 0, 1200)
        q["vel"] = _vec(q.get("vel"), (0, 0))
        q["vel_jitter"] = _vec(q.get("vel_jitter"), (0, 0))
        b = q.get("body") if isinstance(q.get("body"), dict) else {}
        shape = str(b.get("shape", "circle")).lower()
        if shape not in ("circle", "ngon", "capsule", "square", "triangle", "star"):
            shape = "circle"
        q["body"] = {
            "shape": shape, "radius": _range(b.get("radius", [10, 12]), (10, 12)), "sides": int(num(b.get("sides", 5), 5, 3, 8)),
            "elasticity": num(b.get("elasticity", s["physics"]["elasticity"]), s["physics"]["elasticity"], 0, 1.05),
            "friction": num(b.get("friction", s["physics"]["friction"]), s["physics"]["friction"], 0, 2),
            "density": num(b.get("density", 1.0), 1.0, 0.1, 20), "tag": re.sub(r"[^A-Za-z0-9_\-]", "_", str(b.get("tag", "ball")))[:30] or "ball",
            "spin": num(b.get("spin", 0), 0, -40, 40), "aspect": num(b.get("aspect", 2.2), 2.2, 1.2, 5),
        }
        col = q.get("color") if isinstance(q.get("color"), dict) else {}
        cmode = str(col.get("mode", "palette_cycle")).lower()
        if cmode not in ("palette_cycle", "gradient_time", "gradient_x", "gradient_y", "random_palette", "fixed", "hue_cycle", "gradient_index"):
            cmode = "palette_cycle"
        q["color"] = {"mode": cmode, "value": hex_color(parse_color(col.get("value", "#ffffff"))), "speed": num(col.get("speed", 0.35), 0.35, 0, 20), "saturation": num(col.get("saturation", 0.8), 0.8, 0, 1), "lightness": num(col.get("lightness", 0.6), 0.6, 0.2, 0.85)}
        g_in = q.get("grow") if isinstance(q.get("grow"), dict) else None
        q["grow"] = {"to": num(g_in.get("to", 1.5), 1.5, 0.3, 5), "over": num(g_in.get("over", 3), 3, 0.2, 40)} if g_in else None
        q["life"] = num(q.get("life", 0), 0, 0, 120)
        bursts = []
        for bb in q.get("burst") or q.get("bursts") or []:
            if isinstance(bb, dict):
                bursts.append({"t": num(bb.get("t", 0), 0, 0, 200), "n": int(num(bb.get("n", 5), 5, 1, 300))})
        q["bursts"] = bursts
        q["rate_ramp"] = num(q.get("rate_ramp", 0), 0, -60, 60)  # rate change per second (acceleration => escalation)
        ems.append(q)
    s["emitters"] = ems[:16]

    # rules
    rules = []
    for r in s.get("rules") or []:
        if not isinstance(r, dict):
            continue
        q = dict(r)
        q["on"] = str(q.get("on", "hit")).lower()
        if q["on"] not in ("hit", "enter", "time"):
            q["on"] = "hit"
        q["a"] = str(q.get("a", "*"))
        q["b"] = str(q.get("b", "*"))
        q["min_speed"] = num(q.get("min_speed", 30), 30, 0, 3000)
        q["cooldown"] = num(q.get("cooldown", 0.04), 0.04, 0, 5)
        q["prob"] = num(q.get("prob", 1.0), 1.0, 0, 1)
        do = q.get("do")
        if isinstance(do, str):
            do = [do]
        q["do"] = [str(d).lower() for d in (do or []) if isinstance(d, (str,))][:8]
        q["track"] = str(q.get("track", "A"))
        q["at"] = num(q.get("at", 0), 0, 0, 200)
        q["pitch"] = str(q.get("pitch", "melody")).lower()
        q["duplicate"] = {"count": int(num((q.get("duplicate") or {}).get("count", 1), 1, 1, 4)), "cap": int(num((q.get("duplicate") or {}).get("cap", 260), 260, 10, MAX_BODIES_HARD)),
                          "prob": num((q.get("duplicate") or {}).get("prob", 1.0), 1.0, 0, 1), "max_gen": int(num((q.get("duplicate") or {}).get("max_gen", 6), 6, 1, 20)),
                          "scale": num((q.get("duplicate") or {}).get("scale", 0.9), 0.9, 0.3, 1.2)}
        q["grow"] = {"factor": num((q.get("grow") or {}).get("factor", 1.06), 1.06, 1.0, 1.5), "max": num((q.get("grow") or {}).get("max", 2.2), 2.2, 1.0, 6.0)}
        q["recolor"] = str(q.get("recolor", "part")).lower()
        rules.append(q)
    s["rules"] = rules[:24]

    # audio
    au = s.get("audio") if isinstance(s.get("audio"), dict) else {}
    tracks = []
    for i, t in enumerate(au.get("tracks") or []):
        if isinstance(t, dict):
            tr = dict(t)
            tr["id"] = str(tr.get("id", chr(65 + i)))
            tr["material"] = tr.get("material", "marimba")
            tr["scale"] = str(tr.get("scale", au.get("scale", "pentatonic"))).lower()
            tr["custom_scale"] = tr.get("custom_scale") if isinstance(tr.get("custom_scale"), list) else None
            tr["root"] = tr.get("root", au.get("root", "C4"))
            tr["octaves"] = int(num(tr.get("octaves", 3), 3, 1, 6))
            tr["volume"] = num(tr.get("volume", 0.8), 0.8, 0, 1.5)
            tr["decay"] = num(tr.get("decay", 1.0), 1.0, 0.2, 4.0)
            tr["pan"] = str(tr.get("pan", "by_x")).lower()
            tr["melody"] = [int(num(m, 0, -30, 60)) for m in (tr.get("melody") or []) if isinstance(m, (int, float))][:128]
            tr["octave_shift"] = int(num(tr.get("octave_shift", 0), 0, -3, 3))
            tracks.append(tr)
    if not tracks:
        tracks = [{"id": "A", "material": "marimba", "scale": "pentatonic", "custom_scale": None, "root": "C4", "octaves": 3, "volume": 0.8, "decay": 1.0, "pan": "by_x", "melody": [], "octave_shift": 0}]
        notes.append("audio tracks defaulted")
    pad = au.get("pad") if isinstance(au.get("pad"), dict) else {}
    s["audio"] = {
        "tracks": tracks[:6], "reverb": num(au.get("reverb", 0.25), 0.25, 0, 0.9), "master": num(au.get("master", 0.9), 0.9, 0.2, 1.3),
        "pad": {"enabled": bool(pad.get("enabled", False)), "volume": num(pad.get("volume", 0.12), 0.12, 0, 0.5), "material": pad.get("material", "warm"),
                "chords": pad.get("chords") if isinstance(pad.get("chords"), list) else [], "scale": str(pad.get("scale", au.get("scale", "pentatonic"))).lower(),
                "root": pad.get("root", au.get("root", "C3")), "bar_sec": num(pad.get("bar_sec", 4.0), 4.0, 1.5, 16)},
        "bass": {"enabled": bool(((au.get("bass") or {}) if isinstance(au.get("bass"), dict) else {}).get("enabled", False)),
                 "volume": num((au.get("bass") or {}).get("volume", 0.18) if isinstance(au.get("bass"), dict) else 0.18, 0.18, 0, 0.6),
                 "pulse_sec": num((au.get("bass") or {}).get("pulse_sec", 0.5) if isinstance(au.get("bass"), dict) else 0.5, 0.5, 0.15, 4)},
        "materials": au.get("materials") if isinstance(au.get("materials"), dict) else {},
        "swell": bool(au.get("swell", True)), "end_sting": bool(au.get("end_sting", True)),
    }

    # overlay
    ov = s.get("overlay") if isinstance(s.get("overlay"), dict) else {}
    cnt = ov.get("counter") if isinstance(ov.get("counter"), dict) else None
    s["overlay"] = {
        "hook_text": str(ov.get("hook_text", s.get("hook_text", "")))[:40].upper(),
        "hook_until": num(ov.get("hook_until", 3.2), 3.2, 0.5, 12),
        "hook_color": hex_color(parse_color(ov.get("hook_color", "#ffffff"))),
        "counter": ({"label": str(cnt.get("label", "BALLS"))[:16].upper(), "source": str(cnt.get("source", "alive")), "from": num(cnt.get("from", 0), 0, 0, 100), "y": num(cnt.get("y", 150), 150, 60, 1200)} if cnt else None),
        "lines": [{"t": num(l.get("t", 0), 0, 0, 120), "until": num(l.get("until", 3), 3, 0.2, 120), "text": str(l.get("text", ""))[:36].upper(), "y": num(l.get("y", 1130), 1130, 80, 1220)}
                  for l in (ov.get("lines") or []) if isinstance(l, dict) and l.get("text")][:4],
    }
    en = s.get("ending") if isinstance(s.get("ending"), dict) else {}
    s["ending"] = {"fade": num(en.get("fade", 0.7), 0.7, 0.0, 2.5), "flash": bool(en.get("flash", False))}
    s["_notes"] = notes
    return s


# --------------------------------------------------------------------------------------------- generative geometry helpers
def gen_pegs(p: dict, rng: random.Random, world: dict) -> list[tuple[float, float]]:
    pat = str(p.get("pattern", "grid")).lower()
    b = p.get("bounds")
    if isinstance(b, (list, tuple)) and len(b) >= 4:
        x0, y0, x1, y1 = [num(v) for v in b[:4]]
    else:
        c = _vec(p.get("center"), (world["w"] / 2, world["h"] / 2))
        w, h = num(p.get("w", 520), 520, 40, 3000), num(p.get("h", 700), 700, 40, 5000)
        x0, y0, x1, y1 = c[0] - w / 2, c[1] - h / 2, c[0] + w / 2, c[1] + h / 2
    rows = int(num(p.get("rows", 9), 9, 1, 60))
    cols = int(num(p.get("cols", 7), 7, 1, 40))
    pts: list[tuple[float, float]] = []
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    if pat in ("grid", "hex", "triangle", "diamond"):
        for r in range(rows):
            yy = y0 + (y1 - y0) * (r / max(1, rows - 1)) if rows > 1 else cy
            offs = 0.5 if (pat in ("hex", "triangle", "diamond") and r % 2) else 0.0
            n = cols
            if pat == "triangle":
                n = max(1, int(round(1 + (cols - 1) * r / max(1, rows - 1))))
            if pat == "diamond":
                half = (rows - 1) / 2.0
                n = max(1, int(round(1 + (cols - 1) * (1 - abs(r - half) / max(0.5, half)))))
            span = (x1 - x0)
            step = span / max(1, cols - (0 if pat == "grid" else 0))
            if pat in ("triangle", "diamond"):
                row_w = step * (n - 1)
                for k in range(n):
                    pts.append((cx - row_w / 2 + k * step, yy))
            else:
                for k in range(cols):
                    xx = x0 + step * (k + (0.5 if offs else 0.0)) + (step * 0.5 if not offs and pat == "hex" and False else 0)
                    if x0 - 1 <= xx <= x1 + 1 or pat == "grid":
                        pts.append((xx if pat != "grid" else x0 + (x1 - x0) * (k / max(1, cols - 1)), yy))
    elif pat == "ring":
        rad = num(p.get("radius", min(x1 - x0, y1 - y0) / 2), 200, 20, 1500)
        n = int(num(p.get("count", 24), 24, 3, 200))
        a0 = math.radians(num(p.get("a0", 0)))
        for k in range(n):
            a = a0 + 2 * math.pi * k / n
            pts.append((cx + math.cos(a) * rad, cy + math.sin(a) * rad))
    elif pat == "spiral":
        n = int(num(p.get("count", 40), 40, 3, 300))
        r0, r1 = num(p.get("r0", 30), 30, 0, 1500), num(p.get("r1", min(x1 - x0, y1 - y0) / 2), 250, 10, 1800)
        turns = num(p.get("turns", 3), 3, 0.3, 12)
        for k in range(n):
            u = k / max(1, n - 1)
            a = 2 * math.pi * turns * u
            r = r0 + (r1 - r0) * u
            pts.append((cx + math.cos(a) * r, cy + math.sin(a) * r))
    elif pat == "phyllotaxis":
        n = int(num(p.get("count", 90), 90, 3, 400))
        rmax = num(p.get("radius", min(x1 - x0, y1 - y0) / 2), 250, 20, 1800)
        ga = math.pi * (3 - math.sqrt(5))
        for k in range(n):
            r = rmax * math.sqrt((k + 0.5) / n)
            pts.append((cx + math.cos(k * ga) * r, cy + math.sin(k * ga) * r))
    elif pat == "random":
        n = int(num(p.get("count", 40), 40, 1, 300))
        mind = num(p.get("min_dist", 60), 60, 8, 400)
        tries = 0
        while len(pts) < n and tries < n * 80:
            tries += 1
            x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
            if all((x - a) ** 2 + (y - b2) ** 2 >= mind * mind for a, b2 in pts):
                pts.append((x, y))
    mask = str(p.get("mask", "")).lower()
    if mask == "circle":
        rr = min(x1 - x0, y1 - y0) / 2 + 1
        pts = [q for q in pts if math.hypot(q[0] - cx, q[1] - cy) <= rr]
    jit = num(p.get("jitter", 0), 0, 0, 60)
    if jit:
        pts = [(x + rng.uniform(-jit, jit), y + rng.uniform(-jit, jit)) for x, y in pts]
    return pts[:700]
