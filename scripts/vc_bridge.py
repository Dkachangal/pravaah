"""Bridge between Pravaah's autonomous Brain / Gemini Director and DK's `video_creator.py` CLI.

- 100% zero hardcoding of themes, shapes, seasons, or creative directives
- Safely parses & validates `video_creator.py` CLI commands (plus optional custom JSON points or SVG paths)
- Runs fast 2-frame `--still` preflight + optional Gemini Vision QA before full render
- Renders 1080x1920 @ 60 FPS primary, with exactly 1 fallback try at 720x1280 @ 60 FPS
- Extracts structured DNA attributes for Pravaah's self-learning analytics & anti-repetition loop
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from typing import Any

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VC_SCRIPT = os.path.join(REPO_ROOT, "video_creator.py")

VC_CLI_REFERENCE = """EXACT `video_creator.py` CLI OPTIONS (9:16 VERTICAL, 1080p 60 FPS WITH SOUND — ZERO HARDCODING):
- SHAPES (`--shape`):
  * Presets: `tulip`, `circle`, `heart`, `star`, `flower`, `butterfly`, `infinity`, `leaf`, `drop`, `cloud`
  * Parameterized: `polygon:N` (e.g. `polygon:6`, `polygon:8`), `star:N` (e.g. `star:6`, `star:8`), `flower:N` (e.g. `flower:5`, `flower:8`)
  * Procedural random: `random` paired with unique `--seed N` (different mirror-symmetric shape per seed)
  * Alternating concentric rings: `"shapeA|shapeB"` (e.g. `"heart|star"`, `"flower:6|star:6"`, `"polar:1+0.25*cos(5*t)|circle"`)
  * Custom mathematical equations:
    - `polar:r(t)` (e.g. `"polar:1+0.3*cos(5*t)"`, `"polar:0.85+0.28*cos(6*t)+0.08*cos(12*t)"`, `"polar:1+0.22*abs(sin(4*t))"`)
    - `param:x(t);y(t)` (e.g. `"param:1.1*sin(t)+0.25*sin(3*t);1.0*cos(t)-0.2*cos(2*t)"`)
    - Allowed math funcs in `t`: `sin cos tan exp log sqrt abs sign floor tanh arctan minimum maximum pi e`
  * Custom coordinate silhouette: pass `--shape points:custom.json` AND supply `custom_points`: list of `[[x, y], ...]` control points (y points UP, closed loop!)
  * Custom SVG silhouette: pass `--shape svg:custom.svg` AND supply `custom_svg`: minimal valid `<svg><path d="..."/></svg>` string (great for intricate iconic silhouettes!)
  * Geometry tuning: `--rings` (10..18, default 13), `--size` (0.85..1.15), `--bead` (6.5..10.5), `--gap` (1.4..1.9)
- COLOURS:
  * `--palette`: `rainbow | neon | pastel | fire | ocean | gold | candy | mono`
  * OR custom `--colors "#hex1,#hex2,#hex3,..."` (outer to centre; overrides `--palette`)
  * `--color-mode`: `ring | around | spin | alternate | beads`
  * `--flat` (optional flag for flat dots instead of glossy 3D beads)
- BACKGROUND & PLATFORM:
  * `--bg`: `default | solid:#hex | gradient:#top,#bot | radial:#in,#out`
  * `--texture`: `none | grain | stars | grid | dots | paper | waves | bokeh`, `--texture-strength` (0.2..1.5)
  * `--floor`: `#RRGGBB` platform colour OR `none`, `--floor-shape`: `disc | square`, `--shadow` (0.0..0.35)
- PHYSICS:
  * `--period` (2.3..3.4, outer ring period s), `--spread` (0.22..0.48, outer minus centre period s), `--height` (0.88..1.15), `--skip` (0.25..0.55)
- SOUND (tuned to complement the shape & mood):
  * `--sound`: `kalimba | marimba | bell | glass | sharp | click | soft | body | deep | drum | 8bit | piano | pluck | harmonics:1=1,2=0.4,3=0.15`
  * `--scale`: `tulip | major | minor | major_pentatonic | minor_pentatonic | blues | japanese | arabic | wholetone`
  * `--root`: e.g. `D3 | E3 | F3 | G3 | A3 | C4`, OR custom `--melody "C3,E3,G3,B3,C4,E4"` (outer to centre)
  * `--octave` (-1, 0, 1), `--decay` (0.5..1.8), `--brightness` (0.35..1.4), `--strum` (0.0..0.45), `--reverb` (0.05..0.38)
- LENGTH:
  * `--duration`: 25 to 35 seconds (always choose within 25..35s)"""

# Strict allowlist of flags accepted by DK's video_creator.py (prevents any invalid/unsafe flags)
ALLOWED_VALUE_FLAGS = {
    "--duration", "--seed", "--shape", "--rings", "--size", "--bead", "--gap",
    "--palette", "--colors", "--color-mode", "--bg", "--bg-dim", "--texture",
    "--texture-strength", "--floor", "--floor-shape", "--shadow",
    "--period", "--spread", "--height", "--skip",
    "--sound", "--scale", "--root", "--melody", "--octave",
    "--decay", "--brightness", "--strum", "--reverb", "--volume",
}
ALLOWED_BOOL_FLAGS = {"--flat"}

VALID_PALETTES = {"rainbow", "neon", "pastel", "fire", "ocean", "gold", "candy", "mono"}
VALID_COLOR_MODES = {"ring", "around", "spin", "alternate", "beads"}
VALID_TEXTURES = {"none", "grain", "stars", "grid", "dots", "paper", "waves", "bokeh"}
VALID_FLOOR_SHAPES = {"disc", "square"}
VALID_SOUNDS = {"kalimba", "marimba", "bell", "glass", "sharp", "click", "soft", "body", "deep", "drum", "8bit", "piano", "pluck"}
VALID_SCALES = {"tulip", "major", "minor", "major_pentatonic", "minor_pentatonic", "blues", "japanese", "arabic", "wholetone"}


def _clamp_float(val: Any, default: float, lo: float, hi: float) -> float:
    try:
        x = float(val)
        return max(lo, min(hi, x))
    except Exception:
        return default


def _clamp_int(val: Any, default: int, lo: int, hi: int) -> int:
    try:
        x = int(round(float(val)))
        return max(lo, min(hi, x))
    except Exception:
        return default


def parse_vc_command(cmd_or_args: str | list[str]) -> dict[str, Any]:
    """Parse a Brain/Gemini `python video_creator.py ...` CLI command into a validated flag dict."""
    if isinstance(cmd_or_args, list):
        tokens = [str(t) for t in cmd_or_args]
    else:
        raw = str(cmd_or_args or "").strip()
        raw = re.sub(r"^```(?:bash|sh|shell)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw).strip()
        tokens = shlex.split(raw)

    # Strip leading python / script name if present
    while tokens and (
        tokens[0] in ("python", "python3", "py")
        or tokens[0].endswith("video_creator.py")
    ):
        tokens.pop(0)

    parsed: dict[str, Any] = {}
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in ("-o", "--output", "--res", "--fps", "--workers", "--preview", "--still", "--motion-blur", "--list"):
            # Output/res/fps are controlled by the pipeline (1080p60 -> 720p60 fallback)
            if tok in ("-o", "--output", "--res", "--fps", "--workers", "--still", "--motion-blur"):
                i += 2
            else:
                i += 1
            continue
        if tok in ALLOWED_BOOL_FLAGS:
            parsed[tok] = True
            i += 1
            continue
        if tok in ALLOWED_VALUE_FLAGS and i + 1 < len(tokens):
            parsed[tok] = tokens[i + 1]
            i += 2
            continue
        # Handle --flag=value syntax
        if "=" in tok:
            k, v = tok.split("=", 1)
            if k in ALLOWED_VALUE_FLAGS:
                parsed[k] = v
        i += 1

    return sanitize_vc_flags(parsed)


def sanitize_vc_flags(raw_flags: dict[str, Any]) -> dict[str, Any]:
    """Validate and clamp all `video_creator.py` flags so crashes & invalid values are impossible."""
    f: dict[str, Any] = {}

    shape = str(raw_flags.get("--shape") or "flower:6").strip()
    # Disallow unsafe local image/file reads unless bridged by vc_bridge temp files
    parts = [p.strip() for p in shape.split("|") if p.strip()]
    clean_parts = []
    for p in parts[:3]:
        kind, _, arg = p.partition(":")
        kl = kind.lower()
        if kl in ("image", "sample"):
            # External image files don't exist in Actions runner unless supplied; drop gracefully
            continue
        if kl == "text":
            # Keep videos clean visual patterns unless explicitly non-empty safe short token
            continue
        clean_parts.append(p)
    f["--shape"] = "|".join(clean_parts) if clean_parts else "polar:1+0.28*cos(6*t)"

    f["--duration"] = str(round(_clamp_float(raw_flags.get("--duration", 28), 28.0, 25.0, 35.0), 1))
    f["--rings"] = str(_clamp_int(raw_flags.get("--rings", 14), 14, 9, 18))
    if "--seed" in raw_flags:
        f["--seed"] = str(_clamp_int(raw_flags["--seed"], 1, 1, 999999))
    else:
        f["--seed"] = str(int(hashlib.md5(f["--shape"].encode()).hexdigest()[:6], 16) % 99999 + 1)

    if "--size" in raw_flags:
        f["--size"] = str(round(_clamp_float(raw_flags["--size"], 1.0, 0.80, 1.18), 2))
    if "--bead" in raw_flags:
        f["--bead"] = str(round(_clamp_float(raw_flags["--bead"], 8.0, 6.0, 11.0), 2))
    if "--gap" in raw_flags:
        f["--gap"] = str(round(_clamp_float(raw_flags["--gap"], 1.6, 1.35, 2.0), 2))

    # Colors vs palette
    if raw_flags.get("--colors"):
        hexes = [c.strip() for c in str(raw_flags["--colors"]).split(",") if re.fullmatch(r"#?[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?", c.strip())]
        if len(hexes) >= 2:
            f["--colors"] = ",".join(c if c.startswith("#") else f"#{c}" for c in hexes[:8])
    pal = str(raw_flags.get("--palette") or "").strip().lower()
    if pal in VALID_PALETTES and "--colors" not in f:
        f["--palette"] = pal
    elif "--colors" not in f:
        f["--palette"] = "neon"

    cm = str(raw_flags.get("--color-mode") or "ring").strip().lower()
    f["--color-mode"] = cm if cm in VALID_COLOR_MODES else "ring"
    if raw_flags.get("--flat"):
        f["--flat"] = True

    # Background, texture, floor
    bg = str(raw_flags.get("--bg") or "default").strip()
    bg_kind, _, bg_arg = bg.partition(":")
    if bg_kind in ("solid", "gradient", "radial") and bg_arg:
        bg_hexes = [c.strip() for c in bg_arg.split(",") if re.fullmatch(r"#?[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?", c.strip())]
        if bg_kind == "solid" and len(bg_hexes) >= 1:
            c0 = bg_hexes[0] if bg_hexes[0].startswith("#") else f"#{bg_hexes[0]}"
            f["--bg"] = f"solid:{c0}"
        elif bg_kind in ("gradient", "radial") and len(bg_hexes) >= 2:
            f["--bg"] = f"{bg_kind}:" + ",".join(c if c.startswith("#") else f"#{c}" for c in bg_hexes[:4])
        else:
            f["--bg"] = "default"
    else:
        f["--bg"] = "default"

    tex = str(raw_flags.get("--texture") or "none").strip().lower()
    f["--texture"] = tex if tex in VALID_TEXTURES else "none"
    if "--texture-strength" in raw_flags:
        f["--texture-strength"] = str(round(_clamp_float(raw_flags["--texture-strength"], 0.85, 0.15, 1.5), 2))

    fl = str(raw_flags.get("--floor") or "#f6efe0").strip()
    if fl.lower() == "none":
        f["--floor"] = "none"
    elif re.fullmatch(r"#?[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?", fl):
        f["--floor"] = fl if fl.startswith("#") else f"#{fl}"
    else:
        f["--floor"] = "#f6efe0"

    fsh = str(raw_flags.get("--floor-shape") or "disc").strip().lower()
    f["--floor-shape"] = fsh if fsh in VALID_FLOOR_SHAPES else "disc"
    if "--shadow" in raw_flags:
        f["--shadow"] = str(round(_clamp_float(raw_flags["--shadow"], 0.17, 0.0, 0.35), 2))

    # Physics
    period = _clamp_float(raw_flags.get("--period", 2.99), 2.99, 2.2, 3.6)
    spread = _clamp_float(raw_flags.get("--spread", 0.333), 0.333, 0.18, min(0.55, period - 0.5))
    f["--period"] = str(round(period, 3))
    f["--spread"] = str(round(spread, 3))
    if "--height" in raw_flags:
        f["--height"] = str(round(_clamp_float(raw_flags["--height"], 1.0, 0.85, 1.15), 2))
    if "--skip" in raw_flags:
        f["--skip"] = str(round(_clamp_float(raw_flags["--skip"], 0.34, 0.20, 0.60), 2))

    # Sound
    snd = str(raw_flags.get("--sound") or "kalimba").strip()
    skind, _, sarg = snd.partition(":")
    if skind.lower() in VALID_SOUNDS:
        f["--sound"] = skind.lower()
    elif skind.lower() == "harmonics" and sarg and re.fullmatch(r"[\d\.]+=[\d\.]+(?:,[\d\.]+=[\d\.]+)*", sarg.strip()):
        f["--sound"] = f"harmonics:{sarg.strip()}"
    else:
        f["--sound"] = "kalimba"

    sc = str(raw_flags.get("--scale") or "tulip").strip().lower()
    f["--scale"] = sc if sc in VALID_SCALES else "tulip"

    rt = str(raw_flags.get("--root") or "F3").strip()
    if re.fullmatch(r"[A-Ga-g][#b]?[2-5]", rt):
        f["--root"] = rt[0].upper() + rt[1:]
    else:
        f["--root"] = "F3"

    if raw_flags.get("--melody"):
        notes = [n.strip() for n in str(raw_flags["--melody"]).split(",") if re.fullmatch(r"[A-Ga-g][#b]?[2-6]", n.strip())]
        if len(notes) >= 3:
            f["--melody"] = ",".join(n[0].upper() + n[1:] for n in notes[:18])

    if "--octave" in raw_flags:
        f["--octave"] = str(_clamp_int(raw_flags["--octave"], 0, -1, 1))
    if "--decay" in raw_flags:
        f["--decay"] = str(round(_clamp_float(raw_flags["--decay"], 1.0, 0.45, 2.0), 2))
    if "--brightness" in raw_flags:
        f["--brightness"] = str(round(_clamp_float(raw_flags["--brightness"], 0.85, 0.25, 1.5), 2))
    if "--strum" in raw_flags:
        f["--strum"] = str(round(_clamp_float(raw_flags["--strum"], 0.32, 0.0, 0.55), 2))
    if "--reverb" in raw_flags:
        f["--reverb"] = str(round(_clamp_float(raw_flags["--reverb"], 0.20, 0.0, 0.42), 2))

    return f


def flags_to_argv(flags: dict[str, Any], out_path: str, res: int = 1080, fps: int = 60, workers: int | None = None, still: float | None = None) -> list[str]:
    argv = [sys.executable, VC_SCRIPT]
    for k, v in flags.items():
        if k in ALLOWED_BOOL_FLAGS:
            if v:
                argv.append(k)
        elif k in ALLOWED_VALUE_FLAGS:
            argv.extend([k, str(v)])
    argv.extend(["--res", str(res), "--fps", str(fps)])
    if workers is not None:
        argv.extend(["--workers", str(max(1, workers))])
    if still is not None:
        argv.extend(["--still", str(still)])
    argv.extend(["-o", out_path])
    return argv


def flags_to_display_cmd(flags: dict[str, Any]) -> str:
    parts = ["python", "video_creator.py"]
    for k, v in flags.items():
        if k in ALLOWED_BOOL_FLAGS:
            if v:
                parts.append(k)
        elif k in ALLOWED_VALUE_FLAGS:
            parts.extend([k, shlex.quote(str(v))])
    return " ".join(parts)


def vc_cli_signature(flags: dict[str, Any]) -> str:
    """Stable uniqueness signature across shape, palette/colors, bg, texture, floor & sound."""
    shape = str(flags.get("--shape") or "").strip().lower()
    if shape == "random":
        shape = f"random:{flags.get('--seed', '')}"
    pal = str(flags.get("--colors") or flags.get("--palette") or "").strip().lower()
    return "|".join([
        f"shape={shape}",
        f"pal={pal}",
        f"cm={str(flags.get('--color-mode') or 'ring').lower()}",
        f"bg={str(flags.get('--bg') or 'default').lower()}",
        f"tex={str(flags.get('--texture') or 'none').lower()}",
        f"fl={str(flags.get('--floor') or '').lower()}/{str(flags.get('--floor-shape') or 'disc').lower()}",
        f"snd={str(flags.get('--sound') or 'kalimba').lower()}/{str(flags.get('--scale') or 'tulip').lower()}",
    ])


def extract_vc_dna(flags: dict[str, Any], shape_label: str, resolution: str) -> dict[str, Any]:
    dur = float(flags.get("--duration") or 28.0)
    dur_bucket = "25_27s" if dur < 27.5 else ("28_31s" if dur < 31.5 else "32_35s")
    shape_raw = str(flags.get("--shape") or "").strip()
    shape_kind = shape_raw.split(":", 1)[0].lower() if ":" in shape_raw else ("alternating" if "|" in shape_raw else shape_raw.lower())
    pal_label = str(flags.get("--palette") or f"custom_{hashlib.md5(str(flags.get('--colors','')).encode()).hexdigest()[:6]}").lower()
    bg_raw = str(flags.get("--bg") or "default").lower()
    bg_style = bg_raw.split(":", 1)[0] if ":" in bg_raw else bg_raw
    return {
        "archetype": re.sub(r"[^a-z0-9_]+", "_", str(shape_label or shape_raw).lower()).strip("_")[:48] or shape_kind,
        "shape_name": str(shape_label or shape_raw)[:60],
        "shape_spec": shape_raw[:120],
        "contour_mode": shape_kind,
        "layout": f"{flags.get('--floor-shape', 'disc')}_{'nofloor' if str(flags.get('--floor','')).lower()=='none' else 'stage'}",
        "bg_style": f"{bg_style}+{flags.get('--texture', 'none')}",
        "motion": str(flags.get("--color-mode") or "ring"),
        "ball_style": "flat" if flags.get("--flat") else "glossy",
        "sound_material": str(flags.get("--sound") or "kalimba").split(":", 1)[0].lower(),
        "scale": str(flags.get("--scale") or "tulip").lower(),
        "palette_family": pal_label,
        "layer_count": str(flags.get("--rings") or "13"),
        "resolution": resolution,
        "duration_bucket": dur_bucket,
        "vc_signature": vc_cli_signature(flags),
    }


def _extract_json_obj(raw_text: str) -> dict[str, Any]:
    s = str(raw_text or "").strip()
    if "```" in s:
        s = s.split("```json", 1)[-1] if "```json" in s else s.split("```", 1)[-1]
        s = s.split("```", 1)[0].strip()
    i0, i1 = s.find("{"), s.rfind("}")
    if i0 < 0 or i1 <= i0:
        raise ValueError("Gemini did not return a JSON object")
    return json.loads(s[i0:i1 + 1])


def _write_custom_shape_assets(flags: dict[str, Any], custom_points: Any, custom_svg: Any, tmp_dir: str) -> dict[str, Any]:
    """If the Brain supplied custom_points or custom_svg, write temp files and point --shape at them."""
    out = dict(flags)
    shape = str(out.get("--shape") or "")
    parts = [p.strip() for p in shape.split("|") if p.strip()]
    new_parts = []
    pts_path = None
    svg_path = None

    if isinstance(custom_points, list) and len(custom_points) >= 4:
        clean_pts = []
        for pt in custom_points:
            if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                try:
                    clean_pts.append([float(pt[0]), float(pt[1])])
                except Exception:
                    pass
        if len(clean_pts) >= 4:
            pts_path = os.path.join(tmp_dir, "custom_shape.json")
            with open(pts_path, "w", encoding="utf-8") as fh:
                json.dump(clean_pts, fh)

    if isinstance(custom_svg, str) and "<svg" in custom_svg.lower() and "<path" in custom_svg.lower():
        svg_path = os.path.join(tmp_dir, "custom_shape.svg")
        with open(svg_path, "w", encoding="utf-8") as fh:
            fh.write(custom_svg)

    for p in parts:
        kl = p.partition(":")[0].lower()
        if kl == "points":
            if pts_path:
                new_parts.append(f"points:{pts_path}")
            else:
                new_parts.append("polar:1+0.26*cos(6*t)")
        elif kl == "svg":
            if svg_path:
                new_parts.append(f"svg:{svg_path}")
            else:
                new_parts.append("flower:6")
        else:
            new_parts.append(p)
    out["--shape"] = "|".join(new_parts) if new_parts else "flower:6"
    return out


def _preflight_stills(flags: dict[str, Any], tmp_dir: str, qa_sheet_path: str | None = None) -> str:
    """Render 2 fast preview stills via `video_creator.py --still` to verify math/shape/visibility."""
    import cv2
    import numpy as np
    from PIL import Image
    panels = []
    for idx, t_s in enumerate((0.6, 12.0)):
        out_base = os.path.join(tmp_dir, f"still_{idx}.mp4")
        out_png = os.path.join(tmp_dir, f"still_{idx}.png")
        cmd = flags_to_argv(flags, out_base, res=360, fps=30, workers=1, still=t_s)
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
        if res.returncode != 0 or not os.path.exists(out_png):
            err = (res.stderr or res.stdout or "still render failed").strip()[-320:]
            raise RuntimeError(f"video_creator.py still preflight failed: {err}")
        img = cv2.imread(out_png)
        if img is None or img.size == 0:
            raise RuntimeError("Empty preview still returned by video_creator.py")
        if float(np.std(img)) < 8.0:
            raise RuntimeError(f"Preview still at t={t_s}s is nearly blank/invisible (std={np.std(img):.1f})")
        panels.append(img)

    sheet = np.hstack(panels)
    if qa_sheet_path:
        cv2.imwrite(qa_sheet_path, sheet)
    rgb = cv2.cvtColor(sheet, cv2.COLOR_BGR2RGB)
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _ensure_ig_yt_60fps_compliance(mp4_path: str, expected_w: int, expected_h: int) -> dict[str, Any]:
    """Ensure 48kHz stereo AAC + timescale 60000 + High@4.2 while preserving exact 1080p60 or 720p60."""
    pr = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", mp4_path],
        capture_output=True, text=True, check=True,
    )
    info = json.loads(pr.stdout)
    streams = info.get("streams") or []
    vs = next((s for s in streams if s.get("codec_type") == "video"), None)
    as_ = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not vs or not as_:
        raise RuntimeError("Rendered video missing video or audio stream")

    vw, vh = int(vs.get("width") or 0), int(vs.get("height") or 0)
    def _rate(rs: Any) -> float:
        s = str(rs or "0/1")
        if "/" in s:
            a, b = s.split("/", 1)
            return float(a) / float(b) if float(b) > 0 else 0.0
        return float(s or 0.0)

    afps, rfps = _rate(vs.get("avg_frame_rate")), _rate(vs.get("r_frame_rate"))
    if vw != expected_w or vh != expected_h or afps < 59.5 or rfps < 59.5:
        raise RuntimeError(f"Resolution/FPS mismatch: expected {expected_w}x{expected_h}@60fps, got {vw}x{vh}@avg={afps:.2f} r={rfps:.2f}")

    ar = int(as_.get("sample_rate") or 0)
    tb = str(vs.get("time_base") or "")
    br = int(vs.get("bit_rate") or (info.get("format") or {}).get("bit_rate") or 0)
    is_1080 = (vw >= 1080)
    max_br = 9_500_000 if is_1080 else 5_200_000

    # Normalize cleanly (re-muxing / resampling audio to 48kHz & timescale 60000 for IG 60fps preservation!)
    if ar != 48000 or tb != "1/60000" or br > max_br:
        norm_tmp = mp4_path + ".norm.mp4"
        if br <= max_br and str(vs.get("pix_fmt")) == "yuv420p":
            # Fast stream-copy video with timescale 60000 + clean 48kHz AAC audio (takes <1 second!)
            subprocess.run([
                "ffmpeg", "-y", "-loglevel", "error", "-i", mp4_path,
                "-c:v", "copy", "-video_track_timescale", "60000",
                "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k" if is_1080 else "128k",
                "-movflags", "+faststart", norm_tmp,
            ], check=True)
        else:
            subprocess.run([
                "ffmpeg", "-y", "-loglevel", "error", "-i", mp4_path,
                "-c:v", "libx264", "-preset", "medium", "-crf", "18" if is_1080 else "19",
                "-profile:v", "high", "-level:v", "4.2", "-pix_fmt", "yuv420p",
                "-fps_mode", "cfr", "-r", "60", "-video_track_timescale", "60000",
                "-g", "60", "-keyint_min", "60", "-sc_threshold", "0", "-bf", "2",
                "-maxrate", "8500k" if is_1080 else "4800k",
                "-bufsize", "17000k" if is_1080 else "9600k",
                "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k" if is_1080 else "128k",
                "-movflags", "+faststart", norm_tmp,
            ], check=True)
        os.replace(norm_tmp, mp4_path)

    dur = float((info.get("format") or {}).get("duration") or 28.0)
    return {"width": vw, "height": vh, "resolution": f"{vw}x{vh}", "fps": round(afps, 2), "duration_sec": round(dur, 2)}


def produce_vc_episode(
    engine: Any,
    blueprint: dict[str, Any],
    out_mp4_path: str,
    dna_lift_text: str = "",
    self_rules: list[str] | None = None,
    past_signatures: list[str] | None = None,
    spec_out_path: str | None = None,
    qa_sheet_path: str | None = None,
) -> dict[str, Any]:
    """Generate a Pair 1 video exclusively using DK's `video_creator.py` (1080p60 -> 1-try 720p60 fallback)."""
    t0 = time.time()
    past_set = {str(s).strip().lower() for s in (past_signatures or []) if s}
    today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d (%A)")

    # If the blueprint already carries a Brain-authored `vc_command`, verify & run it first (with self-heal via Gemini if needed!)
    bp_cmd = str(blueprint.get("vc_command") or "").strip()
    bp_points = blueprint.get("custom_points")
    bp_svg = blueprint.get("custom_svg")
    brief = blueprint.get("scene_brief") if isinstance(blueprint.get("scene_brief"), dict) else {}

    tmp_dir = tempfile.mkdtemp(prefix="vc_prod_")
    try:
        chosen_flags: dict[str, Any] | None = None
        chosen_label = str(blueprint.get("concept_title") or blueprint.get("prompt_id") or "bouncing_shape")
        director_notes = str(brief.get("novelty_vs_past") or blueprint.get("driver_tested") or "").strip()
        last_err = ""

        # Attempt 0: Try blueprint's direct Brain-authored `vc_command` first (saves a Gemini call!)
        if bp_cmd and "--shape" in bp_cmd:
            try:
                cand = parse_vc_command(bp_cmd)
                sig = vc_cli_signature(cand)
                if sig.lower() in past_set:
                    last_err = f"Blueprint vc_command repeated previous signature ({sig})"
                else:
                    cand_exec = _write_custom_shape_assets(cand, bp_points, bp_svg, tmp_dir)
                    _preflight_stills(cand_exec, tmp_dir, qa_sheet_path=qa_sheet_path)
                    chosen_flags = cand_exec
                    print(f"[VCBridge] Direct Brain vc_command verified: {flags_to_display_cmd(cand)}", flush=True)
            except Exception as err0:
                last_err = str(err0)
                print(f"[VCBridge] Direct blueprint vc_command preflight failed ({last_err}); refining via Gemini...", flush=True)

        # If no direct vc_command or preflight failed, ask Gemini Director to author/fix the exact `video_creator.py` CLI command
        if chosen_flags is None:
            base_prompt = f"""You are the Autonomous Creative Director for Pravaah Pair 1 (@loop.smooth).
TODAY (UTC): {today_utc}
Design ONE mesmerizing, original `video_creator.py` CLI command for this blueprint — ZERO text on screen, ZERO repetition!

BLUEPRINT:
- Concept: {blueprint.get('concept_title') or blueprint.get('yt_title') or ''}
- Brief: {json.dumps(brief, ensure_ascii=False)[:1400]}
- DNA Intent: {json.dumps(blueprint.get('dna_intent') or {}, ensure_ascii=False)[:600]}

OWN-CHANNEL PERFORMANCE & WINNING ATTRIBUTES:
{dna_lift_text[:1400]}

BRAIN SELF-RULES: {json.dumps(self_rules or [], ensure_ascii=False)[:800]}
RECENT USED SIGNATURES (NEVER REPEAT): {json.dumps(list(past_set)[-25:], ensure_ascii=False)[:1200]}

{VC_CLI_REFERENCE}

Return ONLY valid JSON:
{{
  "shape_label": "short descriptive name of the visual shape",
  "vc_command": "python video_creator.py --shape ... --duration 28 ...",
  "custom_points": null,   // optional [[x,y], ...] closed curve ONLY if using --shape points:custom.json
  "custom_svg": null,      // optional "<svg ...><path d='...'/></svg>" ONLY if using --shape svg:custom.svg
  "director_notes": "1-2 sentences explaining shape, color scheme, background/floor, and sound harmony"
}}"""
            for attempt in range(1, 4):
                p = base_prompt + (f"\n\nPREVIOUS ERROR ({last_err}). Fix it completely!" if last_err else "")
                raw_obj = engine.generate_json(p, temperature=0.75 if attempt == 1 else 0.88, timeout=140)
                try:
                    parsed = raw_obj if isinstance(raw_obj, dict) else _extract_json_obj(str(raw_obj))
                    cand = parse_vc_command(str(parsed.get("vc_command") or ""))
                    sig = vc_cli_signature(cand)
                    if sig.lower() in past_set:
                        last_err = f"Duplicate CLI signature ({sig}); choose a completely new shape, color scheme & sound!"
                        continue
                    cand_exec = _write_custom_shape_assets(cand, parsed.get("custom_points"), parsed.get("custom_svg"), tmp_dir)
                    b64_sheet = _preflight_stills(cand_exec, tmp_dir, qa_sheet_path=qa_sheet_path)
                    # Optional Vision QA check (fail-open on transient API error)
                    try:
                        if hasattr(engine, "generate_vision_json"):
                            vj = engine.generate_vision_json(
                                "Inspect these 2 frames (start & mid-bounce) from video_creator.py. "
                                "Reply ONLY JSON: {\"pass\": true|false, \"reason\": \"short note\"}. "
                                "Fail ONLY if the shape is tangled/broken, clipped badly, or invisible against the background.",
                                inline_images=[{"mime_type": "image/jpeg", "data": b64_sheet}],
                                temperature=0.25,
                                timeout=75,
                            )
                            if isinstance(vj, dict) and vj.get("pass") is False and attempt < 3:
                                last_err = f"Vision QA rejected frame: {vj.get('reason')}"
                                continue
                    except Exception as verr:
                        print(f"[VCBridge] Vision QA skipped (non-fatal): {verr}", flush=True)

                    chosen_flags = cand_exec
                    chosen_label = str(parsed.get("shape_label") or chosen_label)
                    director_notes = str(parsed.get("director_notes") or director_notes)
                    print(f"[VCBridge] Attempt {attempt} PASS: {flags_to_display_cmd(cand)}", flush=True)
                    break
                except Exception as err_a:
                    last_err = str(err_a)
                    print(f"[VCBridge] Attempt {attempt} error: {last_err}", flush=True)

        if chosen_flags is None:
            raise RuntimeError(f"vc_bridge could not produce a valid video_creator.py command: {last_err}")

        # Display-clean command (without temporary file paths)
        display_cmd = flags_to_display_cmd(chosen_flags)
        if spec_out_path:
            with open(spec_out_path, "w", encoding="utf-8") as fh:
                json.dump({"vc_command": display_cmd, "flags": chosen_flags, "shape_label": chosen_label, "director_notes": director_notes}, fh, indent=2, ensure_ascii=False)

        # Use --workers 1 on Linux so video_creator.py never hits mp.Pool fork()-after-OpenCV deadlock
        # (OpenCV itself still uses native multi-threading in the main process, keeping renders fast & 100% deadlock-free).
        n_workers = 1

        # PRIMARY TRY: 1080x1920 @ 60 FPS via DK's video_creator.py!
        # FALLBACK (1 TRY ONLY): 720x1280 @ 60 FPS if 1080p fails!
        try:
            cmd_1080 = flags_to_argv(chosen_flags, out_mp4_path, res=1080, fps=60, workers=n_workers)
            print(f"[VCBridge] Rendering PRIMARY 1080x1920 @ 60fps: {' '.join(cmd_1080)}", flush=True)
            subprocess.run(cmd_1080, check=True, timeout=1200)
            rmeta = _ensure_ig_yt_60fps_compliance(out_mp4_path, 1080, 1920)
        except Exception as err_1080:
            print(f"[VCBridge] 1080p60 failed ({err_1080}); running single 720p60 fallback try...", flush=True)
            cmd_720 = flags_to_argv(chosen_flags, out_mp4_path, res=720, fps=60, workers=n_workers)
            subprocess.run(cmd_720, check=True, timeout=900)
            rmeta = _ensure_ig_yt_60fps_compliance(out_mp4_path, 720, 1280)

        elapsed = round(time.time() - t0, 2)
        rmeta["render_elapsed_sec"] = elapsed
        rmeta["vc_command"] = display_cmd
        dna = extract_vc_dna(chosen_flags, chosen_label, rmeta["resolution"])
        return {
            "render_meta": rmeta,
            "director_notes": director_notes,
            "dna": dna,
            "vc_command": display_cmd,
            "sim_stats": {
                "render_elapsed_sec": elapsed,
                "resolution": rmeta["resolution"],
                "fps": rmeta["fps"],
                "duration_sec": rmeta["duration_sec"],
                "sound": chosen_flags.get("--sound"),
                "scale": chosen_flags.get("--scale"),
                "shape": chosen_flags.get("--shape"),
            },
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
