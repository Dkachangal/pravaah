"""Satisfy Lab 2D Physics-Sandbox & 60 FPS Studio Renderer (Pair 1).

100% spec-driven (ZERO hardcoded video concepts). Gemini authors a JSON spec using this
generic toolkit of static/kinematic shapes, generative peg lattices, rotating gapped rings,
spinners, funnels, timed gates, bins, sensors, emitters, collision rules, custom palettes,
and modal musical audio.

Pipeline:
  1. Gemini Spec Director authors a bespoke JSON spec from the blueprint
  2. Fast pymunk 6.11 simulation QA gate checks action, sound richness & in-frame density
     (auto-heals with Gemini if dull/stuck/empty)
  3. 48 kHz stereo collision-triggered modal audio synthesis (satisfy_audio.py)
  4. Multiprocess 720x1280 @ 60.00 FPS OpenCV+NumPy studio render with bloom, trails,
     ripples, sparks, supersampled ball shaders & seamless loop fade
  5. Hard ffprobe 720x1280 @ 60.00 FPS + 48 kHz stereo audio verification
"""
from __future__ import annotations

import base64
from concurrent.futures import ProcessPoolExecutor
import io
import json
import math
import os
import random
import shutil
import subprocess
import tempfile
import time
from typing import Any

import cv2
import numpy as np
import pymunk
from PIL import Image

try:
    from scripts.satisfy_spec import (
        FPS,
        HEIGHT,
        MAX_BODIES_HARD,
        MAX_PARTS_SHAPES,
        WIDTH,
        clamp,
        gen_pegs,
        hex_color,
        hsl_rgb,
        lerp_color,
        normalize_spec,
        num,
        palette_sample,
        parse_color,
    )
    from scripts.satisfy_audio import MATERIALS, synthesize_satisfy_audio
except ModuleNotFoundError:
    from satisfy_spec import (
        FPS,
        HEIGHT,
        MAX_BODIES_HARD,
        MAX_PARTS_SHAPES,
        WIDTH,
        clamp,
        gen_pegs,
        hex_color,
        hsl_rgb,
        lerp_color,
        normalize_spec,
        num,
        palette_sample,
        parse_color,
    )
    from satisfy_audio import MATERIALS, synthesize_satisfy_audio


# =============================================================================
# 1.  GEOMETRY & MOTION HELPERS
# =============================================================================
def _catmull_rom(pts: list[tuple[float, float]], subdiv: int = 6) -> list[tuple[float, float]]:
    if len(pts) < 3:
        return pts
    out: list[tuple[float, float]] = []
    ext = [pts[0]] + list(pts) + [pts[-1]]
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for s in range(subdiv):
            t = s / float(subdiv)
            t2, t3 = t * t, t * t * t
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            out.append((x, y))
    out.append(pts[-1])
    return out


def _eval_motion(motion: dict[str, Any] | None, t: float, base_pos: tuple[float, float], base_ang: float) -> tuple[float, float, float]:
    """Return (x, y, angle_rad) at simulation time t for a kinematic part."""
    if not isinstance(motion, dict) or not motion:
        return base_pos[0], base_pos[1], base_ang
    mtype = str(motion.get("type", "none")).lower()
    x, y, ang = base_pos[0], base_pos[1], base_ang
    if mtype == "rotate":
        spd = math.radians(num(motion.get("speed", 45.0), 45.0, -720.0, 720.0))
        acc = math.radians(num(motion.get("accel", 0.0), 0.0, -180.0, 180.0))
        osc_deg = num(motion.get("oscillate_deg", 0.0), 0.0, -360.0, 360.0)
        freq = num(motion.get("freq", 0.5), 0.5, 0.02, 8.0)
        phase = math.radians(num(motion.get("phase", 0.0), 0.0, -360.0, 360.0))
        if abs(osc_deg) > 1e-3:
            ang = base_ang + math.radians(osc_deg) * math.sin(2.0 * math.pi * freq * t + phase)
        else:
            ang = base_ang + spd * t + 0.5 * acc * t * t
    elif mtype == "oscillate":
        axis = motion.get("axis") if isinstance(motion.get("axis"), (list, tuple)) and len(motion["axis"]) >= 2 else [1.0, 0.0]
        ax, ay = float(axis[0]), float(axis[1])
        mag = math.hypot(ax, ay) or 1.0
        amp = num(motion.get("amp", 60.0), 60.0, 0.0, 800.0)
        freq = num(motion.get("freq", 0.5), 0.5, 0.02, 8.0)
        phase = math.radians(num(motion.get("phase", 0.0), 0.0, -360.0, 360.0))
        d = amp * math.sin(2.0 * math.pi * freq * t + phase)
        x = base_pos[0] + (ax / mag) * d
        y = base_pos[1] + (ay / mag) * d
    elif mtype == "orbit":
        oc = motion.get("center") if isinstance(motion.get("center"), (list, tuple)) and len(motion["center"]) >= 2 else [base_pos[0], base_pos[1]]
        rad = num(motion.get("radius", 80.0), 80.0, 1.0, 900.0)
        spd = math.radians(num(motion.get("speed", 60.0), 60.0, -720.0, 720.0))
        phase = math.radians(num(motion.get("phase", 0.0), 0.0, -360.0, 360.0))
        a = spd * t + phase
        x = float(oc[0]) + math.cos(a) * rad
        y = float(oc[1]) + math.sin(a) * rad
    elif mtype == "keyframes":
        keys = motion.get("keys")
        if isinstance(keys, list) and keys:
            ks = sorted([k for k in keys if isinstance(k, dict)], key=lambda k: num(k.get("t", 0.0)))
            if t <= num(ks[0].get("t", 0.0)):
                k0 = ks[0]
                x = num(k0.get("x", base_pos[0]), base_pos[0])
                y = num(k0.get("y", base_pos[1]), base_pos[1])
                ang = math.radians(num(k0.get("angle", math.degrees(base_ang))))
            elif t >= num(ks[-1].get("t", 0.0)):
                k1 = ks[-1]
                x = num(k1.get("x", base_pos[0]), base_pos[0])
                y = num(k1.get("y", base_pos[1]), base_pos[1])
                ang = math.radians(num(k1.get("angle", math.degrees(base_ang))))
            else:
                for i in range(len(ks) - 1):
                    t0, t1 = num(ks[i].get("t", 0.0)), num(ks[i + 1].get("t", 0.0))
                    if t0 <= t <= t1 and t1 > t0:
                        u = (t - t0) / (t1 - t0)
                        u = u * u * (3.0 - 2.0 * u)
                        x0, y0 = num(ks[i].get("x", base_pos[0]), base_pos[0]), num(ks[i].get("y", base_pos[1]), base_pos[1])
                        x1, y1 = num(ks[i + 1].get("x", base_pos[0]), base_pos[0]), num(ks[i + 1].get("y", base_pos[1]), base_pos[1])
                        a0 = math.radians(num(ks[i].get("angle", math.degrees(base_ang))))
                        a1 = math.radians(num(ks[i + 1].get("angle", math.degrees(base_ang))))
                        x = x0 + (x1 - x0) * u
                        y = y0 + (y1 - y0) * u
                        ang = a0 + (a1 - a0) * u
                        break
    return x, y, ang


def _tag_match(pattern: str, tag: str) -> bool:
    p = str(pattern or "*").strip().lower()
    if p in ("*", "any", "all", ""):
        return True
    t = str(tag or "").strip().lower()
    if "," in p:
        return any(tok.strip() == t for tok in p.split(","))
    return p == t


def _poly_verts(shape_kind: str, radius: float, sides: int = 5, aspect: float = 2.0) -> list[tuple[float, float]]:
    if shape_kind == "square":
        s = radius * 0.88
        return [(-s, -s), (s, -s), (s, s), (-s, s)]
    if shape_kind == "triangle":
        return [(radius * math.cos(math.pi * 2 * k / 3 - math.pi / 2), radius * math.sin(math.pi * 2 * k / 3 - math.pi / 2)) for k in range(3)]
    if shape_kind == "star":
        pts = []
        for k in range(10):
            r = radius if k % 2 == 0 else radius * 0.48
            a = math.pi * 2 * k / 10 - math.pi / 2
            pts.append((r * math.cos(a), r * math.sin(a)))
        return pts
    # ngon
    n = max(3, min(8, int(sides)))
    return [(radius * math.cos(math.pi * 2 * k / n - math.pi / 2), radius * math.sin(math.pi * 2 * k / n - math.pi / 2)) for k in range(n)]


# =============================================================================
# 2.  PYMUNK PHYSICS SANDBOX SIMULATOR
# =============================================================================
def _build_part_primitives(p: dict[str, Any], rng: random.Random, world: dict[str, float], default_thick: float) -> tuple[tuple[float, float], float, list[dict[str, Any]]]:
    """Convert a high-level spec part into (origin_pos, base_angle_rad, local_primitives)."""
    ptype = str(p.get("type", "line")).lower()
    thick = num(p.get("thickness", default_thick), default_thick, 2.0, 50.0)
    prims: list[dict[str, Any]] = []
    origin = (world["w"] * 0.5, world["h"] * 0.5)
    base_ang = math.radians(num(p.get("angle", 0.0), 0.0, -360.0, 360.0))

    if ptype in ("line", "segment", "wall"):
        p0 = p.get("p0") or p.get("a") or [100, 400]
        p1 = p.get("p1") or p.get("b") or [620, 500]
        x0, y0 = num(p0[0], 100), num(p0[1], 400)
        x1, y1 = num(p1[0], 620), num(p1[1], 500)
        cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
        origin = (cx, cy)
        prims.append({"k": "seg", "a": (x0 - cx, y0 - cy), "b": (x1 - cx, y1 - cy), "r": thick * 0.5})

    elif ptype in ("polyline", "ramp", "chute", "curve"):
        raw_pts = p.get("points") or []
        pts = [(num(pt[0]), num(pt[1])) for pt in raw_pts if isinstance(pt, (list, tuple)) and len(pt) >= 2]
        if len(pts) >= 2:
            if p.get("smooth") and len(pts) >= 3:
                pts = _catmull_rom(pts, subdiv=5)
            cx = sum(q[0] for q in pts) / len(pts)
            cy = sum(q[1] for q in pts) / len(pts)
            origin = (cx, cy)
            for i in range(len(pts) - 1):
                a, b = pts[i], pts[i + 1]
                if math.hypot(b[0] - a[0], b[1] - a[1]) > 1.0:
                    prims.append({"k": "seg", "a": (a[0] - cx, a[1] - cy), "b": (b[0] - cx, b[1] - cy), "r": thick * 0.5})

    elif ptype in ("ring", "arc"):
        c = p.get("center") or p.get("pos") or [world["w"] * 0.5, world["h"] * 0.48]
        origin = (num(c[0], world["w"] * 0.5), num(c[1], world["h"] * 0.48))
        rad = num(p.get("radius", 220.0), 220.0, 22.0, 1200.0)
        segs = int(num(p.get("segments", 52), 52, 12, 120))
        # Build gap intervals in degrees [0, 360)
        gaps: list[tuple[float, float]] = []
        if isinstance(p.get("gaps"), list):
            for g in p["gaps"]:
                if isinstance(g, (list, tuple)) and len(g) >= 2:
                    gaps.append((float(g[0]) % 360.0, clamp(float(g[1]), 0.0, 340.0)))
        elif p.get("gap_deg") or p.get("gap_size_deg"):
            gsz = clamp(num(p.get("gap_deg", p.get("gap_size_deg", 0.0))), 0.0, 340.0)
            gstart = num(p.get("gap_start_deg", 0.0)) % 360.0
            if gsz > 0.5:
                gaps.append((gstart, gsz))
        elif p.get("a0") is not None and p.get("a1") is not None:
            a0 = math.radians(num(p.get("a0", 0.0)))
            a1 = math.radians(num(p.get("a1", 180.0)))
            n_arc = max(4, int(round(segs * abs(a1 - a0) / (2.0 * math.pi))))
            for i in range(n_arc):
                th0 = a0 + (a1 - a0) * (i / float(n_arc))
                th1 = a0 + (a1 - a0) * ((i + 1) / float(n_arc))
                prims.append({
                    "k": "seg",
                    "a": (math.cos(th0) * rad, math.sin(th0) * rad),
                    "b": (math.cos(th1) * rad, math.sin(th1) * rad),
                    "r": thick * 0.5,
                })
            return origin, base_ang, prims

        def _in_gap(deg: float) -> bool:
            d = deg % 360.0
            for gs, gw in gaps:
                diff = (d - gs) % 360.0
                if diff < gw:
                    return True
            return False

        step = 360.0 / segs
        for i in range(segs):
            mid = (i + 0.5) * step
            if _in_gap(mid):
                continue
            th0 = math.radians(i * step)
            th1 = math.radians((i + 1) * step)
            prims.append({
                "k": "seg",
                "a": (math.cos(th0) * rad, math.sin(th0) * rad),
                "b": (math.cos(th1) * rad, math.sin(th1) * rad),
                "r": thick * 0.5,
            })

    elif ptype in ("circle", "peg", "bumper"):
        c = p.get("pos") or p.get("center") or [world["w"] * 0.5, world["h"] * 0.5]
        origin = (num(c[0], world["w"] * 0.5), num(c[1], world["h"] * 0.5))
        rad = num(p.get("radius", 16.0), 16.0, 3.0, 400.0)
        prims.append({"k": "cir", "c": (0.0, 0.0), "r": rad})

    elif ptype in ("box", "rect"):
        c = p.get("center") or p.get("pos") or [world["w"] * 0.5, world["h"] * 0.5]
        origin = (num(c[0], world["w"] * 0.5), num(c[1], world["h"] * 0.5))
        bw = num(p.get("w", 120.0), 120.0, 6.0, 1800.0)
        bh = num(p.get("h", 20.0), 20.0, 4.0, 1800.0)
        verts = [(-bw * 0.5, -bh * 0.5), (bw * 0.5, -bh * 0.5), (bw * 0.5, bh * 0.5), (-bw * 0.5, bh * 0.5)]
        prims.append({"k": "poly", "v": verts})

    elif ptype == "polygon":
        raw_pts = p.get("points") or []
        pts = [(num(pt[0]), num(pt[1])) for pt in raw_pts if isinstance(pt, (list, tuple)) and len(pt) >= 2]
        if len(pts) >= 3:
            cx = sum(q[0] for q in pts) / len(pts)
            cy = sum(q[1] for q in pts) / len(pts)
            origin = (cx, cy)
            prims.append({"k": "poly", "v": [(q[0] - cx, q[1] - cy) for q in pts[:12]]})

    elif ptype == "spinner":
        c = p.get("center") or p.get("pos") or [world["w"] * 0.5, world["h"] * 0.5]
        origin = (num(c[0], world["w"] * 0.5), num(c[1], world["h"] * 0.5))
        blades = int(num(p.get("blades", 4), 4, 2, 10))
        length = num(p.get("length", 110.0), 110.0, 18.0, 500.0)
        hub_r = num(p.get("hub_radius", max(8.0, thick * 0.8)), max(8.0, thick * 0.8), 4.0, 80.0)
        prims.append({"k": "cir", "c": (0.0, 0.0), "r": hub_r})
        for b in range(blades):
            a = 2.0 * math.pi * b / blades
            prims.append({"k": "seg", "a": (0.0, 0.0), "b": (math.cos(a) * length, math.sin(a) * length), "r": thick * 0.5})

    elif ptype == "pegs":
        pts = gen_pegs(p, rng, world)
        rad = num(p.get("radius", 9.0), 9.0, 3.0, 55.0)
        if pts:
            cx = sum(q[0] for q in pts) / len(pts)
            cy = sum(q[1] for q in pts) / len(pts)
            origin = (cx, cy)
            for q in pts:
                prims.append({"k": "cir", "c": (q[0] - cx, q[1] - cy), "r": rad})

    elif ptype == "funnel":
        c = p.get("center") or p.get("pos") or [world["w"] * 0.5, 420.0]
        origin = (num(c[0], world["w"] * 0.5), num(c[1], 420.0))
        top_w = num(p.get("top_w", 520.0), 520.0, 80.0, 1800.0)
        bot_w = num(p.get("bottom_w", 64.0), 64.0, 18.0, 800.0)
        fh = num(p.get("height", 220.0), 220.0, 40.0, 1200.0)
        prims.append({"k": "seg", "a": (-top_w * 0.5, -fh * 0.5), "b": (-bot_w * 0.5, fh * 0.5), "r": thick * 0.5})
        prims.append({"k": "seg", "a": (top_w * 0.5, -fh * 0.5), "b": (bot_w * 0.5, fh * 0.5), "r": thick * 0.5})

    elif ptype == "bins":
        b = p.get("bounds")
        if isinstance(b, (list, tuple)) and len(b) >= 4:
            x0, y0, x1, y1 = [num(v) for v in b[:4]]
        else:
            x0, y0, x1, y1 = 40.0, world["h"] - 260.0, world["w"] - 40.0, world["h"] - 30.0
        cnt = int(num(p.get("count", 7), 7, 2, 18))
        cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
        origin = (cx, cy)
        # Floor
        prims.append({"k": "seg", "a": (x0 - cx, y1 - cy), "b": (x1 - cx, y1 - cy), "r": thick * 0.55})
        # Vertical dividers
        for i in range(cnt + 1):
            xx = x0 + (x1 - x0) * (i / float(cnt))
            prims.append({"k": "seg", "a": (xx - cx, y0 - cy), "b": (xx - cx, y1 - cy), "r": thick * 0.45})

    elif ptype == "gate":
        if p.get("p0") and p.get("p1"):
            x0, y0 = num(p["p0"][0]), num(p["p0"][1])
            x1, y1 = num(p["p1"][0]), num(p["p1"][1])
            cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
            origin = (cx, cy)
            prims.append({"k": "seg", "a": (x0 - cx, y0 - cy), "b": (x1 - cx, y1 - cy), "r": thick * 0.55})
        else:
            c = p.get("center") or p.get("pos") or [world["w"] * 0.5, 520.0]
            origin = (num(c[0], world["w"] * 0.5), num(c[1], 520.0))
            gw = num(p.get("w", 120.0), 120.0, 20.0, 900.0)
            prims.append({"k": "seg", "a": (-gw * 0.5, 0.0), "b": (gw * 0.5, 0.0), "r": thick * 0.55})

    elif ptype in ("sensor", "zone"):
        if isinstance(p.get("bounds"), (list, tuple)) and len(p["bounds"]) >= 4:
            x0, y0, x1, y1 = [num(v) for v in p["bounds"][:4]]
            cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
            bw, bh = max(8.0, x1 - x0), max(8.0, y1 - y0)
            origin = (cx, cy)
            prims.append({"k": "poly", "v": [(-bw * 0.5, -bh * 0.5), (bw * 0.5, -bh * 0.5), (bw * 0.5, bh * 0.5), (-bw * 0.5, bh * 0.5)]})
        else:
            c = p.get("center") or p.get("pos") or [world["w"] * 0.5, world["h"] * 0.85]
            origin = (num(c[0], world["w"] * 0.5), num(c[1], world["h"] * 0.85))
            rad = num(p.get("radius", 60.0), 60.0, 10.0, 600.0)
            prims.append({"k": "cir", "c": (0.0, 0.0), "r": rad})

    return origin, base_ang, prims


def simulate_satisfy(spec: dict[str, Any]) -> dict[str, Any]:
    """Run full pymunk physics simulation (preroll + duration) and record render frames + sound events."""
    s = normalize_spec(spec)
    rng = random.Random(int(s["seed"]))
    duration = float(s["duration"])
    preroll = float(s["preroll"])
    total_sim_sec = preroll + duration
    substeps = int(s["physics"]["substeps"])
    dt_frame = 1.0 / float(FPS)
    dt_sub = dt_frame / float(substeps)
    n_record_frames = int(round(duration * FPS))
    n_preroll_frames = int(round(preroll * FPS))
    total_frames = n_preroll_frames + n_record_frames

    world = s["world"]
    palette = [parse_color(c) for c in s["palette"]]
    max_speed = float(s["physics"]["max_speed"])

    space = pymunk.Space()
    g0 = list(s["physics"]["gravity"])
    space.gravity = (g0[0], g0[1])
    space.damping = float(s["physics"]["damping"])
    g_events = s["physics"]["gravity_events"]

    # Track parts & kinematic metadata
    part_records: list[dict[str, Any]] = []
    shape_to_part: dict[pymunk.Shape, dict[str, Any]] = {}
    shape_budget = 0
    default_static_color = parse_color(s["style"]["static"]["color"])
    default_thick = float(s["style"]["static"]["thickness"])

    for idx, p in enumerate(s["parts"]):
        if shape_budget >= MAX_PARTS_SHAPES:
            break
        origin, base_ang, prims = _build_part_primitives(p, rng, world, default_thick)
        if not prims:
            continue
        ptype = p["type"]
        motion = p.get("motion") if isinstance(p.get("motion"), dict) else None
        is_kinematic = bool(motion) or ptype == "gate"
        body = pymunk.Body(body_type=pymunk.Body.KINEMATIC if is_kinematic else pymunk.Body.STATIC)
        body.position = origin
        body.angle = base_ang
        space.add(body)

        is_sensor = ptype in ("sensor", "zone") or bool(p.get("sensor", False))
        p_col = parse_color(p["color"]) if p.get("color") else (palette[idx % len(palette)] if p.get("palette_color") else default_static_color)
        p_elast = num(p.get("elasticity", s["physics"]["elasticity"]), s["physics"]["elasticity"], 0.0, 1.25)
        p_fric = num(p.get("friction", s["physics"]["friction"]), s["physics"]["friction"], 0.0, 2.0)
        conv_spd = num((motion or {}).get("speed", 0.0), 0.0, -2000.0, 2000.0) if (motion and str(motion.get("type", "")).lower() == "conveyor") else 0.0

        prec: dict[str, Any] = {
            "idx": idx,
            "id": p["id"],
            "type": ptype,
            "tag": p["tag"],
            "body": body,
            "origin": origin,
            "base_ang": base_ang,
            "motion": motion,
            "prims": prims,
            "shapes": [],
            "color": p_col,
            "style": str(p.get("style", s["style"]["static"]["style"])).lower(),
            "sensor": is_sensor,
            "visible": bool(p.get("visible", not is_sensor)),
            "breakable": bool(p.get("breakable", False)),
            "hits_left": int(num(p.get("hits_to_break", 1), 1, 1, 50)),
            "alive": True,
            "flash": 0.0,
            "open_at": num(p.get("open_at", -1.0), -1.0, -1.0, 120.0) if ptype == "gate" else -1.0,
            "close_at": num(p.get("close_at", -1.0), -1.0, -1.0, 120.0) if ptype == "gate" else -1.0,
            "gate_open": False,
            "boost": num(p.get("boost", 0.0), 0.0, 0.0, 2500.0),
        }

        for pr in prims:
            if shape_budget >= MAX_PARTS_SHAPES:
                break
            if pr["k"] == "seg":
                sh = pymunk.Segment(body, pr["a"], pr["b"], max(1.0, pr["r"]))
                if abs(conv_spd) > 1e-3:
                    dx, dy = pr["b"][0] - pr["a"][0], pr["b"][1] - pr["a"][1]
                    ln = math.hypot(dx, dy) or 1.0
                    sh.surface_velocity = ((dx / ln) * conv_spd, (dy / ln) * conv_spd)
            elif pr["k"] == "cir":
                sh = pymunk.Circle(body, max(2.0, pr["r"]), pr["c"])
            else:
                sh = pymunk.Poly(body, pr["v"])
            sh.elasticity = p_elast
            sh.friction = p_fric
            sh.sensor = is_sensor
            sh.collision_type = 2
            space.add(sh)
            prec["shapes"].append(sh)
            shape_to_part[sh] = prec
            shape_budget += 1
        part_records.append(prec)

    # Dynamic bodies store
    bodies: dict[int, dict[str, Any]] = {}
    shape_to_body: dict[pymunk.Shape, dict[str, Any]] = {}
    next_bid = 1
    total_spawned = 0
    counter_val = 0

    def _pick_emitter_color(em: dict[str, Any], sim_t: float, x: float, y: float, idx_n: int) -> tuple[int, int, int]:
        c = em["color"]
        cm = c["mode"]
        if cm == "fixed":
            return parse_color(c["value"])
        if cm == "random_palette":
            return rng.choice(palette)
        if cm == "palette_cycle":
            return palette[idx_n % len(palette)]
        if cm == "gradient_index":
            u = (idx_n * 0.045 * max(0.2, c["speed"])) % 1.0
            return palette_sample(palette, u)
        if cm == "gradient_time":
            u = (sim_t * 0.08 * max(0.1, c["speed"])) % 1.0
            return palette_sample(palette, u)
        if cm == "gradient_x":
            return palette_sample(palette, clamp(x / max(1.0, world["w"]), 0.0, 1.0))
        if cm == "gradient_y":
            return palette_sample(palette, clamp(y / max(1.0, world["h"]), 0.0, 1.0))
        # hue_cycle
        h = (idx_n * 14.0 + sim_t * 45.0 * max(0.1, c["speed"])) % 360.0
        return hsl_rgb(h, c["saturation"], c["lightness"])

    def _spawn_body(
        pos: tuple[float, float],
        vel: tuple[float, float],
        bcfg: dict[str, Any],
        col: tuple[int, int, int],
        sim_t: float,
        grow_cfg: dict[str, Any] | None = None,
        life: float = 0.0,
        gen: int = 0,
        rad_override: float | None = None,
    ) -> dict[str, Any] | None:
        nonlocal next_bid, total_spawned
        if len(bodies) >= MAX_BODIES_HARD:
            return None
        rmin, rmax = bcfg["radius"]
        rad = float(rad_override) if rad_override is not None else rng.uniform(rmin, rmax)
        rad = clamp(rad, 4.0, 110.0)
        skind = bcfg["shape"]
        dens = float(bcfg["density"])
        area = math.pi * rad * rad
        mass = max(0.2, dens * area * 0.01)

        if skind == "circle":
            moment = pymunk.moment_for_circle(mass, 0.0, rad)
            body = pymunk.Body(mass, moment)
            shape = pymunk.Circle(body, rad)
        elif skind == "capsule":
            half_l = rad * max(0.6, float(bcfg.get("aspect", 2.0)) * 0.5)
            moment = pymunk.moment_for_segment(mass, (-half_l, 0), (half_l, 0), rad * 0.65)
            body = pymunk.Body(mass, moment)
            shape = pymunk.Segment(body, (-half_l, 0), (half_l, 0), rad * 0.65)
        else:
            verts = _poly_verts(skind, rad, int(bcfg.get("sides", 5)))
            moment = pymunk.moment_for_poly(mass, verts)
            body = pymunk.Body(mass, moment)
            shape = pymunk.Poly(body, verts)

        body.position = pos
        body.velocity = vel
        body.angular_velocity = num(bcfg.get("spin", 0.0), 0.0, -40.0, 40.0)
        shape.elasticity = float(bcfg["elasticity"])
        shape.friction = float(bcfg["friction"])
        shape.collision_type = 1
        space.add(body, shape)

        bid = next_bid
        next_bid += 1
        total_spawned += 1
        rec = {
            "id": bid,
            "body": body,
            "shape": shape,
            "kind": skind,
            "sides": int(bcfg.get("sides", 5)),
            "aspect": float(bcfg.get("aspect", 2.0)),
            "r0": rad,
            "r": rad,
            "tag": bcfg["tag"],
            "color": col,
            "born": sim_t,
            "life": life,
            "grow": grow_cfg,
            "gen": gen,
            "bcfg": bcfg,
            "trail": [],
            "last_hit_t": -10.0,
        }
        bodies[bid] = rec
        shape_to_body[shape] = rec
        return rec

    def _remove_body(brec: dict[str, Any]) -> None:
        bid = brec["id"]
        if bid not in bodies:
            return
        try:
            space.remove(brec["body"], brec["shape"])
        except Exception:
            pass
        shape_to_body.pop(brec["shape"], None)
        bodies.pop(bid, None)

    def _resize_body_circle(brec: dict[str, Any], new_r: float) -> None:
        if brec["kind"] != "circle":
            return
        new_r = clamp(new_r, 4.0, 140.0)
        if abs(new_r - brec["r"]) < 0.25:
            return
        old_s = brec["shape"]
        body = brec["body"]
        new_s = pymunk.Circle(body, new_r)
        new_s.elasticity = old_s.elasticity
        new_s.friction = old_s.friction
        new_s.collision_type = 1
        try:
            space.remove(old_s)
        except Exception:
            pass
        shape_to_body.pop(old_s, None)
        space.add(new_s)
        brec["shape"] = new_s
        brec["r"] = new_r
        shape_to_body[new_s] = brec

    # Rules setup (auto-add default musical hit rule if none play sound)
    rules = list(s["rules"])
    has_audio_rule = any("play_note" in (r.get("do") or []) for r in rules)
    if not has_audio_rule:
        rules.append({
            "on": "hit",
            "a": "*",
            "b": "*",
            "min_speed": 45.0,
            "cooldown": 0.04,
            "prob": 1.0,
            "do": ["play_note", "flash", "ripple"],
            "track": s["audio"]["tracks"][0]["id"],
            "pitch": "melody" if s["audio"]["tracks"][0].get("melody") else "by_x",
            "duplicate": {"count": 1, "cap": 200, "prob": 1.0, "max_gen": 5, "scale": 0.9},
            "grow": {"factor": 1.05, "max": 2.0},
            "recolor": "part",
        })

    # Deferred mutations from collision callbacks (safe outside pymunk step!)
    pending_spawns: list[tuple] = []
    pending_removes: list[dict[str, Any]] = []
    pending_grows: list[tuple[dict[str, Any], float]] = []
    pending_breaks: list[dict[str, Any]] = []
    rule_last_t: dict[tuple[int, int], float] = {}

    sound_events: list[dict[str, Any]] = []
    ripples: list[dict[str, Any]] = []
    sparks: list[dict[str, Any]] = []
    shape_flash: dict[tuple[int, int], float] = {}
    shape_to_prim_idx: dict[pymunk.Shape, int] = {}
    for pr in part_records:
        for pi_s, sh in enumerate(pr["shapes"]):
            shape_to_prim_idx[sh] = pi_s
    sim_t_box = [0.0]
    total_collisions = [0]
    impact_pulse = [0.0]

    def _fire_collision(arbiter: pymunk.Arbiter, _space: pymunk.Space, _data: dict, is_sensor_enter: bool = False) -> bool:
        nonlocal counter_val
        s1, s2 = arbiter.shapes
        b1 = shape_to_body.get(s1)
        b2 = shape_to_body.get(s2)
        p1 = shape_to_part.get(s1)
        p2 = shape_to_part.get(s2)
        t_now = sim_t_box[0]
        rec_t = t_now - preroll

        # Identify dynamic body & other (part or second body)
        dyn = b1 or b2
        if not dyn:
            return True
        other_part = p2 if b1 else p1
        other_shape = s2 if b1 else s1
        other_body = b2 if (b1 and b2) else None
        tag_a = dyn["tag"]
        tag_b = other_part["tag"] if other_part else (other_body["tag"] if other_body else "world")

        # Contact point & relative impact speed
        cpts = arbiter.contact_point_set.points
        if cpts:
            cx, cy = float(cpts[0].point_a.x), float(cpts[0].point_a.y)
        else:
            cx, cy = float(dyn["body"].position.x), float(dyn["body"].position.y)
        v1 = dyn["body"].velocity
        if other_body:
            v2 = other_body["body"].velocity
            rel_spd = math.hypot(v1.x - v2.x, v1.y - v2.y)
        elif other_part:
            v2 = other_part["body"].velocity
            rel_spd = math.hypot(v1.x - v2.x, v1.y - v2.y)
        else:
            rel_spd = math.hypot(v1.x, v1.y)

        if not is_sensor_enter:
            total_collisions[0] += 1

        # Built-in bumper boost on parts
        if other_part and other_part["boost"] > 1.0 and not is_sensor_enter:
            nrm = arbiter.contact_point_set.normal
            nx, ny = float(nrm.x), float(nrm.y)
            if b1:
                nx, ny = -nx, -ny
            dyn["body"].velocity = (v1.x + nx * other_part["boost"], v1.y + ny * other_part["boost"])

        ev_type = "enter" if is_sensor_enter else "hit"
        for ri, r in enumerate(rules):
            if r["on"] != ev_type:
                continue
            if not is_sensor_enter and rel_spd < float(r["min_speed"]):
                continue
            matched = (_tag_match(r["a"], tag_a) and _tag_match(r["b"], tag_b)) or (_tag_match(r["a"], tag_b) and _tag_match(r["b"], tag_a))
            if not matched:
                continue
            ckey = (ri, dyn["id"])
            if t_now - rule_last_t.get(ckey, -10.0) < float(r["cooldown"]):
                continue
            if float(r["prob"]) < 1.0 and rng.random() > float(r["prob"]):
                continue
            rule_last_t[ckey] = t_now

            for act in r["do"]:
                if act == "play_note" and rec_t >= 0.0:
                    vel_norm = clamp((rel_spd - 30.0) / 950.0, 0.16, 1.0)
                    sound_events.append({
                        "t": rec_t,
                        "track": r["track"],
                        "pitch": r["pitch"],
                        "x": cx,
                        "y": cy,
                        "vel": vel_norm,
                        "radius": dyn["r"],
                    })
                elif act == "flash" and other_part:
                    if other_part["type"] in ("pegs", "bins"):
                        p_sub = shape_to_prim_idx.get(other_shape, -1)
                        if p_sub >= 0:
                            shape_flash[(other_part["idx"], p_sub)] = 1.0
                    else:
                        other_part["flash"] = 1.0
                elif act == "ripple" and s["style"]["ripples"] and rec_t >= -0.35:
                    if len(ripples) < 110:
                        ripples.append({"x": cx, "y": cy, "r": max(8.0, dyn["r"]), "max_r": max(42.0, dyn["r"] * 3.8), "color": dyn["color"], "age": 0.0, "life": 0.42})
                elif act == "spark" and s["style"]["sparks"] and rec_t >= -0.25:
                    if len(sparks) < 260:
                        for _ in range(rng.randint(4, 7)):
                            ang = rng.uniform(0, 2.0 * math.pi)
                            sp = rng.uniform(90.0, 320.0)
                            sparks.append({"x": cx, "y": cy, "vx": math.cos(ang) * sp, "vy": math.sin(ang) * sp, "color": dyn["color"], "age": 0.0, "life": rng.uniform(0.22, 0.45), "r": rng.uniform(2.0, 4.2)})
                elif act == "recolor":
                    rc = r.get("recolor", "part")
                    if rc == "part" and other_part:
                        dyn["color"] = other_part["color"]
                    else:
                        dyn["color"] = rng.choice(palette)
                elif act == "grow":
                    gc = r["grow"]
                    target_r = min(dyn["r0"] * float(gc["max"]), dyn["r"] * float(gc["factor"]))
                    pending_grows.append((dyn, target_r))
                elif act == "duplicate":
                    dc = r["duplicate"]
                    if len(bodies) + len(pending_spawns) < int(dc["cap"]) and dyn["gen"] < int(dc["max_gen"]):
                        if rng.random() <= float(dc["prob"]):
                            for _ in range(int(dc["count"])):
                                jx, jy = rng.uniform(-10.0, 10.0), rng.uniform(-10.0, 10.0)
                                vx = float(v1.x) * 0.85 + rng.uniform(-140.0, 140.0)
                                vy = float(v1.y) * 0.85 - rng.uniform(40.0, 160.0)
                                new_r = max(5.0, dyn["r"] * float(dc["scale"]))
                                new_col = palette[(dyn["id"] + dyn["gen"] + 1) % len(palette)]
                                pending_spawns.append(((cx + jx, cy + jy), (vx, vy), dyn["bcfg"], new_col, t_now, dyn["grow"], dyn["life"], dyn["gen"] + 1, new_r))
                elif act == "boost":
                    boost_v = num(r.get("boost_speed", 420.0), 420.0, 60.0, 2200.0)
                    ang = math.atan2(v1.y, v1.x) if math.hypot(v1.x, v1.y) > 10.0 else -math.pi * 0.5
                    dyn["body"].velocity = (v1.x + math.cos(ang) * boost_v * 0.5, v1.y - boost_v * 0.7)
                elif act == "break_part" and other_part and other_part["alive"]:
                    other_part["hits_left"] -= 1
                    if other_part["hits_left"] <= 0:
                        pending_breaks.append(other_part)
                elif act == "count":
                    if rec_t >= 0.0:
                        counter_val += 1
                elif act == "remove":
                    pending_removes.append(dyn)
        return True

    h_ball_part = space.add_collision_handler(1, 2)
    h_ball_part.begin = lambda arb, sp, data: _fire_collision(arb, sp, data, is_sensor_enter=bool(arb.shapes[1].sensor))
    h_ball_ball = space.add_collision_handler(1, 1)
    h_ball_ball.begin = lambda arb, sp, data: _fire_collision(arb, sp, data, is_sensor_enter=False)

    # Emitter runtime state
    em_state = []
    for em in s["emitters"]:
        em_state.append({
            "em": em,
            "initial_done": False,
            "acc": 0.0,
            "spawned": 0,
            "bursts_done": set(),
        })

    # Recorded per-frame state for rendering
    rec_frames: list[dict[str, Any]] = []
    peak_bodies = 0
    in_frame_counts: list[int] = []
    centroid_history: list[tuple[float, float]] = []
    trail_len_frames = int(round(float(s["style"]["trail"]["length"]) * FPS))
    trail_max_bodies = int(s["style"]["trail"]["max_bodies"])

    for fi in range(total_frames):
        sim_t = fi * dt_frame
        rec_t = sim_t - preroll
        sim_t_box[0] = sim_t

        # 1. Gravity events
        if g_events:
            gx, gy = g0[0], g0[1]
            for ev in g_events:
                et = float(ev["t"]) + preroll
                if sim_t >= et:
                    ramp = max(0.01, float(ev["ramp"]))
                    u = clamp((sim_t - et) / ramp, 0.0, 1.0)
                    gx = gx + (ev["g"][0] - gx) * u
                    gy = gy + (ev["g"][1] - gy) * u
            space.gravity = (gx, gy)

        # 2. Emitters
        for es in em_state:
            em = es["em"]
            t_start = float(em["at"])
            t_end = float(em["until"])
            # Initial count burst at t_start
            if not es["initial_done"] and sim_t >= t_start and int(em["count"]) > 0:
                es["initial_done"] = True
                for k in range(int(em["count"])):
                    sx = em["pos"][0] + rng.uniform(-em["spread"] * 0.5, em["spread"] * 0.5)
                    sy = em["pos"][1] + rng.uniform(-16.0, 16.0)
                    vx = em["vel"][0] + rng.uniform(-em["vel_jitter"][0], em["vel_jitter"][0])
                    vy = em["vel"][1] + rng.uniform(-em["vel_jitter"][1], em["vel_jitter"][1])
                    col = _pick_emitter_color(em, sim_t, sx, sy, es["spawned"])
                    _spawn_body((sx, sy), (vx, vy), em["body"], col, sim_t, em["grow"], float(em["life"]))
                    es["spawned"] += 1
            # Timed bursts
            for bi, bb in enumerate(em["bursts"]):
                if bi not in es["bursts_done"] and sim_t >= float(bb["t"]) + preroll:
                    es["bursts_done"].add(bi)
                    for _ in range(int(bb["n"])):
                        sx = em["pos"][0] + rng.uniform(-em["spread"] * 0.5, em["spread"] * 0.5)
                        sy = em["pos"][1] + rng.uniform(-12.0, 12.0)
                        vx = em["vel"][0] + rng.uniform(-em["vel_jitter"][0], em["vel_jitter"][0])
                        vy = em["vel"][1] + rng.uniform(-em["vel_jitter"][1], em["vel_jitter"][1])
                        col = _pick_emitter_color(em, sim_t, sx, sy, es["spawned"])
                        _spawn_body((sx, sy), (vx, vy), em["body"], col, sim_t, em["grow"], float(em["life"]))
                        es["spawned"] += 1
            # Continuous rate + optional escalation ramp
            if t_start <= sim_t <= t_end and (em["rate"] > 0.0 or em["rate_ramp"] > 0.0):
                cur_rate = clamp(float(em["rate"]) + float(em["rate_ramp"]) * max(0.0, sim_t - t_start), 0.0, 90.0)
                es["acc"] += cur_rate * dt_frame
                while es["acc"] >= 1.0:
                    es["acc"] -= 1.0
                    sx = em["pos"][0] + rng.uniform(-em["spread"] * 0.5, em["spread"] * 0.5)
                    sy = em["pos"][1] + rng.uniform(-6.0, 6.0)
                    vx = em["vel"][0] + rng.uniform(-em["vel_jitter"][0], em["vel_jitter"][0])
                    vy = em["vel"][1] + rng.uniform(-em["vel_jitter"][1], em["vel_jitter"][1])
                    col = _pick_emitter_color(em, sim_t, sx, sy, es["spawned"])
                    _spawn_body((sx, sy), (vx, vy), em["body"], col, sim_t, em["grow"], float(em["life"]))
                    es["spawned"] += 1

        # 3. Kinematic updates + timed gates + physics substeps
        for sub in range(substeps):
            t_sub = sim_t + (sub + 1) * dt_sub
            for pr in part_records:
                if not pr["alive"]:
                    continue
                # Timed gate open/close
                if pr["type"] == "gate" and pr["open_at"] >= 0.0:
                    want_open = (t_sub - preroll) >= pr["open_at"] and (pr["close_at"] < 0.0 or (t_sub - preroll) < pr["close_at"])
                    if want_open != pr["gate_open"]:
                        pr["gate_open"] = want_open
                        for sh in pr["shapes"]:
                            sh.sensor = want_open
                        if want_open:
                            pr["flash"] = 1.0
                            impact_pulse[0] = max(impact_pulse[0], 0.85)
                if pr["motion"] and str(pr["motion"].get("type", "")).lower() != "conveyor":
                    nx, ny, nang = _eval_motion(pr["motion"], t_sub, pr["origin"], pr["base_ang"])
                    b = pr["body"]
                    b.velocity = ((nx - b.position.x) / dt_sub, (ny - b.position.y) / dt_sub)
                    b.angular_velocity = (nang - b.angle) / dt_sub
                    b.position = (nx, ny)
                    b.angle = nang
            space.step(dt_sub)

            # Flush deferred collision mutations safely
            if pending_breaks:
                for pr in pending_breaks:
                    if pr["alive"]:
                        pr["alive"] = False
                        impact_pulse[0] = 1.0
                        for sh in pr["shapes"]:
                            try:
                                space.remove(sh)
                            except Exception:
                                pass
                            shape_to_part.pop(sh, None)
                        # Shatter sparks along part!
                        bx, by = float(pr["body"].position.x), float(pr["body"].position.y)
                        for _ in range(22):
                            ang = rng.uniform(0, 2.0 * math.pi)
                            sp = rng.uniform(140.0, 440.0)
                            sparks.append({"x": bx, "y": by, "vx": math.cos(ang) * sp, "vy": math.sin(ang) * sp, "color": pr["color"], "age": 0.0, "life": rng.uniform(0.35, 0.72), "r": rng.uniform(3.0, 5.5)})
                pending_breaks.clear()
            if pending_removes:
                for br in pending_removes:
                    _remove_body(br)
                pending_removes.clear()
            if pending_grows:
                for br, tr_r in pending_grows:
                    if br["id"] in bodies:
                        _resize_body_circle(br, tr_r)
                pending_grows.clear()
            if pending_spawns:
                for sp_args in pending_spawns:
                    _spawn_body(*sp_args)
                pending_spawns.clear()

        # 4. Per-frame dynamic body upkeep (speed clamp, smooth grow, lifetime, cull far off-world, trails)
        to_cull: list[dict[str, Any]] = []
        for br in list(bodies.values()):
            b = br["body"]
            vx, vy = float(b.velocity.x), float(b.velocity.y)
            spd = math.hypot(vx, vy)
            if spd > max_speed:
                sc = max_speed / spd
                b.velocity = (vx * sc, vy * sc)
            if br["grow"] and br["kind"] == "circle":
                age = sim_t - br["born"]
                u = clamp(age / max(0.2, float(br["grow"]["over"])), 0.0, 1.0)
                target_r = br["r0"] * (1.0 + (float(br["grow"]["to"]) - 1.0) * u)
                _resize_body_circle(br, target_r)
            if br["life"] > 0.0 and (sim_t - br["born"]) > br["life"]:
                to_cull.append(br)
                continue
            px, py = float(b.position.x), float(b.position.y)
            if py > world["h"] + 420.0 or py < -620.0 or px < -520.0 or px > world["w"] + 520.0:
                to_cull.append(br)
                continue
            if trail_len_frames > 0 and len(bodies) <= trail_max_bodies:
                tr = br["trail"]
                tr.append((px, py))
                if len(tr) > trail_len_frames:
                    del tr[:-trail_len_frames]
        for br in to_cull:
            _remove_body(br)

        # 5. Decay flashes, impact pulse, advance ripples & sparks
        if impact_pulse[0] > 0.0:
            impact_pulse[0] = max(0.0, impact_pulse[0] - dt_frame * 3.8)
        for pr in part_records:
            if pr["flash"] > 0.0:
                pr["flash"] = max(0.0, pr["flash"] - dt_frame * 3.8)
        if shape_flash:
            dead_sf = []
            for sk_k in list(shape_flash.keys()):
                nv = shape_flash[sk_k] - dt_frame * 3.8
                if nv <= 0.01:
                    dead_sf.append(sk_k)
                else:
                    shape_flash[sk_k] = nv
            for sk_k in dead_sf:
                shape_flash.pop(sk_k, None)
        alive_ripples = []
        for rp in ripples:
            rp["age"] += dt_frame
            if rp["age"] < rp["life"]:
                alive_ripples.append(rp)
        ripples = alive_ripples
        alive_sparks = []
        for sk in sparks:
            sk["age"] += dt_frame
            if sk["age"] < sk["life"]:
                sk["x"] += sk["vx"] * dt_frame
                sk["y"] += sk["vy"] * dt_frame
                sk["vy"] += 320.0 * dt_frame
                sk["vx"] *= 0.96
                alive_sparks.append(sk)
        sparks = alive_sparks

        # 6. Snapshot if past preroll
        if fi >= n_preroll_frames and len(rec_frames) < n_record_frames:
            n_cur = len(bodies)
            if n_cur > peak_bodies:
                peak_bodies = n_cur
            b_snaps = []
            in_view = 0
            sum_x, sum_y = 0.0, 0.0
            for br in bodies.values():
                bx, by = float(br["body"].position.x), float(br["body"].position.y)
                if -40 <= bx <= world["w"] + 40 and -40 <= by <= world["h"] + 40:
                    in_view += 1
                    sum_x += bx
                    sum_y += by
                b_snaps.append((
                    br["kind"],
                    bx,
                    by,
                    float(br["body"].angle),
                    float(br["r"]),
                    br["color"],
                    br["sides"],
                    br["aspect"],
                    list(br["trail"]) if br["trail"] else None,
                ))
            in_frame_counts.append(in_view)
            if in_view > 0:
                centroid_history.append((sum_x / in_view, sum_y / in_view))

            p_snaps = []
            for pr in part_records:
                if not pr["alive"] or not pr["visible"] or (pr["type"] == "gate" and pr["gate_open"]):
                    continue
                p_snaps.append((
                    pr["idx"],
                    float(pr["body"].position.x),
                    float(pr["body"].position.y),
                    float(pr["body"].angle),
                    float(pr["flash"]),
                ))
            rec_frames.append({
                "t": rec_t,
                "bodies": b_snaps,
                "parts": p_snaps,
                "sub_flashes": dict(shape_flash) if shape_flash else {},
                "impact_pulse": round(impact_pulse[0], 3),
                "ripples": [(rp["x"], rp["y"], rp["r"] + (rp["max_r"] - rp["r"]) * (rp["age"] / rp["life"]), 1.0 - rp["age"] / rp["life"], rp["color"]) for rp in ripples],
                "sparks": [(sk["x"], sk["y"], sk["r"] * (1.0 - sk["age"] / sk["life"]), 1.0 - sk["age"] / sk["life"], sk["color"]) for sk in sparks],
                "counter": counter_val if (s["overlay"]["counter"] and s["overlay"]["counter"]["source"] == "count") else (total_spawned if (s["overlay"]["counter"] and s["overlay"]["counter"]["source"] == "spawned") else n_cur),
            })

    # Compute motion & quality metrics for Simulation QA Gate!
    active_frac = sum(1 for c in in_frame_counts if c > 0) / float(max(1, len(in_frame_counts)))
    avg_in_frame = sum(in_frame_counts) / float(max(1, len(in_frame_counts)))
    if len(centroid_history) >= 2:
        step_dists = [math.hypot(centroid_history[i][0] - centroid_history[i - 1][0], centroid_history[i][1] - centroid_history[i - 1][1]) for i in range(1, len(centroid_history))]
        motion_score = sum(step_dists) / float(max(1, len(step_dists)))
    else:
        motion_score = 0.0

    parts_meta = [
        {
            "idx": pr["idx"],
            "prims": pr["prims"],
            "color": pr["color"],
            "style": pr["style"],
            "type": pr["type"],
        }
        for pr in part_records
    ]

    return {
        "spec": s,
        "frames": rec_frames,
        "parts_meta": parts_meta,
        "sound_events": sound_events,
        "stats": {
            "peak_bodies": peak_bodies,
            "total_spawned": total_spawned,
            "sound_events": len(sound_events),
            "collisions": total_collisions[0],
            "active_frames_frac": round(active_frac, 3),
            "avg_in_frame": round(avg_in_frame, 2),
            "motion_score": round(motion_score, 2),
            "total_frames": len(rec_frames),
        },
    }


# =============================================================================
# 3.  HIGH-AESTHETIC 60 FPS OPENCV + NUMPY STUDIO RENDERER
# =============================================================================
def _bgr(rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    return (int(rgb[2]), int(rgb[1]), int(rgb[0]))


def _build_background(spec: dict[str, Any]) -> np.ndarray:
    """Pre-render lush 720x1280 RGB gradient + subtle atmospheric decor."""
    bg = spec["style"]["bg"]
    stops = [parse_color(c) for c in bg["stops"]]
    ang = math.radians(float(bg["angle"]))
    dx, dy = math.cos(ang), math.sin(ang)

    yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
    nx = (xx / float(WIDTH) - 0.5)
    ny = (yy / float(HEIGHT) - 0.5)
    proj = nx * dx + ny * dy
    u = np.clip((proj - proj.min()) / max(1e-6, proj.max() - proj.min()), 0.0, 1.0)

    img = np.zeros((HEIGHT, WIDTH, 3), dtype=np.float32)
    n_seg = len(stops) - 1
    scaled = u * n_seg
    idx = np.clip(scaled.astype(np.int32), 0, n_seg - 1)
    frac = scaled - idx
    stops_arr = np.array(stops, dtype=np.float32)
    c0 = stops_arr[idx]
    c1 = stops_arr[idx + 1]
    img = c0 + (c1 - c0) * frac[:, :, None]

    # Subtle radial center studio spotlight
    rad_d = np.sqrt(((xx - WIDTH * 0.5) / (WIDTH * 0.65)) ** 2 + ((yy - HEIGHT * 0.44) / (HEIGHT * 0.55)) ** 2)
    spot = np.clip(1.0 - rad_d * 0.55, 0.0, 1.0) ** 1.6
    img += spot[:, :, None] * 14.0

    canvas = np.clip(img, 0, 255).astype(np.uint8)
    decor = bg["decor"]
    dens = float(bg["decor_density"])
    dcol = parse_color(bg["decor_color"])
    rng = random.Random(int(spec["seed"]) + 31337)

    if decor == "stars":
        overlay = canvas.copy()
        for _ in range(int(90 + 180 * dens)):
            sx, sy = rng.randint(0, WIDTH - 1), rng.randint(0, HEIGHT - 1)
            sr = 1 if rng.random() < 0.78 else 2
            al = rng.uniform(0.25, 0.85)
            col = tuple(int(canvas[sy, sx, c] * (1 - al) + dcol[c] * al) for c in range(3))
            cv2.circle(overlay, (sx, sy), sr, col, -1, cv2.LINE_AA)
        canvas = overlay
    elif decor == "bokeh":
        overlay = np.zeros_like(canvas, dtype=np.float32)
        for _ in range(int(14 + 24 * dens)):
            bx, by = rng.randint(0, WIDTH), rng.randint(0, HEIGHT)
            br = rng.randint(24, 95)
            tmp = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
            cv2.circle(tmp, (bx, by), br, dcol, -1, cv2.LINE_AA)
            overlay += tmp.astype(np.float32) * rng.uniform(0.03, 0.08)
        overlay = cv2.GaussianBlur(overlay, (0, 0), 18)
        canvas = np.clip(canvas.astype(np.float32) + overlay, 0, 255).astype(np.uint8)
    elif decor == "grid":
        step = int(max(36, 78 - 32 * dens))
        overlay = canvas.copy()
        for gx in range(0, WIDTH, step):
            cv2.line(overlay, (gx, 0), (gx, HEIGHT), dcol, 1, cv2.LINE_AA)
        for gy in range(0, HEIGHT, step):
            cv2.line(overlay, (0, gy), (WIDTH, gy), dcol, 1, cv2.LINE_AA)
        canvas = cv2.addWeighted(canvas, 0.90, overlay, 0.10, 0)
    elif decor == "dots":
        step = int(max(32, 64 - 24 * dens))
        overlay = canvas.copy()
        for gx in range(step // 2, WIDTH, step):
            for gy in range(step // 2, HEIGHT, step):
                cv2.circle(overlay, (gx, gy), 2, dcol, -1, cv2.LINE_AA)
        canvas = cv2.addWeighted(canvas, 0.88, overlay, 0.12, 0)
    elif decor == "rings":
        overlay = canvas.copy()
        for r in range(80, 900, int(max(55, 110 - 45 * dens))):
            cv2.circle(overlay, (WIDTH // 2, int(HEIGHT * 0.46)), r, dcol, 1, cv2.LINE_AA)
        canvas = cv2.addWeighted(canvas, 0.90, overlay, 0.10, 0)
    elif decor == "aurora":
        # Soft translucent diagonal ribbon waves
        overlay = np.zeros((HEIGHT, WIDTH, 3), dtype=np.float32)
        pal = [parse_color(c) for c in spec["palette"]]
        for k in range(3):
            c = np.array(pal[k % len(pal)], dtype=np.float32)
            band = np.exp(-(((ny + 0.18 * np.sin(nx * 5.0 + k * 2.1) - (k - 1) * 0.24) / 0.18) ** 2))
            overlay += band[:, :, None] * c[None, None, :] * (0.14 + 0.08 * dens)
        canvas = np.clip(canvas.astype(np.float32) + overlay, 0, 255).astype(np.uint8)

    # Subtle radial vignette baked into background
    vig_amt = float(spec["style"]["vignette"])
    if vig_amt > 0.01:
        vig = np.clip(1.0 - (rad_d ** 2.2) * vig_amt * 0.65, 0.22, 1.0)
        canvas = np.clip(canvas.astype(np.float32) * vig[:, :, None], 0, 255).astype(np.uint8)
    return canvas


def _make_ball_sprite(radius: int, rgb: tuple[int, int, int], style: str, spec_amt: float, glow_amt: float) -> tuple[np.ndarray, np.ndarray]:
    """Build a studio-shaded supersampled ball RGBA sprite (returned as rgb_u8, alpha_f32)."""
    r = max(3, int(radius))
    pad = max(4, int(r * (0.45 if glow_amt > 0.2 else 0.18)))
    size = (r + pad) * 2 + 1
    cx = cy = r + pad
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    dx = (xx - cx) / float(r)
    dy = (yy - cy) / float(r)
    dist = np.sqrt(dx * dx + dy * dy)

    base = np.array(rgb, dtype=np.float32)
    # 3D hemisphere normal for realistic studio lighting!
    nz = np.sqrt(np.clip(1.0 - dist * dist, 0.0, 1.0))
    # Key light from upper-left (-0.42, -0.52, 0.74)
    lx, ly, lz = -0.42, -0.52, 0.74
    ndotl = np.clip(dx * lx + dy * ly + nz * lz, 0.0, 1.0)
    # Half-vector for glossy specular highlight
    hx, hy, hz = -0.24, -0.30, 0.92
    ndoth = np.clip(dx * hx + dy * hy + nz * hz, 0.0, 1.0)
    fresnel = np.clip(1.0 - nz, 0.0, 1.0) ** 2.2

    if style == "matte":
        shade = 0.52 + 0.52 * ndotl
        col = base[None, None, :] * shade[:, :, None] + fresnel[:, :, None] * 28.0
    elif style == "neon":
        core = np.clip(1.0 - dist * 0.85, 0.0, 1.0) ** 1.4
        col = base[None, None, :] * (0.75 + 0.45 * ndotl)[:, :, None] + core[:, :, None] * 115.0 + (ndoth ** 26)[:, :, None] * 200.0 * spec_amt
    elif style == "glass" or style == "bubble":
        ring = np.clip(1.0 - np.abs(dist - 0.86) / 0.22, 0.0, 1.0)
        col = base[None, None, :] * (0.28 + 0.55 * fresnel + 0.35 * ring)[:, :, None] + (ndoth ** 42)[:, :, None] * 255.0 * max(0.7, spec_amt)
    elif style == "metal":
        band = 0.35 + 0.75 * (ndotl ** 1.3) + 0.35 * np.clip(dx * 0.5 + dy * 0.6 + nz * 0.6, 0.0, 1.0) ** 4
        col = base[None, None, :] * band[:, :, None] + (ndoth ** 22)[:, :, None] * 235.0 * spec_amt
    elif style == "pearl":
        irid = np.stack([
            np.clip(0.95 + 0.18 * dx, 0, 1.2),
            np.clip(0.95 + 0.16 * dy, 0, 1.2),
            np.clip(1.05 - 0.15 * dx, 0, 1.2),
        ], axis=-1)
        col = (base[None, None, :] * 0.65 + 95.0) * irid * (0.55 + 0.50 * ndotl)[:, :, None] + (ndoth ** 18)[:, :, None] * 210.0 * spec_amt
    elif style == "gem":
        facet = 0.55 + 0.45 * np.abs(np.cos(np.arctan2(dy, dx) * 3.0))
        col = base[None, None, :] * (0.48 + 0.65 * ndotl * facet)[:, :, None] + (ndoth ** 36)[:, :, None] * 255.0 * spec_amt + fresnel[:, :, None] * 70.0
    else:
        # gloss / candy (default ultra-clean studio marble!)
        shade = 0.42 + 0.66 * ndotl
        rim = fresnel * 0.35
        col = base[None, None, :] * shade[:, :, None] + (base[None, None, :] * 0.5 + 127.0) * rim[:, :, None] + (ndoth ** 32)[:, :, None] * 245.0 * spec_amt

    # Smooth anti-aliased edge alpha
    aa_w = 1.35 / float(r)
    ball_alpha = np.clip((1.0 + aa_w * 0.5 - dist) / aa_w, 0.0, 1.0)
    if style in ("glass", "bubble"):
        ball_alpha = ball_alpha * (0.36 + 0.64 * np.clip(fresnel * 1.4 + (ndoth ** 18), 0.0, 1.0))

    # Optional soft outer aura glow
    if glow_amt > 0.05:
        halo = np.exp(-((np.maximum(0.0, dist - 0.85) / max(0.18, 0.32 * glow_amt)) ** 2)) * (0.34 * glow_amt)
        halo_only = halo * (1.0 - ball_alpha)
        alpha = np.clip(ball_alpha + halo_only, 0.0, 1.0)
        col = np.where(ball_alpha[:, :, None] > 0.02, col, base[None, None, :] * 1.15)
    else:
        alpha = ball_alpha

    return np.clip(col, 0, 255).astype(np.uint8), alpha.astype(np.float32)


def _blit_sprite(canvas: np.ndarray, spr_rgb: np.ndarray, spr_a: np.ndarray, x: float, y: float) -> None:
    sh, sw = spr_rgb.shape[:2]
    x0 = int(round(x)) - sw // 2
    y0 = int(round(y)) - sh // 2
    x1, y1 = x0 + sw, y0 + sh
    if x1 <= 0 or y1 <= 0 or x0 >= WIDTH or y0 >= HEIGHT:
        return
    sx0, sy0 = max(0, -x0), max(0, -y0)
    dx0, dy0 = max(0, x0), max(0, y0)
    dx1, dy1 = min(WIDTH, x1), min(HEIGHT, y1)
    sx1, sy1 = sx0 + (dx1 - dx0), sy0 + (dy1 - dy0)
    if dx1 <= dx0 or dy1 <= dy0:
        return
    a = spr_a[sy0:sy1, sx0:sx1, None]
    dst = canvas[dy0:dy1, dx0:dx1].astype(np.float32)
    src = spr_rgb[sy0:sy1, sx0:sx1].astype(np.float32)
    canvas[dy0:dy1, dx0:dx1] = (dst * (1.0 - a) + src * a).astype(np.uint8)


def _compute_camera_track(spec: dict[str, Any], frames: list[dict[str, Any]]) -> list[tuple[float, float, float]]:
    """Precompute smooth (cam_cx, cam_cy, zoom) for every recorded frame."""
    cam = spec["camera"]
    mode = cam["mode"]
    w, h = float(spec["world"]["w"]), float(spec["world"]["h"])
    cx, cy = float(cam["center"][0]), float(cam["center"][1])
    z0, z1 = float(cam["zoom"]), float(cam["zoom_to"])
    sm = float(cam["smooth"])
    lead = float(cam["lead"])
    n = len(frames)
    out: list[tuple[float, float, float]] = []

    cur_x, cur_y, cur_z = cx, cy, z0
    for i, fr in enumerate(frames):
        u = i / float(max(1, n - 1))
        t = fr["t"]
        if mode == "fixed":
            tx, ty, tz = cx, cy, z0
        elif mode == "zoom":
            uu = u * u * (3.0 - 2.0 * u)
            tx, ty, tz = cx, cy, z0 + (z1 - z0) * uu
        elif mode == "keyframes" and cam["keys"]:
            ks = cam["keys"]
            if t <= ks[0]["t"]:
                tx, ty, tz = ks[0]["center"][0], ks[0]["center"][1], ks[0]["zoom"]
            elif t >= ks[-1]["t"]:
                tx, ty, tz = ks[-1]["center"][0], ks[-1]["center"][1], ks[-1]["zoom"]
            else:
                tx, ty, tz = cur_x, cur_y, cur_z
                for k in range(len(ks) - 1):
                    if ks[k]["t"] <= t <= ks[k + 1]["t"] and ks[k + 1]["t"] > ks[k]["t"]:
                        uu = (t - ks[k]["t"]) / (ks[k + 1]["t"] - ks[k]["t"])
                        uu = uu * uu * (3.0 - 2.0 * uu)
                        tx = ks[k]["center"][0] + (ks[k + 1]["center"][0] - ks[k]["center"][0]) * uu
                        ty = ks[k]["center"][1] + (ks[k + 1]["center"][1] - ks[k]["center"][1]) * uu
                        tz = ks[k]["zoom"] + (ks[k + 1]["zoom"] - ks[k]["zoom"]) * uu
                        break
        else:
            bs = fr["bodies"]
            if bs:
                if mode == "follow_lowest":
                    tgt = max(bs, key=lambda b: b[2])
                    tx, ty = tgt[1], tgt[2] + lead
                elif mode == "follow_lead":
                    tgt = bs[0]
                    tx, ty = tgt[1], tgt[2] + lead
                else:
                    tx = sum(b[1] for b in bs) / len(bs)
                    ty = sum(b[2] for b in bs) / len(bs) + lead
            else:
                tx, ty = cur_x, cur_y
            tz = z0 + (z1 - z0) * u
        cur_x += (tx - cur_x) * sm
        cur_y += (ty - cur_y) * sm
        cur_z += (tz - cur_z) * sm
        # Clamp camera cleanly inside world bounds when zoom >= 1
        out.append((cur_x, cur_y, cur_z))
    return out


def _draw_overlay_pill(canvas: np.ndarray, text: str, cy: int, alpha: float, accent_rgb: tuple[int, int, int]) -> None:
    if not text or alpha <= 0.02:
        return
    # Strip unsupported unicode/emoji glyphs for OpenCV Hershey font cleanly
    clean_txt = "".join(ch for ch in str(text) if 32 <= ord(ch) <= 126).strip()
    if not clean_txt:
        return
    font = cv2.FONT_HERSHEY_DUPLEX
    scale = 0.76
    thick = 2
    (tw, th), _ = cv2.getTextSize(clean_txt, font, scale, thick)
    if tw > WIDTH - 108:
        scale *= (WIDTH - 108) / float(tw)
        (tw, th), _ = cv2.getTextSize(clean_txt, font, scale, thick)
    px, py = 26, 14
    x0 = max(28, (WIDTH - tw) // 2 - px)
    x1 = min(WIDTH - 28, (WIDTH + tw) // 2 + px)
    y0 = max(24, cy - th // 2 - py)
    y1 = min(HEIGHT - 24, cy + th // 2 + py)
    rad = max(10, (y1 - y0) // 2)

    ov = canvas.copy()
    # Soft drop shadow + rounded stadium fill
    def _stadium(img_dst, sx0, sy0, sx1, sy1, rr, color, border=-1):
        rr = min(rr, max(2, (sx1 - sx0) // 2), max(2, (sy1 - sy0) // 2))
        if border < 0:
            cv2.rectangle(img_dst, (sx0 + rr, sy0), (sx1 - rr, sy1), color, -1, cv2.LINE_AA)
            cv2.rectangle(img_dst, (sx0, sy0 + rr), (sx1, sy1 - rr), color, -1, cv2.LINE_AA)
            cv2.circle(img_dst, (sx0 + rr, sy0 + rr), rr, color, -1, cv2.LINE_AA)
            cv2.circle(img_dst, (sx1 - rr, sy0 + rr), rr, color, -1, cv2.LINE_AA)
            cv2.circle(img_dst, (sx0 + rr, sy1 - rr), rr, color, -1, cv2.LINE_AA)
            cv2.circle(img_dst, (sx1 - rr, sy1 - rr), rr, color, -1, cv2.LINE_AA)
        else:
            cv2.line(img_dst, (sx0 + rr, sy0), (sx1 - rr, sy0), color, border, cv2.LINE_AA)
            cv2.line(img_dst, (sx0 + rr, sy1), (sx1 - rr, sy1), color, border, cv2.LINE_AA)
            cv2.line(img_dst, (sx0, sy0 + rr), (sx0, sy1 - rr), color, border, cv2.LINE_AA)
            cv2.line(img_dst, (sx1, sy0 + rr), (sx1, sy1 - rr), color, border, cv2.LINE_AA)
            cv2.ellipse(img_dst, (sx0 + rr, sy0 + rr), (rr, rr), 0, 180, 270, color, border, cv2.LINE_AA)
            cv2.ellipse(img_dst, (sx1 - rr, sy0 + rr), (rr, rr), 0, 270, 360, color, border, cv2.LINE_AA)
            cv2.ellipse(img_dst, (sx0 + rr, sy1 - rr), (rr, rr), 0, 90, 180, color, border, cv2.LINE_AA)
            cv2.ellipse(img_dst, (sx1 - rr, sy1 - rr), (rr, rr), 0, 0, 90, color, border, cv2.LINE_AA)

    _stadium(ov, x0 + 2, y0 + 5, x1 + 2, y1 + 5, rad, (3, 5, 12), -1)
    _stadium(ov, x0, y0, x1, y1, rad, (12, 17, 34), -1)
    _stadium(ov, x0, y0, x1, y1, rad, accent_rgb, 2)
    cv2.putText(ov, clean_txt, ((WIDTH - tw) // 2, cy + th // 2 - 2), font, scale, (248, 250, 252), thick, cv2.LINE_AA)
    cv2.addWeighted(ov, clamp(alpha, 0.0, 0.92), canvas, 1.0 - clamp(alpha, 0.0, 0.92), 0.0, canvas)


def _render_single_frame(
    fr: dict[str, Any],
    cam: tuple[float, float, float],
    spec: dict[str, Any],
    bg: np.ndarray,
    parts_meta: dict[int, dict[str, Any]],
    sprite_cache: dict[tuple, tuple[np.ndarray, np.ndarray]],
) -> np.ndarray:
    canvas = bg.copy()
    cam_x, cam_y, zoom = cam
    ip = float(fr.get("impact_pulse") or 0.0)
    if ip > 0.02:
        t_sh = float(fr.get("t") or 0.0)
        amp = 5.5 * (ip * ip)
        cam_x += math.sin(t_sh * 78.0) * amp
        cam_y += math.cos(t_sh * 92.0) * amp
    s_style = spec["style"]
    b_style = s_style["ball"]["style"]
    b_spec = float(s_style["ball"]["specular"])
    b_glow = float(s_style["ball"]["glow"])
    glow_layer = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8) if float(s_style["bloom"]) > 0.05 else None

    def to_scr(wx: float, wy: float) -> tuple[int, int]:
        sx = (wx - cam_x) * zoom + WIDTH * 0.5
        sy = (wy - cam_y) * zoom + HEIGHT * 0.5
        return int(round(sx)), int(round(sy))

    # 1. Draw trails behind bodies
    t_alpha = float(s_style["trail"]["alpha"])
    if t_alpha > 0.02:
        trail_ov = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
        has_trails = False
        for b in fr["bodies"]:
            tr = b[8]
            if not tr or len(tr) < 2:
                continue
            has_trails = True
            col = b[5]
            n_tr = len(tr)
            for k in range(1, n_tr):
                u = k / float(n_tr)
                p0 = to_scr(tr[k - 1][0], tr[k - 1][1])
                p1 = to_scr(tr[k][0], tr[k][1])
                w_px = max(1, int(round(b[4] * zoom * 0.85 * u)))
                c_dim = (int(col[0] * u), int(col[1] * u), int(col[2] * u))
                cv2.line(trail_ov, p0, p1, c_dim, w_px, cv2.LINE_AA)
        if has_trails:
            canvas = cv2.addWeighted(canvas, 1.0, trail_ov, t_alpha, 0)
            if glow_layer is not None:
                glow_layer = cv2.add(glow_layer, trail_ov)

    # 2. Draw static & kinematic contraption parts (shadows pass -> colored strokes -> neon inner cores = ZERO segment notches!)
    sub_flashes = fr.get("sub_flashes") or {}
    draw_shadow = float(s_style["shadow"]) > 0.05
    for pidx, px, py, pang, flash in fr["parts"]:
        pm = parts_meta[pidx]
        ca, sa = math.cos(pang), math.sin(pang)
        base_col = pm["color"]
        p_style = pm["style"]
        has_sub = pm["type"] in ("pegs", "bins")

        # Pass 2a: drop shadows (drawn underneath entire part so ring segments never notch each other!)
        if draw_shadow:
            for pr in pm["prims"]:
                if pr["k"] == "seg":
                    ax, ay = pr["a"]
                    bx, by = pr["b"]
                    s0 = to_scr(px + ax * ca - ay * sa, py + ax * sa + ay * ca)
                    s1 = to_scr(px + bx * ca - by * sa, py + bx * sa + by * ca)
                    th = max(2, int(round(pr["r"] * 2.0 * zoom)))
                    cv2.line(canvas, (s0[0] + 3, s0[1] + 5), (s1[0] + 3, s1[1] + 5), (4, 6, 14), th + 2, cv2.LINE_AA)
                elif pr["k"] == "cir":
                    ox, oy = pr["c"]
                    sc = to_scr(px + ox * ca - oy * sa, py + ox * sa + oy * ca)
                    rr = max(2, int(round(pr["r"] * zoom)))
                    cv2.circle(canvas, (sc[0] + 2, sc[1] + 4), rr, (4, 6, 14), -1, cv2.LINE_AA)

        # Pass 2b: base strokes / shapes + glow layer
        seg_cores: list[tuple[tuple[int, int], tuple[int, int], tuple[int, int, int], int]] = []
        for prim_i, pr in enumerate(pm["prims"]):
            fl = float(sub_flashes.get((pidx, prim_i), 0.0)) if has_sub else flash
            if fl > 0.02 and s_style["flash_parts"]:
                draw_col = lerp_color(base_col, (255, 255, 255), clamp(fl * 0.82, 0.0, 0.88))
            else:
                draw_col = base_col

            if pr["k"] == "seg":
                ax, ay = pr["a"]
                bx, by = pr["b"]
                s0 = to_scr(px + ax * ca - ay * sa, py + ax * sa + ay * ca)
                s1 = to_scr(px + bx * ca - by * sa, py + bx * sa + by * ca)
                th = max(2, int(round(pr["r"] * 2.0 * zoom)))
                cv2.line(canvas, s0, s1, draw_col, th, cv2.LINE_AA)
                if p_style in ("neon", "glass", "metal") and th >= 4:
                    seg_cores.append((s0, s1, lerp_color(draw_col, (255, 255, 255), 0.55), max(1, th // 3)))
                if glow_layer is not None and (p_style == "neon" or fl > 0.15):
                    cv2.line(glow_layer, s0, s1, draw_col, max(2, int(th * (1.2 + 0.7 * fl))), cv2.LINE_AA)

            elif pr["k"] == "cir":
                ox, oy = pr["c"]
                sc = to_scr(px + ox * ca - oy * sa, py + ox * sa + oy * ca)
                rr = max(2, int(round(pr["r"] * zoom)))
                cv2.circle(canvas, sc, rr, draw_col, -1, cv2.LINE_AA)
                if rr >= 5:
                    hi = lerp_color(draw_col, (255, 255, 255), 0.58)
                    cv2.circle(canvas, (sc[0] - rr // 3, sc[1] - rr // 3), max(1, rr // 3), hi, -1, cv2.LINE_AA)
                if glow_layer is not None and (p_style == "neon" or fl > 0.12):
                    cv2.circle(glow_layer, sc, int(rr * (1.15 + 0.65 * fl)), draw_col, -1, cv2.LINE_AA)

            elif pr["k"] == "poly":
                pts = [to_scr(px + vx * ca - vy * sa, py + vx * sa + vy * ca) for vx, vy in pr["v"]]
                arr = np.array(pts, dtype=np.int32)
                cv2.fillPoly(canvas, [arr], draw_col, cv2.LINE_AA)
                hi = lerp_color(draw_col, (255, 255, 255), 0.45)
                cv2.polylines(canvas, [arr], True, hi, 2, cv2.LINE_AA)
                if glow_layer is not None and (p_style == "neon" or fl > 0.15):
                    cv2.polylines(glow_layer, [arr], True, draw_col, 4, cv2.LINE_AA)

        # Pass 2c: crisp uninterrupted inner laser core on neon/glass/metal rails
        for s0, s1, inner_col, cth in seg_cores:
            cv2.line(canvas, s0, s1, inner_col, cth, cv2.LINE_AA)

    # 3. Draw expanding shockwave ripples
    for rx, ry, r_rad, r_al, r_col in fr["ripples"]:
        sc = to_scr(rx, ry)
        rr = max(2, int(round(r_rad * zoom)))
        col = (int(r_col[0] * r_al), int(r_col[1] * r_al), int(r_col[2] * r_al))
        cv2.circle(canvas, sc, rr, col, max(1, int(round(2.5 * r_al))), cv2.LINE_AA)
        if glow_layer is not None:
            cv2.circle(glow_layer, sc, rr, col, 3, cv2.LINE_AA)

    # 4. Draw dynamic bodies (circles use supersampled studio sprites!)
    for kind, bx, by, bang, brad, bcol, bsides, baspect, _tr in fr["bodies"]:
        sx, sy = to_scr(bx, by)
        rr = max(2, int(round(brad * zoom)))
        if sx < -rr * 2 or sx > WIDTH + rr * 2 or sy < -rr * 2 or sy > HEIGHT + rr * 2:
            continue
        if kind == "circle":
            key = (rr, bcol, b_style)
            spr = sprite_cache.get(key)
            if spr is None:
                spr = _make_ball_sprite(rr, bcol, b_style, b_spec, b_glow)
                if len(sprite_cache) < 2400:
                    sprite_cache[key] = spr
            _blit_sprite(canvas, spr[0], spr[1], sx, sy)
            if glow_layer is not None and b_glow > 0.25:
                cv2.circle(glow_layer, (sx, sy), max(2, int(rr * 0.9)), bcol, -1, cv2.LINE_AA)
        elif kind == "capsule":
            half_l = brad * max(0.6, baspect * 0.5) * zoom
            ca, sa = math.cos(bang), math.sin(bang)
            p0 = (int(round(sx - ca * half_l)), int(round(sy - sa * half_l)))
            p1 = (int(round(sx + ca * half_l)), int(round(sy + sa * half_l)))
            th = max(3, int(round(brad * 1.3 * zoom)))
            cv2.line(canvas, p0, p1, bcol, th, cv2.LINE_AA)
            cv2.line(canvas, p0, p1, lerp_color(bcol, (255, 255, 255), 0.45), max(1, th // 3), cv2.LINE_AA)
        else:
            verts = _poly_verts(kind, brad * zoom, bsides)
            ca, sa = math.cos(bang), math.sin(bang)
            pts = np.array([(int(round(sx + vx * ca - vy * sa)), int(round(sy + vx * sa + vy * ca))) for vx, vy in verts], dtype=np.int32)
            cv2.fillPoly(canvas, [pts], bcol, cv2.LINE_AA)
            cv2.polylines(canvas, [pts], True, lerp_color(bcol, (255, 255, 255), 0.55), 2, cv2.LINE_AA)
            if glow_layer is not None and b_glow > 0.2:
                cv2.polylines(glow_layer, [pts], True, bcol, 3, cv2.LINE_AA)

    # 5. Draw glowing collision sparks
    for skx, sky, skr, ska, skc in fr["sparks"]:
        sc = to_scr(skx, sky)
        rr = max(1, int(round(skr * zoom)))
        col = lerp_color(skc, (255, 255, 255), 0.45)
        col = (int(col[0] * ska), int(col[1] * ska), int(col[2] * ska))
        cv2.circle(canvas, sc, rr, col, -1, cv2.LINE_AA)
        if glow_layer is not None:
            cv2.circle(glow_layer, sc, rr + 1, col, -1, cv2.LINE_AA)

    # 6. Fast studio Gaussian bloom pass!
    bloom = float(s_style["bloom"])
    if glow_layer is not None and bloom > 0.05:
        small = cv2.resize(glow_layer, (WIDTH // 4, HEIGHT // 4), interpolation=cv2.INTER_AREA)
        blur = cv2.GaussianBlur(small, (0, 0), 5.5)
        up = cv2.resize(blur, (WIDTH, HEIGHT), interpolation=cv2.INTER_LINEAR)
        canvas = np.clip(canvas.astype(np.float32) + up.astype(np.float32) * (bloom * 0.95), 0, 255).astype(np.uint8)

    # 7. Minimal sleek on-screen overlay (hook pill + optional live counter)
    ov = spec["overlay"]
    t = fr["t"]
    if ov["hook_text"] and t < float(ov["hook_until"]):
        fade_in = clamp(t / 0.22, 0.0, 1.0)
        fade_out = clamp((float(ov["hook_until"]) - t) / 0.35, 0.0, 1.0)
        _draw_overlay_pill(canvas, ov["hook_text"], 112, min(fade_in, fade_out), parse_color(spec["palette"][0]))
    if ov["counter"] and t >= float(ov["counter"]["from"]):
        c_cfg = ov["counter"]
        txt = f"{c_cfg['label']}: {fr['counter']}"
        _draw_overlay_pill(canvas, txt, int(c_cfg["y"]), 0.84, parse_color(spec["palette"][-1]))
    for ln in ov.get("lines") or []:
        if float(ln["t"]) <= t <= float(ln["until"]):
            al = min(clamp((t - float(ln["t"])) / 0.2, 0.0, 1.0), clamp((float(ln["until"]) - t) / 0.25, 0.0, 1.0))
            _draw_overlay_pill(canvas, ln["text"], int(ln["y"]), al, parse_color(spec["palette"][0]))

    # 8. Seamless loop ending fade
    fade_s = float(spec["ending"]["fade"])
    dur = float(spec["duration"])
    if fade_s > 0.05 and t > dur - fade_s:
        u = clamp((dur - t) / fade_s, 0.0, 1.0)
        canvas = (canvas.astype(np.float32) * (u * u * (3.0 - 2.0 * u))).astype(np.uint8)
    return canvas


# Multiprocessing worker state
_G_STATE: dict[str, Any] = {}


def _init_render_worker(spec: dict[str, Any], bg: np.ndarray, parts_meta: dict[int, dict[str, Any]]) -> None:
    _G_STATE["spec"] = spec
    _G_STATE["bg"] = bg
    _G_STATE["parts_meta"] = parts_meta
    _G_STATE["cache"] = {}


def _render_chunk_worker(args: tuple[int, list[dict[str, Any]], list[tuple[float, float, float]], str]) -> str:
    chunk_idx, frames_chunk, cam_chunk, out_seg_path = args
    spec = _G_STATE["spec"]
    bg = _G_STATE["bg"]
    parts_meta = _G_STATE["parts_meta"]
    cache = _G_STATE["cache"]

    ffmpeg_cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{WIDTH}x{HEIGHT}",
        "-r", str(FPS),
        "-i", "-",
        "-an",
        "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        "-c:v", "libx264",
        "-profile:v", "high",
        "-level:v", "4.2",
        "-pix_fmt", "yuv420p",
        "-fps_mode", "cfr",
        "-r", str(FPS),
        "-g", str(FPS),
        "-keyint_min", str(FPS),
        "-sc_threshold", "0",
        "-bf", "2",
        "-refs", "3",
        "-video_track_timescale", "60000",
        "-crf", "18",
        "-maxrate", "5500k",
        "-bufsize", "11000k",
        "-preset", "fast",
        "-colorspace", "bt709",
        "-color_primaries", "bt709",
        "-color_trc", "bt709",
        out_seg_path,
    ]
    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE)
    try:
        for fr, cam in zip(frames_chunk, cam_chunk):
            rgb = _render_single_frame(fr, cam, spec, bg, parts_meta, cache)
            proc.stdin.write(np.ascontiguousarray(rgb, dtype=np.uint8).tobytes())
    finally:
        if proc.stdin:
            try:
                proc.stdin.close()
            except Exception:
                pass
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"Satisfy render chunk {chunk_idx} FFmpeg failed with exit code {rc}")
    return out_seg_path


def render_satisfy_mp4(
    sim: dict[str, Any],
    wav_path: str,
    out_mp4_path: str,
    qa_sheet_path: str | None = None,
    workers: int = 3,
) -> dict[str, Any]:
    """Render 720x1280 @ 60.00 FPS video from simulation + audio WAV, save QA contact sheet, verify via ffprobe."""
    spec = sim["spec"]
    frames = sim["frames"]
    n_frames = len(frames)
    if n_frames < FPS * 4:
        raise RuntimeError(f"Too few frames recorded ({n_frames})")

    bg = _build_background(spec)
    parts_meta = {pm["idx"]: pm for pm in sim["parts_meta"]}
    cam_track = _compute_camera_track(spec, frames)

    # 1. Visual preflight QA (4 keyframes across episode) + optional contact sheet
    kf_idxs = [min(n_frames - 1, int(n_frames * f)) for f in (0.04, 0.34, 0.68, 0.90)]
    kf_imgs: list[np.ndarray] = []
    stds: list[float] = []
    local_cache: dict[tuple, tuple[np.ndarray, np.ndarray]] = {}
    for ki in kf_idxs:
        rgb = _render_single_frame(frames[ki], cam_track[ki], spec, bg, parts_meta, local_cache)
        kf_imgs.append(rgb)
        stds.append(float(rgb.astype(np.float32).std()))
    if min(stds) < 12.0:
        raise RuntimeError(f"Satisfy visual preflight failed: blank/flat frame (stds={[round(x, 1) for x in stds]})")

    if qa_sheet_path:
        sheet = Image.new("RGB", (360 * 4, 640), (8, 10, 18))
        for i, arr in enumerate(kf_imgs):
            sheet.paste(Image.fromarray(arr).resize((360, 640), Image.LANCZOS), (i * 360, 0))
        sheet.save(qa_sheet_path)
    print(f"[Satisfy QA] Visual preflight PASS | keyframe stds={[round(x, 1) for x in stds]}", flush=True)

    # 2. Parallel chunk encoding
    tmp_dir = tempfile.mkdtemp(prefix="pravaah_satisfy_")
    try:
        n_workers = max(1, min(workers, os.cpu_count() or 2, 4))
        chunk_sz = math.ceil(n_frames / float(n_workers))
        jobs = []
        for wi in range(n_workers):
            i0 = wi * chunk_sz
            i1 = min(n_frames, (wi + 1) * chunk_sz)
            if i0 < i1:
                jobs.append((wi, frames[i0:i1], cam_track[i0:i1], os.path.join(tmp_dir, f"seg_{wi:02d}.mp4")))

        t0 = time.time()
        if len(jobs) == 1:
            _init_render_worker(spec, bg, parts_meta)
            seg_paths = [_render_chunk_worker(jobs[0])]
        else:
            with ProcessPoolExecutor(max_workers=len(jobs), initializer=_init_render_worker, initargs=(spec, bg, parts_meta)) as ex:
                seg_paths = list(ex.map(_render_chunk_worker, jobs))
        print(f"[Satisfy] Rendered {n_frames} frames @ {FPS}fps in {time.time() - t0:.1f}s ({len(jobs)} workers)", flush=True)

        # 3. Concat + mux 48 kHz AAC stereo audio
        concat_txt = os.path.join(tmp_dir, "concat.txt")
        with open(concat_txt, "w", encoding="utf-8") as cf:
            for sp in seg_paths:
                cf.write(f"file '{os.path.abspath(sp)}'\n")

        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-f", "concat", "-safe", "0", "-i", concat_txt,
                "-i", wav_path,
                "-c:v", "copy",
                "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "160k",
                "-shortest",
                "-video_track_timescale", "60000",
                "-movflags", "+faststart",
                out_mp4_path,
            ],
            check=True,
        )

        # 4. Hard ffprobe 720x1280 @ 60.00 FPS + audio verification gate
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", out_mp4_path],
            capture_output=True, text=True, check=True,
        )
        pdata = json.loads(probe.stdout)
        streams = pdata.get("streams") or []
        v_s = next((s for s in streams if s.get("codec_type") == "video"), None)
        a_s = next((s for s in streams if s.get("codec_type") == "audio"), None)
        if not v_s or not a_s:
            raise RuntimeError("Satisfy post-mux QA failed: missing video or audio stream")
        pw, ph = int(v_s.get("width") or 0), int(v_s.get("height") or 0)

        def _rate(rs: Any) -> float:
            s_val = str(rs or "0/1")
            if "/" in s_val:
                n_v, d_v = s_val.split("/", 1)
                return (float(n_v or 0) / float(d_v or 1)) if float(d_v or 0) > 0 else 0.0
            return float(s_val or 0)

        afps, rfps = _rate(v_s.get("avg_frame_rate")), _rate(v_s.get("r_frame_rate"))
        if pw != WIDTH or ph != HEIGHT or afps < 59.5 or rfps < 59.5:
            raise RuntimeError(f"Satisfy QA failed: need {WIDTH}x{HEIGHT}@60fps, got {pw}x{ph} avg={afps:.2f} r={rfps:.2f}")

        real_dur = float((pdata.get("format") or {}).get("duration") or spec["duration"])
        print(f"[Satisfy QA PASS] {out_mp4_path}: {pw}x{ph} @ {afps:.2f}fps, dur={real_dur:.2f}s, audio=48kHz stereo", flush=True)
        return {
            "width": pw,
            "height": ph,
            "fps": round(afps, 2),
            "duration_sec": round(real_dur, 2),
            "keyframe_stds": [round(x, 1) for x in stds],
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# =============================================================================
# 4.  GEMINI SPEC DIRECTOR + AUTOMATIC SIMULATION QA SELF-HEAL
# =============================================================================
ENGINE_SCHEMA_GUIDE = """
SATISFY LAB 2D PHYSICS SANDBOX SPEC SCHEMA (720x1280 vertical canvas, origin top-left (0,0), bottom-right (720,1280)):
- duration: 16..32 (seconds), preroll: 1.5..4.0 (seconds simulated before Frame 0 so video starts MID-ACTION!), seed: int
- world: {"w": 720, "h": 1280} (can be taller e.g. h=2400 if camera mode is "follow_lowest" or "follow_lead"!)
- physics: {"gravity": [0, 1200], "damping": 0.998, "elasticity": 0.72, "friction": 0.15, "max_speed": 2200, "substeps": 4, "gravity_events": [{"t": 12, "g": [0, -600], "ramp": 0.6}]}
- palette: 4-7 vibrant harmonious hex colors (high contrast against dark/rich bg!)
- style:
    bg: {"stops": ["#060918", "#161036"], "angle": 90, "decor": "none|stars|bokeh|grid|rings|dots|aurora", "decor_density": 0.5, "decor_color": "#ffffff"}
    static: {"style": "neon|solid|glass|wood|metal|pastel|chalk", "color": "#38bdf8", "glow": 0.7, "thickness": 10}
    ball: {"style": "gloss|neon|glass|pearl|metal|matte|gem|candy|bubble", "specular": 0.85, "glow": 0.45}
    trail: {"length": 0.18, "alpha": 0.45, "max_bodies": 120} (length in seconds 0..0.6; great for single/few hero balls!)
    bloom: 0.55, shadow: 0.25, vignette: 0.35, ripples: true, sparks: true, flash_parts: true
- camera: {"mode": "fixed|zoom|follow_lead|follow_centroid|follow_lowest|keyframes", "zoom": 1.0, "zoom_to": 1.0, "center": [360, 640], "smooth": 0.08}
- parts: array of static/kinematic geometry objects! Each supports optional: id, tag, color, palette_color(bool), style, elasticity, friction, boost(impulse), breakable(bool), hits_to_break(int), motion:
    * {"type":"ring", "center":[360,600], "radius":260, "gap_deg":42, "gap_start_deg":0, "thickness":11, "tag":"ring", "motion":{"type":"rotate","speed":45}}
      (Stack 4-8 concentric rotating rings with different radii/speeds/colors and breakable:true for iconic viral Ring Escape!)
    * {"type":"pegs", "pattern":"grid|hex|triangle|diamond|ring|spiral|phyllotaxis|random", "bounds":[80,260,640,940], "rows":10, "cols":8, "radius":9, "tag":"peg", "palette_color":true}
    * {"type":"spinner", "center":[360,540], "blades":4, "length":130, "thickness":10, "tag":"spinner", "motion":{"type":"rotate","speed":90}}
    * {"type":"funnel", "center":[360,340], "top_w":580, "bottom_w":76, "height":210, "thickness":10, "tag":"funnel"}
    * {"type":"bins", "bounds":[45,980,675,1220], "count":7, "thickness":8, "tag":"bin"}
    * {"type":"gate", "center":[360,460], "w":120, "open_at":8.0, "thickness":10, "tag":"gate"} (holds balls back then releases a giant avalanche!)
    * {"type":"line", "p0":[60,300], "p1":[320,440], "thickness":10, "tag":"ramp", "motion":{"type":"conveyor","speed":240}}
    * {"type":"polyline", "points":[[60,260],[280,380],[120,520],[520,680]], "smooth":true, "thickness":10, "tag":"track"}
    * {"type":"circle"|"bumper", "pos":[360,640], "radius":32, "elasticity":1.1, "boost":380, "tag":"bumper"}
    * {"type":"box", "center":[360,720], "w":220, "h":16, "angle":15, "tag":"paddle", "motion":{"type":"rotate","oscillate_deg":28,"freq":0.8}}
    * {"type":"sensor", "bounds":[40,1140,680,1240], "tag":"goal"} (non-blocking trigger zone for count/remove/recolor/boost!)
    * Motion types: {"type":"rotate","speed":deg_per_s,"accel":0,"oscillate_deg":0,"freq":0.5}, {"type":"oscillate","axis":[1,0],"amp":80,"freq":0.6}, {"type":"orbit","center":[360,640],"radius":120,"speed":60}, {"type":"conveyor","speed":250}
- emitters: array of dynamic ball/shape spawners:
    * {"pos":[360,160], "spread":120, "at":0, "until":24, "count":3, "rate":3.5, "rate_ramp":0.3, "vel":[0,40], "vel_jitter":[60,20], "bursts":[{"t":14,"n":25}],
       "body":{"shape":"circle|square|triangle|ngon|star|capsule", "radius":[12,15], "elasticity":0.82, "friction":0.08, "tag":"ball"},
       "color":{"mode":"palette_cycle|gradient_time|gradient_x|gradient_index|hue_cycle|random_palette|fixed", "speed":0.6}}
- rules: array of collision/sensor triggers:
    * {"on":"hit"|"enter", "a":"ball", "b":"peg"|"ring"|"*"|"goal", "min_speed":40, "cooldown":0.04, "track":"A", "pitch":"melody|ascending|by_x|by_y|by_speed|by_radius",
       "do":["play_note","flash","ripple","spark","duplicate","grow","recolor","boost","break_part","count","remove"],
       "duplicate":{"count":1,"cap":220,"prob":0.6,"max_gen":5,"scale":0.92}, "grow":{"factor":1.04,"max":2.6}}
- audio:
    * tracks: [{"id":"A", "material":"marimba|kalimba|handpan|glass|crystal|bell|wood|bamboo|steel_drum|water_drop|bubble|jelly|pluck|velvet|synth_bell|<custom>",
                "scale":"pentatonic|minor_pentatonic|hirajoshi|insen|dorian|lydian|major|minor|blues|whole_tone|kumoi",
                "root":"C4", "octaves":3, "volume":0.85, "decay":1.0, "pan":"by_x|spread|center", "melody":[0,2,4,5,7,5,4,2]}]
    * materials: optional custom partial definitions {"my_chime":{"parts":[[1,1,0.4],[2.7,0.3,0.12]],"noise":[0.1,0.01,"high"]}}
    * reverb: 0.25..0.55, pad: {"enabled":true|false,"volume":0.10,"scale":"pentatonic","root":"C3"}, bass: {"enabled":false}, swell: true, end_sting: true
- overlay: {"hook_text":"<=26 CHARS SHORT HOOK", "hook_until":3.2, "counter":{"label":"BALLS","source":"alive|count|spawned","from":0,"y":165} or null}
- ending: {"fade": 0.7}
"""


def _evaluate_sim_quality(sim: dict[str, Any]) -> tuple[bool, list[str]]:
    """Verify simulation is genuinely active, audible, and visually compelling before spending render time."""
    st = sim["stats"]
    issues: list[str] = []
    if st["peak_bodies"] < 1:
        issues.append("0 bodies ever appeared in recorded frames — check emitter timing/position.")
    if st["active_frames_frac"] < 0.78:
        issues.append(f"Bodies only visible in {st['active_frames_frac']*100:.0f}% of frames (need >=78%) — add walls/containment or continuous emitter so balls don't fall off-screen early.")
    if st["sound_events"] < 16:
        issues.append(f"Only {st['sound_events']} musical sound events (need >=16) — add more peg/ring/wall collisions or lower rule min_speed.")
    if st["motion_score"] < 0.65 and st["collisions"] < 30:
        issues.append(f"Scene appears stuck/frozen (motion_score={st['motion_score']}, collisions={st['collisions']}) — ensure sloped rails, gravity, moving spinners, or higher elasticity.")
    if st["avg_in_frame"] < 0.8:
        issues.append(f"Too few bodies inside viewport (avg_in_frame={st['avg_in_frame']}) — center parts inside 720x1280.")
    return (len(issues) == 0), issues


def extract_measured_dna(spec: dict[str, Any], sim_stats: dict[str, Any], blueprint: dict[str, Any]) -> dict[str, Any]:
    """Extract compact flat DNA tags directly from the realized spec + simulation for Pravaah's self-learning loop."""
    di = blueprint.get("dna_intent") if isinstance(blueprint.get("dna_intent"), dict) else {}
    part_types = sorted({str(p.get("type", "")) for p in (spec.get("parts") or []) if isinstance(p, dict)})
    motions = sorted({str((p.get("motion") or {}).get("type", "")) for p in (spec.get("parts") or []) if isinstance(p, dict) and isinstance(p.get("motion"), dict)})
    tr0 = (spec.get("audio", {}).get("tracks") or [{}])[0]
    dur = float(spec.get("duration", 24))
    dur_bucket = "16-20" if dur <= 20.5 else ("21-26" if dur <= 26.5 else "27-32")
    peak = int(sim_stats.get("peak_bodies", 0))
    density = "single" if peak <= 2 else ("sparse" if peak <= 12 else ("medium" if peak <= 60 else ("dense" if peak <= 180 else "flood")))
    ev_rate = float(sim_stats.get("sound_events", 0)) / max(1.0, dur)
    tempo = "slow" if ev_rate < 2.2 else ("medium" if ev_rate < 6.5 else "fast")

    arch = str(di.get("archetype") or blueprint.get("archetype") or ("_".join(part_types[:2]) or "sandbox")).lower().replace(" ", "_")[:36]
    return {
        "archetype": arch,
        "layout": str(di.get("layout") or "+".join(part_types[:3]) or "custom")[:36],
        "motion": str(di.get("motion") or ("+".join(motions[:2]) if motions else "static"))[:28],
        "ball_style": str(spec["style"]["ball"]["style"])[:20],
        "static_style": str(spec["style"]["static"]["style"])[:20],
        "sound_material": str(tr0.get("material", "marimba"))[:24],
        "scale": str(tr0.get("scale", "pentatonic"))[:24],
        "palette_family": str(di.get("palette_family") or spec["style"]["bg"]["decor"])[:24],
        "tempo": tempo,
        "density": density,
        "hook_type": str(di.get("hook_type") or ("counter" if spec["overlay"].get("counter") else "hook_pill"))[:24],
        "camera": str(spec["camera"]["mode"])[:20],
        "duration_bucket": dur_bucket,
        "n_peak_bodies": peak,
        "n_sound_events": int(sim_stats.get("sound_events", 0)),
    }


def generate_satisfy_spec_with_qa(
    engine: Any,
    blueprint: dict[str, Any],
    dna_lift_text: str = "",
    self_rules: list[Any] | None = None,
    max_attempts: int = 3,
) -> tuple[dict[str, Any], dict[str, Any], str]:
    """Have Gemini author a bespoke Satisfy physics spec, simulate & auto-heal until QA passes."""
    brief = blueprint.get("scene_brief") if isinstance(blueprint.get("scene_brief"), dict) else {}
    dna_intent = blueprint.get("dna_intent") if isinstance(blueprint.get("dna_intent"), dict) else {}
    concept = str(blueprint.get("concept_title") or blueprint.get("prompt_id") or "Satisfying Physics")
    hook_txt = str(blueprint.get("hook_text") or blueprint.get("hook_line") or "").strip()[:28]
    target_dur = int(clamp(num(blueprint.get("duration_sec", 22), 22), 16, 32))

    base_prompt = f"""You are a World-Class Viral Oddly-Satisfying Physics & Sound Designer creating a 10M-view 720x1280 @ 60 FPS YouTube Short / Instagram Reel.
Design a COMPLETE, 100% ORIGINAL, VISUALLY MESMERIZING & ACOUSTICALLY ADDICTIVE physics contraption spec JSON matching this creative brief!

CONCEPT: {concept}
TARGET DURATION: {target_dur}s
HOOK PILL TEXT: {hook_txt}
DRIVER TESTED: {blueprint.get("driver_tested") or ""}
SCENE BRIEF: {json.dumps(brief, ensure_ascii=False)[:1800]}
DNA INTENT: {json.dumps(dna_intent, ensure_ascii=False)[:600]}
OWN-CHANNEL ATTENTION INSIGHTS (exploit what works!): {dna_lift_text[:1200] if dna_lift_text else "Fresh start — make it hypnotic, crisp, and unforgettable!"}
BRAIN SELF-RULES: {json.dumps(self_rules or [], ensure_ascii=False)[:700]}

{ENGINE_SCHEMA_GUIDE}

NON-NEGOTIABLE DESIGN RULES FOR 10M-VIEW SATISFACTION:
1. **INSTANT HOOK AT FRAME 0**: Use `preroll` (1.5–3.0s) so balls are ALREADY bouncing/spinning/playing notes on Frame 0!
2. **GEOMETRIC PRECISION & CONTAINMENT**: Keep the contraption beautifully centered in x=[60..660], y=[190..1140] (leave top 180px clean for the hook pill and bottom 120px clean for UI chrome!). Add subtle side boundary walls or enclosing arcs so balls stay on-screen and interact continuously instead of falling off in 2 seconds!
3. **ESCALATION + PAYOFF**: Build momentum over the {target_dur}s — e.g. growing ball on bounce, accelerating spin, timed `gate` release avalanche, escalating `rate_ramp` or `bursts`, nested `breakable:true` rings shattering one by one, or balls sorting/filling precision musical `bins`!
4. **PURE MUSICAL ASMR CLARITY**: Always include explicit `rules` with `"do": ["play_note", "flash", "ripple", "spark"]` on key surfaces. Use lush tactile materials (`marimba`, `kalimba`, `handpan`, `glass`, `crystal`, `wood`, `water_drop`, `bubble`, `jelly`, `steel_drum`, or custom `materials`) + a musical `melody` degree sequence or `by_x`/`ascending` pitch mapping so every collision sounds like an irresistible song!
5. **LUXURY COLOR HARMONY**: Deep moody dark-studio background gradient (`stops`) with vivid neon/jewel/pastel glowing balls (`gloss`, `neon`, `glass`, `pearl`, `gem`, `candy`) + subtle `bloom` (0.45–0.70) + clean trails for hero balls.
6. **ZERO CHAOS MESS**: Never spawn 500 overlapping balls at once; balance ball radius, gap widths (at least 2.6× ball diameter for escapes/funnels!), and `cap` so every bounce stays readable and deeply satisfying.

Return ONLY one valid JSON object containing:
- `"director_notes"`: 1 concise sentence describing the visual + sound magic
- `"spec"`: the complete runnable Satisfy Lab spec object matching the schema above.
"""

    last_err = ""
    feedback = ""
    for attempt in range(1, max_attempts + 1):
        prompt = base_prompt + (f"\n\nPREVIOUS ATTEMPT FAILED SIMULATION QA — FIX THESE EXACT ISSUES:\n{feedback}" if feedback else "")
        print(f"[SatisfyDirector] Requesting bespoke physics spec (attempt {attempt}/{max_attempts})...", flush=True)
        raw = engine.generate_json(prompt, use_search=False, temperature=0.72 if attempt == 1 else 0.55, timeout=140)
        dnotes = str(raw.get("director_notes") or concept)[:240]
        spec_raw = raw.get("spec") if isinstance(raw.get("spec"), dict) else raw
        # Enforce blueprint hook_text if Gemini omitted it
        if hook_txt and not ((spec_raw.get("overlay") or {}).get("hook_text")):
            spec_raw.setdefault("overlay", {})["hook_text"] = hook_txt
        spec = normalize_spec(spec_raw)
        sim = simulate_satisfy(spec)
        ok, issues = _evaluate_sim_quality(sim)
        print(f"[SatisfyDirector] Attempt {attempt} sim stats={sim['stats']} | ok={ok}", flush=True)
        if ok:
            return spec, sim, dnotes
        last_err = "; ".join(issues)
        feedback = f"Stats were {json.dumps(sim['stats'])}. Problems: {last_err}"
        print(f"[SatisfyDirector] Self-healing spec: {last_err}", flush=True)

    raise RuntimeError(f"Satisfy spec failed simulation QA after {max_attempts} attempts: {last_err}")


def produce_satisfy_episode(
    engine: Any,
    blueprint: dict[str, Any],
    out_mp4_path: str,
    wav_path: str,
    dna_lift_text: str = "",
    self_rules: list[Any] | None = None,
    spec_out_path: str | None = None,
    qa_sheet_path: str | None = None,
) -> dict[str, Any]:
    """End-to-end Satisfy Lab production: Gemini spec -> pymunk sim QA -> 48kHz audio -> 60fps MP4."""
    spec, sim, director_notes = generate_satisfy_spec_with_qa(
        engine=engine,
        blueprint=blueprint,
        dna_lift_text=dna_lift_text,
        self_rules=self_rules,
    )
    if spec_out_path:
        with open(spec_out_path, "w", encoding="utf-8") as sf:
            json.dump(spec, sf, indent=2, ensure_ascii=False)

    audio_meta = synthesize_satisfy_audio(spec, sim["sound_events"], wav_path)
    print(f"[SatisfyAudio] Mastered 48kHz stereo WAV: {audio_meta['rendered_notes']} notes rendered", flush=True)

    render_meta = render_satisfy_mp4(
        sim=sim,
        wav_path=wav_path,
        out_mp4_path=out_mp4_path,
        qa_sheet_path=qa_sheet_path,
    )
    dna = extract_measured_dna(spec, sim["stats"], blueprint)
    return {
        "spec": spec,
        "director_notes": director_notes,
        "render_meta": render_meta,
        "audio_meta": audio_meta,
        "sim_stats": {
            "peak_bodies": sim["stats"]["peak_bodies"],
            "sound_events": sim["stats"]["sound_events"],
            "total_spawned": sim["stats"]["total_spawned"],
            "collisions": sim["stats"]["collisions"],
        },
        "dna": dna,
    }
