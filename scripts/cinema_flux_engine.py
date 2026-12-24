#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pravaah Pair 1 Studio Engine v3: CinemaFlux 60 FPS Photorealistic AI Cinema Studio
--------------------------------------------------------------------------------
Replaces flat 2D vector slides with jaw-dropping, rapid-cut photorealistic AI
cinema artwork (6-8 bespoke FLUX.1-schnell vertical scenes per Short via free
Cloudflare Workers AI — 10,000 free Neurons/day, $0.00 cost) composited at
true 720x1280 @ 60.00 FPS with:
  - Dynamic 60 FPS Ken Burns dolly-zoom, pan, impact-punch & handheld cinema drift
  - Whip-flash, smooth dissolve & subtle RGB glitch beat transitions (~2.2-3.2s cuts)
  - 60 FPS foreground bokeh/ember depth particles, cinema vignette & dark bottom scrim
  - Instant Frame-0 (t=0.0s) full-brightness scroll-stop visual + bold hook banner
  - Ultra-crisp Hormozi/MrBeast/Dan-Koe word-synced kinetic captions with spring pop
  - Authentic Interactive Optical Mind Test modes (real stationary Troxler fading
    and mathematical chroma-inverted Negative-to-Color Afterimage hallucinations!)
"""
from __future__ import annotations

import base64
import io
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from typing import Any

import numpy as np
import requests
from PIL import Image, ImageEnhance, ImageOps

WIDTH = 720
HEIGHT = 1280
FPS = 60


def _find_chrome_executable() -> str | None:
    for cand in (
        os.getenv("CHROME_PATH"),
        shutil.which("google-chrome"),
        shutil.which("google-chrome-stable"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
    ):
        if cand and os.path.isfile(cand):
            return cand
    return None


def _fit_vertical_cover(img: Image.Image, target_w: int = WIDTH, target_h: int = HEIGHT) -> Image.Image:
    """Center-crops & upscales any image cleanly to fill 9:16 vertical with zero distortion."""
    img = img.convert("RGB")
    sw, sh = img.size
    if sw <= 0 or sh <= 0:
        raise ValueError("Empty image dimensions")
    target_ratio = target_w / float(target_h)
    src_ratio = sw / float(sh)
    if src_ratio > target_ratio:
        new_w = max(1, int(round(sh * target_ratio)))
        left = max(0, (sw - new_w) // 2)
        img = img.crop((left, 0, left + new_w, sh))
    else:
        new_h = max(1, int(round(sw / target_ratio)))
        top = max(0, (sh - new_h) // 2)
        img = img.crop((0, top, sw, top + new_h))
    # Render slightly oversized (864x1536) so 1.18x Ken Burns zoom stays razor sharp!
    hi_w = int(round(target_w * 1.2))
    hi_h = int(round(target_h * 1.2))
    img = img.resize((hi_w, hi_h), Image.Resampling.LANCZOS)
    img = ImageEnhance.Contrast(img).enhance(1.08)
    img = ImageEnhance.Color(img).enhance(1.10)
    return img


def _img_to_data_uri(img: Image.Image, quality: int = 90) -> str:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _make_afterimage_pair(img: Image.Image) -> tuple[str, str]:
    """Generates exact chroma-inverted negative stimulus + pure monochrome reveal target for real color-afterimage illusions."""
    neg = ImageOps.invert(img)
    neg = ImageEnhance.Color(neg).enhance(1.45)
    neg = ImageEnhance.Contrast(neg).enhance(1.12)
    bw = ImageOps.grayscale(img).convert("RGB")
    bw = ImageEnhance.Contrast(bw).enhance(1.06)
    return _img_to_data_uri(neg, 90), _img_to_data_uri(bw, 90)


def request_flux_image(
    worker_url: str,
    callback_secret: str,
    prompt: str,
    steps: int = 4,
    timeout: int = 55,
) -> Image.Image:
    """Calls Worker's authenticated POST /ai-image (Cloudflare Workers AI free FLUX.1-schnell)."""
    if not worker_url:
        raise RuntimeError("Missing PRAVAAH_WORKER_URL for Workers AI /ai-image")
    headers = {"Content-Type": "application/json"}
    if callback_secret:
        headers["X-Pravaah-Secret"] = callback_secret
        headers["Authorization"] = f"Bearer {callback_secret}"
    endpoint = worker_url.rstrip("/") + "/ai-image"
    last_err = None
    for attempt in range(2):
        try:
            r = requests.post(endpoint, headers=headers, json={"prompt": prompt, "steps": steps}, timeout=timeout)
            if r.status_code != 200:
                last_err = f"HTTP {r.status_code}: {r.text[:180]}"
                if attempt == 0 and r.status_code >= 500:
                    time.sleep(2.0)
                    continue
                raise RuntimeError(last_err)
            payload = r.json()
            b64 = str(payload.get("image_b64") or "").strip()
            if not b64:
                raise RuntimeError(f"Empty image_b64: {str(payload)[:160]}")
            raw = base64.b64decode(b64)
            im = Image.open(io.BytesIO(raw)).convert("RGB")
            arr = np.asarray(im, dtype=np.float32)
            if im.width < 256 or im.height < 256 or float(arr.std()) < 14.0:
                raise RuntimeError(f"Low-quality/flat AI image ({im.width}x{im.height}, std={arr.std():.1f})")
            return _fit_vertical_cover(im)
        except Exception as exc:
            last_err = str(exc)
            if attempt == 0:
                time.sleep(1.8)
    raise RuntimeError(f"Workers AI image gen failed: {last_err}")


def plan_flux_storyboard(
    engine: Any,
    target_prompt: dict[str, Any],
    episode_data: dict[str, Any],
) -> dict[str, Any]:
    """Asks Gemini (strict 4-model policy) to design a rapid-cut 6-10 shot photorealistic cinema storyboard + optional authentic perceptual mode."""
    dur = float(episode_data["duration_sec"])
    beats = episode_data.get("beats") or []
    pillar = str(target_prompt.get("pillar") or "dark_psychology").lower()
    title = str(episode_data.get("title") or "")
    hook_line = str(target_prompt.get("hook_line") or (beats[0].get("spoken") if beats else "") or "")
    full_script_blob = " ".join([title, hook_line] + [str(b.get("spoken") or "") for b in beats]).lower()
    target_shots = max(5, min(10, int(round(dur / 3.1))))

    prompt = f"""You are an Elite 10M-View Viral Short-Form Film Director & Cinematographer (A24 Noir x Fincher x Kurzgesagt Editorial).
Turn this narrated vertical YouTube Short / Instagram Reel into a **JAW-DROPPING, RAPID-CUT {target_shots}-SHOT PHOTOREALISTIC AI CINEMA STORYBOARD** (one fresh breathtaking image every ~{dur/target_shots:.1f}s!).

EPISODE:
- Title: {title}
- Pillar: {pillar}
- Hook Line: {hook_line}
- Duration: {dur:.2f}s (60 FPS, 9:16 vertical)
- Debate Question: {episode_data.get("debate_question", "")}
- EXACT VOICE-ALIGNED BEATS:
{json.dumps([{"id": b["id"], "start_sec": b["start_sec"], "end_sec": b["end_sec"], "spoken": b["spoken"], "visual_cue": b.get("visual_cue", "")} for b in beats], indent=2, ensure_ascii=False)}

STRICT CINEMA ART-DIRECTION RULES (WHAT MAKES PEOPLE STOP SCROLLING IN 0.2 SECONDS!):
1. **STRICTLY ZERO TEXT / ZERO LETTERS / ZERO LOGOS / ZERO CRYPTO SYMBOLS IN IMAGE PROMPTS**: Never ask FLUX to draw text, words, UI screenshots, numbers, cryptocurrency/Bitcoin coins, currency symbols, brand logos, or watermarks — use timeless realistic human subjects, expressive eyes, dramatic silhouettes, moody rooms, hands, glass, rain, and shadows! Our crisp 60 FPS compositor renders all typography & captions cleanly on top!
2. **CONCRETE, VISCERAL, PHOTOREALISTIC CINEMATOGRAPHY**: Every `flux_prompt` MUST describe a single vivid, dramatic, ultra-detailed film still (8k cinema lens, dramatic chiaroscuro / rim lighting, shallow depth of field, moody dark obsidian background with electric cyan/amber/crimson practical lights, vertical 9:16 composition, subject centered in upper-middle frame leaving darker breathing room near bottom for subtitles!).
3. **COHESIVE VISUAL WORLD + RAPID ESCALATION**: Keep ONE consistent cinematic color grade & atmosphere across all {target_shots} shots while visually escalating every 2-3.5 seconds so there is NEVER a boring static moment!
4. **FRAME-0 HOOK BANNER**: Write a punchy 2-4 word uppercase `hook_banner` (e.g. "STARE AT THE DOT", "DON'T BLINK", "SAY THE COLOR", "WHAT HAPPENED NEXT?") displayed over Shot 1 for the first 2.0s so Frame 0 stops thumbs immediately.
5. **AUTHENTIC INTERACTIVE PERCEPTUAL MODE (`optical_mode`)** — pick the exact mode ONLY when the spoken script literally conducts that real live test on the viewer (NEVER fake illusions!):
   - `"none"`: Standard Photorealistic FLUX Cinema (dark psychology, true curiosity stories, neuroscience, social dynamics, game theory).
   - `"troxler"`: Viewer stares at center dot while steady feathered peripheral pastel orbs vanish via genuine Troxler's Fading.
   - `"afterimage"`: Viewer stares at a mathematically chroma-inverted negative portrait, then sees hallucinated full color on a pure B&W photo.
   - `"spiral_mae"`: Viewer stares at a 60 FPS rotating hypnotic spiral for ~12s, then snaps to a 100% STILL FLUX photo that visibly warps/breathes (Motion Aftereffect / Waterfall Illusion!).
   - `"motion_induced_blindness"`: Viewer stares at a center green dot while 3 stationary bright yellow dots vanish behind a rotating blue cross grid (genuine MIB!).
   - `"blind_spot"`: Viewer closes one eye, stares at a calibrated left `+` cross, and makes the right glowing orb physically vanish inside their optic disc!
   - `"stroop_reflex"`: Live 60 FPS rapid-fire color-word cognitive interference gauntlet ("SAY THE COLOR, NOT THE WORD!") synced to tick SFX so viewers stumble, replay & comment their score!
   - `"same_color_proof"`: Simultaneous Contrast / Checker-Shadow live proof — two 100% identical gray tiles look totally different on contrasting dark/bright halves until a live 60 FPS identical-gray bridge slides across proving they match!
   - `"peripheral_drift"`: Authentic Kitaoka Rotating Snakes asymmetric luminance rings (100% mathematically frozen frame!) that appear to swirl vividly until the viewer locks onto the center dot!

Return ONLY valid JSON:
{{
  "director_notes": "2 crisp sentences summarizing the visual world and pacing",
  "hook_banner": "2-4 WORD UPPERCASE HOOK",
  "optical_mode": "none|troxler|afterimage|spiral_mae|motion_induced_blindness|blind_spot|stroop_reflex|same_color_proof|peripheral_drift",
  "accent": "#38bdf8",
  "hot_color": "#f43f5e",
  "particle_tint": "#f59e0b",
  "shots": [
    {{
      "start_sec": 0.0,
      "end_sec": 3.0,
      "camera": "impact_punch|zoom_in|zoom_out|pan_left|pan_right",
      "transition": "flash|dissolve|whip_zoom|glitch",
      "flux_prompt": "Vertical 9:16 dramatic cinematic film still of ..., moody chiaroscuro rim lighting, shallow depth of field, photorealistic 8k, dark lower third, no text, no logos, no crypto symbols, no watermark"
    }}
  ]
}}"""

    plan = engine.generate_json(prompt, use_search=False, temperature=0.65, timeout=90)
    shots = plan.get("shots") if isinstance(plan, dict) else None
    if not isinstance(shots, list) or len(shots) < 3:
        raise RuntimeError("Gemini storyboard returned fewer than 3 valid shots")

    # Normalize shot timestamps strictly contiguous across [0.0, dur]
    cleaned: list[dict[str, Any]] = []
    n = min(10, len(shots))
    for i in range(n):
        s = shots[i] if isinstance(shots[i], dict) else {}
        fp = re.sub(r"\s+", " ", str(s.get("flux_prompt") or "")).strip()
        if not fp:
            continue
        if "no text" not in fp.lower():
            fp += ", vertical 9:16 portrait cinema composition, moody chiaroscuro lighting, photorealistic, ultra detailed, dark lower third, no text, no letters, no logos, no crypto symbols, no watermark"
        elif "no logos" not in fp.lower():
            fp += ", no logos, no crypto symbols, no watermark"
        cam = str(s.get("camera") or "").lower()
        if cam not in ("impact_punch", "zoom_in", "zoom_out", "pan_left", "pan_right"):
            cam = ("impact_punch", "zoom_in", "pan_right", "zoom_out", "pan_left")[i % 5]
        trans = str(s.get("transition") or "").lower()
        if trans not in ("flash", "dissolve", "whip_zoom", "glitch"):
            trans = "flash" if i in (1, n - 1) else "dissolve"
        try:
            st = float(s.get("start_sec", (i / float(n)) * dur))
            en = float(s.get("end_sec", ((i + 1) / float(n)) * dur))
        except Exception:
            st, en = (i / float(n)) * dur, ((i + 1) / float(n)) * dur
        cleaned.append({"start_sec": st, "end_sec": en, "camera": cam, "transition": trans, "flux_prompt": fp[:900]})

    if len(cleaned) < 3:
        raise RuntimeError("Fewer than 3 non-empty flux_prompts in storyboard")

    # Enforce monotonic contiguous coverage [0.0, dur]
    m = len(cleaned)
    for i in range(m):
        cleaned[i]["start_sec"] = 0.0 if i == 0 else cleaned[i - 1]["end_sec"]
        if i == m - 1:
            cleaned[i]["end_sec"] = round(dur, 3)
        else:
            min_end = cleaned[i]["start_sec"] + max(1.2, (dur / float(m)) * 0.55)
            max_end = dur - (m - 1 - i) * 1.2
            target_end = cleaned[i]["end_sec"]
            if target_end < min_end or target_end > max_end:
                target_end = ((i + 1) / float(m)) * dur
            cleaned[i]["end_sec"] = round(max(min_end, min(max_end, target_end)), 3)

    valid_modes = (
        "none", "troxler", "afterimage", "spiral_mae", "motion_induced_blindness",
        "blind_spot", "stroop_reflex", "same_color_proof", "peripheral_drift",
    )
    opt_mode = str(plan.get("optical_mode") or "none").strip().lower()
    if opt_mode not in valid_modes:
        opt_mode = "none"
    if opt_mode == "none":
        if "troxler" in full_script_blob:
            opt_mode = "troxler"
        elif any(k in full_script_blob for k in ("motion aftereffect", "waterfall illusion", "spinning spiral", "rotating spiral")):
            opt_mode = "spiral_mae"
        elif "motion-induced blindness" in full_script_blob or "motion induced blindness" in full_script_blob:
            opt_mode = "motion_induced_blindness"
        elif any(k in full_script_blob for k in ("blind spot", "optic disc", "close your left eye")):
            opt_mode = "blind_spot"
        elif any(k in full_script_blob for k in ("stroop", "say the color, not the word", "color not the word")):
            opt_mode = "stroop_reflex"
        elif any(k in full_script_blob for k in ("same color", "checker shadow", "simultaneous contrast", "identical gray", "identical shade")):
            opt_mode = "same_color_proof"
        elif any(k in full_script_blob for k in ("rotating snakes", "peripheral drift", "not actually moving", "completely still image")):
            opt_mode = "peripheral_drift"
        elif any(k in full_script_blob for k in ("afterimage", "negative photo", "inverted photo")):
            opt_mode = "afterimage"

    hook_banner = re.sub(r"\s+", " ", str(plan.get("hook_banner") or "")).strip().upper()[:32]
    if not hook_banner:
        hook_banner = " ".join(title.upper().split()[:4])[:32]

    return {
        "director_notes": str(plan.get("director_notes") or "Photorealistic 60fps FLUX cinema choreography")[:380],
        "hook_banner": hook_banner,
        "optical_mode": opt_mode,
        "accent": str(plan.get("accent") or episode_data.get("accent") or "#38bdf8"),
        "hot_color": str(plan.get("hot_color") or episode_data.get("hotColor") or "#f43f5e"),
        "particle_tint": str(plan.get("particle_tint") or "#f59e0b"),
        "shots": cleaned,
    }


def _build_flux_stage_html(payload: dict[str, Any]) -> str:
    """Self-contained 60 FPS HTML5 Canvas Cinema Compositor driven by real FLUX AI art data URIs."""
    data_json = json.dumps(payload, ensure_ascii=False).replace("</script>", "<\\/script>")
    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><style>
html, body {{ margin: 0; padding: 0; width: {WIDTH}px; height: {HEIGHT}px; overflow: hidden; background: #04060c; }}
canvas {{ display: block; width: {WIDTH}px; height: {HEIGHT}px; }}
</style></head>
<body>
<canvas id="stage" width="{WIDTH}" height="{HEIGHT}"></canvas>
<script>
(function() {{
  const W = {WIDTH}, H = {HEIGHT};
  const canvas = document.getElementById("stage");
  const ctx = canvas.getContext("2d", {{ alpha: false }});
  const DATA = {data_json};

  const clamp01 = (v) => Math.max(0, Math.min(1, v));
  const easeOutCubic = (x) => 1 - Math.pow(1 - clamp01(x), 3);
  const easeInOutSine = (x) => -(Math.cos(Math.PI * clamp01(x)) - 1) / 2;

  function hexToRgba(hex, a) {{
    let h = String(hex || "#38bdf8").replace("#", "").trim();
    if (h.length === 3) h = h[0]+h[0]+h[1]+h[1]+h[2]+h[2];
    const n = parseInt(h, 16);
    if (Number.isNaN(n)) return `rgba(56,189,248,${{a}})`;
    return `rgba(${{(n>>16)&255}},${{(n>>8)&255}},${{n&255}},${{a}})`;
  }}

  function roundRect(x, y, w, h, r) {{
    const rr = Math.min(r, w * 0.5, h * 0.5);
    ctx.beginPath();
    ctx.moveTo(x + rr, y);
    ctx.arcTo(x + w, y, x + w, y + h, rr);
    ctx.arcTo(x + w, y + h, x, y + h, rr);
    ctx.arcTo(x, y + h, x, y, rr);
    ctx.arcTo(x, y, x + w, y, rr);
    ctx.closePath();
  }}

  // Preload all Flux artwork images
  const IMGS = [];
  window.__IMAGES_READY__ = Promise.all((DATA.images || []).map((uri, idx) => new Promise((resolve) => {{
    const im = new Image();
    im.onload = () => {{ IMGS[idx] = im; resolve(true); }};
    im.onerror = () => {{ IMGS[idx] = null; resolve(false); }};
    im.src = uri;
  }})));

  // Deterministic atmospheric bokeh / ember particles
  const PARTICLES = [];
  let seed = 13379;
  const rand = () => {{ seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646; }};
  for (let i = 0; i < 42; i++) {{
    PARTICLES.push({{
      x: rand() * W,
      y: rand() * H,
      r: 1.5 + rand() * 5.2,
      vx: (rand() - 0.5) * 18,
      vy: -(10 + rand() * 34),
      alpha: 0.12 + rand() * 0.34,
      phase: rand() * Math.PI * 2,
      hot: rand() > 0.65
    }});
  }}

  // Build clean 1-3 word karaoke chunks respecting sentence breaks, pauses, and long words
  function buildChunks(words) {{
    const chunks = [];
    let cur = [];
    for (let i = 0; i < (words || []).length; i++) {{
      const w = words[i];
      if (!w || !w.word) continue;
      const wLen = String(w.word).length;
      const curChars = cur.reduce((s, x) => s + String(x.word).length + 1, 0);
      const hasLongInCur = cur.some((x) => String(x.word).length >= 9);
      // Flush BEFORE pushing if adding this word would overcrowd the line
      if (cur.length > 0 && ((curChars + wLen > 17) || (wLen >= 10 && cur.length >= 1) || (hasLongInCur && cur.length >= 2))) {{
        chunks.push({{ start: cur[0].start, end: cur[cur.length - 1].end, words: cur }});
        cur = [];
      }}
      cur.push(w);
      const next = words[i + 1];
      const pauseGap = next ? (next.start - w.end) : 9.9;
      const chars = cur.reduce((s, x) => s + String(x.word).length + 1, 0);
      const maxWords = cur.some((x) => String(x.word).length >= 9) ? 2 : 3;
      if (cur.length >= maxWords || chars >= 15 || wLen >= 11 || w.break_after || pauseGap > 0.22 || i === words.length - 1) {{
        chunks.push({{ start: cur[0].start, end: cur[cur.length - 1].end, words: cur }});
        cur = [];
      }}
    }}
    return chunks;
  }}
  const CHUNKS = buildChunks(DATA.words || []);
  const EMPH_SET = new Set((DATA.emphasis_words || []).map((w) => String(w).toLowerCase().replace(/[^a-z0-9]/g, "")));

  function drawShotImage(im, camera, localU, localT, alpha, extraScale) {{
    if (!im) return;
    ctx.save();
    ctx.globalAlpha = clamp01(alpha);
    let scale = 1.06;
    let dx = 0, dy = 0, rot = 0;
    const u = easeInOutSine(localU);
    if (camera === "impact_punch") {{
      const punch = Math.exp(-localT * 6.5) * 0.14;
      scale = 1.07 + punch + u * 0.06;
      dx = Math.sin(localT * 42) * Math.exp(-localT * 10) * 6;
      dy = Math.cos(localT * 37) * Math.exp(-localT * 10) * 5;
    }} else if (camera === "zoom_in") {{
      scale = 1.04 + u * 0.14;
      dy = -u * 14;
    }} else if (camera === "zoom_out") {{
      scale = 1.18 - u * 0.13;
      dy = (1 - u) * 10;
    }} else if (camera === "pan_left") {{
      scale = 1.13 + u * 0.04;
      dx = 30 - u * 60;
    }} else if (camera === "pan_right") {{
      scale = 1.13 + u * 0.04;
      dx = -30 + u * 60;
    }}
    scale *= (extraScale || 1.0);
    // Subtle organic handheld cinema breathing
    dx += Math.sin(localT * 1.15) * 4.5;
    dy += Math.cos(localT * 0.92) * 4.5;
    rot = Math.sin(localT * 0.65) * 0.0055;

    ctx.translate(W * 0.5 + dx, H * 0.5 + dy);
    ctx.rotate(rot);
    const dw = W * scale;
    const dh = H * scale;
    ctx.drawImage(im, -dw * 0.5, -dh * 0.5, dw, dh);
    ctx.restore();
  }}

  function drawTroxlerOverlay(t, dur) {{
    // 100% AUTHENTIC Troxler's Fading: soft feathered peripheral orbs stay COMPLETELY STATIONARY at steady constant opacity!
    const cx = W * 0.5, cy = H * 0.45;
    ctx.save();
    ctx.fillStyle = "rgba(8, 12, 22, 0.86)";
    ctx.fillRect(0, 0, W, H);
    const blobs = [
      {{ a: 0, col: "#c084fc" }}, {{ a: Math.PI/3, col: "#f472b6" }},
      {{ a: 2*Math.PI/3, col: "#a855f7" }}, {{ a: Math.PI, col: "#e879f9" }},
      {{ a: 4*Math.PI/3, col: "#818cf8" }}, {{ a: 5*Math.PI/3, col: "#f472b6" }}
    ];
    const ringR = 205;
    for (const b of blobs) {{
      const bx = cx + Math.cos(b.a) * ringR;
      const by = cy + Math.sin(b.a) * ringR;
      const g = ctx.createRadialGradient(bx, by, 6, bx, by, 78);
      g.addColorStop(0, hexToRgba(b.col, 0.52));
      g.addColorStop(0.55, hexToRgba(b.col, 0.22));
      g.addColorStop(1, hexToRgba(b.col, 0.0));
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(bx, by, 78, 0, Math.PI * 2);
      ctx.fill();
    }}
    // Razor-sharp center cyan fixation dot + calm subtle countdown ring
    const prog = clamp01(t / Math.max(1, dur * 0.72));
    ctx.strokeStyle = "rgba(56,189,248,0.22)";
    ctx.lineWidth = 4;
    ctx.beginPath(); ctx.arc(cx, cy, 26, 0, Math.PI * 2); ctx.stroke();
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 4;
    ctx.beginPath(); ctx.arc(cx, cy, 26, -Math.PI/2, -Math.PI/2 + prog * Math.PI * 2); ctx.stroke();
    ctx.fillStyle = "#38bdf8";
    ctx.shadowColor = "#38bdf8";
    ctx.shadowBlur = 16;
    ctx.beginPath(); ctx.arc(cx, cy, 7.5, 0, Math.PI * 2); ctx.fill();
    ctx.shadowBlur = 0;
    ctx.fillStyle = "rgba(226,232,240,0.85)";
    ctx.font = "800 20px 'Noto Sans','DejaVu Sans',sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("STARE AT THE CYAN DOT • DON'T BLINK", cx, cy - 315);
    ctx.restore();
  }}

  function drawParticles(t) {{
    ctx.save();
    for (const p of PARTICLES) {{
      const px = ((p.x + p.vx * t) % (W + 40) + (W + 40)) % (W + 40) - 20;
      const py = ((p.y + p.vy * t) % (H + 40) + (H + 40)) % (H + 40) - 20;
      const tw = 0.55 + 0.45 * Math.sin(t * 2.6 + p.phase);
      const col = p.hot ? DATA.particle_tint : DATA.accent;
      const g = ctx.createRadialGradient(px, py, 0, px, py, p.r * 2.8);
      g.addColorStop(0, hexToRgba(col, p.alpha * tw));
      g.addColorStop(1, hexToRgba(col, 0));
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(px, py, p.r * 2.8, 0, Math.PI * 2);
      ctx.fill();
    }}
    ctx.restore();
  }}

  function drawScrimAndVignette() {{
    ctx.save();
    // Subtle edge vignette
    const vg = ctx.createRadialGradient(W * 0.5, H * 0.46, W * 0.25, W * 0.5, H * 0.5, H * 0.72);
    vg.addColorStop(0, "rgba(0,0,0,0)");
    vg.addColorStop(1, "rgba(2,4,10,0.68)");
    ctx.fillStyle = vg;
    ctx.fillRect(0, 0, W, H);

    // Top readability gradient
    const tg = ctx.createLinearGradient(0, 0, 0, 220);
    tg.addColorStop(0, "rgba(4,6,14,0.72)");
    tg.addColorStop(1, "rgba(4,6,14,0)");
    ctx.fillStyle = tg;
    ctx.fillRect(0, 0, W, 220);

    // Bottom subtitle contrast scrim
    const bg = ctx.createLinearGradient(0, H * 0.64, 0, H);
    bg.addColorStop(0, "rgba(4,6,14,0)");
    bg.addColorStop(0.55, "rgba(4,6,14,0.68)");
    bg.addColorStop(1, "rgba(4,6,14,0.92)");
    ctx.fillStyle = bg;
    ctx.fillRect(0, H * 0.64, W, H * 0.36);
    ctx.restore();
  }}

  function drawTopChrome(t, dur) {{
    ctx.save();
    // Thin neon top progress bar
    const prog = clamp01(t / Math.max(0.1, dur));
    ctx.fillStyle = "rgba(255,255,255,0.12)";
    ctx.fillRect(0, 0, W, 6);
    const pg = ctx.createLinearGradient(0, 0, W, 0);
    pg.addColorStop(0, DATA.accent);
    pg.addColorStop(1, DATA.hot_color);
    ctx.fillStyle = pg;
    ctx.fillRect(0, 0, W * prog, 6);

    // Crisp top pillar badge
    const badge = String(DATA.badge || "MIND LAB").toUpperCase();
    ctx.font = "800 18px 'Noto Sans','DejaVu Sans',sans-serif";
    const bw = ctx.measureText(badge).width + 38;
    const bx = (W - bw) * 0.5, by = 62;
    ctx.fillStyle = "rgba(8,12,24,0.72)";
    ctx.strokeStyle = hexToRgba(DATA.accent, 0.72);
    ctx.lineWidth = 2;
    roundRect(bx, by, bw, 38, 19);
    ctx.fill(); ctx.stroke();
    ctx.fillStyle = "#f8fafc";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(badge, W * 0.5, by + 19);

    // Frame-0 Instant Scroll-Stop Hook Pill (visible at FULL opacity t=0.0s .. 2.1s for IG cover & YT swipe test!)
    if (DATA.hook_banner && t <= 2.35) {{
      const fadeOut = t > 1.85 ? clamp01(1 - (t - 1.85) / 0.5) : 1.0;
      const pop = t < 0.02 ? 1.0 : (0.94 + 0.06 * easeOutCubic(Math.min(1, t / 0.22)));
      ctx.globalAlpha = fadeOut;
      const hb = String(DATA.hook_banner).toUpperCase();
      ctx.font = "900 42px 'Noto Sans','DejaVu Sans',sans-serif";
      const tw = ctx.measureText(hb).width;
      const scale = tw > 580 ? 580 / tw : 1.0;
      const pillW = Math.min(640, tw * scale + 52);
      const pillH = 68;
      ctx.save();
      ctx.translate(W * 0.5, 160);
      ctx.scale(pop, pop);
      ctx.fillStyle = "rgba(6, 10, 22, 0.82)";
      ctx.strokeStyle = hexToRgba(DATA.hot_color, 0.85);
      ctx.lineWidth = 2.5;
      roundRect(-pillW * 0.5, -pillH * 0.5, pillW, pillH, 18);
      ctx.fill(); ctx.stroke();
      // Vibrant neon bottom accent bar
      const ag = ctx.createLinearGradient(-pillW * 0.35, 0, pillW * 0.35, 0);
      ag.addColorStop(0, DATA.accent);
      ag.addColorStop(1, DATA.hot_color);
      ctx.fillStyle = ag;
      roundRect(-pillW * 0.28, pillH * 0.5 - 5, pillW * 0.56, 4, 2);
      ctx.fill();
      ctx.scale(scale, scale);
      ctx.lineWidth = 8;
      ctx.strokeStyle = "rgba(4,6,14,0.94)";
      ctx.lineJoin = "round";
      ctx.strokeText(hb, 0, -1);
      ctx.fillStyle = "#ffffff";
      ctx.shadowColor = hexToRgba(DATA.accent, 0.72);
      ctx.shadowBlur = 18;
      ctx.fillText(hb, 0, -1);
      ctx.restore();
    }}
    ctx.restore();
  }}

  function drawKineticCaptions(t) {{
    let active = null;
    for (let i = 0; i < CHUNKS.length; i++) {{
      const c = CHUNKS[i];
      const nextStart = (i + 1 < CHUNKS.length) ? CHUNKS[i + 1].start : (c.end + 0.5);
      const holdEnd = Math.min(c.end + 0.42, nextStart - 0.03);
      if (t >= c.start - 0.04 && t <= Math.max(c.end + 0.12, holdEnd)) {{
        active = c;
        break;
      }}
    }}
    // At exact Frame 0 (t=0.0s), show first chunk cleanly if narration begins <=0.25s
    if (!active && t < 0.2 && CHUNKS.length && CHUNKS[0].start < 0.25) {{
      active = CHUNKS[0];
    }}
    if (!active) return;

    ctx.save();
    const y = 935;
    const pop = Math.min(1, (t - active.start + 0.05) / 0.11);
    const chunkScale = 0.90 + 0.10 * easeOutCubic(pop);

    ctx.font = "900 54px 'Noto Sans','DejaVu Sans',sans-serif";
    ctx.textBaseline = "middle";
    const gap = 28;
    const metas = active.words.map((w) => {{
      const txt = String(w.word).toUpperCase();
      const norm = txt.toLowerCase().replace(/[^a-z0-9]/g, "");
      const isNow = t >= w.start - 0.03 && t <= w.end + 0.06;
      const isEmph = EMPH_SET.has(norm);
      const wScale = isNow ? 1.09 : 1.0;
      const baseW = ctx.measureText(txt).width;
      const slotW = baseW * wScale;
      return {{ txt, isNow, isEmph, wScale, baseW, slotW }};
    }});
    const totalW = metas.reduce((a, m) => a + m.slotW, 0) + gap * Math.max(0, metas.length - 1);
    const fit = totalW > 630 ? 630 / totalW : 1.0;

    ctx.translate(W * 0.5, y);
    ctx.scale(chunkScale * fit, chunkScale * fit);
    let x = -totalW * 0.5;
    ctx.textAlign = "left";

    for (let i = 0; i < metas.length; i++) {{
      const m = metas[i];
      ctx.save();
      ctx.translate(x + m.slotW * 0.5, 0);
      ctx.scale(m.wScale, m.wScale);
      ctx.lineJoin = "round";
      ctx.lineWidth = 13;
      ctx.strokeStyle = "rgba(3,5,12,0.95)";
      ctx.strokeText(m.txt, -m.baseW * 0.5, 0);

      if (m.isNow) {{
        ctx.fillStyle = m.isEmph ? DATA.hot_color : "#facc15";
        ctx.shadowColor = m.isEmph ? hexToRgba(DATA.hot_color, 0.85) : "rgba(250,204,21,0.75)";
        ctx.shadowBlur = 24;
      }} else if (m.isEmph) {{
        ctx.fillStyle = DATA.accent;
      }} else {{
        ctx.fillStyle = "#ffffff";
      }}
      ctx.fillText(m.txt, -m.baseW * 0.5, 0);
      ctx.restore();
      x += m.slotW + gap;
    }}
    ctx.restore();
  }}

  function drawFinaleDebateCard(t, dur) {{
    if (!DATA.debate_question || t < dur - 2.65) return;
    const fadeIn = easeOutCubic((t - (dur - 2.65)) / 0.35);
    const fadeOut = t > dur - 0.18 ? clamp01((dur - t) / 0.18) : 1.0;
    const a = fadeIn * fadeOut;
    if (a <= 0.01) return;
    ctx.save();
    ctx.globalAlpha = a;
    const cw = 620, ch = 98;
    const cx = (W - cw) * 0.5, cy = 762;
    ctx.fillStyle = "rgba(10, 15, 30, 0.86)";
    ctx.strokeStyle = hexToRgba(DATA.hot_color, 0.84);
    ctx.lineWidth = 2.5;
    roundRect(cx, cy, cw, ch, 20);
    ctx.fill(); ctx.stroke();

    ctx.fillStyle = "#f8fafc";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    const q = String(DATA.debate_question).trim();
    const maxW = cw - 44;
    let lines = [q];
    if (q.length > 36) {{
      const words = q.split(/\\s+/);
      const mid = Math.ceil(q.length * 0.52);
      let l1 = "", l2 = "";
      for (const wd of words) {{
        if (!l2 && (l1 + " " + wd).trim().length <= Math.max(24, mid)) l1 = (l1 + " " + wd).trim();
        else l2 = (l2 + " " + wd).trim();
      }}
      lines = l2 ? [l1, l2] : [l1];
    }}
    let fs = 24;
    while (fs > 16) {{
      ctx.font = `800 ${{fs}}px 'Noto Sans','DejaVu Sans',sans-serif`;
      const widest = Math.max(...lines.map((ln) => ctx.measureText(ln).width));
      if (widest <= maxW) break;
      fs -= 1;
    }}
    if (lines.length === 2) {{
      ctx.fillText(lines[0], W * 0.5, cy + 34, maxW);
      ctx.fillText(lines[1], W * 0.5, cy + 66, maxW);
    }} else {{
      ctx.fillText(lines[0], W * 0.5, cy + 49, maxW);
    }}
    ctx.restore();
  }}

  function drawSpiralMaeOverlay(t, splitT) {{
    // 100% AUTHENTIC Motion Aftereffect (Waterfall / Spiral Illusion): smooth 60fps rotating dual-arm Archimedean spiral!
    const cx = W * 0.5, cy = H * 0.46;
    ctx.save();
    ctx.fillStyle = "#05070e";
    ctx.fillRect(0, 0, W, H);
    ctx.save();
    ctx.beginPath();
    ctx.arc(cx, cy, 330, 0, Math.PI * 2);
    ctx.clip();
    ctx.translate(cx, cy);
    ctx.rotate(-t * 3.1);
    const turns = 7.5;
    const maxR = 345;
    for (let arm = 0; arm < 2; arm++) {{
      const baseA = arm * Math.PI;
      ctx.beginPath();
      const steps = 260;
      for (let i = 0; i <= steps; i++) {{
        const f = i / steps;
        const ang = baseA + f * turns * Math.PI * 2;
        const r = f * maxR;
        const x = Math.cos(ang) * r;
        const y = Math.sin(ang) * r;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }}
      ctx.strokeStyle = arm === 0 ? "#e2e8f0" : "#38bdf8";
      ctx.lineWidth = 17;
      ctx.lineCap = "round";
      ctx.stroke();
    }}
    ctx.restore();
    // Crisp glowing crimson/white center fixation dot + countdown ring
    const prog = clamp01(t / Math.max(1, splitT));
    ctx.strokeStyle = "rgba(244,63,94,0.30)";
    ctx.lineWidth = 4;
    ctx.beginPath(); ctx.arc(cx, cy, 26, 0, Math.PI * 2); ctx.stroke();
    ctx.strokeStyle = "#f43f5e";
    ctx.lineWidth = 4;
    ctx.beginPath(); ctx.arc(cx, cy, 26, -Math.PI / 2, -Math.PI / 2 + prog * Math.PI * 2); ctx.stroke();
    ctx.fillStyle = "#f43f5e";
    ctx.shadowColor = "#f43f5e";
    ctx.shadowBlur = 16;
    ctx.beginPath(); ctx.arc(cx, cy, 8.5, 0, Math.PI * 2); ctx.fill();
    ctx.shadowBlur = 0;
    ctx.fillStyle = "rgba(248,250,252,0.92)";
    ctx.font = "800 20px 'Noto Sans','DejaVu Sans',sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("STARE AT THE RED DOT • DON'T BLINK", cx, 215);
    ctx.restore();
  }}

  function drawMibOverlay(t, splitT) {{
    // 100% AUTHENTIC Motion-Induced Blindness: 3 completely STATIONARY bright yellow targets + smooth rotating 60fps blue cross grid!
    const cx = W * 0.5, cy = H * 0.46;
    ctx.save();
    ctx.fillStyle = "#04060d";
    ctx.fillRect(0, 0, W, H);
    // Rotating electric-blue cross mask
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(t * 0.82);
    ctx.strokeStyle = "rgba(56,189,248,0.85)";
    ctx.lineWidth = 3.2;
    const step = 74;
    for (let gx = -3; gx <= 3; gx++) {{
      for (let gy = -3; gy <= 3; gy++) {{
        const px = gx * step, py = gy * step;
        if (Math.hypot(px, py) > 315) continue;
        ctx.beginPath();
        ctx.moveTo(px - 10, py); ctx.lineTo(px + 10, py);
        ctx.moveTo(px, py - 10); ctx.lineTo(px, py + 10);
        ctx.stroke();
      }}
    }}
    ctx.restore();
    // 3 ROCK-STEADY stationary bright yellow dots (ZERO fake fading!)
    const angles = [-Math.PI / 2, Math.PI / 6, (5 * Math.PI) / 6];
    for (const a of angles) {{
      const bx = cx + Math.cos(a) * 185;
      const by = cy + Math.sin(a) * 185;
      // Small dark protective halo so blue crosses don't collide directly over yellow dots
      ctx.fillStyle = "#04060d";
      ctx.beginPath(); ctx.arc(bx, by, 22, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = "#facc15";
      ctx.shadowColor = "rgba(250,204,21,0.85)";
      ctx.shadowBlur = 14;
      ctx.beginPath(); ctx.arc(bx, by, 10.5, 0, Math.PI * 2); ctx.fill();
      ctx.shadowBlur = 0;
    }}
    // Flashing emerald center fixation dot + countdown ring
    const prog = clamp01(t / Math.max(1, splitT));
    const blink = (Math.sin(t * 14.0) > -0.2) ? 1.0 : 0.35;
    ctx.strokeStyle = "rgba(52,211,153,0.28)";
    ctx.lineWidth = 3.5;
    ctx.beginPath(); ctx.arc(cx, cy, 24, 0, Math.PI * 2); ctx.stroke();
    ctx.strokeStyle = "#34d399";
    ctx.lineWidth = 3.5;
    ctx.beginPath(); ctx.arc(cx, cy, 24, -Math.PI / 2, -Math.PI / 2 + prog * Math.PI * 2); ctx.stroke();
    ctx.fillStyle = `rgba(52,211,153,${{blink}})`;
    ctx.beginPath(); ctx.arc(cx, cy, 7.5, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = "rgba(248,250,252,0.92)";
    ctx.font = "800 20px 'Noto Sans','DejaVu Sans',sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("STARE AT THE GREEN DOT • WATCH YELLOW DOTS", cx, 215);
    ctx.restore();
  }}

  function drawBlindSpotOverlay(t, splitT) {{
    // 100% AUTHENTIC Optic-Disc Blind Spot Test: calibrated fixation + peripheral orb on dark obsidian field
    const cy = H * 0.46;
    const lx = 155, rx = 565;
    ctx.save();
    ctx.fillStyle = "#05070f";
    ctx.fillRect(0, 0, W, H);
    // Subtle horizon reference line (brain fills it straight across the blind spot!)
    ctx.strokeStyle = "rgba(56,189,248,0.22)";
    ctx.lineWidth = 3;
    ctx.beginPath(); ctx.moveTo(60, cy); ctx.lineTo(W - 60, cy); ctx.stroke();
    // Left sharp fixation cross (+)
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 6;
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.moveTo(lx - 22, cy); ctx.lineTo(lx + 22, cy);
    ctx.moveTo(lx, cy - 22); ctx.lineTo(lx, cy + 22);
    ctx.stroke();
    // Right steady high-contrast orb (physically vanishes inside right-eye optic disc!)
    ctx.fillStyle = "#f43f5e";
    ctx.shadowColor = "rgba(244,63,94,0.85)";
    ctx.shadowBlur = 18;
    ctx.beginPath(); ctx.arc(rx, cy, 24, 0, Math.PI * 2); ctx.fill();
    ctx.shadowBlur = 0;
    // Countdown bar
    const prog = clamp01(t / Math.max(1, splitT));
    ctx.fillStyle = "rgba(255,255,255,0.14)";
    roundRect(140, cy + 125, 440, 8, 4); ctx.fill();
    ctx.fillStyle = "#38bdf8";
    roundRect(140, cy + 125, 440 * prog, 8, 4); ctx.fill();
    ctx.fillStyle = "rgba(248,250,252,0.92)";
    ctx.font = "800 19px 'Noto Sans','DejaVu Sans',sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("CLOSE LEFT EYE • STARE AT + • MOVE PHONE SLOWLY", W * 0.5, 215);
    ctx.restore();
  }}

  function drawStroopOverlay(t, splitT) {{
    // 100% AUTHENTIC Live Stroop Cognitive Interference Gauntlet ("SAY THE COLOR, NOT THE WORD!")
    const items = [
      {{ word: "RED",    ink: "#38bdf8", name: "BLUE" }},
      {{ word: "BLUE",   ink: "#f43f5e", name: "RED" }},
      {{ word: "GREEN",  ink: "#facc15", name: "YELLOW" }},
      {{ word: "YELLOW", ink: "#a855f7", name: "PURPLE" }},
      {{ word: "PURPLE", ink: "#34d399", name: "GREEN" }},
      {{ word: "ORANGE", ink: "#f43f5e", name: "RED" }},
      {{ word: "WHITE",  ink: "#38bdf8", name: "BLUE" }}
    ];
    const startDelay = 1.6;
    const span = Math.max(1.5, splitT - startDelay);
    const stepDur = span / items.length;
    const cx = W * 0.5, cy = H * 0.45;
    ctx.save();
    ctx.fillStyle = "rgba(5,8,18,0.82)";
    ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = "rgba(248,250,252,0.94)";
    ctx.font = "800 22px 'Noto Sans','DejaVu Sans',sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("SAY THE INK COLOR — NOT THE WORD!", cx, 215);

    if (t < startDelay) {{
      const cdown = Math.max(1, Math.ceil((startDelay - t) * 2));
      ctx.fillStyle = "#facc15";
      ctx.font = "900 110px 'Noto Sans','DejaVu Sans',sans-serif";
      ctx.textBaseline = "middle";
      ctx.fillText(String(cdown), cx, cy);
    }} else {{
      const rawIdx = Math.floor((t - startDelay) / stepDur);
      const idx = Math.max(0, Math.min(items.length - 1, rawIdx));
      const localU = clamp01(((t - startDelay) - idx * stepDur) / stepDur);
      const it = items[idx];
      const pop = 0.84 + 0.16 * easeOutCubic(Math.min(1, localU / 0.16));

      // Glowing test card
      const cw = 540, ch = 220;
      ctx.fillStyle = "rgba(15,23,42,0.92)";
      ctx.strokeStyle = hexToRgba(it.ink, 0.85);
      ctx.lineWidth = 4;
      roundRect(cx - cw * 0.5, cy - ch * 0.5, cw, ch, 28);
      ctx.fill(); ctx.stroke();

      // Round counter pill
      ctx.fillStyle = "rgba(148,163,184,0.88)";
      ctx.font = "800 20px 'Noto Sans','DejaVu Sans',sans-serif";
      ctx.fillText(`ROUND ${{idx + 1}} / ${{items.length}}`, cx, cy - 72);

      // Mismatched Stroop word
      ctx.save();
      ctx.translate(cx, cy + 12);
      ctx.scale(pop, pop);
      ctx.font = "900 84px 'Noto Sans','DejaVu Sans',sans-serif";
      ctx.textBaseline = "middle";
      ctx.fillStyle = it.ink;
      ctx.shadowColor = hexToRgba(it.ink, 0.72);
      ctx.shadowBlur = 24;
      ctx.fillText(it.word, 0, 0);
      ctx.restore();

      // Per-round timer bar
      ctx.fillStyle = "rgba(255,255,255,0.14)";
      roundRect(cx - 210, cy + 78, 420, 10, 5); ctx.fill();
      ctx.fillStyle = it.ink;
      roundRect(cx - 210, cy + 78, 420 * (1 - localU), 10, 5); ctx.fill();
    }}
    ctx.restore();
  }}

  function drawSameColorProof(t, splitT) {{
    // 100% AUTHENTIC Simultaneous Luminance Contrast Proof: two pixel-identical #7a7a7a squares + animated solid #7a7a7a bridge!
    const cx = W * 0.5;
    const fx = 46, fy = 236, fw = 628, fh = 496;
    const midY = fy + fh * 0.5;
    const sqSize = 118;
    const ay = fy + fh * 0.25;
    const by = fy + fh * 0.75;
    const GRAY = "#7a7a7a";

    ctx.save();
    ctx.fillStyle = "#05070e";
    ctx.fillRect(0, 0, W, H);

    // Clipped split contrast stage (dark obsidian top vs bright luminous bottom)
    ctx.save();
    roundRect(fx, fy, fw, fh, 28);
    ctx.clip();
    ctx.fillStyle = "#090d1a";
    ctx.fillRect(fx, fy, fw, fh * 0.5);
    ctx.fillStyle = "#eef2f7";
    ctx.fillRect(fx, midY, fw, fh * 0.5);

    // Subtle crisp horizon divider
    ctx.fillStyle = "rgba(15,23,42,0.18)";
    ctx.fillRect(fx, midY - 1, fw, 2);

    // Labels A (top) and B (bottom)
    ctx.font = "900 34px 'Noto Sans','DejaVu Sans',sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillStyle = "rgba(248,250,252,0.72)";
    ctx.fillText("A", cx - 125, ay);
    ctx.fillStyle = "rgba(15,23,42,0.72)";
    ctx.fillText("B", cx - 125, by);

    // Two EXACT #7a7a7a squares (zero shadow, zero gradient!)
    ctx.fillStyle = GRAY;
    roundRect(cx - sqSize * 0.5, ay - sqSize * 0.5, sqSize, sqSize, 12);
    ctx.fill();
    roundRect(cx - sqSize * 0.5, by - sqSize * 0.5, sqSize, sqSize, 12);
    ctx.fill();

    // At splitT, slide a continuous solid #7a7a7a bridge bar linking A directly into B (ZERO color shift!)
    if (t >= splitT) {{
      const u = easeOutCubic(clamp01((t - splitT) / 1.35));
      const bridgeW = 74;
      const topY = ay + sqSize * 0.5 - 6;
      const fullH = (by - sqSize * 0.5 + 6) - topY;
      ctx.fillStyle = GRAY;
      ctx.fillRect(cx - bridgeW * 0.5, topY, bridgeW, fullH * u);
    }}
    ctx.restore();

    // Outer frame border
    ctx.strokeStyle = t >= splitT ? "rgba(52,211,153,0.72)" : "rgba(148,163,184,0.34)";
    ctx.lineWidth = 3;
    roundRect(fx, fy, fw, fh, 28);
    ctx.stroke();

    // Header prompt -> reveal banner
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.font = "800 20px 'Noto Sans','DejaVu Sans',sans-serif";
    if (t < splitT) {{
      ctx.fillStyle = "rgba(248,250,252,0.95)";
      ctx.fillText("WHICH SQUARE IS DARKER — A OR B?", cx, 212);
      const prog = clamp01(t / Math.max(1, splitT));
      ctx.fillStyle = "rgba(255,255,255,0.14)";
      roundRect(140, 744, 440, 7, 4); ctx.fill();
      ctx.fillStyle = "#38bdf8";
      roundRect(140, 744, 440 * prog, 7, 4); ctx.fill();
    }} else {{
      ctx.fillStyle = "#34d399";
      ctx.fillText("100% IDENTICAL PIXEL COLOR (#7A7A7A)!", cx, 212);
    }}
    ctx.restore();
  }}

  function drawPeripheralDrift(t, splitT) {{
    // 100% AUTHENTIC Kitaoka Rotating Snakes Peripheral Drift Illusion: 100% FROZEN asymmetric luminance rings!
    const cx = W * 0.5;
    ctx.save();
    ctx.fillStyle = "#090d1a";
    ctx.fillRect(0, 0, W, H);

    // 4 stationary concentric Rotating-Snakes medallions arranged in a clean 2x2 grid (y=246..738)
    const centers = [
      {{ x: 210, y: 364, spin: 1 }},
      {{ x: 510, y: 364, spin: -1 }},
      {{ x: 210, y: 620, spin: -1 }},
      {{ x: 510, y: 620, spin: 1 }}
    ];
    const bands = [
      {{ rOut: 112, rIn: 82, segs: 18, dir: 1 }},
      {{ rOut: 79,  rIn: 52, segs: 14, dir: -1 }},
      {{ rOut: 49,  rIn: 27, segs: 10, dir: 1 }},
      {{ rOut: 24,  rIn: 9,  segs: 8,  dir: -1 }}
    ];
    // Asymmetric luminance sequence: Black -> Deep Blue -> Crisp White -> Bright Yellow
    const steps = [
      {{ col: "#050505", w: 0.27 }},
      {{ col: "#2563eb", w: 0.23 }},
      {{ col: "#f8fafc", w: 0.27 }},
      {{ col: "#facc15", w: 0.23 }}
    ];

    for (const c of centers) {{
      // Neutral slate disc backdrop
      ctx.fillStyle = "#1e293b";
      ctx.beginPath();
      ctx.arc(c.x, c.y, 117, 0, Math.PI * 2);
      ctx.fill();

      for (const b of bands) {{
        const dir = b.dir * c.spin;
        const unit = (Math.PI * 2) / b.segs;
        for (let s = 0; s < b.segs; s++) {{
          const a0 = s * unit;
          let cur = 0;
          for (const st of steps) {{
            const f0 = dir > 0 ? cur : (1 - cur - st.w);
            const f1 = dir > 0 ? (cur + st.w) : (1 - cur);
            const sa = a0 + f0 * unit;
            const ea = a0 + f1 * unit;
            ctx.beginPath();
            ctx.arc(c.x, c.y, b.rOut, sa, ea);
            ctx.arc(c.x, c.y, b.rIn, ea, sa, true);
            ctx.closePath();
            ctx.fillStyle = st.col;
            ctx.fill();
            cur += st.w;
          }}
        }}
        // Crisp dark ring separator
        ctx.strokeStyle = "#090d1a";
        ctx.lineWidth = 2.5;
        ctx.beginPath();
        ctx.arc(c.x, c.y, b.rIn, 0, Math.PI * 2);
        ctx.stroke();
      }}
      // Center hub dot
      ctx.fillStyle = "#38bdf8";
      ctx.beginPath();
      ctx.arc(c.x, c.y, 8, 0, Math.PI * 2);
      ctx.fill();
    }}

    // Reveal phase: crisp crimson fixation anchor in the exact center — locking eyes freezes the illusory spin!
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.font = "800 19px 'Noto Sans','DejaVu Sans',sans-serif";
    if (t < splitT) {{
      ctx.fillStyle = "rgba(248,250,252,0.95)";
      ctx.fillText("THIS IMAGE IS 100% STILL — DO THEY SPIN?", cx, 212);
    }} else {{
      const a = easeOutCubic(clamp01((t - splitT) / 0.35));
      ctx.save();
      ctx.globalAlpha = a;
      ctx.fillStyle = "#090d1a";
      ctx.beginPath(); ctx.arc(cx, 492, 26, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = "#f43f5e";
      ctx.lineWidth = 3.5;
      ctx.beginPath(); ctx.arc(cx, 492, 22, 0, Math.PI * 2); ctx.stroke();
      ctx.fillStyle = "#f43f5e";
      ctx.shadowColor = "rgba(244,63,94,0.85)";
      ctx.shadowBlur = 16;
      ctx.beginPath(); ctx.arc(cx, 492, 9.5, 0, Math.PI * 2); ctx.fill();
      ctx.restore();
      ctx.fillStyle = "#f43f5e";
      ctx.fillText("LOCK EYES ON THE RED DOT — IT FREEZES!", cx, 212);
    }}
    ctx.restore();
  }}

  function renderAt(t) {{
    const dur = Number(DATA.duration_sec || 22);
    const shots = DATA.shots || [];
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.fillStyle = "#04060c";
    ctx.fillRect(0, 0, W, H);

    // Special authentic 60 FPS perceptual modes when requested by interactive_mind_test
    const mode = DATA.optical_mode || "none";
    const splitMap = {{ troxler: 0.74, afterimage: 0.58, spiral_mae: 0.64, motion_induced_blindness: 0.72, blind_spot: 0.72, stroop_reflex: 0.74, same_color_proof: 0.60, peripheral_drift: 0.62 }};
    const splitT = dur * (splitMap[mode] || 0.72);

    if (mode === "troxler" && t < splitT) {{
      drawShotImage(IMGS[0], "zoom_in", t / Math.max(1, dur), t, 0.22, 1.0);
      drawTroxlerOverlay(t, dur);
    }} else if (mode === "same_color_proof") {{
      drawSameColorProof(t, splitT);
    }} else if (mode === "peripheral_drift") {{
      drawPeripheralDrift(t, splitT);
    }} else if (mode === "spiral_mae") {{
      if (t < splitT) {{
        drawSpiralMaeOverlay(t, splitT);
      }} else {{
        // 100% STILL photorealistic FLUX image (zero Ken Burns drift!) so the viewer's visual cortex visibly warps it!
        const stillImg = IMGS[0];
        if (stillImg) {{
          ctx.drawImage(stillImg, 0, 0, W, H);
        }}
        const dt = t - splitT;
        if (dt < 0.22) {{
          ctx.fillStyle = `rgba(255,255,255,${{(1 - easeOutCubic(dt / 0.22)) * 0.35}})`;
          ctx.fillRect(0, 0, W, H);
        }}
        ctx.save();
        ctx.fillStyle = "rgba(255,255,255,0.94)";
        ctx.font = "800 19px 'Noto Sans','DejaVu Sans',sans-serif";
        ctx.textAlign = "center";
        ctx.fillText("THIS PHOTO IS 100% STILL — IS IT BREATHING?", W * 0.5, 215);
        ctx.restore();
      }}
    }} else if (mode === "motion_induced_blindness" && t < splitT) {{
      drawMibOverlay(t, splitT);
    }} else if (mode === "blind_spot" && t < splitT) {{
      drawBlindSpotOverlay(t, splitT);
    }} else if (mode === "stroop_reflex" && t < splitT) {{
      drawShotImage(IMGS[0], "zoom_in", t / Math.max(1, dur), t, 0.25, 1.0);
      drawStroopOverlay(t, splitT);
    }} else if (mode === "afterimage" && IMGS.length >= 2) {{
      if (t < splitT) {{
        drawShotImage(IMGS[0], "zoom_in", 0.0, 0.0, 1.0, 1.0);
        // Center fixation dot + countdown ring
        const prog = clamp01(t / Math.max(1, splitT));
        ctx.save();
        ctx.strokeStyle = "rgba(255,255,255,0.35)";
        ctx.lineWidth = 4;
        ctx.beginPath(); ctx.arc(W * 0.5, H * 0.45, 24, 0, Math.PI * 2); ctx.stroke();
        ctx.strokeStyle = "#ffffff";
        ctx.lineWidth = 4;
        ctx.beginPath(); ctx.arc(W * 0.5, H * 0.45, 24, -Math.PI / 2, -Math.PI / 2 + prog * Math.PI * 2); ctx.stroke();
        ctx.fillStyle = "#ffffff";
        ctx.strokeStyle = "#000000";
        ctx.lineWidth = 4;
        ctx.beginPath(); ctx.arc(W * 0.5, H * 0.45, 9, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
        ctx.fillStyle = "rgba(255,255,255,0.92)";
        ctx.font = "800 20px 'Noto Sans','DejaVu Sans',sans-serif";
        ctx.textAlign = "center";
        ctx.fillText("STARE AT THE DOT • DON'T MOVE", W * 0.5, 215);
        ctx.restore();
      }} else {{
        drawShotImage(IMGS[1], "zoom_in", 0.0, 0.0, 1.0, 1.0);
        ctx.save();
        ctx.fillStyle = "rgba(255,255,255,0.92)";
        ctx.font = "800 20px 'Noto Sans','DejaVu Sans',sans-serif";
        ctx.textAlign = "center";
        ctx.fillText("THIS PHOTO IS 100% BLACK & WHITE", W * 0.5, 215);
        ctx.restore();
      }}
    }} else {{
      // Rapid-cut Photorealistic FLUX Cinema Mode!
      let idx = shots.length - 1;
      for (let i = 0; i < shots.length; i++) {{
        if (t >= shots[i].start_sec && t < shots[i].end_sec) {{ idx = i; break; }}
      }}
      const cur = shots[idx] || shots[0];
      const span = Math.max(0.2, cur.end_sec - cur.start_sec);
      const localT = Math.max(0, t - cur.start_sec);
      const localU = clamp01(localT / span);
      const transDur = 0.16;

      if (idx > 0 && localT < transDur) {{
        const prev = shots[idx - 1];
        const prevSpan = Math.max(0.2, prev.end_sec - prev.start_sec);
        const blend = easeOutCubic(localT / transDur);
        const whipExtra = cur.transition === "whip_zoom" ? (1.0 + (1 - blend) * 0.14) : 1.0;
        drawShotImage(IMGS[prev.img_idx], prev.camera, 1.0, prevSpan, 1.0, 1.0);
        drawShotImage(IMGS[cur.img_idx], cur.camera, localU, localT, blend, whipExtra);
        if (cur.transition === "flash") {{
          ctx.save();
          ctx.fillStyle = `rgba(255,255,255,${{(1 - blend) * 0.22}})`;
          ctx.fillRect(0, 0, W, H);
          ctx.restore();
        }} else if (cur.transition === "glitch") {{
          ctx.save();
          ctx.fillStyle = hexToRgba(DATA.accent, (1 - blend) * 0.20);
          ctx.fillRect(0, H * 0.28, W, 18);
          ctx.fillStyle = hexToRgba(DATA.hot_color, (1 - blend) * 0.20);
          ctx.fillRect(0, H * 0.62, W, 12);
          ctx.restore();
        }}
      }} else {{
        drawShotImage(IMGS[cur.img_idx], cur.camera, localU, localT, 1.0, 1.0);
      }}

      // Smooth flash dissolve right when an interactive fixation mode hands off to the FLUX reveal
      if (mode !== "none" && mode !== "afterimage" && mode !== "spiral_mae" && mode !== "same_color_proof" && mode !== "peripheral_drift") {{
        const revealDt = t - splitT;
        if (revealDt >= 0 && revealDt < 0.24) {{
          const fa = (1 - easeOutCubic(revealDt / 0.24)) * 0.30;
          ctx.save();
          ctx.fillStyle = `rgba(255,255,255,${{fa}})`;
          ctx.fillRect(0, 0, W, H);
          ctx.restore();
        }}
      }}

      // Seamless visual loop bridge: gently dissolve final 0.36s back toward Shot 0 Frame-0 state
      const loopDur = 0.36;
      if (mode === "none" && shots.length >= 2 && t > dur - loopDur) {{
        const loopU = clamp01((t - (dur - loopDur)) / loopDur);
        const loopAlpha = easeInOutSine(loopU) * 0.94;
        drawShotImage(IMGS[shots[0].img_idx], shots[0].camera, 0.0, 0.0, loopAlpha, 1.0);
      }}
    }}

    if (mode !== "same_color_proof" && mode !== "peripheral_drift") drawScrimAndVignette();
    if (mode === "none" || (t >= splitT && mode !== "spiral_mae" && mode !== "afterimage" && mode !== "same_color_proof" && mode !== "peripheral_drift")) drawParticles(t);
    drawTopChrome(t, dur);
    drawFinaleDebateCard(t, dur);
    drawKineticCaptions(t);
  }}

  window.__renderFrameJpeg = function(t) {{
    renderAt(t);
    return canvas.toDataURL("image/jpeg", 0.94).slice(23);
  }};
  window.__renderFramePng = function(t) {{
    renderAt(t);
    return canvas.toDataURL("image/png").slice(22);
  }};
}})();
</script>
</body>
</html>"""


def _render_flux_chunk_worker(args: tuple[int, int, int, str, str, float]) -> str:
    chunk_idx, f_start, f_end, html_path, out_seg_path, fps_val = args
    from playwright.sync_api import sync_playwright

    chrome = _find_chrome_executable()
    launch_kwargs: dict[str, Any] = {"args": ["--no-sandbox", "--disable-dev-shm-usage"]}
    if chrome:
        launch_kwargs["executable_path"] = chrome

    ffmpeg_cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "image2pipe",
        "-vcodec", "mjpeg",
        "-framerate", str(int(fps_val)),
        "-i", "-",
        "-an",
        "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        "-c:v", "libx264",
        "-profile:v", "high",
        "-level:v", "4.2",
        "-pix_fmt", "yuv420p",
        "-fps_mode", "cfr",
        "-r", str(int(fps_val)),
        "-g", str(int(fps_val)),
        "-keyint_min", str(int(fps_val)),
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

    with sync_playwright() as p:
        browser = p.chromium.launch(**launch_kwargs)
        page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT})
        page.goto(f"file://{os.path.abspath(html_path)}", wait_until="load")
        page.evaluate("() => window.__IMAGES_READY__")

        proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE)
        try:
            for f in range(f_start, f_end):
                t_sec = f / float(fps_val)
                b64 = page.evaluate("(t) => window.__renderFrameJpeg(t)", t_sec)
                proc.stdin.write(base64.b64decode(b64))
        finally:
            if proc.stdin:
                try:
                    proc.stdin.close()
                except Exception:
                    pass
            browser.close()

        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"CinemaFlux chunk {chunk_idx} FFmpeg failed with exit code {rc}")
    return out_seg_path


def render_flux_mp4(
    stage_payload: dict[str, Any],
    mastered_wav_path: str,
    out_mp4_path: str,
    save_keyframes_dir: str | None = None,
    workers: int = 3,
) -> dict[str, Any]:
    """Preflights Frame 0 + 3 beats, renders full 720x1280 @ 60.00 FPS video, muxes audio & verifies with ffprobe."""
    dur = float(stage_payload["duration_sec"])
    total_frames = int(round(dur * FPS))
    html = _build_flux_stage_html(stage_payload)

    tmp_dir = tempfile.mkdtemp(prefix="pravaah_flux_")
    html_path = os.path.join(tmp_dir, "flux_stage.html")
    with open(html_path, "w", encoding="utf-8") as fh:
        fh.write(html)

    try:
        # 1. Preflight QA (Frame 0 + 3 checkpoints)
        from playwright.sync_api import sync_playwright
        chrome = _find_chrome_executable()
        launch_kwargs: dict[str, Any] = {"args": ["--no-sandbox", "--disable-dev-shm-usage"]}
        if chrome:
            launch_kwargs["executable_path"] = chrome
        stamps = [0.0, dur * 0.30, dur * 0.65, dur * 0.92]
        stds = []
        with sync_playwright() as p:
            browser = p.chromium.launch(**launch_kwargs)
            page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT})
            page.goto(f"file://{os.path.abspath(html_path)}", wait_until="load")
            page.evaluate("() => window.__IMAGES_READY__")
            for idx, ts in enumerate(stamps):
                raw = base64.b64decode(page.evaluate("(t) => window.__renderFramePng(t)", float(ts)))
                if save_keyframes_dir:
                    os.makedirs(save_keyframes_dir, exist_ok=True)
                    with open(os.path.join(save_keyframes_dir, f"flux_kf_{idx}_{ts:.2f}s.png"), "wb") as kf:
                        kf.write(raw)
                arr = np.asarray(Image.open(io.BytesIO(raw)).convert("RGB"), dtype=np.float32)
                stds.append(float(arr.std()))
            browser.close()
        if min(stds) < 18.0:
            raise RuntimeError(f"CinemaFlux preflight failed: dim/blank frame detected (stds={[round(x,1) for x in stds]})")
        print(f"[CinemaFlux QA] Preflight PASS | Frame-0 std={stds[0]:.1f} | stds={[round(x,1) for x in stds]}", flush=True)

        # 2. Parallel 60 FPS Chunk Render
        n_workers = max(1, min(workers, 4))
        chunk_size = math.ceil(total_frames / float(n_workers))
        jobs = []
        for wi in range(n_workers):
            f0 = wi * chunk_size
            f1 = min(total_frames, (wi + 1) * chunk_size)
            if f0 < f1:
                jobs.append((wi, f0, f1, html_path, os.path.join(tmp_dir, f"seg_{wi:02d}.mp4"), float(FPS)))

        t0 = time.time()
        seg_paths: list[str] = []
        with ProcessPoolExecutor(max_workers=len(jobs)) as ex:
            seg_paths = list(ex.map(_render_flux_chunk_worker, jobs))
        print(f"[CinemaFlux] Rendered {total_frames} frames @ {FPS}fps in {time.time() - t0:.1f}s ({len(jobs)} workers)", flush=True)

        # 3. Concat + Mux with 48kHz Stereo Mastered Audio
        concat_txt = os.path.join(tmp_dir, "concat.txt")
        with open(concat_txt, "w", encoding="utf-8") as cf:
            for sp in seg_paths:
                cf.write(f"file '{os.path.abspath(sp)}'\n")

        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-f", "concat", "-safe", "0", "-i", concat_txt,
                "-i", mastered_wav_path,
                "-c:v", "copy",
                "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "160k",
                "-shortest",
                "-video_track_timescale", "60000",
                "-movflags", "+faststart",
                out_mp4_path,
            ],
            check=True,
        )

        # 4. Hard ffprobe 720x1280 @ 60.00 FPS Verification Gate
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", out_mp4_path],
            capture_output=True, text=True, check=True,
        )
        pdata = json.loads(probe.stdout)
        streams = pdata.get("streams") or []
        v_s = next((s for s in streams if s.get("codec_type") == "video"), None)
        a_s = next((s for s in streams if s.get("codec_type") == "audio"), None)
        if not v_s or not a_s:
            raise RuntimeError("CinemaFlux post-mux QA failed: missing video or audio stream")
        pw, ph = int(v_s.get("width") or 0), int(v_s.get("height") or 0)

        def _rate(rs):
            s = str(rs or "0/1")
            if "/" in s:
                n, d = s.split("/", 1)
                return (float(n or 0) / float(d or 1)) if float(d or 0) > 0 else 0.0
            return float(s or 0)

        afps, rfps = _rate(v_s.get("avg_frame_rate")), _rate(v_s.get("r_frame_rate"))
        if pw != WIDTH or ph != HEIGHT or afps < 59.5 or rfps < 59.5:
            raise RuntimeError(f"CinemaFlux QA failed: need {WIDTH}x{HEIGHT}@60fps, got {pw}x{ph} avg={afps:.2f} r={rfps:.2f}")

        real_dur = float((pdata.get("format") or {}).get("duration") or dur)
        print(f"[CinemaFlux QA PASS] {out_mp4_path}: {pw}x{ph} @ {afps:.2f}fps, dur={real_dur:.2f}s, audio=48kHz stereo", flush=True)
        return {"width": pw, "height": ph, "fps": round(afps, 2), "duration_sec": round(real_dur, 2)}
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def produce_flux_episode(
    engine: Any,
    target_prompt: dict[str, Any],
    episode_data: dict[str, Any],
    mastered_wav_path: str,
    out_mp4_path: str,
    worker_url: str,
    callback_secret: str,
    save_keyframes_dir: str | None = None,
    remaster_audio_fn: Any = None,
) -> tuple[dict[str, Any], str, int]:
    """
    End-to-end Photorealistic FLUX 60 FPS Cinema pipeline:
    1) Gemini plans 6-8 rapid-cut photorealistic shots
    2) Parallel Workers AI FLUX.1-schnell fetches every shot
    3) Optional cut-synced SFX remastering before 60 FPS Chrome+FFmpeg render & ffprobe QA
    Returns (render_meta, director_notes, num_flux_images).
    """
    plan = plan_flux_storyboard(engine, target_prompt, episode_data)
    shots = plan["shots"]
    opt_mode = plan["optical_mode"]
    dur = float(episode_data["duration_sec"])

    images_uris: list[str] = []
    if opt_mode == "afterimage":
        # Generate 1 vivid flagship portrait & derive exact mathematical negative + B&W reveal pair!
        hero_img = request_flux_image(worker_url, callback_secret, shots[0]["flux_prompt"], steps=4)
        neg_uri, bw_uri = _make_afterimage_pair(hero_img)
        images_uris = [neg_uri, bw_uri]
        for s in shots:
            s["img_idx"] = 0
    elif opt_mode in ("same_color_proof", "peripheral_drift"):
        # Full-canvas scientific optical modes render their own crisp 60 FPS geometry + live reveal; 1 FLUX hero saves free neurons
        hero_img = request_flux_image(worker_url, callback_secret, shots[0]["flux_prompt"], steps=4)
        images_uris = [_img_to_data_uri(hero_img, quality=88)]
        for s in shots:
            s["img_idx"] = 0
    else:
        # Generate all storyboard shots in parallel via Cloudflare Workers AI (free FLUX.1-schnell!)
        img_results: dict[int, Image.Image] = {}
        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = {
                pool.submit(request_flux_image, worker_url, callback_secret, s["flux_prompt"], 4): i
                for i, s in enumerate(shots)
            }
            for fut in as_completed(futs):
                idx = futs[fut]
                try:
                    img_results[idx] = fut.result()
                    print(f"[CinemaFlux] Generated FLUX shot {idx + 1}/{len(shots)}", flush=True)
                except Exception as exc:
                    print(f"[CinemaFlux] Shot {idx + 1} FLUX error: {exc}", flush=True)

        if len(img_results) < min(3, len(shots)):
            raise RuntimeError(f"Only {len(img_results)}/{len(shots)} FLUX images succeeded — falling back to CinemaKit v2")

        # Map each shot to its own image (or nearest neighbor if 1 shot hiccupped)
        sorted_ok = sorted(img_results.keys())
        idx_to_uri_idx: dict[int, int] = {}
        for ok_i in sorted_ok:
            idx_to_uri_idx[ok_i] = len(images_uris)
            images_uris.append(_img_to_data_uri(img_results[ok_i], quality=90))
        for i, s in enumerate(shots):
            nearest = min(sorted_ok, key=lambda k: abs(k - i))
            s["img_idx"] = idx_to_uri_idx[nearest]

    # Sync subtle cut-level Foley to actual visual cuts (non-fatal if remaster fails)
    if callable(remaster_audio_fn):
        cut_hits: list[dict[str, Any]] = []
        split_ratios = {
            "troxler": 0.74,
            "afterimage": 0.58,
            "spiral_mae": 0.64,
            "motion_induced_blindness": 0.72,
            "blind_spot": 0.72,
            "stroop_reflex": 0.74,
            "same_color_proof": 0.60,
            "peripheral_drift": 0.62,
        }
        if opt_mode in split_ratios:
            split_t = round(dur * split_ratios[opt_mode], 3)
            if opt_mode == "stroop_reflex":
                start_d = 1.6
                span_s = max(1.5, split_t - start_d)
                step_s = span_s / 7.0
                for ri in range(7):
                    cut_hits.append({"time_sec": round(start_d + ri * step_s, 3), "transition": "glitch", "camera": ""})
            cut_hits.append({"time_sec": split_t, "transition": "flash", "camera": "impact_punch"})
            if opt_mode not in ("afterimage", "spiral_mae", "same_color_proof", "peripheral_drift"):
                for s in shots[1:]:
                    if float(s.get("start_sec", 0.0)) > split_t + 0.35:
                        cut_hits.append({"time_sec": s["start_sec"], "transition": s.get("transition", "dissolve"), "camera": s.get("camera", "")})
        else:
            for s in shots[1:]:
                cut_hits.append({"time_sec": s["start_sec"], "transition": s.get("transition", "dissolve"), "camera": s.get("camera", "")})
        if cut_hits:
            try:
                remaster_audio_fn(cut_hits)
            except Exception as audio_err:
                print(f"[CinemaFlux] Cut-SFX remaster warning (keeping base master): {audio_err}", flush=True)

    # Collect all emphasis words across beats for bold caption highlights
    emph_words: list[str] = []
    for b in (episode_data.get("beats") or []):
        for ew in (b.get("emphasis_words") or []):
            for tok in str(ew).split():
                if tok.strip():
                    emph_words.append(tok.strip())

    stage_payload = {
        "duration_sec": episode_data["duration_sec"],
        "badge": episode_data.get("badge", "THE HUMAN MIND LAB"),
        "hook_banner": plan["hook_banner"],
        "optical_mode": opt_mode,
        "accent": plan["accent"],
        "hot_color": plan["hot_color"],
        "particle_tint": plan["particle_tint"],
        "debate_question": episode_data.get("debate_question", ""),
        "words": episode_data.get("words") or [],
        "emphasis_words": emph_words,
        "shots": shots,
        "images": images_uris,
    }

    render_meta = render_flux_mp4(
        stage_payload=stage_payload,
        mastered_wav_path=mastered_wav_path,
        out_mp4_path=out_mp4_path,
        save_keyframes_dir=save_keyframes_dir,
    )
    render_meta["optical_mode"] = opt_mode
    return render_meta, f"CinemaFlux 60fps ({len(images_uris)} FLUX shots, optical={opt_mode}): {plan['director_notes']}", len(images_uris)
