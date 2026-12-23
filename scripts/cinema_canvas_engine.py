#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pravaah Pair 1 Arm: Cinema Canvas 60 FPS Bespoke Motion-Graphics Director & Renderer.
- Gemini writes 100% bespoke per-episode JavaScript (`window.renderEpisode`) on top of CinemaKit
- Runs 3-stage QA + self-healing:
    1. JS security audit + `node --check` syntax validation
    2. Headless Chrome 6-keyframe preflight (zero JS errors, contrast, inter-beat motion)
    3. Multimodal Gemini Vision 2x2 contact-sheet art-director critique & self-heal
- Renders exact deterministic 60.00 FPS (720x1280) via parallel headless Chrome workers piped
  directly into FFmpeg (`libx264 High@4.2`, `yuv420p`, `g=60`, `bf=2`, `48 kHz AAC`, `+faststart`)
"""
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
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

WIDTH = 720
HEIGHT = 1280
FPS = 60

STAGE_KIT_PATH = Path(__file__).resolve().parent / "cinema_stage_kit.js"

FORBIDDEN_JS_PATTERNS = [
    r"\bfetch\s*\(",
    r"\bXMLHttpRequest\b",
    r"\bWebSocket\b",
    r"\beval\s*\(",
    r"\bnew\s+Function\b",
    r"\bimportScripts\b",
    r"\bwindow\.location\b",
    r"\bdocument\.cookie\b",
    r"\blocalStorage\b",
]

CINEMA_KIT_CHEATSHEET = """EXACT `kit` (`window.CinemaKit`) API AVAILABLE INSIDE `window.renderEpisode(ctx, W, H, t, duration, data, kit)`:
- Canvas dimensions: `W = 720`, `H = 1280`. Frame rate = 60 FPS.
- `data` contains:
  * `data.title`: episode title string
  * `data.badge`: short top pill label (e.g. `"PSYCHOLOGY FILE"` or `"BRAIN TEST · 6s"`)
  * `data.accent`, `data.accent2`, `data.hotColor`: hex colors chosen for this episode
  * `data.beats`: array of `{ index, id, spoken, visual_cue, sfx, mood, emphasis_words, start_sec, end_sec }`
  * `data.words`: array of `{ word, start, end }` (exact neural narrator timestamps)
  * `data.debate_question`: final comment-trigger question string
- Math & color helpers:
  * `kit.clamp(v, lo, hi)`, `kit.clamp01(v)`, `kit.lerp(a, b, t)`
  * `kit.easeOutCubic(t)`, `kit.easeInOutCubic(t)`, `kit.easeOutBack(t)`, `kit.spring(t, freq, decay)`
  * `kit.hexToRgba(hex, alpha)`, `kit.mixHex(hex1, hex2, t)`, `kit.roundRectPath(ctx, x, y, w, h, r)`, `kit.wrapText(ctx, text, maxW)`
- Backdrop & Camera:
  * `kit.drawBackdrop(ctx, t, { top, mid, bottom, accent, accent2, style })` — `style`: `'noir_nebula'|'grid'|'lab'|'radar'|'spotlight'`
  * `kit.withCamera(ctx, { zoom, panX, panY, rot, shake, t }, () => { ... })`
  * `kit.drawVignette(ctx, intensity)`
- Editorial Vector Actors & Storytelling Props (DRAW MAIN SCENE BETWEEN `y = 175` AND `y = 835` — NEVER OVERLAP CAPTIONS AT `y = 978`!):
  * `kit.drawPerson(ctx, x, y, { scale, t, bodyColor, accent, eyeColor, pose, alpha, aura, flip, lookX, lookY })`
    - `pose`: `'neutral'|'thinking'|'isolated'|'phone'|'confident'|'reaching'|'guarded'|'turning_away'`
  * `kit.drawBrain(ctx, cx, cy, r, { t, accent, hotColor, activity, hotCore })`
  * `kit.drawEye(ctx, cx, cy, r, { accent, lookX, lookY, open, pupilScale })`
  * `kit.drawPhoneChat(ctx, cx, cy, w, h, { t, accent, header, status, messages: [{ from: 'me'|'them', text, showAt, receipt }], typing })`
  * `kit.drawCard(ctx, cx, cy, w, h, { accent, title, value, subtitle, alpha, progress })`
  * `kit.drawOpticalTarget(ctx, cx, cy, r, { t, accent, accent2, mode })` — `mode`: `'fixation'|'rings'|'spiral'|'troxler'`
  * `kit.drawClock(ctx, cx, cy, r, { t, accent, progress, label })`
  * `kit.drawECG(ctx, x, y, w, h, { t, accent, bpm })`
  * `kit.drawNetwork(ctx, nodes, edges, { t, accent, hotColor })` — `nodes: [{x,y,r,color,label}]`, `edges: [[i,j,isHot]]`
  * `kit.drawRipples(ctx, cx, cy, t, accent, count, maxR)`
  * `kit.drawFaceScan(ctx, cx, cy, r, { t, accent, hotColor, smile, eyeTwitch, scanLine, targetEye: 'left'|'right'|'' })` — biometric face silhouette w/ laser scan & eyelid micro-twitch!
  * `kit.drawHeart(ctx, cx, cy, r, { t, accent, cracked: 0..1, shield: 0..1 })` — pulsing emotional heart w/ fracture line or defensive shield!
  * `kit.drawMask(ctx, cx, cy, r, { t, accent, hotColor, split: 0..1 })` — editorial duality mask splitting apart to reveal glowing shadow eyes!
  * `kit.drawSplitCompare(ctx, cx, cy, w, h, { leftTitle, rightTitle, leftBody, rightBody, leftColor, rightColor, reveal: 0..1 })` — crisp side-by-side contrast cards ("SURFACE vs REALITY")!
  * `kit.drawStatGauge(ctx, cx, cy, r, { accent, progress: 0..1, value, label })` — circular neon stat ring!
  * `kit.drawThoughtCloud(ctx, cx, cy, w, h, { t, accent, text })` — floating inner-monologue thought bubble!
- HUD & Word-Synced Kinetic Captions (ALWAYS CALL AT END OF FRAME, OUTSIDE `withCamera`):
  * `kit.drawTopBadge(ctx, data.badge, data.accent, 1.0)` (sits at `y = 74..112`)
  * `kit.drawBigHeadline(ctx, text, cy, { accent, size, alpha })` (great for punchy visual stamps or 0-1.5s hook emphasis at `y = 215` or final reveal card)
  * `kit.drawKineticCaptions(ctx, data.words, t, { accent: data.accent, hotColor: data.hotColor, y: 978, emphasisWords })` (word-by-word glowing karaoke captions in safe zone!)
  * `kit.drawProgressBar(ctx, t, duration, data.accent)`
- IMPORTANT: Only call exact `kit.*` methods listed above (every `kit.draw*` auto-wraps `ctx.save/restore`). You ALSO have the full standard HTML5 2D Canvas API (`ctx.beginPath`, `ctx.createRadialGradient`, `ctx.shadowBlur`, custom vector art, arrows, charts, silhouettes, particles, geometric illusions) — combine `kit` primitives + custom Canvas art freely!
"""


def find_chrome_executable() -> str | None:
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


def audit_scene_js(js_code: str) -> None:
    s = str(js_code or "").strip()
    if len(s) < 120:
        raise ValueError("Generated JS scene code is too short.")
    if "renderEpisode" not in s:
        raise ValueError("Generated JS must define `window.renderEpisode = function(ctx, W, H, t, duration, data, kit) { ... }`.")
    for pat in FORBIDDEN_JS_PATTERNS:
        if re.search(pat, s):
            raise ValueError(f"Disallowed JS pattern detected: {pat}")

    # Syntax check via Node
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
        tf.write(s)
        tmp_js = tf.name
    try:
        chk = subprocess.run(["node", "--check", tmp_js], capture_output=True, text=True, timeout=15)
        if chk.returncode != 0:
            raise SyntaxError(f"node --check failed:\n{(chk.stderr or chk.stdout)[:500]}")
    finally:
        try:
            os.remove(tmp_js)
        except OSError:
            pass


def _extract_js_and_notes(raw_text: str) -> tuple[str, str]:
    text = str(raw_text or "").strip()
    notes = ""
    m_notes = re.search(r"DIRECTOR_NOTES\s*:\s*(.+?)(?:\n\s*```|\n\n|$)", text, flags=re.I | re.S)
    if m_notes:
        notes = re.sub(r"\s+", " ", m_notes.group(1)).strip()[:400]

    blocks = re.findall(r"```(?:javascript|js)?\s*\n(.*?)```", text, flags=re.I | re.S)
    if blocks:
        return notes, max(blocks, key=len).strip()

    if "renderEpisode" in text:
        idx = text.find("window.renderEpisode")
        if idx < 0:
            idx = text.find("function renderEpisode")
        if idx >= 0:
            return notes, text[idx:].strip()
    return notes, ""


def build_stage_html(scene_js: str, episode_data: dict[str, Any]) -> str:
    kit_js = STAGE_KIT_PATH.read_text(encoding="utf-8")
    data_json = json.dumps(episode_data, ensure_ascii=False).replace("</script>", "<\\/script>")
    safe_scene = scene_js.replace("</script>", "<\\/script>")
    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><style>
html, body {{ margin: 0; padding: 0; width: {WIDTH}px; height: {HEIGHT}px; overflow: hidden; background: #05070e; }}
canvas {{ display: block; width: {WIDTH}px; height: {HEIGHT}px; }}
</style></head>
<body>
<canvas id="stage" width="{WIDTH}" height="{HEIGHT}"></canvas>
<script>{kit_js}</script>
<script>window.__EPISODE_DATA__ = {data_json};</script>
<script>{safe_scene}</script>
<script>
(function() {{
  const canvas = document.getElementById("stage");
  const ctx = canvas.getContext("2d", {{ alpha: false }});
  const data = window.__EPISODE_DATA__;
  window.__renderFrameJpeg = function(t) {{
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalAlpha = 1;
    ctx.shadowBlur = 0;
    window.renderEpisode(ctx, {WIDTH}, {HEIGHT}, t, data.duration_sec, data, window.CinemaKit);
    return canvas.toDataURL("image/jpeg", 0.94).slice(23);
  }};
  window.__renderFramePng = function(t) {{
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalAlpha = 1;
    ctx.shadowBlur = 0;
    window.renderEpisode(ctx, {WIDTH}, {HEIGHT}, t, data.duration_sec, data, window.CinemaKit);
    return canvas.toDataURL("image/png").slice(22);
  }};
}})();
</script>
</body>
</html>"""


def preflight_render_keyframes(
    scene_js: str,
    episode_data: dict[str, Any],
    save_dir: str | None = None,
) -> tuple[list[bytes], dict[str, Any]]:
    """Renders 6 keyframe PNGs in headless Chrome to verify zero runtime errors, contrast, and motion."""
    from playwright.sync_api import sync_playwright

    html = build_stage_html(scene_js, episode_data)
    dur = float(episode_data["duration_sec"])
    stamps = [
        0.0,
        dur * 0.18,
        dur * 0.38,
        dur * 0.58,
        dur * 0.78,
        dur * 0.94,
    ]
    chrome = find_chrome_executable()
    launch_kwargs: dict[str, Any] = {"args": ["--no-sandbox", "--disable-dev-shm-usage"]}
    if chrome:
        launch_kwargs["executable_path"] = chrome

    errors: list[str] = []
    pngs: list[bytes] = []
    arrays: list[np.ndarray] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(**launch_kwargs)
        page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT})
        page.on("pageerror", lambda err: errors.append(f"pageerror: {err}"))
        page.on("console", lambda msg: errors.append(f"console.{msg.type}: {msg.text}") if msg.type == "error" else None)
        page.set_content(html, wait_until="load")

        if errors:
            browser.close()
            raise RuntimeError("JS load error(s): " + " | ".join(errors[:3]))

        for idx, ts in enumerate(stamps):
            b64 = page.evaluate("(t) => window.__renderFramePng(t)", float(ts))
            if errors:
                browser.close()
                raise RuntimeError(f"JS runtime error at t={ts:.2f}s: " + " | ".join(errors[:3]))
            raw = base64.b64decode(b64)
            pngs.append(raw)
            if save_dir:
                os.makedirs(save_dir, exist_ok=True)
                with open(os.path.join(save_dir, f"keyframe_{idx}_{ts:.2f}s.png"), "wb") as f:
                    f.write(raw)
            img = Image.open(io.BytesIO(raw)).convert("RGB")
            arrays.append(np.asarray(img, dtype=np.float32))
        browser.close()

    # Check visual contrast & inter-beat motion (including exact Frame 0 cover thumb-stop!)
    lumas = [float(a.mean()) for a in arrays]
    stds = [float(a.std()) for a in arrays]
    diffs = [float(np.abs(arrays[i + 1] - arrays[i]).mean()) for i in range(len(arrays) - 1)]
    min_std = min(stds)
    max_diff = max(diffs) if diffs else 0.0
    avg_diff = sum(diffs) / max(1, len(diffs))

    if stds[0] < 16.0:
        raise RuntimeError(f"Visual QA failed: Frame 0 (t=0.0s cover) is too dim/blank (std0={stds[0]:.1f}) — render hero centerpiece & headline at full alpha=1.0 immediately at t=0.0s!")
    if min_std < 12.0:
        raise RuntimeError(f"Visual QA failed: flat/blank keyframe detected (min_std={min_std:.1f}, lumas={[round(x,1) for x in lumas]})")
    if max_diff < 3.5 or avg_diff < 2.2:
        raise RuntimeError(f"Visual QA failed: scene looks frozen across beats (avg_diff={avg_diff:.2f}, max_diff={max_diff:.2f})")

    stats = {
        "timestamps": [round(x, 2) for x in stamps],
        "min_std": round(min_std, 1),
        "avg_diff": round(avg_diff, 2),
        "max_diff": round(max_diff, 2),
    }
    return pngs, stats


def _make_contact_sheet_b64(pngs: list[bytes]) -> str:
    """Combines 4 representative keyframes (0, 2, 4, 5) into a compact 720x1280 2x2 JPEG for Gemini Vision QA."""
    picks = [pngs[0], pngs[min(2, len(pngs)-1)], pngs[min(4, len(pngs)-1)], pngs[-1]]
    sheet = Image.new("RGB", (720, 1280), (5, 7, 14))
    coords = [(0, 0), (360, 0), (0, 640), (360, 640)]
    for raw, (ox, oy) in zip(picks, coords):
        im = Image.open(io.BytesIO(raw)).convert("RGB").resize((360, 640), Image.Resampling.LANCZOS)
        sheet.paste(im, (ox, oy))
    buf = io.BytesIO()
    sheet.save(buf, format="JPEG", quality=82)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _vision_art_director_check(engine: Any, pngs: list[bytes], episode_data: dict[str, Any]) -> tuple[bool, str]:
    """Multimodal Gemini Vision QA: inspects actual rendered keyframes before full 60fps render."""
    if engine is None:
        return True, "vision_skipped_no_engine"
    try:
        sheet_b64 = _make_contact_sheet_b64(pngs)
        prompt = f"""You are a ruthless Viral Short-Form Art Director reviewing 4 rendered keyframes (top-left=Frame 0 / t=0.0s feed cover hook, top-right=mid-early, bottom-left=climax, bottom-right=finale) of a 720x1280 vertical YouTube Short titled "{episode_data.get('title', '')}".
Check strictly for:
1. Does Frame 0 (top-left, t=0.0s) ALREADY display a bold, bright, scroll-stopping focal visual (NOT blank, NOT faded out from black)?
2. Are all visuals clean, expressive, high-contrast editorial motion graphics (NOT clipped off-screen, NOT messy overlapping text)?
3. Are the bottom kinetic captions clearly readable in the safe zone without colliding with central illustrations?
4. Do the 4 frames clearly progress visually across the story instead of looking identical?

Reply ONLY valid JSON:
{{"verdict": "PASS" or "FIX", "critique": "1 concise sentence explaining exact visual issue to fix if FIX, or what looks strong if PASS"}}"""
        res = engine.generate_json(
            prompt,
            use_search=False,
            temperature=0.2,
            timeout=60,
            inline_images=[("image/jpeg", sheet_b64)],
        )
        verdict = str(res.get("verdict") or "PASS").strip().upper()
        critique = str(res.get("critique") or "").strip()
        print(f"[VisionQA] verdict={verdict} | {critique}", flush=True)
        return (verdict != "FIX"), critique
    except Exception as exc:
        print(f"[VisionQA] Non-fatal skip: {exc}", flush=True)
        return True, f"vision_skipped:{exc}"


def generate_episode_scene_js(
    engine: Any,
    target_prompt: dict[str, Any],
    episode_data: dict[str, Any],
    insight_context: dict[str, Any] | None = None,
    self_rules: list[str] | None = None,
    save_keyframes_dir: str | None = None,
) -> tuple[str, str, int]:
    """
    Asks Gemini (strict 4-model policy) to author a 100% bespoke 60 FPS HTML5 Canvas scene script
    choreographed to the EXACT voice beat timestamps, with 3-attempt self-healing + Vision QA.
    """
    beats_compact = [
        {
            "index": b["index"],
            "start_sec": b["start_sec"],
            "end_sec": b["end_sec"],
            "spoken": b["spoken"],
            "visual_cue": b.get("visual_cue", ""),
            "sfx": b.get("sfx", ""),
            "mood": b.get("mood", ""),
        }
        for b in (episode_data.get("beats") or [])
    ]

    base_prompt = f"""You are an Elite Viral Short-Form Motion-Graphics Director (Kurzgesagt x Dan Koe x Apple Noir Editorial Cinema).
Write a **100% BESPOKE, SINGLE-USE** JavaScript renderer (`window.renderEpisode`) for this exact 720x1280 @ 60 FPS YouTube Short / Instagram Reel.

EPISODE BLUEPRINT:
- Title: {episode_data.get("title")}
- Pillar / Angle: {target_prompt.get("pillar", "human psychology")}
- Hook Line: {target_prompt.get("hook_line", "")}
- Visual Art Direction: {json.dumps(target_prompt.get("visual_direction") or target_prompt.get("visual_spec") or {}, ensure_ascii=False)}
- Debate / Comment Payoff: {episode_data.get("debate_question", "")}
- Total Duration: {episode_data.get("duration_sec")} seconds (60 FPS)
- Palette: accent={episode_data.get("accent")}, accent2={episode_data.get("accent2")}, hotColor={episode_data.get("hotColor")}

EXACT REAL VOICE-ALIGNED STORY BEATS (CHOREOGRAPH A DISTINCT, VIVID VISUAL SCENE FOR EVERY SINGLE BEAT!):
{json.dumps(beats_compact, indent=2, ensure_ascii=False)}

CHANNEL INSIGHTS & RULES:
{json.dumps({"winning_formulas": (insight_context or {}).get("winning_formulas", []), "self_rules": (self_rules or [])[:8]}, ensure_ascii=False)}

{CINEMA_KIT_CHEATSHEET}

NON-NEGOTIABLE CINEMA DIRECTIVES (HOW THIS HITS 1M+ VIEWS):
0. **INSTANT FRAME-0 SCROLL-STOP HOOK (`t = 0.0s` — ZERO FADE-IN FROM BLACK!)**: Frame 0 (`t = 0.0s`) doubles as the Instagram Reels feed thumbnail AND the YouTube Shorts first impression! Beat 0's hero centerpiece (`drawFaceScan`, `drawEye`, `drawMask`, `drawHeart`, `drawBrain`, `drawSplitCompare`, etc.) AND a punchy 2-4 word curiosity visual anchor (`drawBigHeadline` or `drawCard`) MUST render at **FULL OPACITY (`alpha = 1.0`, scale >= 0.92)** AT `t = 0.0s` — NEVER fade Beat 0 in from `0`!
1. **ZERO STATIC FRAMES — SILKY 60 FPS LIFE**: Every single frame must breathe, drift, pulse, zoom gently (`kit.withCamera`), and animate smoothly at 60 FPS. Use crisp cross-fades (`0.22s`) ONLY between Beat 0->1->2->3 (never at `t = 0.0s`) so scene transitions feel like After Effects!
2. **LITERAL VISUAL STORYTELLING PER BEAT**: Do NOT reuse the same visual across beats! Every beat in `data.beats` MUST render a bespoke visual scene matching its exact `visual_cue` & spoken idea (e.g., Beat 0 = hypnotic tracking eye, `drawFaceScan`, `drawMask`, or isolated figure in spotlight; Beat 1 = dark-mode `drawPhoneChat` with `"Seen"` receipt, `drawSplitCompare`, or social circle drifting apart; Beat 2 = glowing `drawBrain` firing hot amygdala sparks, `drawHeart`, `drawStatGauge`, `drawThoughtCloud`, `drawNetwork`, `drawECG`, `drawOpticalTarget`, or `drawClock`; Final Beat = punchy visual mirror + `drawCard` showing the core takeaway / interactive reveal!).
3. **STRICT SAFE-ZONE LAYOUT (ZERO COLLISIONS!)**:
   - Top badge: `kit.drawTopBadge(ctx, data.badge, data.accent, 1.0)` at `y = 74..112`.
   - Visual Theater Stage: Keep ALL figures, brains, phones, eyes, cards, and charts cleanly inside `y = 175 .. 835` and `x = 65 .. 655`.
   - Kinetic Word-Synced Captions: ALWAYS call `kit.drawKineticCaptions(ctx, data.words, t, {{ accent: data.accent, hotColor: data.hotColor, y: 978, emphasisWords: activeBeat.emphasis_words }})` OUTSIDE `withCamera` so subtitles stay rock-steady and crystal clear!
   - Top progress bar: ALWAYS call `kit.drawProgressBar(ctx, t, duration, data.accent)` and `kit.drawVignette(ctx, 0.52)`.
4. **ZERO RUNTIME BUGS**: Guard array indices (`beats[idx] || beats[beats.length - 1]`), never divide by zero, never pass negative radii to `ctx.arc()`, never use external URLs/images/fetch.
5. **SEAMLESS VISUAL LOOP**: In the final 0.35s, smoothly ease camera zoom/alpha toward the opening mood so the loop back to `t = 0` feels hypnotic!
6. **AUTHENTIC OPTICAL-ILLUSION INTEGRITY**: If the episode is an `interactive_mind_test` (such as Troxler fading), NEVER cheat by fading the peripheral blobs' opacity to 0% in JavaScript! Keep the fixation crosshair rock-steady and the soft Gaussian-feathered peripheral orbs completely stationary at steady soft opacity so the viewer's REAL retinal neural adaptation makes them vanish!

RESPONSE FORMAT:
First output ONE concise line:
DIRECTOR_NOTES: <2 sentences summarizing your beat-by-beat visual choreography>

Then output ONE fenced ```javascript code block defining `window.renderEpisode = function(ctx, W, H, t, duration, data, kit) {{ ... }};` (and any small local helper functions inside an IIFE or top-level). Nothing else after the code fence.
"""

    last_err = ""
    last_code = ""
    for attempt in range(1, 4):
        prompt = base_prompt
        if last_err:
            prompt += f"""

PREVIOUS ATTEMPT FAILED QA/REVIEW:
{last_err}

PREVIOUS CODE (FIX THE EXACT ISSUE ABOVE WHILE PRESERVING HIGH VISUAL CRAFT):
```javascript
{last_code[:12000]}
```
Return corrected DIRECTOR_NOTES + full fenced ```javascript code block."""

        raw = engine.generate_text(prompt, temperature=0.55 if attempt == 1 else 0.35, timeout=180)
        notes, js_code = _extract_js_and_notes(raw)
        last_code = js_code
        try:
            audit_scene_js(js_code)
            pngs, stats = preflight_render_keyframes(js_code, episode_data, save_dir=save_keyframes_dir)
            print(f"[CinemaDirector] Attempt {attempt} preflight PASS: {stats}", flush=True)
            # On attempt 1 or 2, run Multimodal Gemini Vision Art-Director check!
            if attempt < 3:
                v_ok, critique = _vision_art_director_check(engine, pngs, episode_data)
                if not v_ok:
                    last_err = f"Vision Art-Director Critique: {critique}"
                    continue
            return js_code, notes or "Bespoke 60fps Cinema Canvas choreography", attempt
        except Exception as exc:
            last_err = str(exc)
            print(f"[CinemaDirector] Attempt {attempt} failed QA: {last_err[:240]}", flush=True)

    raise RuntimeError(f"CinemaCanvas failed all 3 self-heal attempts. Last error: {last_err}")


def _render_chunk_worker(args: tuple[int, int, int, str, str, float]) -> str:
    """Renders frames [f_start, f_end) in an isolated headless Chrome instance directly into an H.264 segment."""
    chunk_idx, f_start, f_end, html_path, out_seg_path, fps_val = args
    from playwright.sync_api import sync_playwright

    chrome = find_chrome_executable()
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
        "-crf", "19",
        "-maxrate", "4800k",
        "-bufsize", "9600k",
        "-preset", "medium",
        "-colorspace", "bt709",
        "-color_primaries", "bt709",
        "-color_trc", "bt709",
        out_seg_path,
    ]

    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(**launch_kwargs)
            page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT})
            page.goto(f"file://{html_path}", wait_until="load")
            for f in range(f_start, f_end):
                t_sec = f / float(fps_val)
                b64 = page.evaluate("(t) => window.__renderFrameJpeg(t)", t_sec)
                proc.stdin.write(base64.b64decode(b64))
            browser.close()
    finally:
        if proc.stdin:
            try:
                proc.stdin.close()
            except Exception:
                pass

    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"FFmpeg segment {chunk_idx} failed with exit code {ret}")
    return out_seg_path


def render_episode_mp4(
    scene_js: str,
    episode_data: dict[str, Any],
    mastered_wav_path: str,
    out_mp4_path: str,
    workers: int | None = None,
) -> dict[str, Any]:
    """
    Renders exact deterministic 60.00 FPS 720x1280 MP4 using parallel headless Chrome workers,
    concatenates losslessly, muxes 48 kHz AAC stereo audio with +faststart, and verifies via ffprobe.
    """
    dur = float(episode_data["duration_sec"])
    total_frames = max(FPS * 10, int(round(dur * FPS)))
    n_workers = workers if workers is not None else min(3, max(1, os.cpu_count() or 1))
    if total_frames < 180:
        n_workers = 1

    t0 = time.perf_counter()
    work_dir = tempfile.mkdtemp(prefix="pravaah_cinema_")
    html_path = os.path.join(work_dir, "stage.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(build_stage_html(scene_js, episode_data))

    try:
        # Split frames into contiguous chunks
        chunk_size = math.ceil(total_frames / n_workers)
        tasks = []
        for idx in range(n_workers):
            s = idx * chunk_size
            e = min(total_frames, s + chunk_size)
            if s >= e:
                continue
            seg_path = os.path.join(work_dir, f"seg_{idx:02d}.mp4")
            tasks.append((idx, s, e, html_path, seg_path, float(FPS)))

        print(f"[CinemaRender] Rendering {total_frames} frames ({dur:.2f}s @ {FPS}fps) across {len(tasks)} Chrome worker(s)...", flush=True)
        if len(tasks) == 1:
            seg_paths = [_render_chunk_worker(tasks[0])]
        else:
            with ProcessPoolExecutor(max_workers=len(tasks)) as ex:
                seg_paths = list(ex.map(_render_chunk_worker, tasks))

        raw_video = os.path.join(work_dir, "raw_concat.mp4")
        if len(seg_paths) == 1:
            shutil.copy2(seg_paths[0], raw_video)
        else:
            list_file = os.path.join(work_dir, "concat.txt")
            with open(list_file, "w", encoding="utf-8") as f:
                for sp in seg_paths:
                    f.write(f"file '{sp}'\n")
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", list_file, "-c", "copy", raw_video],
                check=True,
            )

        # Mux with mastered 48 kHz stereo audio + Instagram/YouTube 60fps +faststart compliance
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-i", raw_video,
                "-i", mastered_wav_path,
                "-c:v", "copy",
                "-c:a", "aac",
                "-ar", "48000",
                "-ac", "2",
                "-b:a", "192k",
                "-shortest",
                "-video_track_timescale", "60000",
                "-movflags", "+faststart",
                out_mp4_path,
            ],
            check=True,
        )
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)

    # Hard ffprobe verification gate (Standing Rules #4 & #6: 720x1280, true 60 FPS, 48 kHz stereo audio!)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", out_mp4_path],
        capture_output=True, text=True, check=True,
    )
    info = json.loads(probe.stdout)
    streams = info.get("streams") or []
    v_s = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_s = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not v_s or not a_s:
        raise RuntimeError("Post-mux QA failed: missing video or audio stream.")

    def _rate(rs):
        s = str(rs or "0/1")
        if "/" in s:
            n, d = s.split("/", 1)
            return float(n or 0) / float(d or 1) if float(d or 0) > 0 else 0.0
        return float(s or 0)

    pw, ph = int(v_s.get("width") or 0), int(v_s.get("height") or 0)
    afps, rfps = _rate(v_s.get("avg_frame_rate")), _rate(v_s.get("r_frame_rate"))
    asr = int(a_s.get("sample_rate") or 0)
    ach = int(a_s.get("channels") or 0)
    if pw != WIDTH or ph != HEIGHT or afps < 59.5 or rfps < 59.5 or asr != 48000 or ach != 2:
        raise RuntimeError(
            f"Post-mux QA failed: expected {WIDTH}x{HEIGHT}@60fps + 48000Hz/2ch, "
            f"got {pw}x{ph}@avg={afps:.2f}/r={rfps:.2f} + {asr}Hz/{ach}ch"
        )

    elapsed = time.perf_counter() - t0
    size_mb = os.path.getsize(out_mp4_path) / (1024 * 1024)
    meta = {
        "width": pw,
        "height": ph,
        "avg_fps": round(afps, 2),
        "r_fps": round(rfps, 2),
        "sample_rate": asr,
        "channels": ach,
        "duration_sec": round(float(info.get("format", {}).get("duration") or dur), 2),
        "size_mb": round(size_mb, 2),
        "render_elapsed_sec": round(elapsed, 1),
    }
    print(f"[CinemaRender QA PASS] {out_mp4_path}: {meta}", flush=True)
    return meta
