#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pravaah Hand #2: Self-Contained Multi-Style 9:16 (720x1280) Viral Loop Generator + Google Drive Uploader
- Zero local module imports that can fail (Drive uploader + video/audio renderer built into one file)
- Supports Service Account (auto-discovers shared folder if GDRIVE_FOLDER_ID is unset) & OAuth2 Drive tokens
- On ANY failure, sends exact failure callback ("Sorry Bitch ! Couldnt Create and Uplaod the video on the drive") to Brain
"""
import os
import re
import sys
import math
import json
import time
import wave
import base64
import argparse
import subprocess
from datetime import datetime, timezone

import numpy as np
from PIL import Image, ImageDraw, ImageFont
import requests

SCHEME = "https:" + "//"


def _host(*parts):
    return SCHEME + ".".join(parts)


URL_GOOGLE_API = _host("www", "googleapis", "com")
URL_GOOGLE_OAUTH = _host("oauth2", "googleapis", "com")
URL_DRIVE_WEB = _host("drive", "google", "com")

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
    "f_lydian": [349.23, 392.00, 440.00, 523.25, 587.33, 659.25, 783.99, 880.00],
}

ARCHETYPES = (
    "perspective_tunnel",
    "harmonic_wave_bars",
    "orbit_pendulum_system",
    "baffle_pinball_cascade",
    "slice_recombine_matrix",
    "tessellation_lock_grid",
    "vortex_spiral_flow",
    "spring_wave_lattice",
    "swarm_attractor_field",
    "kaleidoscope_geometry",
)


def clean_url(raw):
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", str(raw or "").strip())
    return s.replace(SCHEME + SCHEME, SCHEME).strip()


def env_clean(name, default=""):
    return os.getenv(name, default).strip().strip('"').strip("'")


def parse_json_secret(raw):
    if not raw:
        return {}
    for dec in (lambda x: x, lambda x: base64.b64decode(x).decode("utf-8")):
        try:
            obj = json.loads(dec(raw))
            if isinstance(obj, dict):
                return obj
        except Exception:
            continue
    return {}


# ==============================================================================
# BUILT-IN GOOGLE DRIVE STORE ROOM UPLOADER
# ==============================================================================
def _token_from_oauth():
    tok = parse_json_secret(env_clean("GDRIVE_TOKEN_JSON") or env_clean("GOOGLE_DRIVE_TOKEN_JSON"))
    if not tok:
        return None
    sec = parse_json_secret(env_clean("GDRIVE_CLIENT_SECRETS_JSON") or env_clean("YT_CLIENT_SECRETS_JSON"))
    client = sec.get("installed") or sec.get("web") or sec
    cid = tok.get("client_id") or client.get("client_id")
    csec = tok.get("client_secret") or client.get("client_secret")
    rtok = tok.get("refresh_token")
    if not (cid and csec and rtok):
        raise RuntimeError("GDRIVE_TOKEN_JSON is missing client_id, client_secret, or refresh_token.")

    r = requests.post(
        f"{URL_GOOGLE_OAUTH}/token",
        data={
            "client_id": cid,
            "client_secret": csec,
            "refresh_token": rtok,
            "grant_type": "refresh_token",
        },
        timeout=20,
    )
    if r.status_code != 200:
        raise RuntimeError(f"Drive OAuth refresh failed ({r.status_code}): {r.text[:220]}")
    return r.json().get("access_token")


def _token_from_service_account():
    sa = parse_json_secret(env_clean("GDRIVE_SERVICE_ACCOUNT_JSON") or env_clean("GOOGLE_SERVICE_ACCOUNT_JSON"))
    if not sa or sa.get("type") != "service_account":
        return None
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    now = int(time.time())
    header = {"alg": "RS256", "typ": "JWT"}
    claim = {
        "iss": sa["client_email"],
        "scope": f"{URL_GOOGLE_API}/auth/drive.file {URL_GOOGLE_API}/auth/drive",
        "aud": f"{URL_GOOGLE_OAUTH}/token",
        "iat": now,
        "exp": now + 3600,
    }

    def b64url(data):
        return base64.urlsafe_b64encode(json.dumps(data, separators=(",", ":")).encode()).rstrip(b"=")

    signing_input = b64url(header) + b"." + b64url(claim)
    private_key = serialization.load_pem_private_key(sa["private_key"].encode("utf-8"), password=None)
    signature = private_key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    jwt_assertion = (signing_input + b"." + base64.urlsafe_b64encode(signature).rstrip(b"=")).decode("utf-8")

    r = requests.post(
        f"{URL_GOOGLE_OAUTH}/token",
        data={
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "assertion": jwt_assertion,
        },
        timeout=20,
    )
    if r.status_code != 200:
        raise RuntimeError(f"Service account token exchange failed ({r.status_code}): {r.text[:220]}")
    return r.json().get("access_token"), sa.get("client_email", "")


def get_drive_auth():
    oauth_tok = _token_from_oauth()
    if oauth_tok:
        return oauth_tok, "oauth", ""
    sa_res = _token_from_service_account()
    if sa_res:
        return sa_res[0], "service_account", sa_res[1]
    raise RuntimeError("No Google Drive credentials found (set GDRIVE_SERVICE_ACCOUNT_JSON or GDRIVE_TOKEN_JSON).")


def _find_shared_root_folder(token):
    """For Service Accounts without GDRIVE_FOLDER_ID, locates any folder explicitly shared with the SA."""
    headers = {"Authorization": f"Bearer {token}"}
    r = requests.get(
        f"{URL_GOOGLE_API}/drive/v3/files",
        headers=headers,
        params={
            "q": "mimeType = 'application/vnd.google-apps.folder' and trashed = false and sharedWithMe = true",
            "fields": "files(id,name)",
            "pageSize": 10,
            "includeItemsFromAllDrives": "true",
            "supportsAllDrives": "true",
        },
        timeout=15,
    )
    if r.status_code == 200:
        files = r.json().get("files") or []
        for f in files:
            if "pravaah" in f.get("name", "").lower():
                return f["id"]
        if files:
            return files[0]["id"]
    return None


def _find_or_create_folder(token, folder_name, parent_id=None):
    headers = {"Authorization": f"Bearer {token}"}
    q_parts = [
        f"name = '{folder_name}'",
        "mimeType = 'application/vnd.google-apps.folder'",
        "trashed = false",
    ]
    if parent_id:
        q_parts.append(f"'{parent_id}' in parents")

    r = requests.get(
        f"{URL_GOOGLE_API}/drive/v3/files",
        headers=headers,
        params={
            "q": " and ".join(q_parts),
            "fields": "files(id,name)",
            "pageSize": 5,
            "includeItemsFromAllDrives": "true",
            "supportsAllDrives": "true",
        },
        timeout=15,
    )
    if r.status_code == 200:
        files = r.json().get("files") or []
        if files:
            return files[0]["id"]

    meta = {"name": folder_name, "mimeType": "application/vnd.google-apps.folder"}
    if parent_id:
        meta["parents"] = [parent_id]
    cr = requests.post(
        f"{URL_GOOGLE_API}/drive/v3/files?supportsAllDrives=true",
        headers={**headers, "Content-Type": "application/json"},
        json=meta,
        timeout=15,
    )
    if cr.status_code not in (200, 201):
        raise RuntimeError(f"Failed to create Drive folder '{folder_name}': {cr.text[:220]}")
    return cr.json()["id"]


def upload_video_to_drive(file_path, drive_filename, channel_pair="pair1", description=""):
    token, auth_mode, sa_email = get_drive_auth()
    base_folder_id = env_clean("GDRIVE_FOLDER_ID")

    if not base_folder_id and auth_mode == "service_account":
        base_folder_id = _find_shared_root_folder(token)
        if not base_folder_id:
            raise RuntimeError(
                f"Service Account ({sa_email}) has 0 GB personal Drive quota and no shared folder was found. "
                f"Create a folder in your Google Drive, share it as Editor with {sa_email}, and set GDRIVE_FOLDER_ID (or just share it)."
            )

    if not base_folder_id:
        base_folder_id = _find_or_create_folder(token, "Pravaah_StoreRoom")

    pair_folder_id = _find_or_create_folder(token, channel_pair, parent_id=base_folder_id)

    metadata = {
        "name": drive_filename,
        "parents": [pair_folder_id],
        "description": description[:1000],
    }

    boundary = "pravaah_multipart_boundary_720p"
    with open(file_path, "rb") as f:
        video_bytes = f.read()

    body = (
        f"--{boundary}\r\n"
        "Content-Type: application/json; charset=UTF-8\r\n\r\n"
        f"{json.dumps(metadata)}\r\n"
        f"--{boundary}\r\n"
        "Content-Type: video/mp4\r\n\r\n"
    ).encode("utf-8") + video_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

    r = requests.post(
        f"{URL_GOOGLE_API}/upload/drive/v3/files?uploadType=multipart&supportsAllDrives=true&fields=id,name,size,webViewLink,webContentLink",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": f"multipart/related; boundary={boundary}",
        },
        data=body,
        timeout=120,
    )
    if r.status_code not in (200, 201):
        raise RuntimeError(f"Drive upload failed ({r.status_code}): {r.text[:300]}")

    info = r.json()
    file_id = info["id"]

    try:
        requests.post(
            f"{URL_GOOGLE_API}/drive/v3/files/{file_id}/permissions?supportsAllDrives=true",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={"role": "reader", "type": "anyone"},
            timeout=15,
        )
    except Exception:
        pass

    return {
        "drive_file_id": file_id,
        "drive_file_name": info.get("name", drive_filename),
        "folder_id": pair_folder_id,
        "size_bytes": int(info.get("size", len(video_bytes)) or len(video_bytes)),
        "web_view_link": info.get("webViewLink") or f"{URL_DRIVE_WEB}/file/d/{file_id}/view",
        "download_url": f"{URL_GOOGLE_API}/drive/v3/files/{file_id}?alt=media",
    }


# ==============================================================================
# SAFE MATH, COLOR & MULTI-ARCHETYPE 9:16 PROCEDURAL RENDERER
# ==============================================================================
def safe_float(val, default=0.0):
    try:
        x = float(val)
        return default if (math.isnan(x) or math.isinf(x)) else x
    except Exception:
        return float(default)


def safe_pow(base, exp):
    b = max(0.0, safe_float(base, 0.0))
    e = safe_float(exp, 1.0)
    if b == 0.0:
        return 0.0 if e > 0 else 1.0
    try:
        res = math.pow(b, e)
        if isinstance(res, complex) or math.isnan(res) or math.isinf(res):
            return 0.0
        return float(res)
    except Exception:
        return 0.0


def clamp01(x):
    v = safe_float(x, 0.0)
    return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)


def clamp_int(x, lo, hi):
    v = int(round(safe_float(x, lo)))
    return max(int(lo), min(int(hi), v))


def rgba(rgb, alpha=255):
    return (
        clamp_int(rgb[0], 0, 255),
        clamp_int(rgb[1], 0, 255),
        clamp_int(rgb[2], 0, 255),
        clamp_int(alpha, 0, 255),
    )


def hex_to_rgb(h, fallback=(56, 189, 248)):
    s = str(h or "").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) == 6:
        try:
            return (
                clamp_int(int(s[0:2], 16), 0, 255),
                clamp_int(int(s[2:4], 16), 0, 255),
                clamp_int(int(s[4:6], 16), 0, 255),
            )
        except ValueError:
            pass
    return tuple(fallback)


def lerp_color(c1, c2, t):
    k = clamp01(t)
    return (
        clamp_int(c1[0] + (c2[0] - c1[0]) * k, 0, 255),
        clamp_int(c1[1] + (c2[1] - c1[1]) * k, 0, 255),
        clamp_int(c1[2] + (c2[2] - c1[2]) * k, 0, 255),
    )


def build_gradient_bg(top_rgb, bot_rgb, glow_rgb=None, glow_center=(0.5, 0.48), glow_strength=0.25):
    y = np.linspace(0.0, 1.0, HEIGHT, dtype=np.float32)[:, None, None]
    top = np.array(top_rgb, dtype=np.float32)[None, None, :]
    bot = np.array(bot_rgb, dtype=np.float32)[None, None, :]
    bg = top * (1.0 - y) + bot * y
    bg = np.repeat(bg, WIDTH, axis=1)

    if glow_rgb is not None and glow_strength > 0:
        yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
        dx = (xx / float(WIDTH) - clamp01(glow_center[0])) * (float(WIDTH) / float(HEIGHT))
        dy = yy / float(HEIGHT) - clamp01(glow_center[1])
        dist_sq = dx * dx + dy * dy
        radial = np.exp(-dist_sq / 0.14)[:, :, None]
        bg = bg + radial * np.array(glow_rgb, dtype=np.float32)[None, None, :] * float(glow_strength)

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
                return ImageFont.truetype(path, clamp_int(size, 12, 96))
            except Exception:
                pass
    return ImageFont.load_default()


def draw_hook_overlays(img, hook_text, bottom_tag, is_dark=True):
    draw = ImageDraw.Draw(img, "RGBA")
    fg = (255, 255, 255, 248) if is_dark else (24, 22, 34, 248)
    pill_bg = (8, 10, 18, 135) if is_dark else (255, 255, 255, 175)
    sub_fg = (220, 230, 245, 210) if is_dark else (52, 48, 72, 215)

    hook = re.sub(r"\s+", " ", str(hook_text or "")).strip().upper()[:30]
    if hook:
        font_top = load_font(42)
        bbox = draw.textbbox((0, 0), hook, font=font_top)
        tw = max(1, bbox[2] - bbox[0])
        th = max(1, bbox[3] - bbox[1])
        x = max(20, (WIDTH - tw) // 2)
        y = 142
        draw.rounded_rectangle([x - 22, y - 10, x + tw + 22, y + th + 14], radius=18, fill=pill_bg)
        draw.text((x, y), hook, font=font_top, fill=fg)

    tag = re.sub(r"\s+", " ", str(bottom_tag or "")).strip()[:30]
    if tag:
        font_bot = load_font(26)
        bbox = draw.textbbox((0, 0), tag, font=font_bot)
        tw = max(1, bbox[2] - bbox[0])
        th = max(1, bbox[3] - bbox[1])
        x = max(20, (WIDTH - tw) // 2)
        y = 1085
        draw.rounded_rectangle([x - 18, y - 8, x + tw + 18, y + th + 10], radius=14, fill=pill_bg)
        draw.text((x, y), tag, font=font_bot, fill=sub_fg)


def _seed_from_id(text):
    h = 2166136261
    for ch in str(text or "pravaah"):
        h ^= ord(ch)
        h = (h * 16777619) & 0xFFFFFFFF
    return h


def parse_prompt_spec(prompt_obj):
    obj = prompt_obj if isinstance(prompt_obj, dict) else {}
    vis = obj.get("visual_spec") if isinstance(obj.get("visual_spec"), dict) else {}
    aud = obj.get("audio_spec") if isinstance(obj.get("audio_spec"), dict) else {}

    pid = str(obj.get("prompt_id") or obj.get("concept_title") or "loop")
    seed = _seed_from_id(pid)

    blob = " ".join([
        str(obj.get("concept_title") or ""),
        str(obj.get("on_screen_hook") or ""),
        str(vis.get("mechanic") or ""),
        str(vis.get("background_style") or ""),
        str(vis.get("loop_closure") or ""),
        str(aud.get("style") or ""),
        str(aud.get("scale_or_bpm") or ""),
        str(aud.get("sync_rule") or ""),
    ]).lower()

    scores = {k: 0 for k in ARCHETYPES}
    keyword_map = {
        "perspective_tunnel": ("tunnel", "portal", "depth", "corridor", "perspective", "warp", "zoom", "infinity", "hypercube"),
        "harmonic_wave_bars": ("bar", "wave", "ripple", "spectrum", "equalizer", "piano", "marimba", "chime", "column", "acoustic"),
        "orbit_pendulum_system": ("pendulum", "orbit", "gyro", "gimbal", "ring", "clockwork", "gear", "cog", "planet", "concentric"),
        "baffle_pinball_cascade": ("plinko", "peg", "pinball", "baffle", "bounce", "drop", "marble", "ball", "chute", "funnel"),
        "slice_recombine_matrix": ("slice", "cut", "blade", "laser", "wire", "split", "divide", "merge", "recombine", "gelatin", "cube"),
        "tessellation_lock_grid": ("hexagon", "tile", "grid", "tessellat", "lock", "seal", "piston", "press", "mosaic", "brick"),
        "vortex_spiral_flow": ("vortex", "spiral", "helix", "swirl", "whirlpool", "tornado", "coil"),
        "spring_wave_lattice": ("spring", "cloth", "mesh", "lattice", "string", "rope", "oscillat", "elastic"),
        "swarm_attractor_field": ("swarm", "particle", "flock", "attractor", "magnetic", "field", "nebula", "spark", "dot"),
        "kaleidoscope_geometry": ("kaleidoscope", "mandala", "symmetry", "prism", "star", "polygon", "crystal", "fractal"),
    }
    for arch, words in keyword_map.items():
        for w in words:
            if w in blob:
                scores[arch] += 2 if len(w) > 5 else 1

    best_score = max(scores.values())
    if best_score > 0:
        tied = [k for k, v in scores.items() if v == best_score]
        archetype = tied[seed % len(tied)]
    else:
        archetype = ARCHETYPES[seed % len(ARCHETYPES)]

    raw_pal = vis.get("color_palette") if isinstance(vis.get("color_palette"), list) else []
    parsed_colors = [hex_to_rgb(c) for c in raw_pal if isinstance(c, str) and c.strip()]
    bright_colors = [c for c in parsed_colors if (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) >= 105]
    dark_colors = [c for c in parsed_colors if (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) < 105]

    bg_hint = str(vis.get("background_style") or "").lower()
    if "pastel" in bg_hint or "light" in bg_hint or "white" in bg_hint or "cream" in bg_hint or "ivory" in bg_hint:
        is_dark = False
    elif "dark" in bg_hint or "obsidian" in bg_hint or "void" in bg_hint or "black" in bg_hint or "neon" in bg_hint:
        is_dark = True
    else:
        is_dark = (seed % 3) != 0

    fallback_palettes = [
        [(56, 189, 248), (168, 85, 247), (244, 63, 94), (52, 211, 153)],
        [(251, 191, 36), (251, 113, 133), (56, 189, 248), (192, 132, 252)],
        [(34, 211, 238), (129, 140, 248), (244, 114, 182), (74, 222, 128)],
        [(249, 115, 22), (250, 204, 21), (45, 212, 191), (244, 63, 94)],
    ]
    accents = bright_colors if len(bright_colors) >= 2 else fallback_palettes[seed % len(fallback_palettes)]

    if is_dark:
        if dark_colors:
            bg_top = dark_colors[0]
            bg_bot = lerp_color(dark_colors[0], (6, 8, 16), 0.55)
        else:
            dark_bgs = [(10, 12, 22), (14, 10, 24), (8, 16, 22), (18, 12, 16)]
            bg_top = dark_bgs[seed % len(dark_bgs)]
            bg_bot = lerp_color(bg_top, (4, 5, 10), 0.6)
    else:
        light_tops = [(238, 242, 255), (254, 243, 235), (240, 253, 250), (248, 245, 255)]
        light_bots = [(219, 228, 252), (253, 226, 212), (204, 251, 241), (228, 221, 252)]
        bg_top = light_tops[seed % len(light_tops)]
        bg_bot = light_bots[seed % len(light_bots)]

    if "eb" in blob or "e-flat" in blob:
        scale_key = "eb_major_pent"
    elif "g-minor" in blob or "g minor" in blob:
        scale_key = "g_minor_pent"
    elif "c-sharp" in blob or "c# minor" in blob:
        scale_key = "cs_minor_pent"
    elif "d-major" in blob or "d major" in blob:
        scale_key = "d_major_pent"
    elif "lydian" in blob or "ambient" in blob:
        scale_key = "f_lydian"
    else:
        scale_keys = list(SCALES.keys())
        scale_key = scale_keys[seed % len(scale_keys)]

    if any(k in blob for k in ("sub", "bass", "thud", "drop", "heavy", "hydraulic", "press")):
        audio_style = "bass_pulse"
    elif any(k in blob for k in ("click", "snap", "tap", "asmr", "tactile", "pop", "mechanical")):
        audio_style = "tactile_asmr"
    else:
        audio_style = "harmonic_chime"

    duration = clamp_int(obj.get("duration_sec", 16), 14, 20)

    return {
        "seed": seed,
        "archetype": archetype,
        "duration_sec": duration,
        "is_dark": is_dark,
        "bg_top": bg_top,
        "bg_bot": bg_bot,
        "accents": accents,
        "scale_key": scale_key,
        "audio_style": audio_style,
        "hook_text": obj.get("on_screen_hook") or obj.get("concept_title") or "WATCH THE LOOP",
        "bottom_tag": obj.get("bottom_tag") or ("3D Loop" if is_dark else "Pure Satisfying"),
    }


def _draw_glow_orb(draw, x, y, r, col, is_dark=True):
    rad = max(3, clamp_int(r, 3, 180))
    xf, yf = safe_float(x, WIDTH / 2), safe_float(y, HEIGHT / 2)
    if is_dark:
        halo_r = int(rad * 1.9)
        draw.ellipse([xf - halo_r, yf - halo_r, xf + halo_r, yf + halo_r], fill=rgba(col, 48))
    else:
        draw.ellipse([xf - rad - 3, yf - rad + 5, xf + rad + 3, yf + rad + 7], fill=(30, 25, 45, 36))
    draw.ellipse([xf - rad, yf - rad, xf + rad, yf + rad], fill=rgba(col, 245))
    hi_r = max(2, int(rad * 0.34))
    draw.ellipse(
        [xf - rad * 0.42 - hi_r, yf - rad * 0.45 - hi_r, xf - rad * 0.42 + hi_r, yf - rad * 0.45 + hi_r],
        fill=(255, 255, 255, 225),
    )


def render_frames_and_events(spec, ffmpeg_stdin):
    archetype = spec["archetype"]
    duration = spec["duration_sec"]
    total_frames = max(30, duration * FPS)
    accents = spec["accents"]
    n_acc = len(accents)
    scale = SCALES[spec["scale_key"]]
    n_scale = len(scale)
    is_dark = spec["is_dark"]
    audio_style = spec["audio_style"]
    seed = spec["seed"]

    base_bg = build_gradient_bg(
        spec["bg_top"],
        spec["bg_bot"],
        glow_rgb=accents[0],
        glow_center=(0.5, 0.48),
        glow_strength=0.26 if is_dark else 0.14,
    )

    audio_events = []
    ripples = []
    trails = []
    cx = float(WIDTH) * 0.5
    cy = float(HEIGHT) * 0.48

    for f in range(total_frames):
        u = clamp01(f / float(total_frames))
        t_sec = f / float(FPS)
        two_pi_u = 2.0 * math.pi * u

        img = Image.fromarray(base_bg.copy(), mode="RGB")
        draw = ImageDraw.Draw(img, "RGBA")

        if archetype == "perspective_tunnel":
            n_rings = 14
            for k in range(n_rings):
                depth = ((k / float(n_rings)) + u) % 1.0
                prev_depth = ((k / float(n_rings)) + ((f - 1) % total_frames) / float(total_frames)) % 1.0
                if prev_depth > depth + 0.5:
                    audio_events.append((t_sec, scale[k % n_scale], 0.0, audio_style, 0.72))
                    ripples.append([cx, cy, f, accents[k % n_acc]])

                persp = safe_pow(depth, 1.85)
                half_w = 24.0 + persp * 420.0
                half_h = 38.0 + persp * 680.0
                sway_x = math.sin(two_pi_u + k * 0.45 + (seed % 5)) * (26.0 * (1.0 - persp * 0.6))
                sway_y = math.cos(two_pi_u + k * 0.35) * (20.0 * (1.0 - persp * 0.6))
                col = lerp_color(accents[k % n_acc], accents[(k + 1) % n_acc], persp)
                alpha = clamp_int(35 + persp * 205, 35, 240)
                w_line = clamp_int(2 + persp * 9, 2, 11)

                x0, y0 = cx + sway_x - half_w, cy + sway_y - half_h
                x1, y1 = cx + sway_x + half_w, cy + sway_y + half_h
                draw.rounded_rectangle([x0, y0, x1, y1], radius=clamp_int(14 + persp * 45, 14, 65), outline=rgba(col, alpha), width=w_line)

        elif archetype == "harmonic_wave_bars":
            horizon_y = 820.0 if not is_dark else 860.0
            n_bars = 15
            bar_w = 30.0
            gap = 8.0
            total_w = n_bars * bar_w + (n_bars - 1) * gap
            start_x = cx - total_w * 0.5

            if not is_dark:
                draw.rectangle([0, horizon_y, WIDTH, HEIGHT], fill=(205, 198, 245, 130))
            draw.line([(start_x - 16, horizon_y), (start_x + total_w + 16, horizon_y)], fill=rgba(accents[0], 120), width=2)

            for i in range(n_bars):
                phase = two_pi_u * 2.0 - i * 0.42
                prev_phase = 2.0 * math.pi * (((f - 1) % total_frames) / float(total_frames)) * 2.0 - i * 0.42
                wave_val = math.sin(phase)
                prev_val = math.sin(prev_phase)

                if prev_val < 0.88 <= wave_val and i % 2 == 0:
                    pan = (i / float(max(1, n_bars - 1))) * 2.0 - 1.0
                    audio_events.append((t_sec, scale[i % n_scale], pan, audio_style, 0.72))
                    ripples.append([start_x + i * (bar_w + gap) + bar_w * 0.5, horizon_y - 140 - wave_val * 70, f, accents[i % n_acc]])

                h_bar = max(48.0, 155.0 + wave_val * 88.0)
                col = lerp_color(accents[i % n_acc], accents[(i + 1) % n_acc], i / float(max(1, n_bars - 1)))
                bx = start_x + i * (bar_w + gap)
                y_bot = horizon_y - 8.0
                y_top = y_bot - h_bar

                ref_h = min(HEIGHT - horizon_y - 20.0, h_bar * 0.65)
                draw.rounded_rectangle([bx, horizon_y + 8.0, bx + bar_w, horizon_y + 8.0 + ref_h], radius=8, fill=rgba(col, 55))
                draw.rounded_rectangle([bx, y_top, bx + bar_w, y_bot], radius=9, fill=rgba(col, 240))
                draw.rounded_rectangle([bx + 3, y_top + 3, bx + bar_w - 3, y_top + 14], radius=5, fill=(255, 255, 255, 190))

        elif archetype == "orbit_pendulum_system":
            n_orbits = 5
            for idx in range(n_orbits):
                rad = 78.0 + idx * 54.0
                col = accents[idx % n_acc]
                direction = 1.0 if (idx % 2 == 0) else -1.0
                turns = 1.0 + (idx % 3)
                ang = direction * turns * two_pi_u + (idx * 0.7)
                prev_ang = direction * turns * (2.0 * math.pi * (((f - 1) % total_frames) / float(total_frames))) + (idx * 0.7)

                draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=rgba(col, 95), width=3)

                px = cx + rad * math.cos(ang)
                py = cy + rad * math.sin(ang)
                trails.append((f, px, py, col, 14))

                if math.cos(prev_ang) < 0.0 <= math.cos(ang):
                    pan = math.sin(ang)
                    audio_events.append((t_sec, scale[idx % n_scale], pan, audio_style, 0.75))
                    ripples.append([px, py, f, col])

            trails = [t for t in trails if (f - t[0]) <= 16]
            for _, bf, tx, ty, tcol, trad in trails:
                age = clamp01((f - bf) / 16.0)
                draw.ellipse([tx - trad * (1 - age * 0.5), ty - trad * (1 - age * 0.5), tx + trad * (1 - age * 0.5), ty + trad * (1 - age * 0.5)], fill=rgba(tcol, int(150 * (1.0 - age))))

            for idx in range(n_orbits):
                rad = 78.0 + idx * 54.0
                col = accents[idx % n_acc]
                direction = 1.0 if (idx % 2 == 0) else -1.0
                ang = direction * (1.0 + (idx % 3)) * two_pi_u + (idx * 0.7)
                _draw_glow_orb(draw, cx + rad * math.cos(ang), cy + rad * math.sin(ang), 15, col, is_dark=is_dark)

        elif archetype == "baffle_pinball_cascade":
            rows = 6
            top_y = 330.0
            dy = 88.0
            for r in range(rows):
                n_baffles = 3 + (r % 2)
                span = 460.0
                for b in range(n_baffles):
                    bx = (cx - span * 0.5) + (b + 0.5) * (span / float(n_baffles))
                    by = top_y + r * dy
                    tilt = 0.28 if ((r + b) % 2 == 0) else -0.28
                    half_len = 36.0
                    x_a = bx - half_len * math.cos(tilt)
                    y_a = by - half_len * math.sin(tilt)
                    x_b = bx + half_len * math.cos(tilt)
                    y_b = by + half_len * math.sin(tilt)
                    bcol = accents[(r + b) % n_acc]
                    draw.line([(x_a, y_a), (x_b, y_b)], fill=rgba(bcol, 230), width=7)

            n_balls = 3
            for bi in range(n_balls):
                bu = (u + bi / float(n_balls)) % 1.0
                col = accents[bi % n_acc]
                fall_pos = bu * rows
                r_idx = clamp_int(fall_pos, 0, rows - 1)
                frac = clamp01(fall_pos - r_idx)
                bounce_arc = 4.0 * frac * (1.0 - frac) * 26.0
                lane_wave = math.sin(two_pi_u * 2.0 + bi * 2.1 + r_idx * 0.9) * 185.0
                bx = cx + lane_wave * math.cos(frac * math.pi * 0.5)
                by = top_y + fall_pos * dy - bounce_arc

                trails.append((f, bx, by, col, 15))
                if frac < 0.08:
                    pan = max(-1.0, min(1.0, (bx - cx) / 260.0))
                    audio_events.append((t_sec, scale[(r_idx + bi) % n_scale], pan, audio_style, 0.78))
                    ripples.append([bx, by, f, col])

            trails = [t for t in trails if (f - t[0]) <= 15]
            for _, bf, tx, ty, tcol, trad in trails:
                age = clamp01((f - bf) / 15.0)
                draw.ellipse([tx - trad * (1 - age * 0.5), ty - trad * (1 - age * 0.5), tx + trad * (1 - age * 0.5), ty + trad * (1 - age * 0.5)], fill=rgba(tcol, int(145 * (1.0 - age))))

            for bi in range(n_balls):
                bu = (u + bi / float(n_balls)) % 1.0
                fall_pos = bu * rows
                r_idx = clamp_int(fall_pos, 0, rows - 1)
                frac = clamp01(fall_pos - r_idx)
                bounce_arc = 4.0 * frac * (1.0 - frac) * 26.0
                lane_wave = math.sin(two_pi_u * 2.0 + bi * 2.1 + r_idx * 0.9) * 185.0
                _draw_glow_orb(draw, cx + lane_wave * math.cos(frac * math.pi * 0.5), top_y + fall_pos * dy - bounce_arc, 16, accents[bi % n_acc], is_dark=is_dark)

        elif archetype == "slice_recombine_matrix":
            n_cols = 4
            n_rows = 5
            cell = 78.0
            pulse = 0.5 - 0.5 * math.cos(two_pi_u)
            prev_pulse = 0.5 - 0.5 * math.cos(2.0 * math.pi * (((f - 1) % total_frames) / float(total_frames)))
            if prev_pulse < 0.95 <= pulse or (pulse <= 0.05 < prev_pulse):
                audio_events.append((t_sec, scale[f % n_scale], 0.0, audio_style, 0.8))
                ripples.append([cx, cy, f, accents[0]])

            gap_x = 10.0 + pulse * 34.0
            gap_y = 10.0 + pulse * 34.0
            w_all = n_cols * cell + (n_cols - 1) * gap_x
            h_all = n_rows * cell + (n_rows - 1) * gap_y
            x0 = cx - w_all * 0.5
            y0 = cy - h_all * 0.5

            for r in range(n_rows):
                for c in range(n_cols):
                    col = lerp_color(accents[0], accents[min(1, n_acc - 1)], (r + c) / float(max(1, n_rows + n_cols - 2)))
                    bx = x0 + c * (cell + gap_x)
                    by = y0 + r * (cell + gap_y)
                    draw.rounded_rectangle([bx, by, bx + cell, by + cell], radius=14, fill=rgba(col, 235))
                    draw.rounded_rectangle([bx + 5, by + 5, bx + cell - 5, by + 16], radius=6, fill=(255, 255, 255, 165))

            scan_y = y0 - 20.0 + u * (h_all + 40.0)
            laser_col = accents[-1]
            draw.line([(x0 - 30.0, scan_y), (x0 + w_all + 30.0, scan_y)], fill=rgba(laser_col, 220), width=4)

        elif archetype == "tessellation_lock_grid":
            cols = 6
            rows = 8
            tile_s = 68.0
            pad = 12.0
            grid_w = cols * (tile_s + pad) - pad
            grid_h = rows * (tile_s + pad) - pad
            gx = cx - grid_w * 0.5
            gy = cy - grid_h * 0.5

            for r in range(rows):
                for c in range(cols):
                    wave_phase = math.sin(two_pi_u - (r + c) * 0.35)
                    prev_wave = math.sin(2.0 * math.pi * (((f - 1) % total_frames) / float(total_frames)) - (r + c) * 0.35)
                    if prev_wave < 0.90 <= wave_phase and (r + c) % 4 == 0:
                        pan = (c / float(max(1, cols - 1))) * 2.0 - 1.0
                        audio_events.append((t_sec, scale[(r + c) % n_scale], pan, audio_style, 0.68))

                    scale_f = 0.72 + 0.28 * (0.5 + 0.5 * wave_phase)
                    sz = tile_s * scale_f
                    tx = gx + c * (tile_s + pad) + (tile_s - sz) * 0.5
                    ty = gy + r * (tile_s + pad) + (tile_s - sz) * 0.5
                    col = accents[(r * cols + c) % n_acc]
                    draw.rounded_rectangle([tx, ty, tx + sz, ty + sz], radius=clamp_int(12 * scale_f, 6, 16), fill=rgba(col, 230))

        elif archetype == "vortex_spiral_flow":
            n_arms = 3
            pts_per_arm = 44
            for arm in range(n_arms):
                col = accents[arm % n_acc]
                arm_offset = arm * (2.0 * math.pi / n_arms)
                for p in range(pts_per_arm):
                    frac = p / float(pts_per_arm)
                    r = 28.0 + frac * 310.0
                    theta = frac * 7.5 + arm_offset - two_pi_u * 2.0
                    px = cx + r * math.cos(theta)
                    py = cy + r * math.sin(theta)
                    dot_r = 4.0 + frac * 9.0
                    draw.ellipse([px - dot_r, py - dot_r, px + dot_r, py + dot_r], fill=rgba(col, clamp_int(70 + frac * 175, 70, 245)))

            if f % 12 == 0:
                audio_events.append((t_sec, scale[(f // 12) % n_scale], math.cos(two_pi_u), audio_style, 0.7))

        elif archetype == "spring_wave_lattice":
            n_strands = 7
            n_nodes = 11
            span_w = 560.0
            x_start = cx - span_w * 0.5
            y_start = cy - 280.0
            y_step = 93.0

            for s in range(n_strands):
                col = accents[s % n_acc]
                sy = y_start + s * y_step
                nodes = []
                for n in range(n_nodes):
                    nx = x_start + n * (span_w / float(n_nodes - 1))
                    disp = math.sin(two_pi_u * 2.0 + s * 0.65 - n * 0.48) * 34.0
                    nodes.append((nx, sy + disp))

                for n in range(n_nodes - 1):
                    draw.line([nodes[n], nodes[n + 1]], fill=rgba(col, 145), width=3)
                for n, (nx, ny) in enumerate(nodes):
                    draw.ellipse([nx - 7, ny - 7, nx + 7, ny + 7], fill=rgba(col, 240))

            if f % 10 == 0:
                audio_events.append((t_sec, scale[(f // 10) % n_scale], math.sin(two_pi_u * 2.0), audio_style, 0.68))

        elif archetype == "swarm_attractor_field":
            n_particles = 48
            for idx in range(n_particles):
                base_ang = (idx / float(n_particles)) * 2.0 * math.pi
                breath = 0.62 + 0.38 * math.sin(two_pi_u + idx * 0.25)
                rad = (95.0 + (idx % 7) * 42.0) * breath
                ang = base_ang + two_pi_u * (1.0 if idx % 2 == 0 else -1.0)
                px = cx + rad * math.cos(ang)
                py = cy + rad * math.sin(ang) * 1.15
                col = accents[idx % n_acc]
                r_dot = 6.0 + (idx % 4) * 3.0
                draw.ellipse([px - r_dot, py - r_dot, px + r_dot, py + r_dot], fill=rgba(col, 225))

            if f % 15 == 0:
                audio_events.append((t_sec, scale[(f // 15) % n_scale], 0.0, audio_style, 0.7))
                ripples.append([cx, cy, f, accents[0]])

        else:
            folds = 8
            n_layers = 5
            for layer in range(n_layers):
                col = accents[layer % n_acc]
                rad = 55.0 + layer * 56.0 + math.sin(two_pi_u + layer * 0.8) * 18.0
                for k in range(folds):
                    ang = (k / float(folds)) * 2.0 * math.pi + two_pi_u * (0.5 if layer % 2 == 0 else -0.5)
                    px = cx + rad * math.cos(ang)
                    py = cy + rad * math.sin(ang)
                    draw.line([(cx, cy), (px, py)], fill=rgba(col, 65), width=2)
                    _draw_glow_orb(draw, px, py, 11.0 + layer * 1.5, col, is_dark=is_dark)

            if f % 12 == 0:
                audio_events.append((t_sec, scale[(f // 12) % n_scale], math.cos(two_pi_u * 2.0), audio_style, 0.72))

        next_ripples = []
        for rx, ry, bf, rcol in ripples:
            age = (f - bf) / 16.0
            if 0.0 <= age <= 1.0:
                rr = 12.0 + age * 64.0
                ralpha = clamp_int(180 * (1.0 - age), 0, 255)
                draw.ellipse([rx - rr, ry - rr, rx + rr, ry + rr], outline=rgba(rcol, ralpha), width=3)
                next_ripples.append([rx, ry, bf, rcol])
        ripples = next_ripples

        if u >= 0.93:
            lu = clamp01((u - 0.93) / 0.07)
            lrad = 36.0 + lu * 340.0
            lalpha = clamp_int(115 * (1.0 - lu), 0, 255)
            draw.ellipse([cx - lrad, cy - lrad, cx + lrad, cy + lrad], outline=rgba(accents[0], lalpha), width=3)

        draw_hook_overlays(img, spec["hook_text"], spec["bottom_tag"], is_dark=is_dark)
        frame_bytes = np.asarray(img.convert("RGB"), dtype=np.uint8).tobytes()
        ffmpeg_stdin.write(frame_bytes)

    return audio_events


def synthesize_audio(audio_events, duration_sec, wav_path):
    total_samples = max(1, int(safe_float(duration_sec, 16.0) * SAMPLE_RATE))
    left = np.zeros(total_samples, dtype=np.float32)
    right = np.zeros(total_samples, dtype=np.float32)

    events = list(audio_events or [])
    if len(events) < 6:
        scale = SCALES["c_major_pent"]
        steps = max(6, int(duration_sec * 2))
        for i in range(steps):
            events.append((i * 0.5, scale[i % len(scale)], math.sin(i) * 0.5, "harmonic_chime", 0.65))

    rng = np.random.default_rng(108)

    for ev in events:
        t_sec = max(0.0, safe_float(ev[0], 0.0))
        freq = max(36.0, min(4000.0, safe_float(ev[1], 523.25)))
        pan = max(-1.0, min(1.0, safe_float(ev[2], 0.0)))
        etype = str(ev[3] or "harmonic_chime")
        intensity = clamp01(safe_float(ev[4], 0.7))

        start = int(t_sec * SAMPLE_RATE)
        if start >= total_samples:
            continue
        note_len = min(int(0.55 * SAMPLE_RATE), total_samples - start)
        if note_len <= 8:
            continue

        t = np.arange(note_len, dtype=np.float32) / float(SAMPLE_RATE)

        if etype == "bass_pulse":
            env = np.exp(-t * 8.5) * (1.0 - np.exp(-t * 450.0))
            f_inst = 92.0 * np.exp(-t * 13.0) + max(42.0, freq * 0.12)
            sig = np.sin(2.0 * np.pi * f_inst * t) * env * 0.9
        elif etype == "tactile_asmr":
            snap = rng.normal(0.0, 1.0, note_len).astype(np.float32) * np.exp(-t * 175.0) * 0.55
            bell = (np.sin(2.0 * np.pi * freq * t) + 0.3 * np.sin(2.0 * np.pi * freq * 2.0 * t)) * np.exp(-t * 12.0)
            sig = (snap + bell * 0.6) * (1.0 - np.exp(-t * 950.0))
        else:
            env = np.exp(-t * 7.5) * (1.0 - np.exp(-t * 650.0))
            sig = (
                np.sin(2.0 * np.pi * freq * t)
                + 0.4 * np.sin(2.0 * np.pi * (freq * 2.0) * t) * np.exp(-t * 12.0)
                + 0.16 * np.sin(2.0 * np.pi * (freq * 3.0) * t) * np.exp(-t * 18.0)
            ) * env

        sig = sig * intensity * 0.34
        gain_l = math.sqrt(0.5 * (1.0 - pan))
        gain_r = math.sqrt(0.5 * (1.0 + pan))
        left[start : start + note_len] += sig * gain_l
        right[start : start + note_len] += sig * gain_r

    delay_s = int(0.15 * SAMPLE_RATE)
    if total_samples > delay_s + 16:
        left[delay_s:] += right[:-delay_s] * 0.24
        right[delay_s:] += left[:-delay_s] * 0.24

    fade = min(int(0.025 * SAMPLE_RATE), max(1, total_samples // 5))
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
    parser = argparse.ArgumentParser(description="Pravaah Multi-Style 9:16 Video Generator & Google Drive Uploader")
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
        print(f"[VideoGen] Pair={args.channel_pair} | Prompt='{prompt_id}' ({concept_title})", flush=True)

        spec = parse_prompt_spec(target_prompt)
        print(
            f"[VideoGen] Archetype={spec['archetype']} | Dark={spec['is_dark']} | Duration={spec['duration_sec']}s | Audio={spec['audio_style']}/{spec['scale_key']}",
            flush=True,
        )

        raw_video_path = "raw_loop.mp4"
        wav_path = "loop_audio.wav"
        final_video_path = f"{prompt_id}.mp4"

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
            audio_events = render_frames_and_events(spec, proc.stdin)
        finally:
            if proc.stdin:
                try:
                    proc.stdin.close()
                except Exception:
                    pass
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg raw video encoding failed with exit code {ret}")

        print(f"[VideoGen] Rendered {spec['duration_sec'] * FPS} frames; synthesizing {len(audio_events)} audio events...", flush=True)
        synthesize_audio(audio_events, spec["duration_sec"], wav_path)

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

        video_record = {
            "video_id": f"vid-{prompt_id}-{ts_tag}",
            "prompt_id": prompt_id,
            "concept_title": concept_title,
            "archetype": spec["archetype"],
            "duration_sec": spec["duration_sec"],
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

    except Exception as err:
        err_msg = f"Sorry Bitch ! Couldnt Create and Uplaod the video on the drive | Error: {err}"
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