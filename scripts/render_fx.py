#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pravaah Studio 60 FPS Luminous 2D FX & Musical Audio Toolkit (`render_fx`)
Pure general-purpose visual & sound primitives for Gemini runtime-generated Pair 1 scenes.
Zero hardcoded video templates — gives any AI-authored physics or pattern simulation:
  - Deep studio midnight backdrops + subtle vignette
  - Crisp anti-aliased OpenCV glowing orbs with hot specular cores
  - Smooth fading comet/ghost motion trails
  - Multi-pass additive Gaussian neon bloom (fast downscaled GPU-like glow on CPU)
  - Impact flash ripples, glowing lines/arcs/rings, reactive pegs & bars
  - Sleek optional live simulation counter (e.g. "BALLS 42") — zero clunky pill boxes
  - Musical scale tables & tactile stereo instrument AudioMixer (marimba, crystal, kalimba,
    glass bell, harp pluck, warm piano, sub-bass thump, stereo panning & lush studio reverb)
"""
from __future__ import annotations

import math
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

# ==============================================================================
# COLOR & PALETTE UTILITIES
# ==============================================================================

def hsv_to_rgb(h: float, s: float = 0.92, v: float = 1.0) -> tuple[int, int, int]:
    """Convert h in [0, 1), s in [0, 1], v in [0, 1] -> (R, G, B) uint8 tuple."""
    h = float(h) % 1.0
    i = int(h * 6.0)
    f = h * 6.0 - i
    p = v * (1.0 - s)
    q = v * (1.0 - f * s)
    t = v * (1.0 - (1.0 - f) * s)
    i %= 6
    if i == 0:
        r, g, b = v, t, p
    elif i == 1:
        r, g, b = q, v, p
    elif i == 2:
        r, g, b = p, v, t
    elif i == 3:
        r, g, b = p, q, v
    elif i == 4:
        r, g, b = t, p, v
    else:
        r, g, b = v, p, q
    return (int(round(r * 255)), int(round(g * 255)), int(round(b * 255)))


def spectrum_color(t: float, s: float = 0.88, v: float = 1.0, hue_start: float = 0.52, hue_span: float = 0.85) -> tuple[int, int, int]:
    """Smooth luminous rainbow/spectrum color progression (cyan -> blue -> violet -> magenta -> coral -> gold -> emerald)."""
    h = (hue_start + float(t) * hue_span) % 1.0
    return hsv_to_rgb(h, s, v)


def hex_to_rgb(color) -> tuple[int, int, int]:
    """Converts '#rrggbb', '#rgb', or (R, G, B) tuple/list/array -> (R, G, B) int tuple."""
    if isinstance(color, str):
        s = color.strip().lstrip("#")
        if len(s) == 3:
            s = "".join(ch * 2 for ch in s)
        if len(s) >= 6:
            try:
                return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
            except ValueError:
                pass
        return (240, 245, 255)
    try:
        r, g, b = float(color[0]), float(color[1]), float(color[2])
        if max(r, g, b) <= 1.0 and min(r, g, b) >= 0.0 and (r > 0 or g > 0 or b > 0):
            # Guard against 0..1 float RGB passed by mistake
            if any(0.0 < v < 1.0 for v in (r, g, b)):
                r, g, b = r * 255.0, g * 255.0, b * 255.0
        return (
            max(0, min(255, int(round(r)))),
            max(0, min(255, int(round(g)))),
            max(0, min(255, int(round(b)))),
        )
    except Exception:
        return (240, 245, 255)


def lerp_color(c1, c2, t: float) -> tuple[int, int, int]:
    a = hex_to_rgb(c1)
    b = hex_to_rgb(c2)
    u = max(0.0, min(1.0, float(t)))
    return (
        int(round(a[0] + (b[0] - a[0]) * u)),
        int(round(a[1] + (b[1] - a[1]) * u)),
        int(round(a[2] + (b[2] - a[2]) * u)),
    )


def rgb_to_bgr_f(rgb, scale: float = 1.0) -> tuple[float, float, float]:
    r, g, b = hex_to_rgb(rgb)
    return (float(b) * scale, float(g) * scale, float(r) * scale)


# ==============================================================================
# STUDIO CANVAS & ADDITIVE BLOOM ENGINE (float32 BGR internally for blazing cv2 speed)
# ==============================================================================

def make_studio_backdrop(
    width: int,
    height: int,
    top_rgb: tuple[int, int, int] = (7, 8, 20),
    bottom_rgb: tuple[int, int, int] = (3, 4, 11),
    vignette: float = 0.35,
) -> np.ndarray:
    """Returns a (H, W, 3) float32 BGR studio dark canvas with subtle depth gradient & vignette."""
    y = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None, None]
    top_rgb = hex_to_rgb(top_rgb)
    bottom_rgb = hex_to_rgb(bottom_rgb)
    top_bgr = np.array([top_rgb[2], top_rgb[1], top_rgb[0]], dtype=np.float32)[None, None, :]
    bot_bgr = np.array([bottom_rgb[2], bottom_rgb[1], bottom_rgb[0]], dtype=np.float32)[None, None, :]
    bg = top_bgr * (1.0 - y) + bot_bgr * y
    if vignette > 0.0:
        yy = np.linspace(-1.0, 1.0, height, dtype=np.float32)[:, None]
        xx = np.linspace(-1.0, 1.0, width, dtype=np.float32)[None, :]
        dist2 = np.clip(xx * xx + yy * yy, 0.0, 2.0)
        vig = np.clip(1.0 - vignette * 0.45 * dist2, 0.45, 1.0)[:, :, None]
        bg = bg * vig
    return np.ascontiguousarray(bg, dtype=np.float32)


class StudioFrame:
    """
    High-craft 60 FPS frame builder with separate crisp base layer + additive glow layer.
    All colors passed in are standard (R, G, B) 0..255 tuples.
    Call `.finalize(bloom_strength=0.85, bloom_radius=19)` to get (H, W, 3) uint8 RGB.
    """

    def __init__(self, backdrop_f32_bgr: np.ndarray):
        self.base = backdrop_f32_bgr.copy()
        self.glow = np.zeros_like(self.base)
        self.h, self.w = self.base.shape[:2]

    # Friendly aliases so direct OpenCV access via frame.img / frame.canvas / frame.bloom never crashes
    @property
    def img(self) -> np.ndarray:
        return self.base

    @img.setter
    def img(self, value: np.ndarray) -> None:
        self.base = value

    @property
    def canvas(self) -> np.ndarray:
        return self.base

    @canvas.setter
    def canvas(self, value: np.ndarray) -> None:
        self.base = value

    @property
    def bloom(self) -> np.ndarray:
        return self.glow

    @bloom.setter
    def bloom(self, value: np.ndarray) -> None:
        self.glow = value

    def draw_orb(
        self,
        x: float,
        y: float,
        radius: float,
        color_rgb: tuple[int, int, int],
        alpha: float = 1.0,
        glow_boost: float = 0.95,
        hot_core: float = 0.55,
    ) -> None:
        """Draws a crisp anti-aliased luminous orb with optional bright white-tinted core + halo."""
        ix, iy = int(round(x)), int(round(y))
        r = max(1, int(round(radius)))
        if ix + r * 3 < 0 or ix - r * 3 >= self.w or iy + r * 3 < 0 or iy - r * 3 >= self.h:
            return
        a = max(0.0, min(1.0, float(alpha)))
        if a <= 0.01:
            return

        bgr = rgb_to_bgr_f(color_rgb, a)
        # Main crisp orb on base (blended if translucent, direct if opaque)
        if a >= 0.98:
            cv2.circle(self.base, (ix, iy), r, bgr, -1, lineType=cv2.LINE_AA)
        else:
            # Fast localized ROI blend for smooth translucent ghost orbs
            pad = r + 2
            x0, y0 = max(0, ix - pad), max(0, iy - pad)
            x1, y1 = min(self.w, ix + pad + 1), min(self.h, iy + pad + 1)
            if x1 > x0 and y1 > y0:
                roi = self.base[y0:y1, x0:x1]
                tmp = roi.copy()
                cv2.circle(tmp, (ix - x0, iy - y0), r, rgb_to_bgr_f(color_rgb, 1.0), -1, lineType=cv2.LINE_AA)
                self.base[y0:y1, x0:x1] = roi * (1.0 - a) + tmp * a

        # Specular hot core
        if hot_core > 0.02 and r >= 4:
            core_r = max(1, int(round(r * 0.48)))
            core_rgb = lerp_color(color_rgb, (255, 255, 255), hot_core)
            cv2.circle(self.base, (ix, iy), core_r, rgb_to_bgr_f(core_rgb, max(0.35, a)), -1, lineType=cv2.LINE_AA)

        # Additive bloom contribution on glow layer
        if glow_boost > 0.01:
            g_r = max(2, int(round(r * 1.15)))
            cv2.circle(self.glow, (ix, iy), g_r, rgb_to_bgr_f(color_rgb, a * glow_boost), -1, lineType=cv2.LINE_AA)

    def draw_trail(
        self,
        points: list[tuple[float, float]],
        radius: float,
        color_rgb: tuple[int, int, int],
        max_alpha: float = 0.65,
        glow_boost: float = 0.45,
        shrink: float = 0.45,
    ) -> None:
        """Draws a silky multi-step fading comet trail from oldest point -> newest point."""
        n = len(points)
        if n == 0:
            return
        c_rgb = hex_to_rgb(color_rgb)
        col_arr = np.array([c_rgb[2], c_rgb[1], c_rgb[0]], dtype=np.float32)[None, None, :]
        for idx, (px, py) in enumerate(points):
            frac = (idx + 1) / float(n + 1)
            a = max_alpha * (frac ** 1.7)
            rr = max(1.2, radius * (1.0 - shrink * (1.0 - frac)))
            ix, iy = int(round(px)), int(round(py))
            if ix + 30 < 0 or ix - 30 >= self.w or iy + 30 < 0 or iy - 30 >= self.h:
                continue
            # Additive trail onto glow + gentle base lift (super fast & silky!)
            cv2.circle(self.glow, (ix, iy), max(1, int(round(rr))), rgb_to_bgr_f(c_rgb, a * glow_boost), -1, lineType=cv2.LINE_AA)
            r_int = max(1, int(round(rr)))
            pad = r_int + 1
            x0, y0 = max(0, ix - pad), max(0, iy - pad)
            x1, y1 = min(self.w, ix + pad + 1), min(self.h, iy + pad + 1)
            if x1 > x0 and y1 > y0:
                roi = self.base[y0:y1, x0:x1]
                mask = np.zeros((y1 - y0, x1 - x0), dtype=np.float32)
                cv2.circle(mask, (ix - x0, iy - y0), r_int, a, -1, lineType=cv2.LINE_AA)
                self.base[y0:y1, x0:x1] = np.clip(roi * (1.0 - mask[:, :, None] * 0.55) + col_arr * mask[:, :, None], 0.0, 255.0)

    def draw_peg(
        self,
        x: float,
        y: float,
        radius: float,
        base_rgb: tuple[int, int, int] = (145, 160, 200),
        flash: float = 0.0,
        flash_rgb: tuple[int, int, int] = (255, 255, 255),
    ) -> None:
        """Draws a crisp peg/pin that softly illuminates on impact (`flash` in 0..1)."""
        ix, iy = int(round(x)), int(round(y))
        f = max(0.0, min(1.0, float(flash)))
        col = lerp_color(base_rgb, flash_rgb, f)
        r = max(1, int(round(radius * (1.0 + 0.35 * f))))
        cv2.circle(self.base, (ix, iy), r, rgb_to_bgr_f(col), -1, lineType=cv2.LINE_AA)
        if f > 0.05:
            cv2.circle(self.glow, (ix, iy), max(2, int(round(r * 2.0))), rgb_to_bgr_f(flash_rgb, f * 0.9), -1, lineType=cv2.LINE_AA)

    def draw_line(
        self,
        p1: tuple[float, float],
        p2: tuple[float, float],
        color_rgb: tuple[int, int, int],
        thickness: int = 2,
        glow_boost: float = 0.55,
    ) -> None:
        pt1 = (int(round(p1[0])), int(round(p1[1])))
        pt2 = (int(round(p2[0])), int(round(p2[1])))
        cv2.line(self.base, pt1, pt2, rgb_to_bgr_f(color_rgb), max(1, int(thickness)), lineType=cv2.LINE_AA)
        if glow_boost > 0.01:
            cv2.line(self.glow, pt1, pt2, rgb_to_bgr_f(color_rgb, glow_boost), max(1, int(thickness) + 2), lineType=cv2.LINE_AA)

    def draw_ring(
        self,
        cx: float,
        cy: float,
        radius: float,
        color_rgb: tuple[int, int, int],
        thickness: int = 3,
        glow_boost: float = 0.75,
        start_deg: float = 0.0,
        end_deg: float = 360.0,
    ) -> None:
        """Draws a crisp anti-aliased glowing ring or slotted arc."""
        ic = (int(round(cx)), int(round(cy)))
        ir = max(1, int(round(radius)))
        th = max(1, int(thickness))
        if abs(end_deg - start_deg) >= 359.5:
            cv2.circle(self.base, ic, ir, rgb_to_bgr_f(color_rgb), th, lineType=cv2.LINE_AA)
            if glow_boost > 0.01:
                cv2.circle(self.glow, ic, ir, rgb_to_bgr_f(color_rgb, glow_boost), th + 2, lineType=cv2.LINE_AA)
        else:
            cv2.ellipse(self.base, ic, (ir, ir), 0.0, float(start_deg), float(end_deg), rgb_to_bgr_f(color_rgb), th, lineType=cv2.LINE_AA)
            if glow_boost > 0.01:
                cv2.ellipse(self.glow, ic, (ir, ir), 0.0, float(start_deg), float(end_deg), rgb_to_bgr_f(color_rgb, glow_boost), th + 2, lineType=cv2.LINE_AA)

    def draw_ripple(self, cx: float, cy: float, radius: float, color_rgb: tuple[int, int, int], intensity: float = 0.7) -> None:
        """Draws a soft expanding shockwave ring on collision/impact."""
        a = max(0.0, min(1.0, float(intensity)))
        if a <= 0.02 or radius < 2:
            return
        ic = (int(round(cx)), int(round(cy)))
        ir = int(round(radius))
        cv2.circle(self.glow, ic, ir, rgb_to_bgr_f(color_rgb, a * 0.9), 2, lineType=cv2.LINE_AA)

    def draw_rect(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        color_rgb: tuple[int, int, int],
        filled: bool = True,
        thickness: int = 2,
        glow_boost: float = 0.4,
    ) -> None:
        p1 = (int(round(min(x0, x1))), int(round(min(y0, y1))))
        p2 = (int(round(max(x0, x1))), int(round(max(y0, y1))))
        t = -1 if filled else max(1, int(thickness))
        cv2.rectangle(self.base, p1, p2, rgb_to_bgr_f(color_rgb), t, lineType=cv2.LINE_AA)
        if glow_boost > 0.01:
            cv2.rectangle(self.glow, p1, p2, rgb_to_bgr_f(color_rgb, glow_boost), t, lineType=cv2.LINE_AA)

    def draw_polygon(
        self,
        points,
        color_rgb,
        filled: bool = True,
        thickness: int = 2,
        alpha: float = 1.0,
        glow_boost: float = 0.45,
    ) -> None:
        """Draws a crisp anti-aliased filled or outlined polygon with optional alpha & neon bloom."""
        pts = np.asarray(points, dtype=np.float32)
        if pts.ndim != 2 or pts.shape[0] < 3 or pts.shape[1] < 2:
            return
        ipts = np.round(pts[:, :2]).astype(np.int32).reshape((-1, 1, 2))
        a = max(0.0, min(1.0, float(alpha)))
        if a <= 0.01:
            return
        bgr = rgb_to_bgr_f(color_rgb, 1.0)
        if filled:
            if a >= 0.98:
                cv2.fillPoly(self.base, [ipts], bgr, lineType=cv2.LINE_AA)
            else:
                x, y, w, h = cv2.boundingRect(ipts)
                x0, y0 = max(0, x - 2), max(0, y - 2)
                x1, y1 = min(self.w, x + w + 2), min(self.h, y + h + 2)
                if x1 > x0 and y1 > y0:
                    roi = self.base[y0:y1, x0:x1]
                    tmp = roi.copy()
                    shifted = ipts.copy()
                    shifted[:, 0, 0] -= x0
                    shifted[:, 0, 1] -= y0
                    cv2.fillPoly(tmp, [shifted], bgr, lineType=cv2.LINE_AA)
                    self.base[y0:y1, x0:x1] = roi * (1.0 - a) + tmp * a
            if glow_boost > 0.01:
                cv2.fillPoly(self.glow, [ipts], rgb_to_bgr_f(color_rgb, a * glow_boost), lineType=cv2.LINE_AA)
        else:
            th = max(1, int(thickness))
            cv2.polylines(self.base, [ipts], True, rgb_to_bgr_f(color_rgb, a), th, lineType=cv2.LINE_AA)
            if glow_boost > 0.01:
                cv2.polylines(self.glow, [ipts], True, rgb_to_bgr_f(color_rgb, a * glow_boost), th + 2, lineType=cv2.LINE_AA)

    def draw_polyline(
        self,
        points,
        color_rgb,
        closed: bool = False,
        thickness: int = 2,
        alpha: float = 1.0,
        glow_boost: float = 0.55,
    ) -> None:
        """Draws a smooth anti-aliased glowing polyline (ribbons, waves, strings, laser paths)."""
        pts = np.asarray(points, dtype=np.float32)
        if pts.ndim != 2 or pts.shape[0] < 2 or pts.shape[1] < 2:
            return
        ipts = np.round(pts[:, :2]).astype(np.int32).reshape((-1, 1, 2))
        a = max(0.0, min(1.0, float(alpha)))
        if a <= 0.01:
            return
        th = max(1, int(thickness))
        cv2.polylines(self.base, [ipts], bool(closed), rgb_to_bgr_f(color_rgb, a), th, lineType=cv2.LINE_AA)
        if glow_boost > 0.01:
            cv2.polylines(self.glow, [ipts], bool(closed), rgb_to_bgr_f(color_rgb, a * glow_boost), th + 2, lineType=cv2.LINE_AA)

    def draw_arc(
        self,
        cx: float,
        cy: float,
        radius: float,
        start_deg: float,
        end_deg: float,
        color_rgb,
        thickness: int = 3,
        glow_boost: float = 0.75,
    ) -> None:
        self.draw_ring(cx, cy, radius, color_rgb, thickness=thickness, glow_boost=glow_boost, start_deg=start_deg, end_deg=end_deg)

    def draw_ellipse(
        self,
        cx: float,
        cy: float,
        rx: float,
        ry: float,
        color_rgb,
        angle_deg: float = 0.0,
        filled: bool = True,
        thickness: int = 2,
        glow_boost: float = 0.55,
    ) -> None:
        ic = (int(round(cx)), int(round(cy)))
        axes = (max(1, int(round(rx))), max(1, int(round(ry))))
        t = -1 if filled else max(1, int(thickness))
        cv2.ellipse(self.base, ic, axes, float(angle_deg), 0.0, 360.0, rgb_to_bgr_f(color_rgb), t, lineType=cv2.LINE_AA)
        if glow_boost > 0.01:
            cv2.ellipse(self.glow, ic, axes, float(angle_deg), 0.0, 360.0, rgb_to_bgr_f(color_rgb, glow_boost), t if filled else t + 2, lineType=cv2.LINE_AA)

    def draw_circle(
        self,
        cx: float,
        cy: float,
        radius: float,
        color_rgb,
        filled: bool = True,
        thickness: int = 2,
        alpha: float = 1.0,
        glow_boost: float = 0.65,
    ) -> None:
        if filled:
            self.draw_orb(cx, cy, radius, color_rgb, alpha=alpha, glow_boost=glow_boost, hot_core=0.0)
        else:
            self.draw_ring(cx, cy, radius, color_rgb, thickness=thickness, glow_boost=glow_boost)

    def draw_counter(self, text: str, y: int = 86, font_size: int = 48, color_rgb: tuple[int, int, int] = (245, 248, 255)) -> None:
        """Draws a sleek minimalist live simulation counter (e.g. 'BALLS  42') with zero ugly box."""
        if not text:
            return
        font = _load_bold_font(font_size)
        # Render crisp white alpha mask via PIL and composite cleanly onto base + subtle glow
        tmp = Image.new("L", (self.w, font_size * 2), 0)
        draw = ImageDraw.Draw(tmp)
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = max(1, bbox[2] - bbox[0])
        tx = max(10, (self.w - tw) // 2)
        draw.text((tx, 8), text, font=font, fill=255)
        mask = np.asarray(tmp, dtype=np.float32) / 255.0
        y0 = max(0, int(y))
        y1 = min(self.h, y0 + mask.shape[0])
        mh = y1 - y0
        if mh <= 0:
            return
        m = mask[:mh, :, None]
        c_rgb = hex_to_rgb(color_rgb)
        col = np.array([c_rgb[2], c_rgb[1], c_rgb[0]], dtype=np.float32)[None, None, :]
        self.base[y0:y1] = self.base[y0:y1] * (1.0 - m) + col * m
        self.glow[y0:y1] += col * m * 0.35

    def finalize(self, bloom_strength: float = 0.85, bloom_radius: int = 21) -> np.ndarray:
        """Applies fast 2-scale additive Gaussian bloom and converts BGR float32 -> RGB uint8."""
        out = self.base
        if bloom_strength > 0.01:
            # Fast dual-scale bloom on 1/2 and 1/4 resolution for rich cinematic neon glow (<4ms!)
            small1 = cv2.resize(self.glow, (self.w // 2, self.h // 2), interpolation=cv2.INTER_AREA)
            k1 = max(3, int(bloom_radius) | 1)
            blur1 = cv2.GaussianBlur(small1, (k1, k1), 0)
            small2 = cv2.resize(blur1, (self.w // 4, self.h // 4), interpolation=cv2.INTER_AREA)
            k2 = max(5, (int(bloom_radius) + 6) | 1)
            blur2 = cv2.GaussianBlur(small2, (k2, k2), 0)
            up1 = cv2.resize(blur1, (self.w, self.h), interpolation=cv2.INTER_LINEAR)
            up2 = cv2.resize(blur2, (self.w, self.h), interpolation=cv2.INTER_LINEAR)
            out = out + (up1 * 0.65 + up2 * 0.55) * float(bloom_strength)
        bgr_u8 = np.clip(out, 0.0, 255.0).astype(np.uint8)
        return cv2.cvtColor(bgr_u8, cv2.COLOR_BGR2RGB)


_FONT_CACHE: dict[int, ImageFont.FreeTypeFont] = {}


def _load_bold_font(size: int):
    sz = max(14, min(96, int(size)))
    if sz in _FONT_CACHE:
        return _FONT_CACHE[sz]
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ):
        try:
            f = ImageFont.truetype(path, sz)
            _FONT_CACHE[sz] = f
            return f
        except Exception:
            continue
    return ImageFont.load_default()


# ==============================================================================
# PROCEDURAL MUSICAL SCALE & TACTILE ASMR AUDIO MIXER
# ==============================================================================

SCALES = {
    "pentatonic": [0, 2, 4, 7, 9],
    "minor_pentatonic": [0, 3, 5, 7, 10],
    "major": [0, 2, 4, 5, 7, 9, 11],
    "minor": [0, 2, 3, 5, 7, 8, 10],
    "lydian": [0, 2, 4, 6, 7, 9, 11],
    "dorian": [0, 2, 3, 5, 7, 9, 10],
    "hirajoshi": [0, 2, 3, 7, 8],
}


def scale_freq(index: int, scale_name: str = "pentatonic", root_midi: int = 60, octaves: int = 3) -> float:
    """Returns a SINGLE pleasing musical frequency in Hz (float) for integer `index`."""
    steps = SCALES.get(str(scale_name or "pentatonic").lower(), SCALES["pentatonic"])
    total = len(steps) * max(1, int(octaves))
    idx = int(index) % total
    oct_shift, deg = divmod(idx, len(steps))
    midi = int(root_midi) + oct_shift * 12 + steps[deg]
    return 440.0 * (2.0 ** ((midi - 69) / 12.0))


def scale_freqs(count: int = 16, scale_name: str = "pentatonic", root_midi: int = 60, octaves: int = 3) -> list[float]:
    """Returns a LIST of `count` ascending musical frequencies in Hz."""
    return [scale_freq(i, scale_name=scale_name, root_midi=root_midi, octaves=octaves) for i in range(max(1, int(count)))]


class AudioMixer:
    """
    Studio stereo musical synthesizer for physics impact & harmonic wave events.
    Supports timbres: 'marimba', 'crystal', 'kalimba', 'glass', 'harp', 'piano', 'thock', 'bell', 'sub'.
    """

    def __init__(self, duration_sec: float, sample_rate: int = 44100):
        self.duration_sec = float(duration_sec)
        self.sr = int(sample_rate)
        self.n_samples = int(round(self.duration_sec * self.sr))
        self.left = np.zeros(self.n_samples, dtype=np.float32)
        self.right = np.zeros(self.n_samples, dtype=np.float32)

    def add_note(
        self,
        t_sec: float,
        freq_hz: float,
        pan: float = 0.0,
        velocity: float = 0.75,
        timbre: str = "marimba",
        decay_sec: float = 0.45,
        **kwargs,
    ) -> None:
        if "volume" in kwargs and velocity == 0.75:
            velocity = kwargs["volume"]
        if "amp" in kwargs and velocity == 0.75:
            velocity = kwargs["amp"]
        if "duration" in kwargs and decay_sec == 0.45:
            decay_sec = kwargs["duration"]
        s0 = int(round(float(t_sec) * self.sr))
        if s0 < 0 or s0 >= self.n_samples - 16:
            return
        dur = max(0.06, min(1.8, float(decay_sec)))
        n = min(int(dur * self.sr), self.n_samples - s0)
        if n <= 16:
            return
        t = np.arange(n, dtype=np.float32) / float(self.sr)
        f = max(40.0, min(6000.0, float(freq_hz)))
        vel = max(0.05, min(1.2, float(velocity)))
        tb = str(timbre or "marimba").lower()

        if tb == "crystal" or tb == "bell":
            attack = 1.0 - np.exp(-t * 900.0)
            sig = (
                np.sin(2.0 * np.pi * f * t) * np.exp(-t * (4.5 / dur))
                + 0.42 * np.sin(2.0 * np.pi * (f * 2.756) * t) * np.exp(-t * (8.5 / dur))
                + 0.18 * np.sin(2.0 * np.pi * (f * 5.404) * t) * np.exp(-t * (14.0 / dur))
            ) * attack
        elif tb == "glass":
            attack = 1.0 - np.exp(-t * 1200.0)
            sig = (
                np.sin(2.0 * np.pi * f * t) * np.exp(-t * (5.5 / dur))
                + 0.35 * np.sin(2.0 * np.pi * (f * 2.32) * t) * np.exp(-t * (11.0 / dur))
            ) * attack
        elif tb == "kalimba" or tb == "harp":
            attack = 1.0 - np.exp(-t * 750.0)
            sig = (
                np.sin(2.0 * np.pi * f * t) * np.exp(-t * (5.0 / dur))
                + 0.50 * np.sin(2.0 * np.pi * (f * 2.0) * t) * np.exp(-t * (9.0 / dur))
                + 0.22 * np.sin(2.0 * np.pi * (f * 3.0) * t) * np.exp(-t * (15.0 / dur))
            ) * attack
        elif tb == "piano":
            attack = 1.0 - np.exp(-t * 650.0)
            sig = (
                np.sin(2.0 * np.pi * f * t) * np.exp(-t * (4.0 / dur))
                + 0.45 * np.sin(2.0 * np.pi * (f * 2.0) * t) * np.exp(-t * (6.5 / dur))
                + 0.20 * np.sin(2.0 * np.pi * (f * 3.0) * t) * np.exp(-t * (10.0 / dur))
                + 0.08 * np.sin(2.0 * np.pi * (f * 4.0) * t) * np.exp(-t * (14.0 / dur))
            ) * attack
        elif tb == "thock":
            attack = 1.0 - np.exp(-t * 1800.0)
            glide = f * (1.0 + 0.35 * np.exp(-t * 95.0))
            phase = 2.0 * np.pi * np.cumsum(glide) / float(self.sr)
            sig = np.sin(phase) * np.exp(-t * 28.0) * attack
        elif tb == "sub":
            attack = 1.0 - np.exp(-t * 180.0)
            sig = np.sin(2.0 * np.pi * min(130.0, f) * t) * np.exp(-t * (4.5 / dur)) * attack
        else:  # warm resonant marimba (default)
            attack = 1.0 - np.exp(-t * 1100.0)
            sig = (
                np.sin(2.0 * np.pi * f * t) * np.exp(-t * (6.2 / dur))
                + 0.28 * np.sin(2.0 * np.pi * (f * 4.0) * t) * np.exp(-t * (18.0 / dur))
                + 0.09 * np.sin(2.0 * np.pi * (f * 10.0) * t) * np.exp(-t * (40.0 / dur))
            ) * attack

        sig = (sig * vel * 0.26).astype(np.float32)
        p = max(-0.92, min(0.92, float(pan)))
        gl = math.sqrt(0.5 * (1.0 - p))
        gr = math.sqrt(0.5 * (1.0 + p))
        self.left[s0 : s0 + n] += sig * gl
        self.right[s0 : s0 + n] += sig * gr

    def add_drone(
        self,
        t_start: float,
        duration: float,
        freq_hz: float,
        volume: float = 0.18,
        pan: float = 0.0,
    ) -> None:
        """Adds a warm, breathing harmonic pad/sub-bass drone with smooth fade-in/out."""
        s0 = max(0, int(round(float(t_start) * self.sr)))
        n = min(int(round(max(0.05, float(duration)) * self.sr)), self.n_samples - s0)
        if n <= 32:
            return
        t = np.arange(n, dtype=np.float32) / float(self.sr)
        f = max(35.0, min(2000.0, float(freq_hz)))
        fade = min(int(0.25 * self.sr), n // 4)
        env = np.ones(n, dtype=np.float32)
        if fade > 1:
            ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
            env[:fade] = ramp
            env[-fade:] = ramp[::-1]
        lfo = 0.85 + 0.15 * np.sin(2.0 * np.pi * 0.5 * t)
        sig = (
            np.sin(2.0 * np.pi * f * t)
            + 0.32 * np.sin(2.0 * np.pi * (f * 1.5) * t)
            + 0.18 * np.sin(2.0 * np.pi * (f * 2.0) * t)
        ) * env * lfo * max(0.01, min(0.6, float(volume))) * 0.25
        p = max(-0.92, min(0.92, float(pan)))
        self.left[s0 : s0 + n] += sig.astype(np.float32) * math.sqrt(0.5 * (1.0 - p))
        self.right[s0 : s0 + n] += sig.astype(np.float32) * math.sqrt(0.5 * (1.0 + p))

    def add_noise_burst(
        self,
        t_sec: float,
        duration: float = 0.14,
        pan: float = 0.0,
        velocity: float = 0.35,
    ) -> None:
        """Adds a soft filtered air/shimmer/pneumatic transient burst."""
        s0 = int(round(float(t_sec) * self.sr))
        if s0 < 0 or s0 >= self.n_samples - 32:
            return
        n = min(int(round(max(0.03, min(1.0, float(duration))) * self.sr)), self.n_samples - s0)
        if n <= 32:
            return
        rng = np.random.default_rng(s0 + n)
        noise = rng.standard_normal(n).astype(np.float32)
        # Smooth low-pass moving average for airy silkiness (no harsh static)
        kernel = np.ones(9, dtype=np.float32) / 9.0
        smooth = np.convolve(noise, kernel, mode="same")
        t = np.arange(n, dtype=np.float32) / float(n)
        env = np.sin(np.pi * t) ** 1.6
        sig = smooth * env * max(0.02, min(0.8, float(velocity))) * 0.22
        p = max(-0.92, min(0.92, float(pan)))
        self.left[s0 : s0 + n] += sig.astype(np.float32) * math.sqrt(0.5 * (1.0 - p))
        self.right[s0 : s0 + n] += sig.astype(np.float32) * math.sqrt(0.5 * (1.0 + p))

    def finalize(self, reverb_mix: float = 0.22) -> np.ndarray:
        """Adds gentle lush stereo tap reverb + soft tanh limiter and returns (N, 2) float32."""
        L = self.left.copy()
        R = self.right.copy()
        if reverb_mix > 0.01:
            taps = [(0.043, 0.36), (0.079, 0.25), (0.131, 0.17), (0.211, 0.11)]
            wet_l = np.zeros_like(L)
            wet_r = np.zeros_like(R)
            for idx, (delay_s, gain) in enumerate(taps):
                d = int(delay_s * self.sr)
                if d < self.n_samples:
                    if idx % 2 == 0:
                        wet_l[d:] += R[:-d] * gain
                        wet_r[d:] += L[:-d] * gain
                    else:
                        wet_l[d:] += L[:-d] * gain
                        wet_r[d:] += R[:-d] * gain
            mix = max(0.0, min(0.5, float(reverb_mix)))
            L = L + wet_l * mix
            R = R + wet_r * mix

        stereo = np.stack([L, R], axis=1)
        # Soft saturation prevents harsh digital clipping during dense ball cascades
        peak = max(float(np.max(np.abs(stereo))), 1e-6)
        if peak > 0.85:
            stereo = np.tanh(stereo * (1.25 / peak)) * 0.86
        else:
            stereo = stereo * (0.85 / peak)
        return stereo.astype(np.float32)
