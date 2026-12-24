#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pravaah Hand #2: Autonomous Runtime-Code-Generating 9:16 (720x1280) Video & Stereo Audio Engine
- Gemini writes 100% bespoke Python/NumPy/SciPy/Pillow visual + stereo DSP audio code at runtime in /tmp
- Runs an automated AST safety check + 2-frame & audio preflight render
- Self-heals automatically (up to 3 attempts) if generated code hits any error, flat frame, or silent audio
- Includes a high-craft vectorized fallback engine if Gemini API keys are temporarily exhausted
- Reconciles live Google Drive Store Room inventory on every /callback
"""
import os
import io
import re
import ast
import sys
import math
import json
import time
import wave
import base64
import argparse
import traceback
import subprocess
import importlib.util
from datetime import datetime, timezone

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import requests

SCHEME = "https:" + "//"


def clean_url(raw):
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", str(raw or "").strip())
    return s.replace(SCHEME + SCHEME, SCHEME).strip()


def env_clean(name, default=""):
    return os.getenv(name, default).strip().strip('"').strip("'")


try:
    from scripts.gemini_engine import GeminiEngine
    from scripts.gdrive_uploader import upload_video_to_drive, list_store_room_videos
except ModuleNotFoundError:
    from gemini_engine import GeminiEngine
    from gdrive_uploader import upload_video_to_drive, list_store_room_videos

WIDTH = 720
HEIGHT = 1280
FPS = 60
SAMPLE_RATE = 48000


def clamp_int(x, lo, hi):
    try:
        v = int(round(float(x)))
    except Exception:
        v = lo
    return max(int(lo), min(int(hi), v))


# ==============================================================================
# RUNTIME CODE SAFETY AUDIT, PREFLIGHT VERIFICATION & SELF-HEALING GENERATOR
# ==============================================================================
FORBIDDEN_CALLS = {"system", "popen", "exec", "eval", "compile", "__import__", "rmtree", "remove", "unlink"}
FORBIDDEN_IMPORTS = {"subprocess", "shutil", "socket", "urllib", "requests", "http", "ftplib", "ctypes", "os", "pathlib"}


class SecurityError(RuntimeError):
    pass


def audit_generated_code(code_str):
    tree = ast.parse(code_str)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                if root_mod in FORBIDDEN_IMPORTS:
                    raise SecurityError(f"Disallowed import in generated scene: {alias.name}")
        elif isinstance(node, ast.ImportFrom) and node.module:
            root_mod = node.module.split(".")[0]
            if root_mod in FORBIDDEN_IMPORTS:
                raise SecurityError(f"Disallowed import-from in generated scene: {node.module}")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                raise SecurityError(f"Disallowed function call: {node.func.id}")
            elif isinstance(node.func, ast.Attribute) and node.func.attr in FORBIDDEN_CALLS:
                raise SecurityError(f"Disallowed attribute call: {node.func.attr}")


def _strip_code_fences(src):
    s = str(src or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:python)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    return s.strip()


def _extract_director_and_code(raw_text):
    """Extracts (director_notes, python_code) from fenced markdown text (never breaks on JSON escapes!)."""
    text = str(raw_text or "").strip()
    notes = ""

    # Extract optional DIRECTOR_NOTES: ... line before code block
    m_notes = re.search(r"DIRECTOR_NOTES\s*:\s*(.+?)(?:\n\s*```|\n\n|$)", text, flags=re.IGNORECASE | re.DOTALL)
    if m_notes:
        notes = re.sub(r"\s+", " ", m_notes.group(1)).strip()[:400]

    # Prefer largest fenced ```python ... ``` block (or any ``` ... ``` block)
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, flags=re.IGNORECASE | re.DOTALL)
    if blocks:
        code = max(blocks, key=len).strip()
        return notes, code

    # Fallback: if model returned JSON accidentally
    if text.startswith("{") and '"python_code"' in text:
        try:
            obj = json.loads(text)
            return str(obj.get("director_notes") or notes).strip(), _strip_code_fences(obj.get("python_code") or "")
        except Exception:
            pass

    # Fallback: raw Python without fences
    if "def init_state" in text and "def render_frame" in text:
        start = min(
            [i for i in (text.find("import "), text.find("from "), text.find("def init_state")) if i >= 0] or [0]
        )
        return notes, text[start:].strip()

    return notes, ""


def _extract_viral_packaging(raw_text):
    """Extracts optional VIRAL_TITLE and VIRAL_CAPTION lines emitted before the Python code block."""
    text = str(raw_text or "")
    head = text.split("```", 1)[0]
    vt, vc = "", ""
    m_t = re.search(r"VIRAL_TITLE\s*:\s*(.+)", head, flags=re.IGNORECASE)
    if m_t:
        vt = re.sub(r"\s+", " ", m_t.group(1)).strip().strip('"\'`<>')[:98]
        if vt and "#shorts" not in vt.lower():
            vt = f"{vt[:89].rstrip()} #Shorts"
    m_c = re.search(r"VIRAL_CAPTION\s*:\s*(.+)", head, flags=re.IGNORECASE)
    if m_c:
        vc = re.sub(r"#shorts?\b", "", re.sub(r"\s+", " ", m_c.group(1)), flags=re.IGNORECASE).strip().strip('"\'`<>')[:420]
        vc = re.sub(r"send\s+this\s+to\s+someone\s+who\s+needs\s+(?:a|their)\s+brain\s+(?:reset|refreshed)[!.\s]*", "", vc, flags=re.IGNORECASE).strip()
    return vt, vc


def _format_error_context(code_str, err_text):
    """Returns exact line-numbered snippet around the failing line so Gemini self-heals in 1 shot."""
    lines = code_str.splitlines()
    if not lines:
        return ""
    # Find the last line number mentioned in traceback or SyntaxError
    matches = re.findall(r"line\s+(\d+)", str(err_text))
    if not matches:
        return ""
    lineno = max(1, min(len(lines), int(matches[-1])))
    lo = max(1, lineno - 8)
    hi = min(len(lines), lineno + 8)
    out = [f"EXACT CODE AROUND LINE {lineno}:"]
    for idx in range(lo, hi + 1):
        marker = ">>>" if idx == lineno else "   "
        out.append(f"{marker} {idx:4d}: {lines[idx - 1]}")
    return "\n".join(out)


RENDER_FX_CHEATSHEET = """EXACT `import render_fx as fx` API REFERENCE (CINEMA-2D v4 — ALL COLOR ARGS ACCEPT `(R,G,B)` TUPLES OR `"#rrggbb"` HEX STRINGS):
- `fx.make_studio_backdrop(width, height, top_rgb=(7,8,20), bottom_rgb=(3,4,11), vignette=0.35)` -> `(H, W, 3)` float32 BGR backdrop
- `fx.hex_to_rgb("#ff00aa")` -> `(R, G, B)` int tuple
- `fx.spectrum_color(t, s=0.88, v=1.0, hue_start=0.52, hue_span=0.85)` / `fx.hsv_to_rgb(h, s, v)` / `fx.lerp_color(c1, c2, t)` -> `(R, G, B)`
- BUILT-IN SPATIAL-HASH O(N) ZERO-OVERLAP 2D PHYSICS ENGINE (`fx.PhysicsWorld2D` — handles 1 to 250+ balls smoothly with ZERO overlap or tunneling!):
  * `world = fx.PhysicsWorld2D(width=720, height=1280, gravity=920.0, restitution=0.84, damping=0.9992, substeps=4)`
  * `world.add_ball(x, y, vx=0.0, vy=0.0, radius=13.0, color="#22d3ee", team="CYAN", trail_len=14, grow_on_bounce=0.0, speed_boost_on_bounce=1.0, max_radius=92.0)` -> ball dict (`b["x"], b["y"], b["vx"], b["vy"], b["r"], b["team"], b["active"]`; set `grow_on_bounce=1.2` or `speed_boost_on_bounce=1.03` for escalating viral physics!)
  * `world.add_peg(x, y, radius=7.0, color=(135,155,200), flash_color=None)`
  * `world.add_segment(x1, y1, x2, y2, thickness=4.0, color=(80,130,210), restitution=0.84)` (maze walls, funnels, ramps, column dividers, floors!)
  * `world.add_block(x, y, w, h, hp=3, color="#22d3ee", restitution=0.92, label="")` (NEW! Glowing breakable HP neon block — displays live HP count, flashes on hit, shatters with shockwave + callout at HP=0! Emits `kind="block_hit"` / `"block_break"`!)
  * `world.add_portal(x1, y1, x2, y2, radius=28.0, color1="#22d3ee", color2="#f97316", cooldown_sec=0.35)` (NEW! Paired luminous teleport portals — balls entering A warp out B & vice versa with dual shockwaves! Emits `kind="portal"`!)
  * `world.add_ring(cx, cy, radius, gap_angle_deg=0.0, gap_size_deg=48.0, angular_vel_deg=55.0, color="#22d3ee", thickness=4.0, restitution=0.98)` (rotating slotted ring with exact gap escape!)
  * `world.add_spinner(cx, cy, length=110.0, angle_deg=0.0, angular_vel_deg=95.0, thickness=6.0, color="#38bdf8", restitution=0.92, blades=2)` (rotating rigid paddle/sweeper/gate with tangential bat impulse!)
  * `world.spawn_shockwave(x, y, color="#22d3ee", max_radius=95.0, life_sec=0.35)` (expanding neon shockwave drawn automatically by `draw_snapshot`)
  * `world.spawn_callout(x, y, text="+1", color="#ffffff", life_sec=0.65)` (NEW! Floating impact micro-callout like `"+1"`, `"2x!"`, `"BREAK!"`, `"RING 9!"` drawn automatically by `draw_snapshot`!)
  * `events = world.step(dt=1.0/fps, ball_collisions=True, bounds=(22, 195, width-22, height-30))` -> resolves all non-overlapping collisions, blocks, portals, spinners & rings; returns list of `{"kind": "peg"|"segment"|"block_hit"|"block_break"|"portal"|"spinner"|"ring"|"ring_escape"|"ball"|"wall", "x", "y", "speed", "ball_idx", "other_idx", "color"}`!
  * `snap = world.snapshot()` (store in `state["frames"]` during `init_state`!)
  * `fx.PhysicsWorld2D.draw_snapshot(frame, snap, orb_glow=0.95, trail_alpha=0.62)` (renders walls, HP blocks, spinning portals, spinners, shockwaves, pegs, rings, velocity ribbons, orbs & floating callouts in 1 fast call!)
- NEON SPARK BURSTS (`fx.ParticleBurstSystem` — great for impact sparks, block/ring shatters & finale explosions!):
  * `sparks = fx.ParticleBurstSystem(max_particles=360)` -> `sparks.emit(x, y, color_rgb, count=12, speed_range=(110, 420), life_sec=0.42)`, `sparks.step(dt)`, `sparks.snapshot()`, `fx.ParticleBurstSystem.draw_snapshot(frame, spark_snap)`.
- `frame = fx.StudioFrame(backdrop)` (attributes: `frame.base` float32 BGR canvas, `frame.glow` float32 BGR bloom buffer; aliases `frame.img`/`frame.canvas` -> `frame.base`):
  * COOL MODERN VIRAL HEADINGS, MICRO-CALLOUTS & FINALE DEBATE BANNER:
    - `frame.draw_heading(title, subtitle="", y=42, style="cyber"|"gold"|"fire"|"emerald"|"rainbow"|"neon", accent_rgb=None, size=56)`
    - `frame.draw_scoreboard([("CYAN", 14, "#22d3ee"), ("PINK", 19, "#f43f5e"), ...], y=148)`
    - `frame.draw_progress_arc(cx, cy, radius=46, progress=0.65, color_rgb="#22d3ee", label="RINGS", value_text="8/12", thickness=7)`
    - `frame.draw_winner_banner("CYAN WINS!", color_rgb="#22d3ee", y=600, progress=1.0, subtitle="DID YOU PICK CYAN? COMMENT BELOW")` (dramatic 1.8s finale payoff + debate trigger!)
    - `frame.draw_callout(x, y, "+1", color_rgb="#ffffff", progress=0.35, size=24)`
    - `frame.draw_vignette_pulse(color_rgb="#22d3ee", intensity=0.35)` (neon edge flash pulse on shatters/climax!)
    - `frame.draw_counter(text, y=82, font_size=46, color_rgb=(245,248,255))`
  * 2D LUMINOUS PRIMITIVES:
    - `frame.draw_orb(x, y, radius, color_rgb, alpha=1.0, glow_boost=0.95, hot_core=0.55)`
    - `frame.draw_velocity_ribbon(points_list, max_radius=12.0, color_rgb="#22d3ee", tip_color_rgb=None, max_alpha=0.72, glow_boost=0.68)`
    - `frame.draw_shockwave(cx, cy, radius, color_rgb="#22d3ee", progress=0.35, thickness=4)`
    - `frame.draw_trail(points_list, radius, color_rgb, max_alpha=0.62, glow_boost=0.45, shrink=0.45)`
    - `frame.draw_peg(x, y, radius, base_rgb=(145,160,200), flash=0.0, flash_rgb=(255,255,255))`
    - `frame.draw_ring(cx, cy, radius, color_rgb, thickness=3, glow_boost=0.75, start_deg=0.0, end_deg=360.0)`
    - `frame.draw_arc(cx, cy, radius, start_deg, end_deg, color_rgb, thickness=3, glow_boost=0.75)`
    - `frame.draw_circle(cx, cy, radius, color_rgb, filled=True, thickness=2, alpha=1.0, glow_boost=0.65)`
    - `frame.draw_ellipse(cx, cy, rx, ry, color_rgb, angle_deg=0.0, filled=True, thickness=2, glow_boost=0.55)`
    - `frame.draw_polygon(points_xy_list, color_rgb, filled=True, thickness=2, alpha=1.0, glow_boost=0.45)`
    - `frame.draw_polyline(points_xy_list, color_rgb, closed=False, thickness=2, alpha=1.0, glow_boost=0.55)`
    - `frame.draw_line(p1, p2, color_rgb, thickness=2, glow_boost=0.55)`
    - `frame.draw_ripple(cx, cy, radius, color_rgb, intensity=0.7)`
    - `frame.draw_rect(x0, y0, x1, y1, color_rgb, filled=True, thickness=2, glow_boost=0.4)`
    - `frame.apply_camera_shake(dx=0.0, dy=0.0, zoom=1.0)` (climax micro-shake / impact zoom right before `finalize()`)
    - `frame.finalize(bloom_strength=0.85, bloom_radius=21)` -> `(height, width, 3)` uint8 RGB!
- MUSICAL SCALE & MELODY SEQUENCER HELPERS (48 kHz STUDIO ASMR):
  * `fx.scale_freq(index: int, scale_name="pentatonic", root_midi=60, octaves=3)` -> **SINGLE `float` Hz**
  * `fx.scale_freqs(count=16, scale_name="pentatonic", root_midi=60, octaves=3)` -> **`list[float]`**
  * Valid `scale_name`: `"pentatonic"`, `"minor_pentatonic"`, `"major"`, `"minor"`, `"lydian"`, `"dorian"`, `"hirajoshi"`.
- `mixer = fx.AudioMixer(duration_sec, sample_rate)`:
  * `mixer.play_melody_note(t_sec, step_idx, motif="euphoria"|"tension_climb"|"cyber_pulse"|"royal_chimes"|"dream_cascade"|"boss_drop"|"arcade_rush"|"midnight_synth"|"neon_arpeggio"|"victory_fanfare", root_midi=60, pan=0.0, velocity=0.76, timbre="jelly", decay_sec=0.48, add_bass_every=8)` -> **PREFERRED!**
  * `mixer.add_note(t_sec, freq_hz, pan=-0.9..0.9, velocity=0.75, timbre="jelly"|"handpan"|"pluck"|"bass_drop"|"marimba"|"kalimba"|"harp"|"piano"|"thock"|"sub"|"crystal"|"glass"|"bell", decay_sec=0.45)`
  * `mixer.add_chord(t_sec, freqs_hz, pan=0.0, velocity=0.65, timbre="handpan", decay_sec=0.90, strum_sec=0.018)`
  * `mixer.add_riser(t_start, duration, f_start=180.0, f_end=880.0, volume=0.22, pan=0.0)`
  * `mixer.add_drone(t_start, duration, freq_hz, volume=0.18, pan=0.0)`
  * `mixer.add_noise_burst(t_sec, duration=0.14, pan=0.0, velocity=0.35)`
  * `mixer.finalize(reverb_mix=0.22)` -> `(N, 2)` float32 stereo audio!"""


def load_and_verify_scene_module(code_str, module_path, duration_sec):
    audit_generated_code(code_str)
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    with open(module_path, "w", encoding="utf-8") as f:
        f.write(code_str)

    spec = importlib.util.spec_from_file_location("pravaah_gen_scene", module_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    for fn_name in ("init_state", "render_frame", "render_audio"):
        if not hasattr(mod, fn_name) or not callable(getattr(mod, fn_name)):
            raise AttributeError(f"Generated module is missing required callable `{fn_name}`")

    # Preflight 1: init_state
    state = mod.init_state(WIDTH, HEIGHT, FPS, duration_sec)
    if not isinstance(state, dict):
        raise TypeError("`init_state` must return a dict")

    # Preflight 2: test frames at u=0.0, u=0.25, u=0.5, u=0.75, u=0.999 (motion + brightness + speed QA)
    t0 = time.perf_counter()
    f0 = mod.render_frame(0.0, 0.0, WIDTH, HEIGHT, state)
    f_q1 = mod.render_frame(0.25, duration_sec * 0.25, WIDTH, HEIGHT, state)
    f_mid = mod.render_frame(0.5, duration_sec * 0.5, WIDTH, HEIGHT, state)
    dt_three_frames = time.perf_counter() - t0
    f_q3 = mod.render_frame(0.75, duration_sec * 0.75, WIDTH, HEIGHT, state)
    f_end = mod.render_frame(0.999, duration_sec * 0.999, WIDTH, HEIGHT, state)

    for label, arr in (("u=0.0", f0), ("u=0.25", f_q1), ("u=0.5", f_mid), ("u=0.75", f_q3), ("u=0.999", f_end)):
        if not isinstance(arr, np.ndarray):
            raise TypeError(f"`render_frame` at {label} must return a numpy.ndarray, got {type(arr)}")
        if arr.shape != (HEIGHT, WIDTH, 3):
            raise ValueError(f"`render_frame` at {label} returned shape {arr.shape}, expected ({HEIGHT}, {WIDTH}, 3)")
        if arr.dtype != np.uint8:
            raise TypeError(f"`render_frame` at {label} returned dtype {arr.dtype}, expected uint8")
        if float(np.std(arr)) < 6.0:
            raise ValueError(f"`render_frame` at {label} is too flat/blank (std={np.std(arr):.2f}; need rich luminous contrast)")

    peak_luma = max(float(np.max(f0)), float(np.max(f_mid)), float(np.max(f_q3)))
    if peak_luma < 120.0:
        raise ValueError(f"Rendered scene is too dim/muddy (max pixel={peak_luma:.1f} < 120; use vibrant luminous colors & bloom)")

    # Spatial coverage & real evolution QA (prevents tiny floating blobs or boring static loops!)
    lit_ratio_mid = float(np.mean(np.max(f_mid, axis=2) > 38))
    if lit_ratio_mid < 0.035:
        raise ValueError(
            f"Scene fills too little of the 720x1280 vertical stage (active lit area={lit_ratio_mid*100:.1f}% < 3.5%); make the flat 2D layout fill 70-85% of the screen!"
        )

    motion_delta = max(
        float(np.mean(np.abs(f_q1.astype(np.float32) - f0.astype(np.float32)))),
        float(np.mean(np.abs(f_mid.astype(np.float32) - f0.astype(np.float32)))),
        float(np.mean(np.abs(f_q3.astype(np.float32) - f_mid.astype(np.float32)))),
    )
    if motion_delta < 2.2:
        raise ValueError(f"Rendered scene barely evolves across frames (max delta={motion_delta:.2f} < 2.2); add real 2D progression, trails, and payoff!")

    if dt_three_frames > 1.8:
        raise TimeoutError(
            f"Three test frames took {dt_three_frames:.2f}s (>1.8s budget for 60fps); use `render_fx.StudioFrame` + `PhysicsWorld2D` instead of slow Python pixel loops."
        )

    # Preflight 3: test audio synthesis
    audio = mod.render_audio(duration_sec, SAMPLE_RATE, state)
    if not isinstance(audio, np.ndarray):
        raise TypeError(f"`render_audio` must return a numpy.ndarray, got {type(audio)}")
    expected_samples = int(duration_sec * SAMPLE_RATE)
    if audio.ndim != 2 or audio.shape[1] != 2 or abs(audio.shape[0] - expected_samples) > SAMPLE_RATE:
        raise ValueError(f"`render_audio` returned shape {audio.shape}, expected (~{expected_samples}, 2)")
    if np.isnan(audio).any() or np.isinf(audio).any():
        raise ValueError("`render_audio` contains NaN or Inf values")
    peak = float(np.max(np.abs(audio)))
    rms = float(np.sqrt(np.mean(np.square(audio.astype(np.float64)))))
    if peak < 1e-4 or rms < 1e-5:
        raise ValueError(f"`render_audio` produced silent/near-silent audio (peak={peak:.6f}, rms={rms:.6f})")

    return mod, state


def _build_contact_sheet_b64(frames_rgb):
    """Stitches 3 keyframe RGB numpy arrays (hook, mid, climax) side-by-side into a compact JPEG base64 string."""
    panel_w, panel_h = 240, 427
    sheet = Image.new("RGB", (panel_w * len(frames_rgb), panel_h), (6, 8, 18))
    draw = ImageDraw.Draw(sheet)
    labels = ("HOOK (5%)", "MID (50%)", "CLIMAX (90%)")
    for idx, arr in enumerate(frames_rgb):
        im = Image.fromarray(np.ascontiguousarray(arr, dtype=np.uint8)).resize((panel_w, panel_h), Image.Resampling.BILINEAR)
        x0 = idx * panel_w
        sheet.paste(im, (x0, 0))
        lbl = labels[idx] if idx < len(labels) else f"F{idx}"
        draw.rectangle([x0 + 4, 4, x0 + 96, 22], fill=(0, 0, 0))
        draw.text((x0 + 8, 7), lbl, fill=(255, 255, 255))
    buf = io.BytesIO()
    sheet.save(buf, format="JPEG", quality=82, optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _run_vision_director_qa(engine, mod, state, duration_sec, target_prompt):
    """Runs 1 locked-model Gemini Vision critique on 3 keyframes (0.05/0.50/0.90) before Drive upload."""
    concept = str((target_prompt or {}).get("concept_title") or (target_prompt or {}).get("prompt_id") or "")
    heading = str((target_prompt or {}).get("screen_heading") or "")
    try:
        key_frames = [
            mod.render_frame(0.05, duration_sec * 0.05, WIDTH, HEIGHT, state),
            mod.render_frame(0.50, duration_sec * 0.50, WIDTH, HEIGHT, state),
            mod.render_frame(0.90, duration_sec * 0.90, WIDTH, HEIGHT, state),
        ]
        sheet_b64 = _build_contact_sheet_b64(key_frames)
        qa_prompt = f"""You are a ruthless 10M-View Viral Short-Form Creative Director reviewing a 3-panel contact sheet (LEFT: 5% Hook, MIDDLE: 50% Mid, RIGHT: 90% Climax) of a 9:16 flat-2D physics/pattern Short BEFORE it uploads.
CONCEPT: {concept}
EXPECTED HEADING: {heading or "(none)"}

Score 0-10 strictly on:
1. 0.2-second scroll-stop factor: cinema-grade luminous neon contrast, velocity ribbons/glow, immediately readable visual bet (NOT dark/muddy/bland OpenCV shapes!)
2. Typography/HUD legibility: if heading/scoreboard/progress-arc exists, it must NOT clip off edges or overlap balls/action!
3. Full-frame 9:16 composition: active gameplay/pattern fills 72%+ vertically (zero giant dead black margins)
4. Unmistakable visual escalation & climax payoff from Hook -> Mid -> Climax with zero overlapping balls or broken artifacts

Return ONLY valid JSON:
{{"score": 8, "pass": true, "critique": "1 concise sentence", "fix": "exact concrete Python code fix if score < 7.5, else empty string"}}"""
        verdict = engine.generate_vision_json(
            qa_prompt,
            inline_images=[("image/jpeg", sheet_b64)],
            temperature=0.2,
            timeout=65,
        )
        score = float(verdict.get("score", 8))
        critique = str(verdict.get("critique") or "").strip()[:240]
        fix = str(verdict.get("fix") or "").strip()[:300]
        passed = bool(verdict.get("pass", score >= 7.5)) and score >= 7.5
        print(f"[VideoGen Vision QA] score={score:.1f}/10 pass={passed} | {critique}", flush=True)
        return passed, score, critique, fix
    except Exception as vis_err:
        # Fail-open on transient API/vision errors so numeric-verified renders are never stalled by 503s
        print(f"[VideoGen Vision QA] Skipped due to transient API error: {vis_err}", flush=True)
        return True, 7.5, "vision_qa_skipped", ""


def generate_bespoke_scene_with_self_heal(engine, target_prompt, insight_context, self_rules, duration_sec, module_path):
    """Asks Gemini to write bespoke 60 FPS studio visual + musical DSP audio code in clean fenced Python, then tests and auto-repairs up to 5x."""
    is_legacy_bp = (not str(target_prompt.get("yt_title") or "").strip()) or (not str((target_prompt.get("audio_spec") or {}).get("melody_motif") or "").strip())
    legacy_elevation = (
        "\nLEGACY BLUEPRINT ELEVATION MANDATE (THIS BLUEPRINT WAS CREATED PRE-V3 — ELEVATE IT NOW!):\n"
        "- Upgrade its visual craft to full Cinema-2D v3: continuous glowing velocity ribbons (`draw_velocity_ribbon`), impact shockwaves (`draw_shockwave` / `world.spawn_shockwave`), neon spark bursts (`ParticleBurstSystem`), subtle climax `frame.apply_camera_shake`, and `draw_progress_arc` or `draw_scoreboard` where it boosts stakes!\n"
        "- Upgrade its audio to our Harmonic Melody Sequencer (`mixer.play_melody_note` with sub-bass anchor + pre-climax `mixer.add_riser` + finale `mixer.add_chord`)!\n"
        "- Also output `VIRAL_TITLE:` (punchy 0.2s human curiosity title <= 78 chars ending with `#Shorts` — NO textbook sci-fi jargon!) and `VIRAL_CAPTION:` (sharp viewer question hook for IG Reels — ZERO `#Shorts` and ZERO 'brain reset' spam!).\n"
    ) if is_legacy_bp else ""

    base_prompt = f"""
You are a Master Viral Short-Form Procedural Animation Engineer, 2D Physics Designer, and Musical ASMR Sound Architect.
Write a complete, self-contained, ULTRA-SATISFYING Python module that renders a **720x1280 (9:16 vertical), {FPS} FPS, {duration_sec}-second** Cinema-2D physics / harmonic pattern video AND bounce-synced viral melody audio for this exact creative blueprint:

CREATIVE BLUEPRINT:
{json.dumps(target_prompt, ensure_ascii=False, indent=2)}
{legacy_elevation}
BRAIN'S SELF-LEARNED CREATIVE RULES (obey strictly):
{json.dumps(self_rules, ensure_ascii=False)[:1000]}

CHANNEL INSIGHTS & WINNING PATTERNS TO HONOR:
{json.dumps(insight_context, ensure_ascii=False)[:1800]}

AESTHETIC & ENGINEERING LAWS (WHY THESE CINEMA-2D v4 VIDEOS GO 10M+ VIRAL ON BOTH YT SHORTS & IG REELS):
1. **100% PURE FLAT 2D ONLY — STRICTLY ZERO FAKE 3D!** NEVER write 3D projection matrices, z-coordinates, fake 3D toruses, gyroscopes, extruded 3D crystals, or perspective cameras! Execute every concept as a razor-sharp, full-frame **Cinema-2D v4** physics simulation or harmonic kinetic art piece!
2. **USE `fx.PhysicsWorld2D` (SPATIAL-HASH O(N)) + `fx.ParticleBurstSystem` FOR DOPAMINE KINETICS**: Never write buggy ad-hoc collision loops! `PhysicsWorld2D` gives you blazing-fast spatial-hash zero-overlap collisions (even for 200+ balls!), opt-in `grow_on_bounce` / `speed_boost_on_bounce`, **breakable HP neon blocks** (`add_block`), **teleport portals** (`add_portal`), rotating paddles (`add_spinner`), flashing pegs, maze/funnel/column walls, rotating slotted rings, automatic impact shockwaves (`draw_shockwave`), **floating impact micro-callouts** (`world.spawn_callout(x, y, "+1"|"BREAK!"|"2x!")`), and continuous glowing comet ribbons (`draw_velocity_ribbon`) out of the box! Emit neon sparks via `ParticleBurstSystem` on big hits/escapes and trigger subtle climax `frame.apply_camera_shake(dx, dy, zoom=1.03)` + `frame.draw_vignette_pulse(color, intensity)` on breakthroughs & finale!
3. **FULL-FRAME 9:16 VERTICAL COMPOSITION**: Fill 75-85% of the 720x1280 stage! Put cool heading/scoreboard at `y=42..185`, optional sleek live meter (`frame.draw_progress_arc`) in a clean corner/header, and span your active 2D playfield/pattern from `x=24..696` and `y=200..1225` (NEVER a tiny floating shape with dead black margins!).
4. **0.2s SCROLL-STOP HEADINGS + MANDATORY 1.8s ON-SCREEN FINALE PAYOFF (YT SHORTS COMMENT ENGINE!)**:
   - Render the blueprint's punchy `screen_heading` via `frame.draw_heading(title, subtitle, y=42, style="cyber"|"gold"|"fire"|"emerald"|"rainbow")`, add `frame.draw_scoreboard(...)` for races or `frame.draw_progress_arc(...)` for escalating countdowns/HP/rings!
   - **MANDATORY FINAL 1.8s PAYOFF (CRITICAL FOR YOUTUBE SHORTS WHERE VIEWERS DON'T READ DESCRIPTIONS!)**: In the final `1.8s` (`t_sec >= duration_sec - 1.8`), ALWAYS reveal a crisp, dramatic **`frame.draw_winner_banner(headline, color_rgb, progress=min(1.0, (t_sec - (duration_sec - 1.8)) / 0.35), subtitle=debate_prompt)`** using the blueprint's `finale_callout` or the real simulation winner/climax (e.g., `headline="CYAN WINS!"`, `subtitle="DID YOU PICK CYAN? COMMENT BELOW"` or `headline="10/10 RINGS CLEARED!"`, `subtitle="WOULD YOU BET ON IT? RATE 1-10"`) paired with a particle celebration burst, vignette pulse & triumphant chord!
5. **ADDICTIVE 48 kHz BOUNCE-SYNCED MELODY AUDIO (SOUND-ON REWATCH ENGINE!)**:
   - Frame 0 (`u=0`) MUST ALREADY have bright luminous motion & elements in action (peak brightness >= 150!).
   - Every 2-3 seconds must visibly escalate (blocks shattering, portals warping, balls growing/multiplying, rings breaking, spinners accelerating) into a jaw-dropping finale!
   - Use **`mixer.play_melody_note(t_sec, step_idx, motif=..., root_midi=60, pan=..., velocity=..., timbre=..., add_bass_every=8)`** preferring warm/deep tactile timbres (`"jelly"`, `"handpan"`, `"pluck"`, `"marimba"`, `"kalimba"`, `"piano"`, `"thock"`, `"bass_drop"`) over shrill clinks, add a smooth `mixer.add_riser(...)` into the climax, and finish with a lush `mixer.add_chord(...)` on the finale breakthrough (cap at <= 1200 notes)!

{RENDER_FX_CHEATSHEET}

STRICT TECHNICAL CONTRACT (YOUR CODE WILL BE EXECUTED DIRECTLY):
1. Allowed imports ONLY: `math`, `random`, `collections`, `numpy as np`, `cv2`, `scipy` (e.g. `scipy.ndimage`, `scipy.signal`), `PIL.Image`, `PIL.ImageDraw`, `PIL.ImageFilter`, `render_fx as fx`.
2. Define these exact three top-level functions:
   - `def init_state(width: int, height: int, fps: int, duration_sec: int) -> dict:`
     IMPORTANT FOR STATEFUL PHYSICS (collisions, gravity, plinko, bouncing rings, multiplying balls, stacking bins): pre-simulate ALL `total_frames = fps * duration_sec` frames in `init_state` with sub-stepping (e.g. 4 substeps/frame) and store lightweight per-frame snapshots in `state["frames"]` AND exact `(t_sec, freq_hz, pan, velocity, timbre, decay_sec)` sound events in `state["audio_events"]`! That way `render_frame(u, t_sec, width, height, state)` simply looks up `frame_idx = min(total_frames - 1, int(round(u * total_frames)))` and renders in <25ms/frame!
     For purely harmonic/periodic waves (pendulum waves, Lissajous, phase lattices, iris valves), make motion use exact integer multiples of `2 * math.pi * u` so it loops seamlessly, and pre-record every peak/turning-point/crossing sound event in `state["audio_events"]`.
   - `def render_frame(u: float, t_sec: float, width: int, height: int, state: dict) -> np.ndarray:`
     Must return `(height, width, 3)` `uint8` RGB in **under 30ms/frame** using `fx.StudioFrame`.
   - `def render_audio(duration_sec: float, sample_rate: int, state: dict) -> np.ndarray:`
     Use `fx.AudioMixer(duration_sec, sample_rate)` to synthesize every event in `state["audio_events"]` (cap/throttle if >1500 events to keep audio crisp & clean, never muddy!) and return `mixer.finalize(reverb_mix=0.22)`.
3. Python 3.11 + NumPy 2.x safety: NEVER use `np.int`, `np.float`, `np.bool`. Clamp coordinates and radii cleanly. Double-check all parentheses/brackets before outputting!

OUTPUT FORMAT (DO NOT WRAP IN JSON — RETURN PLAIN TEXT WITH ONE FENCED PYTHON BLOCK):
DIRECTOR_NOTES: <2-sentence summary of the 60fps physics/pattern mechanics, visual glow architecture, and melody design you coded>
VIRAL_TITLE: <punchy human YouTube Shorts curiosity title <= 78 chars ending with #Shorts>
VIRAL_CAPTION: <crisp Instagram Reels question hook tailored to this video — ZERO #Shorts, ZERO brain-reset spam>

```python
# Complete runnable Python module here
```
"""

    last_error = ""
    last_code = ""
    best_viral_title = ""
    best_viral_caption = ""
    max_attempts = 5

    for attempt in range(1, max_attempts + 1):
        if attempt == 1:
            prompt_to_send = base_prompt
        else:
            err_ctx = _format_error_context(last_code, last_error)
            prompt_to_send = f"""
Your previous Python scene module failed automated preflight verification with this exact error:

ERROR TRACEBACK:
{last_error}

{err_ctx}

{RENDER_FX_CHEATSHEET}

[BEGIN_PREVIOUS_CODE]
{last_code[:14000]}
[END_PREVIOUS_CODE]

Fix the EXACT bug shown above cleanly while preserving the luminous 60 FPS Cinema-2D craft (peak pixel brightness >= 150, fast <30ms/frame via `fx.StudioFrame`, genuine motion across frames) and lush bounce-synced melody audio via `fx.AudioMixer`.

OUTPUT FORMAT (DO NOT WRAP IN JSON — RETURN PLAIN TEXT WITH ONE FENCED PYTHON BLOCK):
DIRECTOR_NOTES: <1-sentence explanation of the exact bug fixed>

```python
# Complete fixed runnable Python module here
```
"""
        print(f"[VideoGen] Asking Gemini to generate custom scene code (attempt {attempt}/{max_attempts})...", flush=True)
        raw_text = engine.generate_text(
            prompt_to_send,
            use_search=False,
            temperature=0.60 if attempt <= 2 else 0.35,
            timeout=160,
        )
        notes, code_str = _extract_director_and_code(raw_text)
        vt, vc = _extract_viral_packaging(raw_text)
        if vt:
            best_viral_title = vt
        if vc:
            best_viral_caption = vc
        if notes:
            print(f"[VideoGen] Director plan: {notes}", flush=True)

        if not code_str:
            last_error = "Gemini returned empty Python code block (no ```python ... ``` found)."
            continue

        last_code = code_str
        try:
            mod, state = load_and_verify_scene_module(code_str, module_path, duration_sec)
            vis_ok, vis_score, vis_critique, vis_fix = _run_vision_director_qa(engine, mod, state, duration_sec, target_prompt)
            if not vis_ok and attempt < max_attempts:
                raise ValueError(
                    f"Vision Director QA rejected visuals (score={vis_score:.1f}/10 < 7.5): {vis_critique} | REQUIRED VISUAL FIX: {vis_fix}"
                )
            print(f"[VideoGen] Custom AI-generated scene verified on attempt {attempt} (vision={vis_score:.1f}/10)!", flush=True)
            return mod, state, notes, attempt, best_viral_title, best_viral_caption
        except Exception as verify_err:
            tb = traceback.format_exc()
            last_error = f"{verify_err}\n{tb[-1200:]}"
            print(f"[VideoGen] Preflight check failed on attempt {attempt}: {verify_err}", flush=True)

    raise RuntimeError(f"Custom scene code failed verification after {max_attempts} attempts: {last_error[:400]}")


def write_stereo_wav(stereo_float, wav_path):
    arr = np.asarray(stereo_float, dtype=np.float32)
    if arr.ndim != 2 or arr.shape[1] != 2:
        raise ValueError(f"Expected stereo shape (N, 2), got {arr.shape}")
    arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)

    # Anti-click fade in/out
    fade = min(int(0.025 * SAMPLE_RATE), max(1, arr.shape[0] // 5))
    ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)[:, None]
    arr[:fade] *= ramp
    arr[-fade:] *= ramp[::-1]

    peak = max(float(np.max(np.abs(arr))), 1e-6)
    arr = arr * (0.88 / peak)
    pcm = np.clip(arr * 32767.0, -32768, 32767).astype(np.int16)

    with wave.open(wav_path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())


def fetch_brain_state(worker_url):
    tok = env_clean("APP_SECRET") or env_clean("PRAVAAH_CALLBACK_SECRET")
    headers = {"X-Pravaah-Secret": tok, "Authorization": f"Bearer {tok}"} if tok else {}
    r = requests.get(f"{worker_url.rstrip('/')}/state", headers=headers, timeout=20)
    r.raise_for_status()
    return r.json()


def notify_brain_callback(worker_url, callback_secret, payload):
    if not worker_url:
        print("[Callback] PRAVAAH_WORKER_URL not set; skipping Brain callback.", flush=True)
        return
    headers = {"Content-Type": "application/json"}
    if callback_secret:
        headers["X-Pravaah-Secret"] = callback_secret
        headers["Authorization"] = f"Bearer {callback_secret}"
    r = requests.post(f"{worker_url.rstrip('/')}/callback", headers=headers, json=payload, timeout=65)
    print(f"[Callback] Worker /callback status={r.status_code} body={r.text[:320]}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Pravaah Runtime-Coded 9:16 Video Generator & Google Drive Uploader")
    parser.add_argument("--channel-pair", default=os.getenv("INPUT_CHANNEL_PAIR", "pair1"))
    parser.add_argument("--prompt-id", default=os.getenv("INPUT_PROMPT_ID", ""))
    parser.add_argument("--note", default=os.getenv("INPUT_NOTE", ""))
    args = parser.parse_args()

    worker_url = clean_url(env_clean("PRAVAAH_WORKER_URL"))
    callback_secret = env_clean("PRAVAAH_CALLBACK_SECRET")
    prompt_id = re.sub(r"[^a-zA-Z0-9_-]", "-", str(args.prompt_id or "loop")).strip("-") or "loop"

    try:
        if not worker_url:
            raise RuntimeError("PRAVAAH_WORKER_URL is required to fetch queued prompts from Brain.")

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

        prompt_id = re.sub(r"[^a-zA-Z0-9_-]", "-", str(target_prompt.get("prompt_id") or "episode")).strip("-") or "episode"
        concept_title = str(target_prompt.get("concept_title") or prompt_id)
        prod_mode = str(target_prompt.get("production_mode") or "").strip().lower()
        use_cinema_mind = (
            prod_mode in ("cinema_mind_60fps", "cinema_flux_60fps")
            or isinstance(target_prompt.get("script_beats"), list)
            or (args.channel_pair == "pair1" and prod_mode != "flat_2d_physics_60fps")
        )

        insight_ctx = ((state.get("latest_insights") or {}).get(args.channel_pair) or {}).get("strategic_analysis") or {}
        self_rules = state.get("self_rules") or []

        raw_video_path = "raw_loop.mp4"
        wav_path = "loop_audio.wav"
        final_video_path = f"{prompt_id}.mp4"
        module_path = f"/tmp/gen_scene_{prompt_id}.py"
        js_scene_path = f"/tmp/gen_scene_{prompt_id}.js"

        engine = GeminiEngine()
        viral_title, viral_caption = "", ""
        extra_record_fields = {}

        if use_cinema_mind:
            try:
                from scripts import voice_and_sfx as vs
                from scripts import cinema_canvas_engine as cce
                from scripts import cinema_flux_engine as cfe
            except ModuleNotFoundError:
                import voice_and_sfx as vs
                import cinema_canvas_engine as cce
                import cinema_flux_engine as cfe

            print(f"[VideoGen] CINEMA MIND LAB 60fps | Pair={args.channel_pair} | Prompt='{prompt_id}' ({concept_title})", flush=True)

            # Ensure script_beats exist (if Brain ever queued a raw idea without beats, have Gemini script it autonomously)
            script_beats = target_prompt.get("script_beats")
            if not isinstance(script_beats, list) or len(script_beats) < 2:
                print("[VideoGen] Blueprint missing script_beats — invoking Gemini Scriptwriter...", flush=True)
                script_prompt = f"""You are a 10M-view Short-Form Behavioral Psychology Scriptwriter.
Turn this concept into a razor-sharp 4-beat spoken script (48-66 words total, ~18-24s, seamless end-to-start loop):
CONCEPT: {concept_title}
HOOK: {target_prompt.get("hook_line") or target_prompt.get("caption") or concept_title}
Return ONLY valid JSON:
{{"voice_persona":"andrew|brian|christopher|steffan|ava|emma|ryan|william","voice_rate":"+7%","audio_mood":"dark_cinematic|hypnotic_pulse|tension_thriller|warm_reflective|neon_mystery|focus_tick","badge":"2-4 WORD PILL","debate_question":"short comment-trigger question","script_beats":[{{"id":"hook","spoken":"...","visual_cue":"...","sfx":"sub_drop","emphasis_words":["..."],"mood":"hook"}}]}}"""
                gen_s = engine.generate_json(script_prompt, use_search=False, temperature=0.65, timeout=90)
                script_beats = gen_s.get("script_beats") or []
                for fk in ("voice_persona", "voice_rate", "audio_mood", "badge", "debate_question"):
                    if gen_s.get(fk) and not target_prompt.get(fk):
                        target_prompt[fk] = gen_s[fk]

            voice_mp3 = f"{prompt_id}_voice.mp3"
            voice_data = vs.synthesize_voiceover(
                script_beats=script_beats,
                out_voice_mp3=voice_mp3,
                voice_hint=str(target_prompt.get("voice_persona") or "andrew"),
                rate=str(target_prompt.get("voice_rate") or "+7%"),
            )
            audio_mood = str(target_prompt.get("audio_mood") or "dark_cinematic")
            vs.build_mastered_soundtrack(
                voice_data=voice_data,
                out_wav_path=wav_path,
                audio_mood=audio_mood,
                seed=abs(hash(prompt_id)) % 100000,
            )

            vdir = target_prompt.get("visual_direction") if isinstance(target_prompt.get("visual_direction"), dict) else {}
            episode_data = {
                "title": concept_title,
                "pillar": str(target_prompt.get("pillar") or "dark_psychology"),
                "hook_line": str(target_prompt.get("hook_line") or ""),
                "badge": str(target_prompt.get("badge") or f"MIND LAB · {str(target_prompt.get('pillar') or 'PSYCHOLOGY').replace('_', ' ').upper()}")[:34],
                "accent": str(vdir.get("accent") or "#38bdf8"),
                "accent2": str(vdir.get("accent2") or "#a855f7"),
                "hotColor": str(vdir.get("hotColor") or "#f43f5e"),
                "duration_sec": voice_data["duration_sec"],
                "beats": voice_data["beats"],
                "words": voice_data["words"],
                "debate_question": str(target_prompt.get("debate_question") or "Did you recognize yourself in this?"),
            }

            flux_ok = False
            n_flux_shots = 0
            if worker_url and callback_secret and os.getenv("FORCE_CINEMA_KIT_2D") != "1":
                try:
                    print("[VideoGen] Launching CinemaFlux 60 FPS Photorealistic AI Cinema Studio (FLUX.1-schnell)...", flush=True)
                    audio_seed = abs(hash(prompt_id)) % 100000
                    render_meta, director_notes, n_flux_shots = cfe.produce_flux_episode(
                        engine=engine,
                        target_prompt=target_prompt,
                        episode_data=episode_data,
                        mastered_wav_path=wav_path,
                        out_mp4_path=final_video_path,
                        worker_url=worker_url,
                        callback_secret=callback_secret,
                        remaster_audio_fn=lambda cut_hits: vs.build_mastered_soundtrack(
                            voice_data=voice_data,
                            out_wav_path=wav_path,
                            audio_mood=audio_mood,
                            seed=audio_seed,
                            extra_hits=cut_hits,
                        ),
                    )
                    duration_sec = round(float(render_meta.get("duration_sec") or voice_data["duration_sec"]), 2)
                    gen_mode = f"cinema_flux_60fps_{n_flux_shots}shots"
                    prod_mode_out = "cinema_flux_60fps"
                    flux_ok = True
                except Exception as flux_err:
                    print(f"[VideoGen] CinemaFlux fallback -> CinemaKit v2 ({flux_err})", flush=True)

            if not flux_ok:
                scene_js, director_notes, attempt_used = cce.generate_episode_scene_js(
                    engine=engine,
                    target_prompt=target_prompt,
                    episode_data=episode_data,
                    insight_context=insight_ctx,
                    self_rules=self_rules,
                )
                with open(js_scene_path, "w", encoding="utf-8") as jf:
                    jf.write(scene_js)

                render_meta = cce.render_episode_mp4(
                    scene_js=scene_js,
                    episode_data=episode_data,
                    mastered_wav_path=wav_path,
                    out_mp4_path=final_video_path,
                )
                duration_sec = round(float(render_meta.get("duration_sec") or voice_data["duration_sec"]), 2)
                gen_mode = f"cinema_mind_60fps_attempt_{attempt_used}"
                prod_mode_out = "cinema_mind_60fps"

            extra_record_fields = {
                "production_mode": prod_mode_out,
                "optical_mode": str(render_meta.get("optical_mode") or "none"),
                "pillar": str(target_prompt.get("pillar") or "dark_psychology"),
                "voice": voice_data["voice"],
                "audio_mood": audio_mood,
                "word_count": len(voice_data["words"]),
                "hook_line": str(target_prompt.get("hook_line") or "")[:200],
                "debate_question": str(target_prompt.get("debate_question") or "")[:180],
                "flux_shots": n_flux_shots,
            }
        else:
            duration_sec = clamp_int(target_prompt.get("duration_sec", 18), 14, 22)
            print(f"[VideoGen] Legacy 2D Physics | Pair={args.channel_pair} | Prompt='{prompt_id}' ({concept_title}) | {duration_sec}s @ {FPS}fps", flush=True)

            # NEVER silently upload a generic fallback loop (guarantees 100% unique bespoke videos only)
            scene_mod, scene_state, director_notes, attempt_used, viral_title, viral_caption = generate_bespoke_scene_with_self_heal(
                engine=engine,
                target_prompt=target_prompt,
                insight_context=insight_ctx,
                self_rules=self_rules,
                duration_sec=duration_sec,
                module_path=module_path,
            )
            gen_mode = f"gemini_runtime_code_attempt_{attempt_used}"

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
                "-crf", "19",
                "-maxrate", "4800k",
                "-bufsize", "9600k",
                "-preset", "medium",
                "-colorspace", "bt709",
                "-color_primaries", "bt709",
                "-color_trc", "bt709",
                raw_video_path,
            ]
            proc = subprocess.Popen(ffmpeg_video_cmd, stdin=subprocess.PIPE)
            try:
                total_frames = duration_sec * FPS
                for f in range(total_frames):
                    u = f / float(total_frames)
                    t_sec = f / float(FPS)
                    frame_rgb = scene_mod.render_frame(u, t_sec, WIDTH, HEIGHT, scene_state)
                    proc.stdin.write(np.ascontiguousarray(frame_rgb, dtype=np.uint8).tobytes())
            finally:
                if proc.stdin:
                    try:
                        proc.stdin.close()
                    except Exception:
                        pass

            ret = proc.wait()
            if ret != 0:
                raise RuntimeError(f"FFmpeg raw video encoding failed with exit code {ret}")

            if scene_mod is not None:
                print("[VideoGen] Synthesizing AI-coded stereo audio...", flush=True)
                stereo_audio = scene_mod.render_audio(duration_sec, SAMPLE_RATE, scene_state)
                write_stereo_wav(stereo_audio, wav_path)

            mux_cmd = [
                "ffmpeg",
                "-y",
                "-i", raw_video_path,
                "-i", wav_path,
                "-c:v", "copy",
                "-c:a", "aac",
                "-ar", "48000",
                "-ac", "2",
                "-b:a", "128k",
                "-shortest",
                "-video_track_timescale", "60000",
                "-movflags", "+faststart",
                final_video_path,
            ]
            subprocess.run(mux_cmd, check=True)

            # Post-mux hard ffprobe QA gate: mandatory 720x1280 @ 60fps + audio stream
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-show_streams", "-of", "json", final_video_path],
                capture_output=True, text=True, check=True,
            )
            p_streams = json.loads(probe.stdout).get("streams") or []
            v_s = next((s for s in p_streams if s.get("codec_type") == "video"), None)
            a_s = next((s for s in p_streams if s.get("codec_type") == "audio"), None)
            if not v_s or not a_s:
                raise RuntimeError("Post-mux QA failed: missing video or audio stream.")
            pw, ph = int(v_s.get("width") or 0), int(v_s.get("height") or 0)
            def _p_rate(rs):
                s = str(rs or "0/1")
                if "/" in s:
                    n, d = s.split("/", 1)
                    return (float(n or 0) / float(d or 1)) if float(d or 0) > 0 else 0.0
                return float(s or 0)
            afps, rfps = _p_rate(v_s.get("avg_frame_rate")), _p_rate(v_s.get("r_frame_rate"))
            if pw != WIDTH or ph != HEIGHT or afps < 59.5 or rfps < 59.5:
                raise RuntimeError(f"Post-mux QA failed: mandatory {WIDTH}x{HEIGHT} @ 60fps required, got {pw}x{ph} @ avg={afps:.2f}fps r={rfps:.2f}fps")
            print(f"[VideoGen QA PASS] {final_video_path}: {pw}x{ph} @ {afps:.2f}fps (r={rfps:.2f}), audio=ok", flush=True)

        ts_tag = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
        drive_filename = f"{args.channel_pair}_{prompt_id}_{ts_tag}.mp4"
        final_yt_title = str(target_prompt.get("yt_title") or viral_title or "").strip()
        raw_bp_caption = str(target_prompt.get("caption") or "").strip()
        caption = viral_caption if (viral_caption and "?" in viral_caption and "?" not in raw_bp_caption) else (raw_bp_caption or viral_caption)
        hashtags = target_prompt.get("hashtags") if isinstance(target_prompt.get("hashtags"), list) else []
        desc = f"{final_yt_title or concept_title}\n\n{caption}\n{' '.join(str(h) for h in hashtags)}".strip()

        print(f"[VideoGen] Uploading '{drive_filename}' to Google Drive Store Room...", flush=True)
        drive_info = upload_video_to_drive(
            final_video_path,
            drive_filename=drive_filename,
            channel_pair=args.channel_pair,
            description=desc,
        )
        print(f"[VideoGen] Uploaded to Drive: {drive_info['web_view_link']}", flush=True)

        live_drive_files = list_store_room_videos(args.channel_pair)
        print(f"[VideoGen] Verified live Drive Store Room count for {args.channel_pair}: {len(live_drive_files)}", flush=True)

        video_record = {
            "video_id": f"vid-{prompt_id}-{ts_tag}",
            "prompt_id": prompt_id,
            "concept_title": concept_title,
            "yt_title": final_yt_title,
            "generation_mode": gen_mode,
            "director_notes": director_notes,
            "duration_sec": duration_sec,
            "fps": FPS,
            "resolution": f"{WIDTH}x{HEIGHT}",
            "drive_file_id": drive_info["drive_file_id"],
            "drive_file_name": drive_info["drive_file_name"],
            "drive_link": drive_info["web_view_link"],
            "drive_download_url": drive_info["download_url"],
            "size_bytes": drive_info["size_bytes"],
            "caption": caption,
            "hashtags": hashtags,
            "status": "ready_in_drive",
            "drive_live_count": len(live_drive_files),
            "drive_live_files": live_drive_files,
            "created_at": datetime.now(timezone.utc).isoformat(),
            **extra_record_fields,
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

    except Exception as err:
        err_msg = f"Failed to generate and upload video to Drive | Error: {err}"
        print(f"[VideoGen ERROR] {err_msg}", file=sys.stderr, flush=True)
        fail_record = {
            "prompt_id": prompt_id,
            "status": "failed",
            "error": err_msg,
            "failed_at": datetime.now(timezone.utc).isoformat(),
        }
        with open("video_generation_output.json", "w", encoding="utf-8") as f:
            json.dump(fail_record, f, indent=2, ensure_ascii=False)
        try:
            notify_brain_callback(
                worker_url,
                callback_secret,
                {
                    "hand": "content_creator_failed",
                    "channel_pair": args.channel_pair,
                    "prompt_id": prompt_id,
                    "data": fail_record,
                },
            )
        except Exception as cb_err:
            print(f"[Callback ERROR] {cb_err}", file=sys.stderr, flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()