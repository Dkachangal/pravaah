#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pravaah Hand #2: Procedural 9:16 (720x1280) Satisfaction Loop & ASMR/Musical Video Generator
- Fetches the target queued prompt from Cloudflare Worker /state (zero giant workflow inputs)
- Dynamically configures one of 6 seamless procedural physics/geometry engines + stereo synth audio
- Renders 720x1280 30fps H.264 MP4 via NumPy + Pillow + FFmpeg
- Uploads directly to Google Drive Store Room and posts results to Cloudflare Worker /callback
"""
import os
import re
import sys
import math
import json
import wave
import struct
import argparse
import subprocess
from datetime import datetime, timezone

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import requests

SCHEME = "https:" + "//"


def clean_url(raw):
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", str(raw or "").strip())
    return s.replace(SCHEME + SCHEME, SCHEME).strip()


try:
    from scripts.gemini_engine import GeminiEngine
    from scripts.gdrive_uploader import upload_video_to_drive
except ModuleNotFoundError:
    from gemini_engine import GeminiEngine
    from gdrive_uploader import upload_video_to_drive

WIDTH = 720
HEIGHT = 1280
FPS = 30
SAMPLE_RATE = 44100

SCALES = {
    "d_major_pent": [587.33, 659.25, 739.99, 880.00, 987.77, 1174.66, 1318.51, 1479.98],
    "eb_major_pent": [622.25, 698.46, 783.99, 932.33, 1046.50, 1244.51, 1396.91, 1567.98],
    "g_minor_pent": [392.00, 466.16, 523.25, 587.33, 698.46, 783.99, 932.33, 1046.50],
    "cs_minor_pent": [554.37, 659.25, 739.99, 830.61, 987.77, 1108.73, 1318.51, 1479.98],
    "c_major_pent": [523.25, 587.33, 659.25, 783.99, 880.00, 1046.50, 1174.66, 1318.51],
}


def env_clean(name, default=""):
    return os.getenv(name, default).strip().strip('"').strip("'")


def hex_to_rgb(h, fallback=(56, 189, 248)):
    s = str(h or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except ValueError:
            pass
    return fallback


def lerp_color(c1, c2, t):
    t = max(0.0, min(1.0, float(t)))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def build_gradient_bg(top_rgb, bot_rgb, glow_rgb=None, glow_center=(0.5, 0.48)):
    y = np.linspace(0.0, 1.0, HEIGHT, dtype=np.float32)[:, None, None]
    top = np.array(top_rgb, dtype=np.float32)[None, None, :]
    bot = np.array(bot_rgb, dtype=np.float32)[None, None, :]
    bg = top * (1.0 - y) + bot * y
    bg = np.repeat(bg, WIDTH, axis=1)

    if glow_rgb is not None:
        yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
        dx = (xx / WIDTH - glow_center[0]) * (WIDTH / HEIGHT)
        dy = yy / HEIGHT - glow_center[1]
        dist = np.sqrt(dx * dx + dy * dy)
        radial = np.exp(- (dist ** 2) / 0.14)[:, :, None]
        bg = bg + radial * np.array(glow_rgb, dtype=np.float32)[None, None, :] * 0.28

    return np.clip(bg, 0, 255).astype(np.uint8)


def load_font(size):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()


def draw_hook_overlays(img, hook_text, bottom_tag, is_dark=True):
    draw = ImageDraw.Draw(img, "RGBA")
    fg = (255, 255, 255, 245) if is_dark else (28, 25, 38, 245)
    pill_bg = (10, 12, 20, 130) if is_dark else (255, 255, 255, 165)
    sub_fg = (215, 225, 240, 205) if is_dark else (55, 50, 75, 210)

    if hook_text:
        font_top = load_font(44)
        txt = str(hook_text).strip().upper()[:32]
        bbox = draw.textbbox((0, 0), txt, font=font_top)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        x = (WIDTH - tw) // 2
        y = 148
        draw.rounded_rectangle([x - 24, y - 12, x + tw + 24, y + th + 16], radius=18, fill=pill_bg)
        draw.text((x, y), txt, font=font_top, fill=fg)

    if bottom_tag:
        font_bot = load_font(28)
        btxt = str(bottom_tag).strip()[:32]
        bbox = draw.textbbox((0, 0), btxt, font=font_bot)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        x = (WIDTH - tw) // 2
        y = 1075
        draw.rounded_rectangle([x - 18, y - 8, x + tw + 18, y + th + 10], radius=14, fill=pill_bg)
        draw.text((x, y), btxt, font=font_bot, fill=sub_fg)


def select_engine_config(prompt_obj):
    """Maps any Brain content_prompt JSON into deterministic visual + audio parameters."""
    text_blob = json.dumps(prompt_obj, ensure_ascii=False).lower()
    raw_palette = (prompt_obj.get("visual_spec") or {}).get("color_palette") or []
    rgb_palette = [hex_to_rgb(c) for c in raw_palette if isinstance(c, str)]

    if any(k in text_blob for k in ("hexagon", "tile", "pastel", "clay", "extrusion", "bar", "ripple")):
        archetype = "pastel_wave_bars"
    elif any(k in text_blob for k in ("gyro", "gimbal", "triple-ring", "clearance")):
        archetype = "gyro_weave"
    elif any(k in text_blob for k in ("plinko", "peg", "spectrum", "cog", "gear", "spiral run")):
        archetype = "neon_plinko_spectrum"
    elif any(k in text_blob for k in ("pendulum", "stair", "double-helix", "marble")):
        archetype = "pendulum_wave"
    elif any(k in text_blob for k in ("gelatin", "slice", "guillotine", "laser", "wire", "cube")):
        archetype = "laser_slice_grid"
    else:
        archetype = "concentric_rings"

    if "eb" in text_blob or "e-flat" in text_blob:
        scale_key = "eb_major_pent"
    elif "g-minor" in text_blob or "g minor" in text_blob:
        scale_key = "g_minor_pent"
    elif "c-sharp" in text_blob or "c# minor" in text_blob:
        scale_key = "cs_minor_pent"
    elif "d-major" in text_blob or "d major" in text_blob:
        scale_key = "d_major_pent"
    else:
        scale_key = "c_major_pent"

    duration = int(prompt_obj.get("duration_sec", 16) or 16)
    duration = max(14, min(20, duration))

    if archetype == "pastel_wave_bars":
        is_dark = False
        bg_top = (237, 233, 254)
        bg_bot = (216, 210, 252)
        accents = rgb_palette if len(rgb_palette) >= 3 else [
            (251, 113, 133),
            (251, 191, 36),
            (52, 211, 153),
            (56, 189, 248),
            (167, 139, 250),
        ]
    else:
        is_dark = True
        bg_top = rgb_palette[0] if rgb_palette and sum(rgb_palette[0]) < 120 else (10, 12, 22)
        bg_bot = (max(4, bg_top[0] - 5), max(5, bg_top[1] - 5), max(10, bg_top[2] - 8))
        bright = [c for c in rgb_palette if sum(c) >= 140]
        accents = bright if len(bright) >= 2 else [
            (56, 189, 248),
            (168, 85, 247),
            (244, 63, 94),
            (52, 211, 153),
            (251, 191, 36),
        ]

    return {
        "archetype": archetype,
        "duration_sec": duration,
        "is_dark": is_dark,
        "bg_top": bg_top,
        "bg_bot": bg_bot,
        "accents": accents,
        "scale_key": scale_key,
        "hook_text": prompt_obj.get("on_screen_hook", "WATCH UNTIL THE LOOP"),
        "bottom_tag": prompt_obj.get("bottom_tag", "oddly satisfying"),
    }


def render_frames_and_events(cfg, ffmpeg_stdin):
    """Renders 720x1280 30fps frames directly to ffmpeg stdin and logs exact audio trigger events."""
    archetype = cfg["archetype"]
    duration = cfg["duration_sec"]
    total_frames = duration * FPS
    accents = cfg["accents"]
    scale = SCALES[cfg["scale_key"]]
    is_dark = cfg["is_dark"]

    base_bg = build_gradient_bg(
        cfg["bg_top"],
        cfg["bg_bot"],
        glow_rgb=accents[0] if is_dark else (255, 255, 255),
        glow_center=(0.5, 0.47),
    )

    audio_events = []
    ripples = []  # [x, y, birth_frame, color]
    trail_history = []

    cx, cy = WIDTH // 2, int(HEIGHT * 0.48)

    for f in range(total_frames):
        u = f / float(total_frames)  # exact [0, 1) loop phase
        t_sec = f / float(FPS)

        img = Image.fromarray(base_bg.copy(), mode="RGB")
        draw = ImageDraw.Draw(img, "RGBA")

        if archetype == "pastel_wave_bars":
            # Inspired by video_2.mp4: floor reflection + rainbow 3D bars tapped into a harmonic wave
            horizon_y = 770
            draw.rectangle([0, horizon_y, WIDTH, HEIGHT], fill=(205, 198, 246, 255))
            draw.line([(0, horizon_y), (WIDTH, horizon_y)], fill=(255, 255, 255, 190), width=3)

            n_bars = 16
            bar_w = 28
            gap = 6
            total_w = n_bars * bar_w + (n_bars - 1) * gap
            start_x = (WIDTH - total_w) // 2
            base_h = 210

            for i in range(n_bars):
                # Phase 1 (0..0.32): sequential click tap; Phase 2 (0.32..0.88): sine wave ripple; Phase 3 (0.88..1.0): seamless lock
                tap_u = 0.04 + (i / n_bars) * 0.26
                if abs(u - tap_u) < (0.5 / total_frames):
                    audio_events.append((t_sec, scale[i % len(scale)], (i / (n_bars - 1)) * 2 - 1, "click_chime", 0.85))
                    ripples.append([start_x + i * (bar_w + gap) + bar_w // 2, horizon_y - base_h - 30, f, accents[i % len(accents)]])

                tap_bump = math.exp(-((u - tap_u) ** 2) / 0.00025) * 44.0

                if 0.30 <= u <= 0.92:
                    wu = (u - 0.30) / 0.62
                    env = math.sin(math.pi * wu) ** 1.4
                    wave_offset = env * 135.0 * math.sin(2.0 * math.pi * (3.0 * wu - i * 0.11))
                    # Chime on wave crest crossings
                    prev_wu = max(0.0, wu - (1.0 / (total_frames * 0.62)))
                    s_now = math.sin(2.0 * math.pi * (3.0 * wu - i * 0.11))
                    s_prev = math.sin(2.0 * math.pi * (3.0 * prev_wu - i * 0.11))
                    if s_prev < 0.92 <= s_now and i % 2 == 0:
                        audio_events.append((t_sec, scale[(i // 2) % len(scale)], (i / (n_bars - 1)) * 2 - 1, "chime", 0.65))
                else:
                    wave_offset = 0.0

                col = lerp_color(accents[i % len(accents)], accents[(i + 1) % len(accents)], i / max(1, n_bars - 1))
                top_col = lerp_color(col, (255, 255, 255), 0.35)
                side_col = lerp_color(col, (35, 30, 55), 0.25)

                bx = start_x + i * (bar_w + gap)
                y_bottom = horizon_y - 16 - max(0.0, wave_offset * 0.45 + tap_bump * 0.5)
                y_top = y_bottom - base_h - wave_offset * 0.55 - tap_bump * 0.5

                # Floor reflection (mirrored below horizon_y)
                dist_above = horizon_y - y_bottom
                ref_top = horizon_y + dist_above
                ref_bot = ref_top + (y_bottom - y_top) * 0.72
                draw.rounded_rectangle(
                    [bx, int(ref_top), bx + bar_w, int(min(HEIGHT - 20, ref_bot))],
                    radius=7,
                    fill=(col[0], col[1], col[2], 62),
                )

                # Main 3D bar
                draw.rounded_rectangle([bx, int(y_top), bx + bar_w, int(y_bottom)], radius=8, fill=col + (255,))
                draw.rectangle([bx + bar_w - 6, int(y_top) + 6, bx + bar_w, int(y_bottom) - 6], fill=side_col + (220,))
                draw.rounded_rectangle([bx + 2, int(y_top) + 2, bx + bar_w - 2, int(y_top) + 14], radius=5, fill=top_col + (235,))

        elif archetype == "neon_plinko_spectrum":
            # Inspired by video_1.mp4: neon Plinko orbs leaving glowing trails + bottom spectrum bars
            rows = 7
            peg_top = 340
            peg_dy = 76
            peg_dx = 68
            bar_count = 14
            bar_heights = [45.0] * bar_count

            # Deterministic 4 looping orbs staggered by 0.25 phase
            for orb_idx in range(4):
                ou = (u + orb_idx * 0.25) % 1.0
                col = accents[orb_idx % len(accents)]
                if ou < 0.78:
                    p = ou / 0.78
                    row_f = p * rows
                    r_idx = min(rows - 1, int(row_f))
                    frac = row_f - r_idx
                    # Deterministic zig-zag path
                    path_seed = (orb_idx * 3 + r_idx) % 2
                    dir_sign = 1 if path_seed == 0 else -1
                    x_shift = math.sin(r_idx * 1.7 + orb_idx) * 1.4
                    ox = cx + (x_shift + dir_sign * (frac - 0.5)) * peg_dx
                    oy = peg_top + r_idx * peg_dy + (frac ** 1.35) * peg_dy - math.sin(math.pi * frac) * 18

                    if frac < (1.0 / (total_frames * 0.78 / rows)):
                        note = scale[(orb_idx + r_idx) % len(scale)]
                        pan = max(-1.0, min(1.0, (ox - cx) / 280.0))
                        audio_events.append((t_sec, note, pan, "marimba", 0.8))
                        ripples.append([ox, peg_top + r_idx * peg_dy, f, col])

                    trail_history.append((orb_idx, f, ox, oy, col))
                    b_idx = int(max(0, min(bar_count - 1, (ox - (cx - 280)) / (560 / bar_count))))
                    bar_heights[b_idx] += 95.0 * (p ** 2)
                else:
                    # Smooth drain phase for perfect loop closure
                    drain = 1.0 - (ou - 0.78) / 0.22
                    b_idx = (orb_idx * 3 + 2) % bar_count
                    bar_heights[b_idx] += 95.0 * drain

            # Draw pegs
            for r in range(rows):
                cols_in_row = r + 3
                row_w = (cols_in_row - 1) * peg_dx
                for c in range(cols_in_row):
                    px = cx - row_w / 2 + c * peg_dx
                    py = peg_top + r * peg_dy
                    draw.ellipse([px - 10, py - 10, px + 10, py + 10], fill=(255, 255, 255, 35))
                    draw.ellipse([px - 5, py - 5, px + 5, py + 5], fill=(235, 245, 255, 225))

            # Draw glowing orb trails
            trail_history = [item for item in trail_history if f - item[1] <= 18]
            for _, bf, tx, ty, tcol in trail_history:
                age = (f - bf) / 18.0
                rad = int(16 * (1.0 - age * 0.65))
                alpha = int(175 * (1.0 - age))
                draw.ellipse([tx - rad, ty - rad, tx + rad, ty + rad], fill=tcol + (alpha,))

            # Bottom spectrum equalizer bars
            spec_y = 1015
            bw = 34
            bgap = 8
            sw = bar_count * bw + (bar_count - 1) * bgap
            sx0 = (WIDTH - sw) // 2
            for bi in range(bar_count):
                bcol = accents[bi % len(accents)]
                bh = min(195, int(bar_heights[bi] + 22 * math.sin(2 * math.pi * u + bi * 0.5)))
                bx = sx0 + bi * (bw + bgap)
                draw.rounded_rectangle([bx, spec_y - bh, bx + bw, spec_y], radius=8, fill=bcol + (230,))
                draw.rounded_rectangle([bx + 3, spec_y - bh + 3, bx + bw - 3, spec_y - bh + 12], radius=4, fill=(255, 255, 255, 190))

        elif archetype == "gyro_weave":
            # Triple-ring gimbal with sub-millimeter aperture clearance
            radii = [250, 185, 120]
            speeds = [1.0, -2.0, 3.0]
            for idx, (rad, spd) in enumerate(zip(radii, speeds)):
                ang = 2.0 * math.pi * spd * u
                tilt = 0.55 + 0.45 * abs(math.cos(ang))
                rx = rad
                ry = max(28, int(rad * tilt))
                rcol = accents[idx % len(accents)]
                draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], outline=rcol + (75,), width=14)
                draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], outline=rcol + (240,), width=5)

            # Vertical weaving chrome/neon sphere passing apertures at u = 0.25, 0.50, 0.75
            orb_y = cy - math.cos(2.0 * math.pi * u) * 310
            orb_x = cx + math.sin(4.0 * math.pi * u) * 36
            orb_col = accents[0]
            trail_history.append((0, f, orb_x, orb_y, orb_col))
            trail_history = [item for item in trail_history if f - item[1] <= 16]
            for _, bf, tx, ty, tcol in trail_history:
                age = (f - bf) / 16.0
                r = int(20 * (1.0 - age * 0.6))
                draw.ellipse([tx - r, ty - r, tx + r, ty + r], fill=tcol + (int(180 * (1.0 - age)),))
            draw.ellipse([orb_x - 20, orb_y - 20, orb_x + 20, orb_y + 20], fill=(245, 250, 255, 255))
            draw.ellipse([orb_x - 10, orb_y - 12, orb_x - 2, orb_y - 4], fill=(255, 255, 255, 255))

            for pass_idx, pu in enumerate((0.125, 0.25, 0.375, 0.5, 0.625, 0.75, 0.875)):
                if abs(u - pu) < (0.5 / total_frames):
                    audio_events.append((t_sec, scale[pass_idx % len(scale)], 0.0, "crystal_bell", 0.9))
                    ripples.append([orb_x, orb_y, f, accents[pass_idx % len(accents)]])

        elif archetype == "pendulum_wave":
            # 14-orb polyrhythmic harmonic pendulum wave
            n_orbs = 14
            top_y = 260
            bot_y = 980
            for i in range(n_orbs):
                cycles = 6 + i
                phase = 2.0 * math.pi * cycles * u
                oy = top_y + (i + 0.5) * ((bot_y - top_y) / n_orbs)
                amp = 240.0
                ox = cx + amp * math.sin(phase)
                col = lerp_color(accents[0], accents[min(1, len(accents) - 1)], i / (n_orbs - 1))

                # Center crossing trigger
                prev_phase = 2.0 * math.pi * cycles * max(0.0, u - 1.0 / total_frames)
                if math.sin(prev_phase) < 0 <= math.sin(phase):
                    audio_events.append((t_sec, scale[i % len(scale)], (i / (n_orbs - 1)) * 2 - 1, "kalimba", 0.7))
                    ripples.append([cx, oy, f, col])

                draw.line([(cx, top_y - 20), (ox, oy)], fill=col + (75,), width=2)
                draw.ellipse([ox - 24, oy - 24, ox + 24, oy + 24], fill=col + (70,))
                draw.ellipse([ox - 15, oy - 15, ox + 15, oy + 15], fill=col + (245,))
                draw.ellipse([ox - 6, oy - 8, ox - 1, oy - 3], fill=(255, 255, 255, 230))

            draw.line([(cx, top_y - 20), (cx, bot_y + 20)], fill=(255, 255, 255, 45), width=2)

        elif archetype == "laser_slice_grid":
            # Glowing laser wire grid slicing and re-fusing an elastic 6x6 block matrix
            grid_n = 6
            cell = 54
            slice_u = 0.5 - 0.5 * math.cos(2.0 * math.pi * u)  # 0 -> 1 -> 0 seamlessly
            spread = slice_u * 26.0
            jiggle = math.sin(10.0 * math.pi * u) * slice_u * 8.0

            total_span = grid_n * cell + (grid_n - 1) * spread
            gx0 = cx - total_span / 2
            gy0 = cy - total_span / 2

            for r in range(grid_n):
                for c in range(grid_n):
                    bx = gx0 + c * (cell + spread) + math.sin(r * 1.1 + u * 12) * jiggle
                    by = gy0 + r * (cell + spread) + math.cos(c * 1.1 + u * 12) * jiggle
                    bcol = lerp_color(accents[0], accents[min(1, len(accents) - 1)], (r + c) / (2 * grid_n - 2))
                    draw.rounded_rectangle([bx, by, bx + cell, by + cell], radius=10, fill=bcol + (235,))
                    draw.rounded_rectangle([bx + 4, by + 4, bx + cell - 4, by + 14], radius=5, fill=(255, 255, 255, 140))

            # Glowing laser cutting wires
            laser_col = accents[-1]
            for k in range(1, grid_n):
                lx = gx0 + k * (cell + spread) - spread / 2
                ly = gy0 + k * (cell + spread) - spread / 2
                draw.line([(lx, gy0 - 40), (lx, gy0 + total_span + 40)], fill=laser_col + (160,), width=3)
                draw.line([(gx0 - 40, ly), (gx0 + total_span + 40, ly)], fill=laser_col + (160,), width=3)

            for beat in range(8):
                bu = (beat + 0.5) / 8.0
                if abs(u - bu) < (0.5 / total_frames):
                    etype = "sub_thud" if beat in (0, 4) else "click_chime"
                    audio_events.append((t_sec, scale[beat % len(scale)], 0.0, etype, 0.85))
                    ripples.append([cx, cy, f, laser_col])

        else:
            # Default: concentric_rings (5 nested harmonic rings with notch-passing glowing beads)
            n_rings = 5
            base_r = 85
            step_r = 52
            speeds = [1.0, -2.0, 3.0, -4.0, 5.0]
            for idx in range(n_rings):
                rad = base_r + idx * step_r
                rcol = accents[idx % len(accents)]
                ang_deg = (speeds[idx] * 360.0 * u) % 360.0
                # Draw ring with a clean 36-degree aperture notch
                draw.arc(
                    [cx - rad, cy - rad, cx + rad, cy + rad],
                    start=ang_deg + 18,
                    end=ang_deg + 342,
                    fill=rcol + (75,),
                    width=16,
                )
                draw.arc(
                    [cx - rad, cy - rad, cx + rad, cy + rad],
                    start=ang_deg + 18,
                    end=ang_deg + 342,
                    fill=rcol + (245,),
                    width=6,
                )

            # Two symmetric counter-weaving glowing mercury/neon beads
            for b_idx, sign in enumerate((1.0, -1.0)):
                radial_wave = 0.5 - 0.5 * math.cos(2.0 * math.pi * u)
                orb_r = 35 + radial_wave * (base_r + (n_rings - 1) * step_r + 25)
                theta = sign * (4.0 * math.pi * u + b_idx * math.pi)
                ox = cx + orb_r * math.cos(theta)
                oy = cy + orb_r * math.sin(theta)
                bcol = accents[b_idx % len(accents)]
                trail_history.append((b_idx, f, ox, oy, bcol))

                # Trigger harmonic chime whenever bead crosses a ring radius
                for r_idx in range(n_rings):
                    ring_rad = base_r + r_idx * step_r
                    if abs(orb_r - ring_rad) < 2.2 and f % 4 == 0:
                        pan = max(-1.0, min(1.0, (ox - cx) / 280.0))
                        audio_events.append((t_sec, scale[r_idx % len(scale)], pan, "crystal_bell", 0.75))
                        ripples.append([ox, oy, f, bcol])

            trail_history = [item for item in trail_history if f - item[1] <= 18]
            for _, bf, tx, ty, tcol in trail_history:
                age = (f - bf) / 18.0
                r = int(15 * (1.0 - age * 0.65))
                draw.ellipse([tx - r, ty - r, tx + r, ty + r], fill=tcol + (int(175 * (1.0 - age)),))

            for b_idx, sign in enumerate((1.0, -1.0)):
                radial_wave = 0.5 - 0.5 * math.cos(2.0 * math.pi * u)
                orb_r = 35 + radial_wave * (base_r + (n_rings - 1) * step_r + 25)
                theta = sign * (4.0 * math.pi * u + b_idx * math.pi)
                ox = cx + orb_r * math.cos(theta)
                oy = cy + orb_r * math.sin(theta)
                draw.ellipse([ox - 16, oy - 16, ox + 16, oy + 16], fill=(245, 250, 255, 255))

        # Render expanding impact shockwave ripples
        next_ripples = []
        for rx, ry, bf, rcol in ripples:
            age = (f - bf) / 18.0
            if age <= 1.0:
                rr = int(14 + age * 58)
                ralpha = int(185 * (1.0 - age))
                draw.ellipse([rx - rr, ry - rr, rx + rr, ry + rr], outline=rcol + (ralpha,), width=3)
                next_ripples.append([rx, ry, bf, rcol])
        ripples = next_ripples

        # Subtle seamless loop pulse ring in final 0.8s
        if u > 0.92:
            lu = (u - 0.92) / 0.08
            lrad = int(40 + lu * 340)
            lalpha = int(110 * (1.0 - lu))
            draw.ellipse([cx - lrad, cy - lrad, cx + lrad, cy + lrad], outline=accents[0] + (lalpha,), width=3)

        draw_hook_overlays(img, cfg["hook_text"], cfg["bottom_tag"], is_dark=is_dark)
        ffmpeg_stdin.write(np.asarray(img.convert("RGB"), dtype=np.uint8).tobytes())

    return audio_events


def synthesize_audio(audio_events, duration_sec, wav_path):
    """Synthesizes stereo 44.1kHz marimba/crystal chimes, tactile ASMR clicks, sub-bass thuds, and reverb."""
    total_samples = int(duration_sec * SAMPLE_RATE)
    left = np.zeros(total_samples, dtype=np.float32)
    right = np.zeros(total_samples, dtype=np.float32)

    # Guarantee at least a gentle rhythmic pulse even if few collision events fired
    if len(audio_events) < 6:
        scale = SCALES["c_major_pent"]
        for i in range(int(duration_sec * 2)):
            audio_events.append((i * 0.5, scale[i % len(scale)], math.sin(i) * 0.5, "crystal_bell", 0.65))

    rng = np.random.default_rng(42)

    for t_sec, freq, pan, etype, intensity in audio_events:
        start = int(t_sec * SAMPLE_RATE)
        if start >= total_samples:
            continue

        note_len = min(int(0.65 * SAMPLE_RATE), total_samples - start)
        if note_len <= 10:
            continue
        t = np.arange(note_len, dtype=np.float32) / SAMPLE_RATE

        if etype == "sub_thud":
            env = np.exp(-t * 9.0) * (1.0 - np.exp(-t * 400.0))
            sweep_f = 95.0 * np.exp(-t * 14.0) + 42.0
            sig = np.sin(2.0 * np.pi * sweep_f * t) * env * 0.85
        elif etype == "click_chime":
            click = rng.normal(0, 1, note_len).astype(np.float32) * np.exp(-t * 180.0) * 0.55
            tone = (np.sin(2.0 * np.pi * freq * t) + 0.35 * np.sin(4.0 * np.pi * freq * t)) * np.exp(-t * 11.0)
            sig = (click + tone * 0.65) * (1.0 - np.exp(-t * 900.0))
        else:
            # Warm marimba / crystal bell harmonic voice
            env = np.exp(-t * 7.5) * (1.0 - np.exp(-t * 600.0))
            sig = (
                np.sin(2.0 * np.pi * freq * t)
                + 0.42 * np.sin(2.0 * np.pi * (freq * 2.0) * t) * np.exp(-t * 12.0)
                + 0.18 * np.sin(2.0 * np.pi * (freq * 3.0) * t) * np.exp(-t * 20.0)
            ) * env

        sig = sig * float(intensity) * 0.36
        pan = max(-1.0, min(1.0, float(pan)))
        gain_l = math.sqrt(0.5 * (1.0 - pan))
        gain_r = math.sqrt(0.5 * (1.0 + pan))

        left[start : start + note_len] += sig * gain_l
        right[start : start + note_len] += sig * gain_r

    # Stereo ping-pong reverb tail
    d1 = int(0.145 * SAMPLE_RATE)
    d2 = int(0.235 * SAMPLE_RATE)
    if total_samples > d2:
        left[d1:] += right[:-d1] * 0.28
        right[d1:] += left[:-d1] * 0.28
        left[d2:] += left[:-d2] * 0.16
        right[d2:] += right[:-d2] * 0.16

    # Smooth fade-in/fade-out on loop boundary to prevent any click
    fade = min(int(0.03 * SAMPLE_RATE), total_samples // 4)
    ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
    left[:fade] *= ramp
    right[:fade] *= ramp
    left[-fade:] *= ramp[::-1]
    right[-fade:] *= ramp[::-1]

    peak = max(float(np.max(np.abs(left))), float(np.max(np.abs(right))), 1e-6)
    norm = 0.88 / peak
    stereo = np.stack([left * norm, right * norm], axis=1)
    pcm = np.clip(stereo * 32767.0, -32768, 32767).astype(np.int16)

    with wave.open(wav_path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())


def fetch_brain_state(worker_url):
    r = requests.get(f"{worker_url.rstrip('/')}/state", timeout=20)
    r.raise_for_status()
    return r.json()


def notify_brain_callback(worker_url, callback_secret, payload):
    if not worker_url:
        print("[Callback] PRAVAAH_WORKER_URL not set; skipping Brain callback.", flush=True)
        return
    headers = {"Content-Type": "application/json"}
    if callback_secret:
        headers["X-Pravaah-Secret"] = callback_secret
    r = requests.post(f"{worker_url.rstrip('/')}/callback", headers=headers, json=payload, timeout=25)
    print(f"[Callback] Worker /callback status={r.status_code} body={r.text[:300]}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Pravaah Procedural 9:16 Video Generator & Google Drive Uploader")
    parser.add_argument("--channel-pair", default=os.getenv("INPUT_CHANNEL_PAIR", "pair1"))
    parser.add_argument("--prompt-id", default=os.getenv("INPUT_PROMPT_ID", ""))
    parser.add_argument("--note", default=os.getenv("INPUT_NOTE", ""))
    args = parser.parse_args()

    worker_url = clean_url(env_clean("PRAVAAH_WORKER_URL"))
    callback_secret = env_clean("PRAVAAH_CALLBACK_SECRET")
    if not worker_url:
        raise RuntimeError("PRAVAAH_WORKER_URL is required to pull queued prompts from Brain.")

    state = fetch_brain_state(worker_url)
    queue = (state.get("prompt_queues") or {}).get(args.channel_pair) or []

    target_prompt = None
    if args.prompt_id:
        for item in queue:
            if isinstance(item, dict) and item.get("prompt_id") == args.prompt_id:
                target_prompt = item
                break
    if target_prompt is None:
        for item in queue:
            if isinstance(item, dict) and item.get("status") in ("queued", "rendering"):
                target_prompt = item
                break
    if target_prompt is None and queue:
        target_prompt = queue[-1]

    if not target_prompt:
        raise RuntimeError(f"No prompt found in prompt_queues['{args.channel_pair}']. Run trend-analyzer.yml first.")

    prompt_id = target_prompt.get("prompt_id") or f"loop-{int(datetime.now(timezone.utc).timestamp())}"
    concept_title = target_prompt.get("concept_title") or prompt_id
    print(f"[VideoGen] Pair={args.channel_pair} | Prompt='{prompt_id}' ({concept_title})", flush=True)

    cfg = select_engine_config(target_prompt)
    print(
        f"[VideoGen] Archetype={cfg['archetype']} | Duration={cfg['duration_sec']}s | Scale={cfg['scale_key']}",
        flush=True,
    )

    raw_video_path = "raw_loop.mp4"
    wav_path = "loop_audio.wav"
    final_video_path = f"{prompt_id}.mp4"

    # Pipe raw 720x1280 RGB frames straight into ffmpeg
    ffmpeg_video_cmd = [
        "ffmpeg",
        "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{WIDTH}x{HEIGHT}",
        "-r", str(FPS),
        "-i", "-",
        "-an",
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-crf", "18",
        "-preset", "medium",
        raw_video_path,
    ]
    proc = subprocess.Popen(ffmpeg_video_cmd, stdin=subprocess.PIPE)
    audio_events = render_frames_and_events(cfg, proc.stdin)
    proc.stdin.close()
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"FFmpeg raw video encoding failed with exit code {ret}")

    print(f"[VideoGen] Rendered {cfg['duration_sec'] * FPS} frames; synthesizing {len(audio_events)} audio cues...", flush=True)
    synthesize_audio(audio_events, cfg["duration_sec"], wav_path)

    # Mux video + stereo AAC audio with +faststart for mobile streaming
    mux_cmd = [
        "ffmpeg",
        "-y",
        "-i", raw_video_path,
        "-i", wav_path,
        "-c:v", "copy",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        "-movflags", "+faststart",
        final_video_path,
    ]
    subprocess.run(mux_cmd, check=True)

    ts_tag = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    drive_filename = f"{args.channel_pair}_{prompt_id}_{ts_tag}.mp4"
    caption = target_prompt.get("caption", "")
    hashtags = target_prompt.get("hashtags") or []
    desc = f"{concept_title}\n\n{caption}\n{' '.join(hashtags)}"

    print(f"[VideoGen] Uploading '{drive_filename}' to Google Drive Store Room...", flush=True)
    drive_info = upload_video_to_drive(
        final_video_path,
        drive_filename=drive_filename,
        channel_pair=args.channel_pair,
        description=desc,
    )
    print(f"[VideoGen] Uploaded to Drive: {drive_info['web_view_link']}", flush=True)

    video_record = {
        "video_id": f"vid-{prompt_id}-{ts_tag}",
        "prompt_id": prompt_id,
        "concept_title": concept_title,
        "archetype": cfg["archetype"],
        "duration_sec": cfg["duration_sec"],
        "resolution": f"{WIDTH}x{HEIGHT}",
        "drive_file_id": drive_info["drive_file_id"],
        "drive_file_name": drive_info["drive_file_name"],
        "drive_link": drive_info["web_view_link"],
        "drive_download_url": drive_info["download_url"],
        "size_bytes": drive_info["size_bytes"],
        "caption": caption,
        "hashtags": hashtags,
        "status": "ready_in_drive",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    with open("video_generation_output.json", "w", encoding="utf-8") as f:
        json.dump(video_record, f, indent=2, ensure_ascii=False)

    notify_brain_callback(
        worker_url,
        callback_secret,
        {
            "hand": "content_creator",
            "channel_pair": args.channel_pair,
            "prompt_id": prompt_id,
            "data": video_record,
        },
    )


if __name__ == "__main__":
    main()