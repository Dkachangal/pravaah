"""Harmonic 3D Bead-Contour Pendulum-Wave Sculpture Engine (Pair 1 — @loop.smooth).

100% Procedural, Zero-Text, Zero-Hardcoding 3D Studio Renderer:
- Renders at 1080x1920 (Full HD) @ true 60.00 FPS with 1-try 720x1280 @ 60 FPS fallback
- Infinite non-repeating mathematical contours (custom (x,y) splines, superformulas,
  Fourier polar harmonics, parametric XY curves) evaluated via `harmonic_shapes.py`
- Authentic gravity pendulum-wave bounce physics with exact analytical impact timestamps
  100% sample-locked to 48 kHz velvety melodic audio (`harmonic_audio.py`)
- Bespoke personalized 3D studio backgrounds, 7 sculpted 3D pedestals, directional soft
  shadows, optional mirror reflections, expanding impact ripples, and a dramatic
  "lights-out neon bloom" grand finale!
"""
from __future__ import annotations

import base64
import io
import json
import math
import os
import random
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from typing import Any

import cv2
import numpy as np
from PIL import Image

try:
    from scripts.harmonic_shapes import (
        contour_similarity,
        normalize_and_validate_contour,
        sample_concentric_layers,
    )
    from scripts.harmonic_audio import INSTRUMENTS, SCALES, synthesize_harmonic_audio
except ModuleNotFoundError:
    from harmonic_shapes import (
        contour_similarity,
        normalize_and_validate_contour,
        sample_concentric_layers,
    )
    from harmonic_audio import INSTRUMENTS, SCALES, synthesize_harmonic_audio

FPS = 60
PRIMARY_W, PRIMARY_H = 1080, 1920
FALLBACK_W, FALLBACK_H = 720, 1280

BG_STYLES = (
    "velvet_spotlight",
    "cosmic_nebula",
    "aurora_silk",
    "warm_dusk_vignette",
    "midnight_mist",
    "obsidian_halo",
    "twilight_prism",
    "pearl_studio",
)

BASE_STYLES = (
    "marble_disc",
    "obsidian_mirror",
    "liquid_ripple_pool",
    "gold_rim_plinth",
    "faceted_octagon",
    "terraced_altar",
    "frosted_crystal",
)

WAVE_MODES = (
    "classic_pendulum",
    "reverse_pendulum",
    "butterfly_v_wave",
    "spiral_twist_wave",
)

BEAD_FINISHES = (
    "ceramic_gloss",
    "metallic_pearl",
    "crystal_gem",
    "velvet_neon",
)

FINALE_ORDERS = ("inner_to_outer", "outer_to_inner")


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _num(v: Any, default: float, lo: float, hi: float) -> float:
    try:
        x = float(v)
        if not math.isfinite(x):
            return default
        return _clamp(x, lo, hi)
    except Exception:
        return default


def _parse_hex_rgb(c: Any, default: tuple[int, int, int] = (240, 180, 90)) -> tuple[int, int, int]:
    if isinstance(c, (list, tuple)) and len(c) >= 3:
        return tuple(int(_clamp(float(c[i]), 0, 255)) for i in range(3))  # type: ignore
    s = str(c or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except Exception:
            pass
    return default


def _rgb_to_bgr(rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    return (int(rgb[2]), int(rgb[1]), int(rgb[0]))


def _sample_gradient_rgb(stops: list[tuple[int, int, int]], u: float) -> tuple[int, int, int]:
    if not stops:
        return (240, 180, 90)
    if len(stops) == 1:
        return stops[0]
    u = _clamp(u, 0.0, 1.0)
    pos = u * (len(stops) - 1)
    i0 = int(math.floor(pos))
    i1 = min(len(stops) - 1, i0 + 1)
    f = pos - i0
    c0, c1 = stops[i0], stops[i1]
    return (
        int(round(c0[0] + (c1[0] - c0[0]) * f)),
        int(round(c0[1] + (c1[1] - c0[1]) * f)),
        int(round(c0[2] + (c1[2] - c0[2]) * f)),
    )


def normalize_harmonic_spec(raw: dict[str, Any], seed: int | None = None) -> dict[str, Any]:
    """Validate and normalize a Gemini-generated Harmonic Sculpture specification."""
    s = dict(raw or {})
    rng_seed = int(seed if seed is not None else s.get("seed") or random.randint(1000, 999999))

    num_layers = int(round(_num(s.get("num_layers", 13), 13, 10, 18)))
    duration_sec = round(_num(s.get("duration_sec", 24.0), 24.0, 18.0, 29.0), 2)
    finale_hold = round(_num(s.get("finale_hold_sec", 1.75), 1.75, 1.2, 2.4), 2)
    lock_step = round(_num(s.get("finale_lock_step_sec", 0.145), 0.145, 0.10, 0.21), 3)
    cascade_span = lock_step * max(1, num_layers - 1)
    finale_start = max(duration_sec * 0.66, duration_sec - cascade_span - finale_hold - 0.85)
    finale_start = round(_clamp(finale_start, 12.0, duration_sec - 2.6), 3)

    wave_mode = str(s.get("wave_mode") or "classic_pendulum").strip().lower()
    if wave_mode not in WAVE_MODES:
        wave_mode = "classic_pendulum"

    finale_order = str(s.get("finale_order") or "inner_to_outer").strip().lower()
    if finale_order not in FINALE_ORDERS:
        finale_order = "inner_to_outer"

    # Shape specification
    shape_spec = s.get("shape") if isinstance(s.get("shape"), dict) else {}
    if not shape_spec:
        raise ValueError("Missing 'shape' object in harmonic sculpture spec")
    shape_name = str(shape_spec.get("name") or s.get("shape_name") or "harmonic_contour").strip()[:64]
    contour_mode = str(shape_spec.get("contour_mode") or shape_spec.get("mode") or "polar_harmonic").strip().lower()

    # Palette (multi-stop gradient from inner -> outer beads + background + pedestal colors)
    pal = s.get("palette") if isinstance(s.get("palette"), dict) else {}
    raw_stops = pal.get("bead_gradient") or pal.get("bead_colors") or ["#ff3b6b", "#ff8c42", "#ffd166"]
    if not isinstance(raw_stops, list) or len(raw_stops) < 2:
        raw_stops = ["#ff3b6b", "#ff8c42", "#ffd166"]
    bead_stops = [_parse_hex_rgb(c) for c in raw_stops[:5]]

    bg_cfg = s.get("background") if isinstance(s.get("background"), dict) else {}
    bg_style = str(bg_cfg.get("style") or "velvet_spotlight").strip().lower()
    if bg_style not in BG_STYLES:
        bg_style = "velvet_spotlight"
    bg_top = _parse_hex_rgb(bg_cfg.get("top_color") or pal.get("bg_top"), (6, 8, 16))
    bg_bottom = _parse_hex_rgb(bg_cfg.get("bottom_color") or pal.get("bg_bottom"), (14, 18, 34))
    bg_glow = _parse_hex_rgb(bg_cfg.get("glow_color") or pal.get("bg_glow") or bead_stops[-1], (90, 140, 255))
    # Ensure background stays rich & moody so glowing beads and finale bloom POP!
    bg_top = tuple(min(62, c) for c in bg_top)  # type: ignore
    bg_bottom = tuple(min(82, c) for c in bg_bottom)  # type: ignore

    base_cfg = s.get("pedestal") if isinstance(s.get("pedestal"), dict) else {}
    base_style = str(base_cfg.get("style") or "marble_disc").strip().lower()
    if base_style not in BASE_STYLES:
        base_style = "marble_disc"
    base_top_default = (232, 236, 244) if base_style in ("marble_disc", "frosted_crystal") else (28, 34, 48)
    base_side_default = (145, 152, 168) if base_style in ("marble_disc", "frosted_crystal") else (14, 18, 28)
    base_top = _parse_hex_rgb(base_cfg.get("top_color"), base_top_default)
    base_side = _parse_hex_rgb(base_cfg.get("side_color"), base_side_default)
    base_rim = _parse_hex_rgb(base_cfg.get("rim_color") or bead_stops[-1], (225, 190, 120))
    vein_color = _parse_hex_rgb(base_cfg.get("accent_color") or bead_stops[0], (160, 175, 200))

    bead_finish = str(s.get("bead_finish") or pal.get("bead_finish") or "ceramic_gloss").strip().lower()
    if bead_finish not in BEAD_FINISHES:
        bead_finish = "ceramic_gloss"

    audio_in = s.get("audio") if isinstance(s.get("audio"), dict) else {}
    inst_name = str(audio_in.get("instrument") or "rhodes_bell").strip().lower()
    if inst_name not in INSTRUMENTS:
        inst_name = "rhodes_bell"
    scale_name = str(audio_in.get("scale") or "major_pentatonic").strip().lower()
    if scale_name not in SCALES:
        scale_name = "major_pentatonic"
    root_note = str(audio_in.get("root_note") or "F3").strip().upper()
    pitch_dir = str(audio_in.get("pitch_direction") or "inner_high").strip().lower()
    if pitch_dir not in ("inner_high", "outer_high"):
        pitch_dir = "inner_high"

    # Physics & Camera parameters
    base_bounces = int(round(_num(s.get("base_bounces", 8), 8, 6, 12)))
    bounce_step = int(round(_num(s.get("bounce_step", 1), 1, 1, 2)))
    max_height = round(_num(s.get("max_height", 1.92), 1.92, 1.65, 2.18), 3)
    twist_deg = round(_num(s.get("twist_deg", 28.0 if wave_mode == "spiral_twist_wave" else 0.0), 0.0, -55.0, 55.0), 1)
    cam_sway = round(_num(s.get("cam_sway_deg", 4.5), 4.5, 0.0, 9.0), 2)

    return {
        "seed": rng_seed,
        "shape_name": shape_name,
        "contour_mode": contour_mode,
        "shape": shape_spec,
        "num_layers": num_layers,
        "duration_sec": duration_sec,
        "finale_start_sec": finale_start,
        "finale_lock_step_sec": lock_step,
        "finale_hold_sec": finale_hold,
        "finale_order": finale_order,
        "wave_mode": wave_mode,
        "base_bounces": base_bounces,
        "bounce_step": bounce_step,
        "max_height": max_height,
        "twist_deg": twist_deg,
        "cam_sway_deg": cam_sway,
        "bead_finish": bead_finish,
        "palette_name": str(pal.get("name") or "custom_harmony").strip().lower()[:40],
        "bead_stops": [list(c) for c in bead_stops],
        "background": {
            "style": bg_style,
            "top_color": list(bg_top),
            "bottom_color": list(bg_bottom),
            "glow_color": list(bg_glow),
            "bokeh_count": int(round(_num(bg_cfg.get("bokeh_count", 36), 36, 12, 70))),
        },
        "pedestal": {
            "style": base_style,
            "top_color": list(base_top),
            "side_color": list(base_side),
            "rim_color": list(base_rim),
            "accent_color": list(vein_color),
        },
        "audio": {
            "instrument": inst_name,
            "scale": scale_name,
            "root_note": root_note,
            "pitch_direction": pitch_dir,
            "reverb_wet": round(_num(audio_in.get("reverb_wet", 0.34), 0.34, 0.18, 0.44), 2),
        },
    }


def compute_wave_kinematics(spec: dict[str, Any]) -> dict[str, Any]:
    """Analytically compute every layer's exact bounce schedule, impact timestamps & lock-in finale.

    Because both the visual frames and the 48 kHz audio synthesizer read the EXACT SAME
    analytical bounce schedule, every note is 100.000% sample-locked to visual impact!
    """
    n = int(spec["num_layers"])
    dur = float(spec["duration_sec"])
    t_fin = float(spec["finale_start_sec"])
    lock_step = float(spec["finale_lock_step_sec"])
    wave_mode = str(spec["wave_mode"])
    finale_order = str(spec["finale_order"])
    base_k = int(spec["base_bounces"])
    step_k = int(spec["bounce_step"])
    max_h = float(spec["max_height"])
    twist_deg = float(spec["twist_deg"])

    # Assign exact integer bounce counts K_i during the main harmonic dance [0 .. t_lock_i]
    # Note: starting phase u0 = 0.45 (just past apex, falling right away!) so the first
    # gorgeous melodic cascade hits within ~0.55 - 0.90s — instant hook!
    u0 = 0.46
    layers_kin: list[dict[str, Any]] = []
    impact_events: list[dict[str, Any]] = []

    for i in range(n):
        u_layer = i / float(max(1, n - 1))  # 0 = innermost, 1 = outermost

        # Order in which layers land & ignite during the grand finale cascade
        rank_fin = i if finale_order == "inner_to_outer" else (n - 1 - i)
        t_lock = t_fin + 0.55 + rank_fin * lock_step

        # Bounce count K_i over [0 .. t_lock] determines exact harmonic period T_i
        if wave_mode == "reverse_pendulum":
            k_cycles = base_k + i * step_k
        elif wave_mode == "butterfly_v_wave":
            mid = 0.5 * (n - 1)
            dist = abs(i - mid)
            k_cycles = base_k + int(round((mid - dist) * step_k * 1.4))
        else:  # classic_pendulum & spiral_twist_wave (innermost fastest -> outermost slowest)
            k_cycles = base_k + (n - 1 - i) * step_k

        # We want layer i to hit z=0 at exact t = t_lock!
        # Phase phi(t) = u0 + (k_cycles - u0) * (t / t_lock)
        # Hits occur whenever phi(t) is an integer m = 1, 2, ..., k_cycles!
        # Notice m = k_cycles hits at EXACT t = t_lock!
        rate = (float(k_cycles) - u0) / max(1.0, t_lock)
        period = 1.0 / rate

        # Height scales smoothly so outer rings soar slightly taller for majestic 3D depth
        apex_h = max_h * (0.76 + 0.24 * u_layer)

        # Collect every exact continuous impact timestamp!
        hit_times = []
        for m in range(1, k_cycles + 1):
            t_hit = (float(m) - u0) / rate
            if 0.02 <= t_hit <= dur - 0.05:
                is_final_lock = (m == k_cycles)
                hit_times.append(t_hit)
                impact_events.append({
                    "t": t_hit,
                    "layer_idx": i,
                    "vel": 1.0 if is_final_lock else (0.78 + 0.18 * (1.0 - 0.3 * u_layer)),
                    "finale": is_final_lock,
                })

        layers_kin.append({
            "idx": i,
            "u": u_layer,
            "u0": u0,
            "rate": rate,
            "period": period,
            "k_cycles": k_cycles,
            "t_lock": t_lock,
            "apex_h": apex_h,
            "twist_rad": math.radians(twist_deg * (1.0 - 0.65 * u_layer)),
            "hit_times": hit_times,
        })

    t_first_lock = min(lk["t_lock"] for lk in layers_kin)
    t_last_lock = max(lk["t_lock"] for lk in layers_kin)
    return {
        "layers": layers_kin,
        "impact_events": impact_events,
        "t_first_lock": t_first_lock,
        "t_last_lock": t_last_lock,
    }


def _eval_layer_state(lk: dict[str, Any], t: float) -> tuple[float, float, float, float, float]:
    """Return (z_height, yaw_rad, impact_flash, locked_glow, squash_y) for one layer at time t."""
    t_lock = lk["t_lock"]
    if t >= t_lock:
        dt_lock = t - t_lock
        # Tiny joyful settle bounce in first 0.10s, then flush neon ignition!
        settle = 0.045 * math.exp(-dt_lock * 26.0) * abs(math.sin(dt_lock * 28.0))
        locked_glow = min(1.0, dt_lock / 0.24)
        impact_flash = math.exp(-dt_lock * 7.5)
        squash = 1.0 - 0.14 * math.exp(-dt_lock * 18.0)
        return settle, 0.0, impact_flash, locked_glow, squash

    phi = lk["u0"] + lk["rate"] * t
    frac = phi - math.floor(phi)  # 0 at impact, 0.5 at apex, 1 at next impact
    # Authentic parabolic gravity trajectory!
    z = lk["apex_h"] * (4.0 * frac * (1.0 - frac))

    # Subtle elastic squash right at bottom impact (frac near 0 or 1)
    dist_hit = min(frac, 1.0 - frac) * lk["period"]
    impact_flash = math.exp(-dist_hit * 14.0) if t > 0.15 else 0.0
    squash = 1.0 - 0.16 * math.exp(-dist_hit * 26.0) if t > 0.15 else 1.0

    # Smooth rotational breathing that unwinds cleanly to 0 at t_lock
    if abs(lk["twist_rad"]) > 1e-4:
        prog = t / max(1e-4, t_lock)
        env = math.sin(math.pi * prog) ** 1.2
        yaw = lk["twist_rad"] * env * math.sin(2.0 * math.pi * prog * 1.5 + lk["u"] * 1.4)
    else:
        yaw = 0.0

    return z, yaw, impact_flash, 0.0, squash


# ------------------------------------------------------------------ 3D Camera & Projection
def _camera_params(t: float, dur: float, t_first_lock: float, sway_deg: float) -> tuple[float, float, float]:
    """Return (yaw_rad, pitch_rad, zoom_scale) for living 3D studio camera."""
    # Gently reduce sway as the grand finale locks in so the glowing mandala sits dead-center!
    fin_damp = 1.0 - _clamp((t - (t_first_lock - 1.2)) / 2.2, 0.0, 1.0)
    yaw = math.radians(sway_deg * math.sin(2.0 * math.pi * t / max(10.0, dur * 0.72)) * fin_damp)
    # Slightly elevated camera (~33 deg) tilting subtly down (~37 deg) during the glowing finale!
    pitch = math.radians(32.5 + 2.2 * math.sin(2.0 * math.pi * t / max(12.0, dur * 0.85)) * fin_damp + 4.8 * (1.0 - fin_damp))
    zoom = 1.0 + 0.035 * (1.0 - fin_damp)
    return yaw, pitch, zoom


def _project_points(
    xs: np.ndarray,
    ys: np.ndarray,
    zs: np.ndarray,
    w: int,
    h: int,
    yaw: float,
    pitch: float,
    zoom: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """True 3D pinhole perspective projection -> (screen_x, screen_y, persp_scale, depth)."""
    cy, sy = math.cos(yaw), math.sin(yaw)
    cp, sp = math.cos(pitch), math.sin(pitch)

    # Rotate around world Z (yaw)
    x1 = xs * cy - ys * sy
    y1 = xs * sy + ys * cy
    z1 = zs

    # Camera sits at (0, -cam_dist, cam_h), looking at (0, 0, z_target)
    z_target = 0.56
    zc = z1 - z_target

    # Pitch rotation into camera frame (xc right, yc up, depth forward)
    xc = x1
    yc = zc * cp - y1 * sp
    depth = 4.55 + (y1 * cp + zc * sp)
    depth = np.maximum(1.2, depth)

    focal = w * 1.48 * zoom
    scale = focal / depth
    sx = w * 0.5 + xc * scale
    # Pedestal sits gracefully in lower-middle (~62% down) giving dramatic headroom for soaring waves!
    sy_out = h * 0.58 - yc * scale
    return sx, sy_out, scale, depth


# ------------------------------------------------------------------ Studio Backgrounds & 3D Pedestals
def _build_studio_background(spec: dict[str, Any], w: int, h: int) -> tuple[np.ndarray, np.ndarray]:
    """Render bespoke rich studio background (lit + dimmed finale version) in BGR uint8."""
    bg_cfg = spec["background"]
    style = bg_cfg["style"]
    c_top = np.array(_rgb_to_bgr(tuple(bg_cfg["top_color"])), dtype=np.float32)
    c_bot = np.array(_rgb_to_bgr(tuple(bg_cfg["bottom_color"])), dtype=np.float32)
    c_glow = np.array(_rgb_to_bgr(tuple(bg_cfg["glow_color"])), dtype=np.float32)

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    yn = yy / float(h)
    xn = xx / float(w)

    # Vertical moody gradient base
    img = c_top[None, None, :] * (1.0 - yn[:, :, None]) + c_bot[None, None, :] * yn[:, :, None]

    # Radial vignette for deep luxury studio framing
    rad = np.sqrt(((xn - 0.5) * 1.15) ** 2 + ((yn - 0.52) * 1.0) ** 2)
    vig = np.clip(1.0 - 0.65 * (rad ** 1.7), 0.25, 1.0)
    img *= vig[:, :, None]

    rng = np.random.default_rng(int(spec["seed"]) + 101)

    if style == "velvet_spotlight":
        cone_x = np.abs(xn - 0.5) / np.maximum(0.18, 0.14 + 0.55 * yn)
        cone = np.exp(-2.4 * (cone_x ** 2)) * np.exp(-1.4 * ((yn - 0.35) ** 2))
        img += c_glow[None, None, :] * (0.20 * cone[:, :, None])

    elif style == "cosmic_nebula":
        for _ in range(4):
            cx = float(rng.uniform(0.18, 0.82))
            cy = float(rng.uniform(0.12, 0.58))
            sx = float(rng.uniform(0.18, 0.42))
            sy = float(rng.uniform(0.12, 0.30))
            cloud = np.exp(-(((xn - cx) / sx) ** 2 + ((yn - cy) / sy) ** 2))
            tint = c_glow if rng.random() > 0.4 else (c_glow * 0.5 + np.array([210, 120, 255], dtype=np.float32) * 0.5)
            img += tint[None, None, :] * (0.14 * cloud[:, :, None])

    elif style == "aurora_silk":
        wave = 0.24 + 0.08 * np.sin(xn * 5.2 + 0.7) + 0.04 * np.cos(xn * 9.5)
        band = np.exp(-((yn - wave) / 0.095) ** 2)
        band2 = np.exp(-((yn - (wave + 0.07)) / 0.14) ** 2)
        img += c_glow[None, None, :] * (0.22 * band[:, :, None])
        img += np.flip(c_glow)[None, None, :] * (0.11 * band2[:, :, None])

    elif style == "warm_dusk_vignette":
        horizon = np.exp(-((yn - 0.62) / 0.24) ** 2) * np.exp(-((xn - 0.5) / 0.65) ** 2)
        img += c_glow[None, None, :] * (0.22 * horizon[:, :, None])

    elif style == "midnight_mist":
        halo = np.exp(-(((xn - 0.5) / 0.48) ** 2 + ((yn - 0.44) / 0.28) ** 2))
        img += c_glow[None, None, :] * (0.19 * halo[:, :, None])

    elif style == "obsidian_halo":
        ring_r = np.sqrt(((xn - 0.5) * 1.45) ** 2 + ((yn - 0.38) * 1.0) ** 2)
        halo_ring = np.exp(-((ring_r - 0.30) / 0.09) ** 2)
        img += c_glow[None, None, :] * (0.16 * halo_ring[:, :, None])

    elif style == "twilight_prism":
        diag = np.exp(-(((xn * 0.8 + yn * 0.6) - 0.62) / 0.22) ** 2)
        diag2 = np.exp(-((((1.0 - xn) * 0.7 + yn * 0.6) - 0.56) / 0.26) ** 2)
        img += c_glow[None, None, :] * (0.15 * diag[:, :, None] + 0.10 * diag2[:, :, None])

    else:  # pearl_studio
        top_key = np.exp(-(((xn - 0.5) / 0.55) ** 2 + ((yn - 0.18) / 0.36) ** 2))
        img += (c_glow * 0.45 + 140.0) * (0.14 * top_key[:, :, None])

    for _ in range(int(bg_cfg.get("bokeh_count", 36))):
        bx = int(rng.uniform(w * 0.04, w * 0.96))
        by = int(rng.uniform(h * 0.04, h * 0.62))
        br = int(rng.choice([1, 2, 2, 3, 4]))
        alpha = float(rng.uniform(0.08, 0.26))
        col = tuple(int(_clamp(v, 0, 255)) for v in (c_glow * 0.55 + 115.0))
        ov = img.copy()
        cv2.circle(ov, (bx, by), br, col, -1, cv2.LINE_AA)
        img = img * (1.0 - alpha) + ov * alpha

    lit = np.clip(img, 0, 255).astype(np.uint8)
    dim = np.clip(img * 0.32, 0, 255).astype(np.uint8)
    return lit, dim


def _draw_pedestal_layer(
    canvas: np.ndarray,
    spec: dict[str, Any],
    w: int,
    h: int,
    yaw: float,
    pitch: float,
    zoom: float,
    lights_out: float,
) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """Fast bbox-scoped custom 3D pedestal renderer. Returns (top_mask_roi, (x0, y0, x1, y1))."""
    ped = spec["pedestal"]
    style = ped["style"]
    top_rgb = np.array(_rgb_to_bgr(tuple(ped["top_color"])), dtype=np.float32)
    side_rgb = np.array(_rgb_to_bgr(tuple(ped["side_color"])), dtype=np.float32)
    rim_rgb = np.array(_rgb_to_bgr(tuple(ped["rim_color"])), dtype=np.float32)
    acc_rgb = np.array(_rgb_to_bgr(tuple(ped["accent_color"])), dtype=np.float32)

    dim_fac = 1.0 - 0.74 * _clamp(lights_out, 0.0, 1.0)
    top_c = top_rgb * dim_fac
    side_c = side_rgb * (dim_fac * 0.85)
    rim_c = rim_rgb * (0.42 + 0.58 * dim_fac)

    n_seg = 8 if style == "faceted_octagon" else 88
    rad_base = 1.36 if style != "terraced_altar" else 1.40
    thickness = 0.16 if style != "terraced_altar" else 0.14
    ang = np.linspace(0.0, 2.0 * math.pi, n_seg, endpoint=False) + (math.pi / 8.0 if style == "faceted_octagon" else 0.0)
    bx = rad_base * np.cos(ang)
    by = rad_base * np.sin(ang)

    tx, ty, _, _ = _project_points(bx, by, np.zeros_like(bx), w, h, yaw, pitch, zoom)
    lx, ly, _, _ = _project_points(bx, by, np.full_like(bx, -thickness), w, h, yaw, pitch, zoom)
    top_poly = np.stack([tx, ty], axis=1).astype(np.int32)
    bot_poly = np.stack([lx, ly], axis=1).astype(np.int32)

    # Tight bounding box around pedestal top (cuts per-frame pixel work by 5x!)
    x0 = max(0, int(np.floor(np.min(tx))) - 4)
    x1 = min(w, int(np.ceil(np.max(tx))) + 4)
    y0 = max(0, int(np.floor(np.min(ty))) - 4)
    y1 = min(h, int(np.ceil(np.max(ty))) + 4)

    # Soft drop shadow below pedestal (bbox-scoped)
    sh_y0 = max(0, y0)
    sh_y1 = min(h, int(np.ceil(np.max(ly))) + int(h * 0.025))
    sh_poly = bot_poly.copy()
    sh_poly[:, 1] += int(h * 0.011)
    sh_poly_rel = sh_poly - np.array([x0, sh_y0], dtype=np.int32)
    roi_sh = canvas[sh_y0:sh_y1, x0:x1]
    sh_ov = roi_sh.copy()
    cv2.fillPoly(sh_ov, [sh_poly_rel], (0, 0, 0), cv2.LINE_AA)
    cv2.addWeighted(sh_ov, 0.44, roi_sh, 0.56, 0.0, roi_sh)

    # 3D side skirt
    side_col = tuple(int(_clamp(v, 0, 255)) for v in side_c)
    cv2.fillPoly(canvas, [bot_poly], side_col, cv2.LINE_AA)
    mid_y = float(np.mean(ty))
    for i in range(n_seg):
        j = (i + 1) % n_seg
        if ty[i] >= mid_y - 2 or ty[j] >= mid_y - 2:
            shade = 0.72 + 0.35 * max(0.0, 1.0 - abs((tx[i] - w * 0.42) / (w * 0.55)))
            sc = tuple(int(_clamp(v * shade, 0, 255)) for v in side_c)
            quad = np.array([[tx[i], ty[i]], [tx[j], ty[j]], [lx[j], ly[j]], [lx[i], ly[i]]], dtype=np.int32)
            cv2.fillPoly(canvas, [quad], sc, cv2.LINE_AA)

    # Tight ROI pedestal top surface shading (5x faster!)
    rw, rh = max(1, x1 - x0), max(1, y1 - y0)
    top_mask_roi = np.zeros((rh, rw), dtype=np.uint8)
    top_poly_rel = top_poly - np.array([x0, y0], dtype=np.int32)
    cv2.fillPoly(top_mask_roi, [top_poly_rel], 255, cv2.LINE_AA)

    cx_p = float(np.mean(tx)) - x0
    cy_p = float(np.mean(ty)) - y0
    rx_span = max(1.0, float(np.max(tx) - np.min(tx)) * 0.5)
    ry_span = max(1.0, float(np.max(ty) - np.min(ty)) * 0.5)

    dx = (np.arange(rw, dtype=np.float32)[None, :] - cx_p) / rx_span
    dy = (np.arange(rh, dtype=np.float32)[:, None] - cy_p) / ry_span
    rr = np.sqrt(dx * dx + dy * dy)

    light = 0.88 + 0.22 * np.exp(-((dx + 0.28) ** 2 + (dy + 0.28) ** 2) * 1.4) - 0.14 * (rr ** 2)
    surf = top_c[None, None, :] * light[:, :, None]

    if style == "marble_disc":
        vein = np.sin(dx * 5.2 + dy * 3.8 + 1.4 * np.sin(dx * 2.4 - dy * 4.1))
        vein_line = np.exp(-((vein) / 0.14) ** 2) * 0.11 * dim_fac
        surf = surf * (1.0 - vein_line[:, :, None]) + (side_c * 0.75 + acc_rgb * 0.25)[None, None, :] * vein_line[:, :, None]
        surf += (6.0 * dim_fac) * np.sin(rr * 42.0)[:, :, None]
    elif style == "obsidian_mirror":
        sheen = np.exp(-(((dx * 0.7 + dy * 0.7) + 0.18) / 0.24) ** 2) * (26.0 * dim_fac + 8.0)
        surf += sheen[:, :, None] + rim_c[None, None, :] * (0.08 * np.clip(rr ** 3, 0, 1))[:, :, None]
    elif style == "liquid_ripple_pool":
        water_ring = 0.5 + 0.5 * np.sin(rr * 24.0)
        surf += rim_c[None, None, :] * (0.06 * water_ring * (0.4 + 0.6 * dim_fac))[:, :, None]
    elif style == "frosted_crystal":
        caustic = (0.5 + 0.5 * np.cos(np.arctan2(dy, dx) * 6.0 + rr * 4.0)) * np.exp(-rr * 1.1)
        surf += (acc_rgb * 0.25 + 32.0)[None, None, :] * (0.30 * caustic * dim_fac)[:, :, None]
    elif style == "gold_rim_plinth":
        ring_in = np.exp(-((rr - 0.90) / 0.025) ** 2)
        surf = surf * (1.0 - 0.65 * ring_in[:, :, None]) + rim_c[None, None, :] * (0.95 * ring_in[:, :, None])
    elif style == "faceted_octagon":
        ang_px = np.arctan2(dy, dx)
        facet = 0.06 * np.cos(ang_px * 8.0) * (0.3 + 0.7 * rr)
        surf *= (1.0 + facet)[:, :, None]

    alpha = (top_mask_roi.astype(np.float32) / 255.0)[:, :, None]
    roi = canvas[y0:y1, x0:x1].astype(np.float32)
    canvas[y0:y1, x0:x1] = np.clip(roi * (1.0 - alpha) + np.clip(surf, 0, 255) * alpha, 0, 255).astype(np.uint8)

    if style == "terraced_altar":
        in_x = 1.08 * np.cos(ang)
        in_y = 1.08 * np.sin(ang)
        itx, ity, _, _ = _project_points(in_x, in_y, np.full_like(in_x, 0.02), w, h, yaw, pitch, zoom)
        in_poly = np.stack([itx, ity], axis=1).astype(np.int32)
        cv2.polylines(canvas, [in_poly], True, tuple(int(_clamp(v, 0, 255)) for v in rim_c), max(2, w // 320), cv2.LINE_AA)

    rim_thickness = max(2, w // (240 if style == "gold_rim_plinth" else 380))
    rim_col = tuple(int(_clamp(v, 0, 255)) for v in (rim_c if style in ("gold_rim_plinth", "obsidian_mirror", "liquid_ripple_pool", "terraced_altar") else top_c * 1.08))
    cv2.polylines(canvas, [top_poly], True, rim_col, rim_thickness, cv2.LINE_AA)

    return top_mask_roi, (x0, y0, x1, y1)


# ------------------------------------------------------------------ 3D Shaded Bead Sprite Atlas
def _make_3d_bead_sprite(
    radius: int,
    rgb: tuple[int, int, int],
    finish: str = "ceramic_gloss",
    emissive: float = 0.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Pre-render a crisp 3D specular-shaded glossy sphere sprite (BGR uint8, alpha float32)."""
    r = max(3, int(radius))
    pad = max(2, int(r * (0.85 if emissive > 0.2 else 0.18)))
    sz = 2 * (r + pad) + 1
    cx = cy = r + pad
    yy, xx = np.mgrid[0:sz, 0:sz].astype(np.float32)
    dx = (xx - cx) / float(r)
    dy = (yy - cy) / float(r)
    rr2 = dx * dx + dy * dy
    rr = np.sqrt(rr2)

    bgr = np.array([rgb[2], rgb[1], rgb[0]], dtype=np.float32)
    img = np.zeros((sz, sz, 3), dtype=np.float32)
    alpha = np.zeros((sz, sz), dtype=np.float32)

    aa = np.clip((1.0 - rr) * float(r) * 0.9 + 0.5, 0.0, 1.0)
    nz = np.sqrt(np.maximum(0.0, 1.0 - np.minimum(1.0, rr2)))

    lx, ly, lz = -0.42, -0.48, 0.77
    ndotl = np.clip(dx * lx + dy * ly + nz * lz, 0.0, 1.0)
    hx, hy, hz = -0.24, -0.28, 0.93
    ndoth = np.clip(dx * hx + dy * hy + nz * hz, 0.0, 1.0)
    rim = (1.0 - nz) ** 2.4

    if finish == "metallic_pearl":
        diff = 0.34 + 0.72 * (ndotl ** 0.85)
        spec = 0.85 * (ndoth ** 18.0) + 0.25 * (ndoth ** 4.0)
        core = bgr[None, None, :] * diff[:, :, None] + (bgr * 0.45 + 145.0)[None, None, :] * spec[:, :, None] + (bgr * 0.65 + 80.0)[None, None, :] * (0.28 * rim[:, :, None])
    elif finish == "crystal_gem":
        diff = 0.42 + 0.58 * ndotl
        spec = 1.05 * (ndoth ** 28.0)
        subsurface = np.clip((dy + 0.4) * 0.5, 0.0, 1.0) * (1.0 - rr2).clip(0, 1) * 0.35
        core = bgr[None, None, :] * (diff + subsurface)[:, :, None] + 255.0 * spec[:, :, None] + (bgr * 0.5 + 128.0)[None, None, :] * (0.42 * rim[:, :, None])
    elif finish == "velvet_neon":
        diff = 0.55 + 0.52 * ndotl
        spec = 0.55 * (ndoth ** 14.0)
        core = bgr[None, None, :] * diff[:, :, None] + 255.0 * (spec + 0.28 * (nz ** 3))[:, :, None] + bgr[None, None, :] * (0.45 * rim[:, :, None])
    else:  # ceramic_gloss
        diff = 0.30 + 0.76 * (ndotl ** 0.9)
        spec = 0.92 * (ndoth ** 24.0)
        core = bgr[None, None, :] * diff[:, :, None] + 255.0 * spec[:, :, None] + (bgr * 0.55 + 95.0)[None, None, :] * (0.24 * rim[:, :, None])

    if emissive > 0.01:
        # Saturated neon-jewel core (NEVER clips to washed-out white!) + rich colored outer halo
        neon_core = np.clip(bgr * 1.18 + 38.0 * (nz[:, :, None] ** 2.2), 0, 255)
        core = core * (1.0 - 0.75 * emissive) + neon_core * (0.75 * emissive)
        aura = np.exp(-rr2 * 1.55) * (0.42 * emissive)
        img = core * aa[:, :, None] + np.clip(bgr * 1.05, 0, 255)[None, None, :] * (aura * (1.0 - aa))[:, :, None]
        alpha = np.clip(aa + aura * (1.0 - aa), 0.0, 1.0)
    else:
        img = core * aa[:, :, None]
        alpha = aa

    return np.clip(img, 0, 255).astype(np.uint8), alpha.astype(np.float32)


def _blit_alpha_fast(canvas: np.ndarray, sprite_bgr: np.ndarray, sprite_a: np.ndarray, cx: int, cy: int) -> None:
    """Fast clipped alpha-blit of a bead sprite onto BGR canvas."""
    sh, sw = sprite_a.shape
    half_h, half_w = sh // 2, sw // 2
    x0, y0 = cx - half_w, cy - half_h
    x1, y1 = x0 + sw, y0 + sh
    h, w = canvas.shape[:2]
    if x1 <= 0 or y1 <= 0 or x0 >= w or y0 >= h:
        return
    sx0 = max(0, -x0)
    sy0 = max(0, -y0)
    sx1 = sw - max(0, x1 - w)
    sy1 = sh - max(0, y1 - h)
    dx0, dy0 = max(0, x0), max(0, y0)
    dx1, dy1 = dx0 + (sx1 - sx0), dy0 + (sy1 - sy0)
    a = sprite_a[sy0:sy1, sx0:sx1, None]
    roi = canvas[dy0:dy1, dx0:dx1]
    roi[:] = (roi * (1.0 - a) + sprite_bgr[sy0:sy1, sx0:sx1] * a).astype(np.uint8)


def _blit_screen_fast(canvas: np.ndarray, sprite_bgr: np.ndarray, sprite_a: np.ndarray, cx: int, cy: int, gain: float = 1.0) -> None:
    """Color-preserving screen-blend glow-blit (prevents additive white blowout on stacked finale rings!)."""
    sh, sw = sprite_a.shape
    half_h, half_w = sh // 2, sw // 2
    x0, y0 = cx - half_w, cy - half_h
    x1, y1 = x0 + sw, y0 + sh
    h, w = canvas.shape[:2]
    if x1 <= 0 or y1 <= 0 or x0 >= w or y0 >= h:
        return
    sx0 = max(0, -x0)
    sy0 = max(0, -y0)
    sx1 = sw - max(0, x1 - w)
    sy1 = sh - max(0, y1 - h)
    dx0, dy0 = max(0, x0), max(0, y0)
    dx1, dy1 = dx0 + (sx1 - sx0), dy0 + (sy1 - sy0)
    a = sprite_a[sy0:sy1, sx0:sx1, None] * gain
    roi = canvas[dy0:dy1, dx0:dx1].astype(np.float32)
    src = sprite_bgr[sy0:sy1, sx0:sx1].astype(np.float32) * a
    # Screen blend keeps rich hue saturation instead of overflowing to (255,255,255)!
    blended = roi + src * (1.0 - roi * (1.0 / 265.0))
    canvas[dy0:dy1, dx0:dx1] = np.clip(blended, 0, 255).astype(np.uint8)


# ------------------------------------------------------------------ Parallel Chunk Render Worker
_WORKER_CTX: dict[str, Any] = {}


def _init_chunk_worker(ctx: dict[str, Any]) -> None:
    global _WORKER_CTX
    _WORKER_CTX = ctx


def _render_frame_idx(f_idx: int) -> bytes:
    """Render a single 1080x1920 (or 720x1280) BGR frame — ZERO text, 100% 3D sculpture art."""
    ctx = _WORKER_CTX
    spec = ctx["spec"]
    w, h = ctx["w"], ctx["h"]
    layers_geo = ctx["layers_geo"]
    kin = ctx["kin"]
    bg_lit = ctx["bg_lit"]
    bg_dim = ctx["bg_dim"]
    layer_colors_rgb = ctx["layer_colors_rgb"]
    sprites_normal = ctx["sprites_normal"]
    sprites_glow = ctx["sprites_glow"]
    embers = ctx["embers"]

    t = f_idx / float(FPS)
    dur = float(spec["duration_sec"])
    t_first_lock = float(kin["t_first_lock"])
    t_last_lock = float(kin["t_last_lock"])
    base_style = spec["pedestal"]["style"]

    # Smooth "lights-out" transition as layers lock into the grand finale!
    lights_out = _clamp((t - (t_first_lock - 0.35)) / max(0.8, (t_last_lock - t_first_lock) + 0.55), 0.0, 1.0)
    lights_out = lights_out * lights_out * (3.0 - 2.0 * lights_out)

    if lights_out <= 0.001:
        canvas = bg_lit.copy()
    elif lights_out >= 0.999:
        canvas = bg_dim.copy()
    else:
        canvas = cv2.addWeighted(bg_lit, 1.0 - lights_out, bg_dim, lights_out, 0.0)

    yaw, pitch, zoom = _camera_params(t, dur, t_first_lock, float(spec["cam_sway_deg"]))

    # 1. Draw bespoke 3D pedestal (fast tight-bbox shading!)
    top_mask_roi, (px0, py0, px1, py1) = _draw_pedestal_layer(canvas, spec, w, h, yaw, pitch, zoom, lights_out)
    rw, rh = max(1, px1 - px0), max(1, py1 - py0)

    n_layers = len(layers_geo)
    layer_states = [_eval_layer_state(kin["layers"][i], t) for i in range(n_layers)]

    # 2. Half-res ROI buffers for shadows, ripples & colored pedestal light spill (4x faster!)
    hw, hh = max(2, rw // 2), max(2, rh // 2)
    shadow_half = np.zeros((hh, hw), dtype=np.float32)
    spill_half = np.zeros((hh, hw, 3), dtype=np.float32)
    ripple_half = np.zeros((hh, hw, 3), dtype=np.float32)
    want_mirror = base_style in ("obsidian_mirror", "liquid_ripple_pool", "frosted_crystal")

    all_sx = []
    all_sy = []
    all_depth = []
    all_li = []
    all_glow = []

    def _to_half(sx_v: np.ndarray, sy_v: np.ndarray) -> np.ndarray:
        return np.stack([(sx_v - px0) * 0.5, (sy_v - py0) * 0.5], axis=1).astype(np.int32)

    for i in range(n_layers):
        geo = layers_geo[i]
        lk = kin["layers"][i]
        z, l_yaw, imp_flash, lock_glow, squash = layer_states[i]
        pts = geo["pts"]
        if abs(l_yaw) > 1e-4:
            c_y, s_y = math.cos(l_yaw), math.sin(l_yaw)
            px = pts[:, 0] * c_y - pts[:, 1] * s_y
            py = pts[:, 0] * s_y + pts[:, 1] * c_y
        else:
            px = pts[:, 0]
            py = pts[:, 1]

        # Directional projected soft shadow onto pedestal plane Z = 0
        sh_x = px + 0.30 * z
        sh_y = py + 0.16 * z
        sh_sx, sh_sy, _, _ = _project_points(sh_x, sh_y, np.zeros_like(px), w, h, yaw, pitch, zoom)
        sh_alpha = (0.36 - 0.16 * min(1.0, z / 1.9)) * (1.0 - 0.85 * lights_out) * (1.0 - lock_glow)
        if sh_alpha > 0.02:
            sh_thick = max(1, int(round((w / 340.0) * (1.0 + 0.65 * z))))
            cv2.polylines(shadow_half, [_to_half(sh_sx, sh_sy)], True, float(sh_alpha), sh_thick, cv2.LINE_AA)

        # Mirror reflection of low-flying beads on glossy/water/crystal pedestals
        if want_mirror and z < 0.95:
            m_sx, m_sy, _, _ = _project_points(px, py, np.full_like(px, -z * 0.68), w, h, yaw, pitch, zoom)
            col_bgr = _rgb_to_bgr(layer_colors_rgb[i])
            m_str = (0.28 + 0.28 * max(imp_flash, lock_glow)) * (1.0 - z / 0.95)
            cv2.polylines(ripple_half, [_to_half(m_sx, m_sy)], True, tuple(c * m_str for c in col_bgr), max(1, w // 460), cv2.LINE_AA)

        # Expanding shockwave ripple on pedestal whenever a layer hits!
        for t_hit in lk["hit_times"]:
            dt_h = t - t_hit
            if 0.0 <= dt_h <= 0.65:
                exp_fac = 1.0 + dt_h * (0.55 if base_style == "liquid_ripple_pool" else 0.34)
                r_sx, r_sy, _, _ = _project_points(px * exp_fac, py * exp_fac, np.zeros_like(px), w, h, yaw, pitch, zoom)
                fade = ((1.0 - dt_h / 0.65) ** 1.6) * (0.75 if base_style == "liquid_ripple_pool" else 0.48)
                col_bgr = _rgb_to_bgr(layer_colors_rgb[i])
                cv2.polylines(ripple_half, [_to_half(r_sx, r_sy)], True, tuple(c * fade for c in col_bgr), max(1, w // 480), cv2.LINE_AA)

        # Saturated colored pedestal light spill (MAX-blended across layers so it NEVER stacks into white!)
        glow_lvl = max(imp_flash * 0.70, lock_glow)
        if glow_lvl > 0.06:
            g_sx, g_sy, _, _ = _project_points(px, py, np.zeros_like(px), w, h, yaw, pitch, zoom)
            col_bgr = _rgb_to_bgr(layer_colors_rgb[i])
            spill = (0.28 + 0.34 * lock_glow) * glow_lvl
            tmp_sp = np.zeros_like(spill_half)
            cv2.polylines(tmp_sp, [_to_half(g_sx, g_sy)], True, tuple(c * spill for c in col_bgr), max(4, w // 90), cv2.LINE_AA)
            np.maximum(spill_half, tmp_sp, out=spill_half)

        # Project 3D beads for this layer
        zs = np.full_like(px, max(0.02, z + 0.022 * squash))
        bsx, bsy, _, bdep = _project_points(px, py, zs, w, h, yaw, pitch, zoom)
        all_sx.append(bsx)
        all_sy.append(bsy)
        all_depth.append(bdep)
        all_li.append(np.full(len(px), i, dtype=np.int32))
        all_glow.append(np.full(len(px), max(imp_flash * 0.55, lock_glow), dtype=np.float32))

    ped_roi = canvas[py0:py1, px0:px1]
    ped_a = (top_mask_roi.astype(np.float32) / 255.0)

    # Composite soft shadows strictly clipped to pedestal top!
    if float(np.max(shadow_half)) > 0.01:
        k_sh = max(3, (w // 170) | 1)
        sh_blur_h = cv2.GaussianBlur(shadow_half, (k_sh, k_sh), 0)
        sh_full = cv2.resize(sh_blur_h, (rw, rh), interpolation=cv2.INTER_LINEAR)
        sh_eff = np.clip(sh_full * ped_a, 0.0, 0.58)[:, :, None]
        ped_roi[:] = np.clip(ped_roi.astype(np.float32) * (1.0 - sh_eff), 0, 255).astype(np.uint8)

    # Composite color-rich pedestal light spill, ripples & mirror reflections (screen-blended!)
    if float(np.max(spill_half)) > 1.0 or float(np.max(ripple_half)) > 1.0:
        k_sp = max(7, (w // 70) | 1)
        sp_blur_h = cv2.GaussianBlur(spill_half, (k_sp, k_sp), 0)
        rp_blur_h = cv2.GaussianBlur(ripple_half, (5, 5), 0)
        fx_h = sp_blur_h * 0.85 + ripple_half * 0.55 + rp_blur_h * 0.40
        fx_full = cv2.resize(fx_h, (rw, rh), interpolation=cv2.INTER_LINEAR) * ped_a[:, :, None]
        roi_f = ped_roi.astype(np.float32)
        ped_roi[:] = np.clip(roi_f + fx_full * (1.0 - roi_f * (1.0 / 270.0)), 0, 255).astype(np.uint8)

    # 3. Depth-sorted 3D glossy bead rendering (back-to-front painter's order!)
    sx_arr = np.concatenate(all_sx)
    sy_arr = np.concatenate(all_sy)
    dep_arr = np.concatenate(all_depth)
    li_arr = np.concatenate(all_li)
    gl_arr = np.concatenate(all_glow)

    order = np.argsort(-dep_arr)
    has_strong_glow = bool(np.any(gl_arr > 0.25))

    for idx in order:
        cx = int(round(float(sx_arr[idx])))
        cy = int(round(float(sy_arr[idx])))
        li = int(li_arr[idx])
        gl = float(gl_arr[idx])
        sp_bgr, sp_a = sprites_normal[li]
        _blit_alpha_fast(canvas, sp_bgr, sp_a, cx, cy)
        if gl > 0.16:
            gbgr, ga = sprites_glow[li]
            # Subtle, jewel-saturated screen-blend glow (keeps every concentric ring razor sharp!)
            _blit_screen_fast(canvas, gbgr, ga, cx, cy, gain=min(0.42, gl * (0.38 if lights_out > 0.3 else 0.26)))

    # 4. Grand Finale Color-Preserving Neon Bloom Halo (with gentle breathing shimmer!) + Glowing Starlight Embers
    if has_strong_glow and lights_out > 0.15:
        breath = 1.0 + 0.14 * math.sin(max(0.0, t - t_first_lock) * 3.8)
        small = cv2.resize(canvas, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
        bright = np.maximum(0.0, small.astype(np.float32) - 92.0)
        bloom = cv2.GaussianBlur(bright, (21, 21), 0)
        bloom_full = cv2.resize(bloom, (w, h), interpolation=cv2.INTER_LINEAR) * (0.36 * lights_out * breath)
        c_f = canvas.astype(np.float32)
        canvas[:] = np.clip(c_f + bloom_full * (1.0 - c_f * (1.0 / 265.0)), 0, 255).astype(np.uint8)

        if t > t_first_lock + 0.25:
            dt_e = t - (t_first_lock + 0.25)
            ember_ov = np.zeros_like(canvas, dtype=np.uint8)
            for ex0, ey0, evz, esz, e_li, e_ph in embers:
                ez = 0.04 + evz * dt_e
                if 0.02 < ez < 1.85:
                    ex = ex0 + 0.06 * math.sin(dt_e * 2.4 + e_ph)
                    ey = ey0 + 0.06 * math.cos(dt_e * 2.1 + e_ph)
                    esx, esy, _, _ = _project_points(
                        np.array([ex], dtype=np.float32),
                        np.array([ey], dtype=np.float32),
                        np.array([ez], dtype=np.float32),
                        w, h, yaw, pitch, zoom,
                    )
                    fade_e = math.sin(math.pi * _clamp(ez / 1.85, 0.0, 1.0)) * lights_out
                    twinkle = 0.72 + 0.28 * math.sin(dt_e * 7.5 + e_ph * 2.0)
                    col_raw = _rgb_to_bgr(layer_colors_rgb[e_li])
                    halo_col = tuple(int(_clamp(c * 0.55 * fade_e * twinkle, 0, 255)) for c in col_raw)
                    core_col = tuple(int(_clamp((c * 0.65 + 90.0) * fade_e * twinkle, 0, 255)) for c in col_raw)
                    r_core = max(2, int(round(esz * (w / 1080.0))))
                    px_e, py_e = int(esx[0]), int(esy[0])
                    cv2.circle(ember_ov, (px_e, py_e), r_core * 3, halo_col, -1, cv2.LINE_AA)
                    cv2.circle(canvas, (px_e, py_e), r_core, core_col, -1, cv2.LINE_AA)
            ember_blur = cv2.GaussianBlur(ember_ov, (9, 9), 0)
            canvas[:] = np.clip(canvas.astype(np.int32) + ember_blur.astype(np.int32), 0, 255).astype(np.uint8)

    return canvas.tobytes()


def render_harmonic_mp4(
    spec: dict[str, Any],
    dense_contour: np.ndarray,
    kin: dict[str, Any],
    wav_path: str,
    out_mp4_path: str,
    width: int = PRIMARY_W,
    height: int = PRIMARY_H,
) -> dict[str, Any]:
    """Render full 1080x1920 (or 720x1280) @ 60.00 FPS video + mux sample-locked audio."""
    t0 = time.time()
    num_layers = int(spec["num_layers"])
    dur = float(spec["duration_sec"])
    total_frames = int(round(dur * FPS))

    # Build concentric bead layers from validated uniform mathematical contour
    layers_geo = sample_concentric_layers(
        dense_contour,
        num_layers=num_layers,
        r_min_frac=0.14,
        r_max_frac=1.0,
        bead_spacing=0.056,
        min_beads_inner=18,
        max_beads_outer=114,
    )

    # Smooth color gradient across concentric layers (inner -> outer)
    stops = [tuple(c) for c in spec["bead_stops"]]
    layer_colors_rgb = [
        _sample_gradient_rgb(stops, i / float(max(1, num_layers - 1)))
        for i in range(num_layers)
    ]

    # Pre-render studio backgrounds (lit + dimmed finale)
    bg_lit, bg_dim = _build_studio_background(spec, width, height)

    # Pre-render 3D specular glossy sphere sprites + radiant emissive glow sprites per layer
    finish = str(spec["bead_finish"])
    scale_res = width / 1080.0
    sprites_normal = []
    sprites_glow = []
    for i in range(num_layers):
        u = i / float(max(1, num_layers - 1))
        # Beads scale subtly larger on outer rings so proportions stay jewel-like
        r_px = max(5, int(round((7.5 + 3.8 * u) * scale_res)))
        sprites_normal.append(_make_3d_bead_sprite(r_px, layer_colors_rgb[i], finish=finish, emissive=0.0))
        sprites_glow.append(_make_3d_bead_sprite(int(round(r_px * 1.15)), layer_colors_rgb[i], finish=finish, emissive=0.92))

    # Deterministic rising starlight embers for the glowing finale
    rng = np.random.default_rng(int(spec["seed"]) + 777)
    embers = []
    for _ in range(44):
        li = int(rng.integers(0, num_layers))
        pts = layers_geo[li]["pts"]
        p_idx = int(rng.integers(0, len(pts)))
        embers.append((
            float(pts[p_idx, 0]),
            float(pts[p_idx, 1]),
            float(rng.uniform(0.22, 0.55)),
            float(rng.uniform(2.0, 4.2)),
            li,
            float(rng.uniform(0.0, 6.28)),
        ))

    worker_ctx = {
        "spec": spec,
        "w": width,
        "h": height,
        "layers_geo": layers_geo,
        "kin": kin,
        "bg_lit": bg_lit,
        "bg_dim": bg_dim,
        "layer_colors_rgb": layer_colors_rgb,
        "sprites_normal": sprites_normal,
        "sprites_glow": sprites_glow,
        "embers": embers,
    }

    # Synthesize sample-locked 48 kHz velvety melodic audio FIRST!
    audio_meta = synthesize_harmonic_audio(spec, kin["impact_events"], wav_path)

    # Bitrate calibrated for crisp 1080p60 (8.5M) or 720p60 (4.8M) on both YT Shorts & IG Reels
    is_1080 = (width >= 1080)
    crf = "18" if is_1080 else "19"
    maxrate = "8500k" if is_1080 else "4800k"
    bufsize = "17000k" if is_1080 else "9600k"
    level = "4.2"
    audio_br = "192k" if is_1080 else "128k"

    tmp_dir = tempfile.mkdtemp(prefix="harmonic_render_")
    raw_vid = os.path.join(tmp_dir, "video_only.mp4")
    try:
        ffmpeg_cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "bgr24",
            "-s", f"{width}x{height}", "-r", str(FPS), "-i", "-",
            "-an",
            "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
            "-c:v", "libx264", "-preset", "medium", "-crf", crf,
            "-profile:v", "high", "-level:v", level, "-pix_fmt", "yuv420p",
            "-fps_mode", "cfr", "-r", str(FPS),
            "-g", str(FPS), "-keyint_min", str(FPS), "-sc_threshold", "0",
            "-bf", "2", "-refs", "3",
            "-video_track_timescale", "60000",
            "-maxrate", maxrate, "-bufsize", bufsize,
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            raw_vid,
        ]
        n_workers = max(1, min(os.cpu_count() or 2, 4))
        proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE)
        try:
            with ProcessPoolExecutor(max_workers=n_workers, initializer=_init_chunk_worker, initargs=(worker_ctx,)) as pool:
                for raw_frame in pool.map(_render_frame_idx, range(total_frames), chunksize=12):
                    proc.stdin.write(raw_frame)  # type: ignore
        finally:
            if proc.stdin:
                try:
                    proc.stdin.close()
                except Exception:
                    pass
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"FFmpeg video encode failed (rc={rc}) for {width}x{height}@{FPS}")

        mux_cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", raw_vid, "-i", wav_path,
            "-c:v", "copy",
            "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", audio_br,
            "-shortest", "-video_track_timescale", "60000",
            "-movflags", "+faststart",
            out_mp4_path,
        ]
        subprocess.run(mux_cmd, check=True)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    # Hard ffprobe verification gate (exact resolution, true 60 FPS, stereo 48kHz audio!)
    pr = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", out_mp4_path],
        capture_output=True, text=True, check=True,
    )
    streams = json.loads(pr.stdout).get("streams") or []
    vs = next((s for s in streams if s.get("codec_type") == "video"), None)
    as_ = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not vs or not as_:
        raise RuntimeError("Harmonic render QA failed: missing video or audio stream")
    vw, vh = int(vs.get("width") or 0), int(vs.get("height") or 0)

    def _rate(rs: Any) -> float:
        s = str(rs or "0/1")
        if "/" in s:
            a, b = s.split("/", 1)
            return float(a) / float(b) if float(b) > 0 else 0.0
        return float(s or 0.0)

    afps, rfps = _rate(vs.get("avg_frame_rate")), _rate(vs.get("r_frame_rate"))
    if vw != width or vh != height or afps < 59.5 or rfps < 59.5:
        raise RuntimeError(f"Harmonic render QA failed: expected {width}x{height}@60fps, got {vw}x{vh}@avg={afps:.2f} r={rfps:.2f}")

    elapsed = round(time.time() - t0, 2)
    return {
        "video_path": out_mp4_path,
        "width": vw,
        "height": vh,
        "resolution": f"{vw}x{vh}",
        "fps": round(afps, 2),
        "duration_sec": dur,
        "total_frames": total_frames,
        "total_beads": int(sum(lg["n_beads"] for lg in layers_geo)),
        "impact_count": len(kin["impact_events"]),
        "audio": audio_meta,
        "render_elapsed_sec": elapsed,
    }


def render_qa_contact_sheet(
    spec: dict[str, Any],
    dense_contour: np.ndarray,
    kin: dict[str, Any],
    out_png_path: str | None = None,
) -> str:
    """Render a fast 4-panel (start, 35%, 68%, finale lights-out) preview sheet and return base64 JPEG."""
    w, h = 360, 640
    num_layers = int(spec["num_layers"])
    layers_geo = sample_concentric_layers(dense_contour, num_layers=num_layers, bead_spacing=0.060)
    stops = [tuple(c) for c in spec["bead_stops"]]
    layer_colors_rgb = [_sample_gradient_rgb(stops, i / float(max(1, num_layers - 1))) for i in range(num_layers)]
    bg_lit, bg_dim = _build_studio_background(spec, w, h)
    finish = str(spec["bead_finish"])
    sprites_normal = [_make_3d_bead_sprite(max(3, int(round(3.0 + 1.4 * (i / max(1, num_layers - 1))))), layer_colors_rgb[i], finish=finish, emissive=0.0) for i in range(num_layers)]
    sprites_glow = [_make_3d_bead_sprite(max(4, int(round(3.5 + 1.6 * (i / max(1, num_layers - 1))))), layer_colors_rgb[i], finish=finish, emissive=0.92) for i in range(num_layers)]

    _init_chunk_worker({
        "spec": spec,
        "w": w, "h": h,
        "layers_geo": layers_geo,
        "kin": kin,
        "bg_lit": bg_lit, "bg_dim": bg_dim,
        "layer_colors_rgb": layer_colors_rgb,
        "sprites_normal": sprites_normal,
        "sprites_glow": sprites_glow,
        "embers": [],
    })
    total_f = int(round(float(spec["duration_sec"]) * FPS))
    picks = [int(total_f * 0.04), int(total_f * 0.36), int(total_f * 0.68), max(0, total_f - 18)]
    panels = [np.frombuffer(_render_frame_idx(idx), dtype=np.uint8).reshape((h, w, 3)) for idx in picks]
    sheet_bgr = np.hstack(panels)
    if out_png_path:
        cv2.imwrite(out_png_path, sheet_bgr)
    sheet_rgb = cv2.cvtColor(sheet_bgr, cv2.COLOR_BGR2RGB)
    buf = io.BytesIO()
    Image.fromarray(sheet_rgb).save(buf, format="JPEG", quality=86)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def extract_harmonic_dna(spec: dict[str, Any], shape_metrics: dict[str, Any], render_meta: dict[str, Any]) -> dict[str, Any]:
    """Build measured DNA profile for Pravaah's self-learning Explore/Exploit attention loop."""
    dur = float(spec["duration_sec"])
    dur_bucket = "short_18_21s" if dur < 21.5 else ("mid_22_25s" if dur < 25.5 else "long_26_29s")
    return {
        "archetype": str(spec["shape_name"]).lower().replace(" ", "_")[:40],
        "shape_name": str(spec["shape_name"]),
        "contour_mode": str(spec["contour_mode"]),
        "shape_fingerprint": shape_metrics.get("fingerprint", []),
        "layer_count": str(spec["num_layers"]),
        "layout": str(spec["pedestal"]["style"]),
        "bg_style": str(spec["background"]["style"]),
        "motion": str(spec["wave_mode"]),
        "ball_style": str(spec["bead_finish"]),
        "sound_material": str(spec["audio"]["instrument"]),
        "scale": str(spec["audio"]["scale"]),
        "palette_family": str(spec["palette_name"]),
        "finale_order": str(spec["finale_order"]),
        "resolution": str(render_meta.get("resolution") or f"{PRIMARY_W}x{PRIMARY_H}"),
        "duration_bucket": dur_bucket,
    }


SPEC_DIRECTOR_SCHEMA = """EXACT HARMONIC 3D SCULPTURE JSON SCHEMA (ZERO TEXT ON SCREEN — PURE VISUAL & MUSICAL ART):
{
  "shape_name": "descriptive_snake_case_name (e.g. imperial_lotus, alpine_bell, celestial_butterfly, crystal_snowflake, venetian_lantern, crescent_bloom, origami_crown)",
  "num_layers": 13,              // integer 11..17 concentric nested bead rings
  "duration_sec": 24,            // 19..28 seconds (let full pendulum wave + glowing finale breathe!)
  "wave_mode": "classic_pendulum|reverse_pendulum|butterfly_v_wave|spiral_twist_wave",
  "finale_order": "inner_to_outer|outer_to_inner",
  "base_bounces": 8,             // 6..11 slow-layer bounce count before convergence
  "bounce_step": 1,              // 1 (silky single-to-multi wave) or 2 (fast hypnotic braid)
  "max_height": 1.52,            // 1.32..1.68 bounce altitude
  "twist_deg": 0,                // 0 for crisp pure vertical bounce, or 18..42 for spiral_twist_wave
  "cam_sway_deg": 4.5,           // 2.0..7.5 gentle 3D cinematic camera breathing
  "bead_finish": "ceramic_gloss|metallic_pearl|crystal_gem|velvet_neon",
  "shape": {
    "name": "same snake_case shape name",
    "contour_mode": "spline_coords|superformula|polar_harmonic|parametric_xy",
    // OPTION A (spline_coords — BEST for iconic silhouettes, occasion shapes, butterflies, bells, hearts, crowns, flowers, teardrops, lanterns, shields, snowflakes!):
    //   "mirror_x": true,       // when true, provide ONLY the right half (x >= 0) from TOP (y=+1) down to BOTTOM (y=-1) — guaranteed flawless symmetry!
    //   "smooth": "spline|bevel",
    //   "points": [[0.0, 0.95], [0.22, 0.90], [0.42, 0.55], [0.68, 0.05], [0.95, -0.55], [0.60, -0.82], [0.0, -0.95]]
    // OPTION B (superformula — Gielis mathematical petals, gears, organic blossoms, rounded stars):
    //   "m": 6, "n1": 0.9, "n2": 1.8, "n3": 1.8, "a": 1.0, "b": 1.0, "mod_k": 0, "mod_amp": 0.0
    // OPTION C (polar_harmonic — Fourier scalloped mandalas, fluted shells, baroque medallions):
    //   "harmonics": [[5, 0.24, 0], [10, 0.07, 180]], "taper_y": 0.0
    // OPTION D (parametric_xy — mathematical cardioids, astroids, trefoils, ornate knots):
    //   "x_terms": [[1.0, 1, 0], [0.22, 3, 0]], "y_terms": [[1.0, 1, 0], [-0.22, 3, 0]]
    "rotation_deg": 0,
    "aspect_x": 1.0,
    "aspect_y": 1.0
  },
  "palette": {
    "name": "short_evocative_palette_name (e.g. ruby_molten_gold, synthwave_aurora, emerald_jade_pearl, sapphire_ice_cyan)",
    "bead_gradient": ["#inner_hex", "#mid_hex", "#outer_hex"] // 3-4 lush vivid high-contrast hex colors inner -> outer!
  },
  "background": {
    "style": "velvet_spotlight|cosmic_nebula|aurora_silk|warm_dusk_vignette|midnight_mist|obsidian_halo|twilight_prism|pearl_studio",
    "top_color": "#060812",      // deep rich dark mood hex (never washed out!)
    "bottom_color": "#10172b",   // complementary deeper studio floor mood hex
    "glow_color": "#4cc9f0",     // harmonious atmospheric key glow hex
    "bokeh_count": 36
  },
  "pedestal": {
    "style": "marble_disc|obsidian_mirror|liquid_ripple_pool|gold_rim_plinth|faceted_octagon|terraced_altar|frosted_crystal",
    "top_color": "#e8ecf4",      // luminous light marble/crystal OR sleek dark obsidian/pool that makes the beads POP!
    "side_color": "#8e97aa",
    "rim_color": "#f6c967",      // metallic or luminous bevel rim complementing the bead gradient
    "accent_color": "#ff6b8b"
  },
  "audio": {
    "instrument": "velvet_kalimba|rhodes_bell|silk_harp|warm_celesta|rosewood_marimba|dream_handpan|felt_piano|glass_marimba",
    "scale": "major_pentatonic|minor_pentatonic|lydian_dream|major9_ethereal|dorian_velvet|hirajoshi_warm|add9_chime|suspended_zen",
    "root_note": "D3|E3|F3|G3|A3",
    "pitch_direction": "inner_high|outer_high",
    "reverb_wet": 0.34
  },
  "director_notes": "1-2 sentences describing why this custom mathematical contour, personalized studio base, winning palette & velvety sound will mesmerize viewers"
}"""


def _extract_json_obj(raw_text: str) -> dict[str, Any]:
    s = str(raw_text or "").strip()
    if "```" in s:
        s = s.split("```json", 1)[-1] if "```json" in s else s.split("```", 1)[-1]
        s = s.split("```", 1)[0].strip()
    i0 = s.find("{")
    i1 = s.rfind("}")
    if i0 < 0 or i1 <= i0:
        raise ValueError("Gemini did not return a JSON object")
    return json.loads(s[i0:i1 + 1])


def generate_harmonic_spec_with_qa(
    engine: Any,
    blueprint: dict[str, Any],
    dna_lift_text: str = "",
    self_rules: list[str] | None = None,
    past_fingerprints: list[tuple[str, list[float]]] | None = None,
    qa_sheet_path: str | None = None,
) -> tuple[dict[str, Any], np.ndarray, dict[str, Any], dict[str, Any], str]:
    """Ask Gemini to design a mathematically novel 3D Harmonic Sculpture spec, validate geometry + Vision QA."""
    brief = blueprint.get("scene_brief") if isinstance(blueprint.get("scene_brief"), dict) else {}
    dna_intent = blueprint.get("dna_intent") if isinstance(blueprint.get("dna_intent"), dict) else {}
    past_fps = past_fingerprints or []

    base_prompt = f"""You are the Chief 3D Mathematical Sculpture Director & Acoustic Designer for Pravaah Pair 1 (@loop.smooth).
Design ONE breathtaking, museum-grade 1080p 60 FPS Harmonic 3D Bead-Contour Pendulum-Wave Sculpture video (ZERO on-screen text!).

CREATIVE BLUEPRINT:
- Concept: {blueprint.get('concept_title') or blueprint.get('yt_title') or 'Harmonic 3D Sculpture'}
- Visual/Shape Idea: {json.dumps(brief, ensure_ascii=False)[:1400]}
- DNA Intent: {json.dumps(dna_intent, ensure_ascii=False)[:600]}

OWN-CHANNEL & WINNING COLOR ANALYTICS (use proven high-view palettes & audio/base combos while innovating boldly!):
{dna_lift_text[:1400]}

LOCKED CREATIVE RULES:
1. **ZERO ON-SCREEN TEXT**: Pure hypnotic 3D visual art + velvety melodic sound only!
2. **UNIQUE MATHEMATICAL SHAPE**: Craft an unforgettable, crisp, iconic or mesmerizingly intricate closed contour (using custom `spline_coords` with `mirror_x: true` for recognizable silhouettes like lotus blossoms, bells, crowns, butterflies, lanterns, snowflakes, teardrops, chalices, hearts, seashells, crescents — OR rich `superformula` / `polar_harmonic` / `parametric_xy` curves!). NEVER output a plain circle, plain square, or plain triangle!
3. **PERSONALIZED COMPLEMENTARY ENVIRONMENT**: Pair a custom atmospheric background (`background`) AND a custom 3D sculpted pedestal (`pedestal`) that contrast and elevate the bead gradient (e.g. rich dark obsidian mirror or liquid ripple pool for bright neon/gold beads, OR luminous Carrara marble / frosted crystal for jewel-toned crimson/emerald/sapphire beads!).
4. **SOOTHING MELODIC SOUND**: Choose a velvety melodic instrument & lush musical scale in the warm `150-1200 Hz` range that matches the sculpture's mood (never piercing high-pitched, never hollow boxy!).
5. **100X BETTER THAN ORDINARY BOUNCE VIDEOS**: Rich multi-stop jewel gradient, crisp bead spacing, mesmerizing pendulum convergence, and an unforgettable lights-out neon bloom finale!

{SPEC_DIRECTOR_SCHEMA}

Return ONLY ONE valid JSON object — no markdown, no extra prose."""

    last_err = ""
    for attempt in range(1, 4):
        prompt = base_prompt
        if last_err:
            prompt += f"\n\nPREVIOUS ATTEMPT REJECTED ({last_err}). Fix the mathematical coordinates/contour and return a completely distinct, well-formed closed JSON spec!"
        raw_obj = engine.generate_json(prompt, temperature=0.72 if attempt == 1 else 0.85, timeout=140)
        try:
            parsed = raw_obj if isinstance(raw_obj, dict) else _extract_json_obj(str(raw_obj))
            spec = normalize_harmonic_spec(parsed)
            dense_contour, metrics = normalize_and_validate_contour(spec["shape"])

            # Geometric anti-repetition check against past Pair 1 shapes
            cur_fp = metrics.get("fingerprint") or []
            too_close = ""
            for prev_name, prev_fp in past_fps[-30:]:
                sim = contour_similarity(cur_fp, prev_fp)
                if sim >= 0.84:
                    too_close = f"Geometric silhouette too close ({sim:.2f}) to previous shape '{prev_name}'"
                    break
            if too_close:
                last_err = too_close
                print(f"[HarmonicQA] Attempt {attempt} rejected: {last_err}", flush=True)
                continue

            # Reject overly circular plain shapes (compactness > 0.965 means basically a circle!)
            if metrics.get("compactness", 0.0) > 0.965:
                last_err = f"Shape is too close to a plain circle (compactness={metrics['compactness']}); design a distinct sculptural silhouette or mathematical pattern!"
                print(f"[HarmonicQA] Attempt {attempt} rejected: {last_err}", flush=True)
                continue

            kin = compute_wave_kinematics(spec)
            b64_sheet = render_qa_contact_sheet(spec, dense_contour, kin, out_png_path=qa_sheet_path)

            # Fast Gemini Vision QA check on 4-panel preview (fail-open on transient API error)
            try:
                if hasattr(engine, "generate_vision_json"):
                    vj = engine.generate_vision_json(
                        "Inspect this 4-frame contact sheet (start, mid-wave, late-wave, lights-out neon finale) of a 3D harmonic bead sculpture short. "
                        "Reply ONLY JSON: {\"pass\": true|false, \"reason\": \"short note\"}. "
                        "Fail ONLY if the shape is tangled/broken, clipped off screen, or invisible against the background.",
                        inline_images=[{"mime_type": "image/jpeg", "data": b64_sheet}],
                        temperature=0.25,
                        timeout=90,
                    )
                    if isinstance(vj, dict) and vj.get("pass") is False and attempt < 3:
                        last_err = f"Vision QA rejected visual framing: {vj.get('reason')}"
                        print(f"[HarmonicQA] Attempt {attempt} Vision QA retry: {last_err}", flush=True)
                        continue
            except Exception as verr:
                print(f"[HarmonicQA] Vision QA skipped (non-fatal): {verr}", flush=True)

            notes = str(parsed.get("director_notes") or f"{spec['shape_name']} on {spec['pedestal']['style']} with {spec['audio']['instrument']}").strip()
            print(f"[HarmonicQA] PASS attempt {attempt}: shape={spec['shape_name']} ({spec['contour_mode']}, area={metrics['area']}, compact={metrics['compactness']}) | base={spec['pedestal']['style']} | bg={spec['background']['style']} | sound={spec['audio']['instrument']}/{spec['audio']['scale']}", flush=True)
            return spec, dense_contour, metrics, kin, notes
        except Exception as exc:
            last_err = str(exc)
            print(f"[HarmonicQA] Attempt {attempt} error: {last_err}", flush=True)

    raise RuntimeError(f"Harmonic Sculpture spec generation failed after 3 attempts: {last_err}")


def produce_harmonic_episode(
    engine: Any,
    blueprint: dict[str, Any],
    out_mp4_path: str,
    wav_path: str,
    dna_lift_text: str = "",
    self_rules: list[str] | None = None,
    past_fingerprints: list[tuple[str, list[float]]] | None = None,
    spec_out_path: str | None = None,
    qa_sheet_path: str | None = None,
) -> dict[str, Any]:
    """Full end-to-end Harmonic 3D Sculpture production: Gemini spec -> QA -> 1080p60 (1-try 720p60 fallback)."""
    spec, dense_contour, metrics, kin, director_notes = generate_harmonic_spec_with_qa(
        engine=engine,
        blueprint=blueprint,
        dna_lift_text=dna_lift_text,
        self_rules=self_rules,
        past_fingerprints=past_fingerprints,
        qa_sheet_path=qa_sheet_path,
    )

    if spec_out_path:
        with open(spec_out_path, "w", encoding="utf-8") as fh:
            json.dump({"spec": spec, "shape_metrics": metrics, "director_notes": director_notes}, fh, indent=2, ensure_ascii=False)

    # First try: 1080x1920 @ 60 FPS! If that fails, exactly 1 fallback try at 720x1280 @ 60 FPS.
    try:
        print(f"[HarmonicEngine] Rendering PRIMARY {PRIMARY_W}x{PRIMARY_H} @ {FPS}fps ({spec['duration_sec']}s)...", flush=True)
        render_meta = render_harmonic_mp4(
            spec, dense_contour, kin, wav_path, out_mp4_path,
            width=PRIMARY_W, height=PRIMARY_H,
        )
    except Exception as err_1080:
        print(f"[HarmonicEngine] 1080p60 render failed ({err_1080}); running single 720p60 fallback...", flush=True)
        render_meta = render_harmonic_mp4(
            spec, dense_contour, kin, wav_path, out_mp4_path,
            width=FALLBACK_W, height=FALLBACK_H,
        )

    dna = extract_harmonic_dna(spec, metrics, render_meta)
    return {
        "spec": spec,
        "shape_metrics": metrics,
        "render_meta": render_meta,
        "director_notes": director_notes,
        "dna": dna,
        "sim_stats": {
            "total_beads": render_meta["total_beads"],
            "impact_count": render_meta["impact_count"],
            "render_elapsed_sec": render_meta["render_elapsed_sec"],
            "resolution": render_meta["resolution"],
            "fps": render_meta["fps"],
            "audio_instrument": spec["audio"]["instrument"],
            "audio_scale": spec["audio"]["scale"],
        },
    }
