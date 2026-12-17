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
import re
import ast
import sys
import math
import json
import time
import wave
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
FPS = 30
SAMPLE_RATE = 44100


def clamp_int(x, lo, hi):
    try:
        v = int(round(float(x)))
    except Exception:
        v = lo
    return max(int(lo), min(int(hi), v))


def load_font(size):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, clamp_int(size, 12, 96))
            except Exception:
                pass
    return ImageFont.load_default()


def apply_hook_overlays_to_array(rgb_arr, hook_text, bottom_tag, is_dark=True):
    """Applies crisp, anti-aliased hook pill & subtle bottom tag onto any (H, W, 3) uint8 frame."""
    hook = re.sub(r"\s+", " ", str(hook_text or "")).strip().upper()[:32]
    tag = re.sub(r"\s+", " ", str(bottom_tag or "")).strip()[:30]
    if not hook and not tag:
        return rgb_arr

    img = Image.fromarray(rgb_arr, mode="RGB")
    draw = ImageDraw.Draw(img, "RGBA")
    fg = (255, 255, 255, 250) if is_dark else (22, 20, 34, 250)
    pill_bg = (8, 10, 18, 145) if is_dark else (255, 255, 255, 185)
    border_col = (255, 255, 255, 45) if is_dark else (22, 20, 34, 35)
    sub_fg = (220, 230, 245, 215) if is_dark else (52, 48, 72, 220)

    if hook:
        font_top = load_font(40)
        bbox = draw.textbbox((0, 0), hook, font=font_top)
        tw = max(1, bbox[2] - bbox[0])
        th = max(1, bbox[3] - bbox[1])
        x = max(20, (WIDTH - tw) // 2)
        y = 148
        draw.rounded_rectangle(
            [x - 24, y - 11, x + tw + 24, y + th + 15],
            radius=18,
            fill=pill_bg,
            outline=border_col,
            width=2,
        )
        draw.text((x, y), hook, font=font_top, fill=fg)

    if tag:
        font_bot = load_font(24)
        bbox = draw.textbbox((0, 0), tag, font=font_bot)
        tw = max(1, bbox[2] - bbox[0])
        th = max(1, bbox[3] - bbox[1])
        x = max(20, (WIDTH - tw) // 2)
        y = 1095
        draw.rounded_rectangle(
            [x - 18, y - 8, x + tw + 18, y + th + 10],
            radius=14,
            fill=pill_bg,
            outline=border_col,
            width=1,
        )
        draw.text((x, y), tag, font=font_bot, fill=sub_fg)

    return np.asarray(img, dtype=np.uint8)


# ==============================================================================
# RUNTIME CODE SAFETY AUDIT, PREFLIGHT VERIFICATION & SELF-HEALING GENERATOR
# ==============================================================================
FORBIDDEN_CALLS = {"system", "popen", "exec", "eval", "compile", "__import__", "rmtree", "remove", "unlink"}
FORBIDDEN_IMPORTS = {"subprocess", "shutil", "socket", "urllib", "requests", "http", "ftplib", "ctypes"}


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


def load_and_verify_scene_module(code_str, module_path, duration_sec):
    audit_generated_code(code_str)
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

    # Preflight 2: test frames at u=0.0, u=0.25, u=0.5, u=0.75, u=0.999 (motion + loop QA)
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
        if float(np.std(arr)) < 5.0:
            raise ValueError(f"`render_frame` at {label} is too flat/blank (std={np.std(arr):.2f}; need rich contrast)")

    motion_delta = max(
        float(np.mean(np.abs(f_q1.astype(np.float32) - f0.astype(np.float32)))),
        float(np.mean(np.abs(f_mid.astype(np.float32) - f0.astype(np.float32)))),
        float(np.mean(np.abs(f_q3.astype(np.float32) - f_mid.astype(np.float32)))),
    )
    if motion_delta < 1.5:
        raise ValueError(f"Rendered scene is nearly static across frames (max delta={motion_delta:.2f} < 1.5)")

    if dt_three_frames > 1.8:
        raise TimeoutError(
            f"Three test frames took {dt_three_frames:.2f}s (>1.8s budget); vectorize NumPy/PIL operations instead of Python pixel loops."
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


def generate_bespoke_scene_with_self_heal(engine, target_prompt, insight_context, duration_sec, module_path):
    """Asks Gemini to write bespoke Python visual + stereo DSP audio code, then tests and auto-repairs up to 3x."""
    base_prompt = f"""
You are a Principal Creative Technologist, 3D/2D Shader & Physics Simulation Engineer, and Procedural Sound Designer.
Write a complete, self-contained, ultra-satisfying Python module that renders a 720x1280 (9:16 vertical), {FPS} FPS, {duration_sec}-second seamless loop video AND synchronized stereo audio for this exact creative blueprint:

CREATIVE BLUEPRINT:
{json.dumps(target_prompt, ensure_ascii=False, indent=2)}

CHANNEL INSIGHTS & WINNING PATTERNS TO HONOR:
{json.dumps(insight_context, ensure_ascii=False)[:1800]}

STRICT TECHNICAL CONTRACT (YOUR CODE WILL BE EXECUTED DIRECTLY):
1. Allowed imports ONLY: `math`, `random`, `numpy as np`, `scipy` (e.g. `scipy.ndimage`, `scipy.signal`), `PIL.Image`, `PIL.ImageDraw`, `PIL.ImageFilter`.
2. Python 3.11 + NumPy 2.x + Pillow 10+ compatibility rules:
   - NEVER use removed aliases `np.int`, `np.float`, `np.bool`, or `Image.ANTIALIAS` (use `int`, `float`, `bool`, `Image.Resampling.LANCZOS`).
   - Always ensure `x1 >= x0` and `y1 >= y0` in `draw.ellipse([x0, y0, x1, y1])` and `draw.rectangle(...)`.
3. You MUST define these exact three top-level functions:
   - `def init_state(width: int, height: int, fps: int, duration_sec: int) -> dict:`
     Precompute coordinate grids, smooth background gradient, color palettes, physics/geometry trajectories across `total_frames = fps * duration_sec`, and record exact `(t_sec, freq_hz, pan_minus1_to_1, velocity_0_to_1, timbre_tag)` sound trigger events into `state["audio_events"]`.
   - `def render_frame(u: float, t_sec: float, width: int, height: int, state: dict) -> np.ndarray:`
     `u` is normalized loop phase in `[0.0, 1.0)`. Must return a `np.ndarray` of shape `(height, width, 3)` and `dtype=np.uint8`.
     CRITICAL PERFORMANCE RULE: Must render in **under 35 milliseconds per frame** on CPU! Use vectorized NumPy arrays + `PIL.ImageDraw` primitives + `scipy.ndimage.gaussian_filter` (on downscaled glow layers if needed) — NEVER write nested Python `for y in range(1280): for x in range(720):` loops!
   - `def render_audio(duration_sec: float, sample_rate: int, state: dict) -> np.ndarray:`
     Synthesize rich, warm, tactile stereo sound (harmonic marimba/chime overtones, glass/wood ASMR clicks, sub-bass swells, stereo ping-pong delay, anti-click envelopes) triggered directly by `state["audio_events"]`. Return `np.ndarray` of shape `(int(duration_sec * sample_rate), 2)` in `float32` normalized to `[-0.88, 0.88]`.
4. VISUAL CRAFT & SEAMLESS LOOP MANDATE:
   - Every periodic motion MUST use integer multiples of `2 * math.pi * u` so frame at `u=1.0` matches `u=0.0` identically with zero jump cut.
   - Do NOT draw text overlays in `render_frame` (the pipeline overlays the crisp hook typography cleanly afterward). Keep the center 65% of the 720x1280 frame visually captivating with depth, specular highlights, glow halos, trails, and satisfying geometric/physical precision.

Return ONLY valid JSON with keys:
{{
  "director_notes": "2-sentence summary of the custom physics & audio architecture you coded",
  "python_code": "Complete runnable Python module source code as a single string"
}}
"""

    last_error = ""
    last_code = ""

    for attempt in range(1, 5):
        if attempt == 1:
            prompt_to_send = base_prompt
        else:
            prompt_to_send = f"""
Your previous Python scene module failed automated preflight verification with this exact error:

ERROR TRACEBACK:
{last_error}

[BEGIN_PREVIOUS_CODE]
{last_code[:12000]}
[END_PREVIOUS_CODE]

Fix the exact bug while keeping the visual richness, vectorized speed (<35ms/frame), real kinetic motion across frames, seamless 2*pi*u loop closure, and rich non-silent synchronized stereo audio.
Return ONLY valid JSON: {{"director_notes": "...", "python_code": "..."}}
"""
        print(f"[VideoGen] Asking Gemini to generate custom scene code (attempt {attempt}/4)...", flush=True)
        resp = engine.generate_json(prompt_to_send, use_search=False, temperature=0.65 if attempt <= 2 else 0.45, timeout=160)
        code_str = _strip_code_fences(resp.get("python_code") or "")
        notes = str(resp.get("director_notes") or "").strip()
        if notes:
            print(f"[VideoGen] Director plan: {notes}", flush=True)

        if not code_str:
            last_error = "Gemini returned empty `python_code`."
            continue

        last_code = code_str
        try:
            mod, state = load_and_verify_scene_module(code_str, module_path, duration_sec)
            print(f"[VideoGen] Custom AI-generated scene verified on attempt {attempt}!", flush=True)
            return mod, state, notes, attempt
        except Exception as verify_err:
            tb = traceback.format_exc()
            last_error = f"{verify_err}\n{tb[-1200:]}"
            print(f"[VideoGen] Preflight check failed on attempt {attempt}: {verify_err}", flush=True)

    raise RuntimeError(f"Custom scene code failed verification after 4 attempts: {last_error[:400]}")


# ==============================================================================
# BUILT-IN EMERGENCY FALLBACK ENGINE (ONLY IF GEMINI API IS 100% DOWN)
# ==============================================================================
def render_fallback_scene(duration_sec, ffmpeg_stdin, wav_path):
    """High-craft vectorized fallback loop if all Gemini API keys are rate-limited."""
    total_frames = duration_sec * FPS
    yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
    y_norm = (yy / float(HEIGHT))[:, :, None]
    bg = (
        np.array([10, 12, 24], dtype=np.float32)[None, None, :] * (1.0 - y_norm)
        + np.array([22, 14, 38], dtype=np.float32)[None, None, :] * y_norm
    ).astype(np.uint8)

    scale = [523.25, 587.33, 659.25, 783.99, 880.00, 1046.50, 1174.66, 1318.51]
    palette = [(56, 189, 248), (168, 85, 247), (244, 63, 94), (52, 211, 153), (251, 191, 36)]
    cx, cy = WIDTH * 0.5, HEIGHT * 0.49
    events = []

    for f in range(total_frames):
        u = f / float(total_frames)
        two_pi_u = 2.0 * math.pi * u
        img = Image.fromarray(bg.copy(), mode="RGB")
        draw = ImageDraw.Draw(img, "RGBA")

        for ring in range(8):
            r = 58.0 + ring * 38.0
            col = palette[ring % len(palette)]
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(col[0], col[1], col[2], 70), width=2)
            turns = 1 + (ring % 4)
            direction = 1.0 if ring % 2 == 0 else -1.0
            ang = direction * turns * two_pi_u
            prev_ang = direction * turns * (2.0 * math.pi * ((f - 1) % total_frames) / float(total_frames))
            if math.cos(prev_ang) < 0.0 <= math.cos(ang):
                events.append((f / float(FPS), scale[ring % len(scale)], math.sin(ang), 0.75))
            px = cx + r * math.cos(ang)
            py = cy + r * math.sin(ang)
            draw.ellipse([px - 22, py - 22, px + 22, py + 22], fill=(col[0], col[1], col[2], 55))
            draw.ellipse([px - 12, py - 12, px + 12, py + 12], fill=(col[0], col[1], col[2], 245))
            draw.ellipse([px - 5, py - 5, px - 1, py - 1], fill=(255, 255, 255, 220))

        ffmpeg_stdin.write(np.ascontiguousarray(np.asarray(img, dtype=np.uint8)).tobytes())

    total_samples = duration_sec * SAMPLE_RATE
    left = np.zeros(total_samples, dtype=np.float32)
    right = np.zeros(total_samples, dtype=np.float32)
    for t_sec, freq, pan, vel in events:
        s0 = int(t_sec * SAMPLE_RATE)
        n = min(int(0.5 * SAMPLE_RATE), total_samples - s0)
        if n <= 8:
            continue
        t = np.arange(n, dtype=np.float32) / float(SAMPLE_RATE)
        env = np.exp(-t * 8.0) * (1.0 - np.exp(-t * 600.0))
        sig = (np.sin(2.0 * np.pi * freq * t) + 0.35 * np.sin(4.0 * np.pi * freq * t) * np.exp(-t * 14.0)) * env * vel * 0.32
        left[s0 : s0 + n] += sig * math.sqrt(0.5 * (1.0 - pan))
        right[s0 : s0 + n] += sig * math.sqrt(0.5 * (1.0 + pan))
    write_stereo_wav(np.stack([left, right], axis=1), wav_path)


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

        prompt_id = re.sub(r"[^a-zA-Z0-9_-]", "-", str(target_prompt.get("prompt_id") or "loop")).strip("-") or "loop"
        concept_title = str(target_prompt.get("concept_title") or prompt_id)
        duration_sec = clamp_int(target_prompt.get("duration_sec", 16), 14, 20)
        hook_text = target_prompt.get("on_screen_hook") or concept_title
        bottom_tag = target_prompt.get("bottom_tag") or ""

        vis = target_prompt.get("visual_spec") if isinstance(target_prompt.get("visual_spec"), dict) else {}
        bg_hint = str(vis.get("background_style") or "").lower()
        is_dark = not any(w in bg_hint for w in ("pastel", "light", "white", "cream", "ivory"))

        insight_ctx = ((state.get("latest_insights") or {}).get(args.channel_pair) or {}).get("strategic_analysis") or {}

        print(f"[VideoGen] Pair={args.channel_pair} | Prompt='{prompt_id}' ({concept_title}) | {duration_sec}s", flush=True)

        raw_video_path = "raw_loop.mp4"
        wav_path = "loop_audio.wav"
        final_video_path = f"{prompt_id}.mp4"
        module_path = f"/tmp/gen_scene_{prompt_id}.py"

        engine = GeminiEngine()
        # NEVER silently upload a generic fallback loop (guarantees 100% unique bespoke videos only)
        scene_mod, scene_state, director_notes, attempt_used = generate_bespoke_scene_with_self_heal(
            engine=engine,
            target_prompt=target_prompt,
            insight_context=insight_ctx,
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
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-crf", "18",
            "-preset", "medium",
            raw_video_path,
        ]
        proc = subprocess.Popen(ffmpeg_video_cmd, stdin=subprocess.PIPE)
        try:
            if scene_mod is not None:
                total_frames = duration_sec * FPS
                for f in range(total_frames):
                    u = f / float(total_frames)
                    t_sec = f / float(FPS)
                    frame_rgb = scene_mod.render_frame(u, t_sec, WIDTH, HEIGHT, scene_state)
                    frame_rgb = apply_hook_overlays_to_array(frame_rgb, hook_text, bottom_tag, is_dark=is_dark)
                    proc.stdin.write(np.ascontiguousarray(frame_rgb, dtype=np.uint8).tobytes())
            else:
                render_fallback_scene(duration_sec, proc.stdin, wav_path)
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
            "-b:a", "192k",
            "-shortest",
            "-movflags", "+faststart",
            final_video_path,
        ]
        subprocess.run(mux_cmd, check=True)

        ts_tag = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
        drive_filename = f"{args.channel_pair}_{prompt_id}_{ts_tag}.mp4"
        caption = str(target_prompt.get("caption") or "")
        hashtags = target_prompt.get("hashtags") if isinstance(target_prompt.get("hashtags"), list) else []
        desc = f"{concept_title}\n\n{caption}\n{' '.join(str(h) for h in hashtags)}".strip()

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
            "generation_mode": gen_mode,
            "director_notes": director_notes,
            "duration_sec": duration_sec,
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