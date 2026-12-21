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

    def draw_velocity_ribbon(
        self,
        points: list[tuple[float, float]],
        max_radius: float = 12.0,
        color_rgb=(56, 189, 248),
        tip_color_rgb=None,
        max_alpha: float = 0.72,
        glow_boost: float = 0.68,
    ) -> None:
        """Draws a continuous tapered glowing comet ribbon (no dotted gaps even at high velocity)."""
        n = len(points)
        if n < 2:
            return
        c_tail = hex_to_rgb(color_rgb)
        c_tip = hex_to_rgb(tip_color_rgb) if tip_color_rgb else lerp_color(c_tail, (255, 255, 255), 0.35)
        for i in range(n - 1):
            p1, p2 = points[i], points[i + 1]
            # Skip huge teleport discontinuities
            if (p2[0] - p1[0]) ** 2 + (p2[1] - p1[1]) ** 2 > 14000.0:
                continue
            frac = (i + 1) / float(n - 1)
            fade = max_alpha * (frac ** 1.65)
            th = max(1, int(round(max_radius * 1.45 * (0.18 + 0.82 * frac))))
            seg_col = lerp_color(c_tail, c_tip, frac * 0.65)
            pt1 = (int(round(p1[0])), int(round(p1[1])))
            pt2 = (int(round(p2[0])), int(round(p2[1])))
            cv2.line(self.glow, pt1, pt2, rgb_to_bgr_f(seg_col, fade * glow_boost), th + 3, lineType=cv2.LINE_AA)
            cv2.line(self.base, pt1, pt2, rgb_to_bgr_f(seg_col, fade * 0.85), max(1, int(round(th * 0.65))), lineType=cv2.LINE_AA)

    def draw_shockwave(
        self,
        cx: float,
        cy: float,
        radius: float,
        color_rgb=(56, 189, 248),
        progress: float = 0.35,
        thickness: int = 4,
    ) -> None:
        """Draws a dramatic dual-ring neon impact shockwave (outer chromatic halo + white-hot inner edge)."""
        p = max(0.0, min(1.0, float(progress)))
        fade = (1.0 - p) ** 1.35
        if fade <= 0.03 or radius < 3.0:
            return
        c = hex_to_rgb(color_rgb)
        ic = (int(round(cx)), int(round(cy)))
        ir = max(2, int(round(radius)))
        th = max(1, int(round(thickness * (0.45 + 0.55 * fade))))
        cv2.circle(self.glow, ic, ir, rgb_to_bgr_f(c, fade * 1.15), th + 4, lineType=cv2.LINE_AA)
        cv2.circle(self.base, ic, ir, rgb_to_bgr_f(lerp_color(c, (255, 255, 255), 0.55 * fade), fade), th, lineType=cv2.LINE_AA)

    def draw_progress_arc(
        self,
        cx: float,
        cy: float,
        radius: float,
        progress: float,
        color_rgb=(56, 189, 248),
        label: str = "",
        value_text: str = "",
        thickness: int = 7,
    ) -> None:
        """Draws a sleek glowing circular meter (e.g., SPEED / RINGS / SIZE / SYNC %) with clean center readout."""
        p = max(0.0, min(1.0, float(progress)))
        c = hex_to_rgb(color_rgb)
        ic = (int(round(cx)), int(round(cy)))
        ir = max(14, int(round(radius)))
        th = max(2, int(thickness))
        # Subtle dark track ring
        cv2.circle(self.base, ic, ir, rgb_to_bgr_f((40, 52, 78), 0.7), th, lineType=cv2.LINE_AA)
        if p > 0.005:
            end_deg = -90.0 + 360.0 * p
            cv2.ellipse(self.glow, ic, (ir, ir), 0.0, -90.0, end_deg, rgb_to_bgr_f(c, 0.95), th + 3, lineType=cv2.LINE_AA)
            cv2.ellipse(self.base, ic, (ir, ir), 0.0, -90.0, end_deg, rgb_to_bgr_f(lerp_color(c, (255, 255, 255), 0.25)), th, lineType=cv2.LINE_AA)
        if value_text or label:
            from PIL import Image, ImageDraw
            box = int(ir * 2.2)
            im = Image.new("RGBA", (box, box), (0, 0, 0, 0))
            dr = ImageDraw.Draw(im)
            if value_text:
                fv = _load_bold_font(max(16, int(ir * 0.55)))
                vb = dr.textbbox((0, 0), str(value_text), font=fv)
                vw, vh = vb[2] - vb[0], vb[3] - vb[1]
                vy = (box - vh) // 2 - (int(ir * 0.16) if label else 0)
                dr.text(((box - vw) // 2, vy), str(value_text), font=fv, fill=(248, 250, 252, 255))
            if label:
                fl = _load_bold_font(max(11, int(ir * 0.24)))
                lb = dr.textbbox((0, 0), str(label).upper(), font=fl)
                lw = lb[2] - lb[0]
                ly = box // 2 + int(ir * 0.18)
                dr.text(((box - lw) // 2, ly), str(label).upper(), font=fl, fill=(c[0], c[1], c[2], 235))
            arr = np.asarray(im, dtype=np.float32)
            x0, y0 = int(round(cx - box * 0.5)), int(round(cy - box * 0.5))
            sx0, sy0 = max(0, x0), max(0, y0)
            sx1, sy1 = min(self.w, x0 + box), min(self.h, y0 + box)
            if sx1 > sx0 and sy1 > sy0:
                sub = arr[sy0 - y0 : sy1 - y0, sx0 - x0 : sx1 - x0]
                alpha = sub[:, :, 3:4] / 255.0
                bgr = sub[:, :, [2, 1, 0]]
                self.base[sy0:sy1, sx0:sx1] = self.base[sy0:sy1, sx0:sx1] * (1.0 - alpha) + bgr * alpha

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

    def draw_heading(
        self,
        title: str,
        subtitle: str = "",
        y: int = 44,
        style: str = "cyber",
        accent_rgb=None,
        size: int = 56,
    ) -> None:
        """
        Draws a sleek, modern viral-Shorts-style neon gradient heading with crisp dark stroke,
        colored bloom halo, tapered glowing accent divider, and optional spaced subtitle.
        Styles: 'cyber' (cyan->violet), 'gold' (champagne->amber), 'fire' (yellow->rose->magenta),
                'emerald' (mint->cyan), 'rainbow', or 'neon' (white->accent_rgb).
        """
        title_s = str(title or "").strip().upper()
        if not title_s:
            return
        cache_key = ("heading", self.w, title_s, str(subtitle or "").strip().upper(), str(style).lower(), hex_to_rgb(accent_rgb) if accent_rgb else None, int(size))
        cached = _HEADING_CACHE.get(cache_key)
        if cached is None:
            # Auto-fit font size cleanly inside 86% of frame width
            fsz = max(24, min(74, int(size)))
            font = _load_bold_font(fsz)
            tmp_probe = ImageDraw.Draw(Image.new("L", (16, 16), 0))
            while fsz > 24:
                bb = tmp_probe.textbbox((0, 0), title_s, font=font)
                if (bb[2] - bb[0]) <= int(self.w * 0.86):
                    break
                fsz -= 3
                font = _load_bold_font(fsz)

            bb = tmp_probe.textbbox((0, 0), title_s, font=font)
            tw, th = max(1, bb[2] - bb[0]), max(1, bb[3] - bb[1])
            tx = (self.w - tw) // 2 - bb[0]
            pad_top = 12
            sub_s = str(subtitle or "").strip().upper()
            sub_h = 34 if sub_s else 0
            band_h = th + pad_top + 24 + sub_h

            # Render crisp text mask + thicker dark outline stroke mask
            text_mask_img = Image.new("L", (self.w, band_h), 0)
            stroke_mask_img = Image.new("L", (self.w, band_h), 0)
            d_txt = ImageDraw.Draw(text_mask_img)
            d_str = ImageDraw.Draw(stroke_mask_img)
            d_str.text((tx, pad_top - bb[1]), title_s, font=font, fill=255, stroke_width=4, stroke_fill=255)
            d_txt.text((tx, pad_top - bb[1]), title_s, font=font, fill=255)

            tmask = np.asarray(text_mask_img, dtype=np.float32) / 255.0
            smask = np.asarray(stroke_mask_img, dtype=np.float32) / 255.0
            # Soft drop shadow shifted down 4px
            shadow = np.zeros_like(smask)
            shadow[4:, :] = smask[:-4, :] * 0.72

            # Build smooth diagonal/horizontal gradient in BGR float32
            st = str(style or "cyber").lower()
            if st == "gold":
                stops = [(255, 250, 210), (251, 191, 36), (249, 115, 22)]
                glow_rgb = (251, 191, 36)
            elif st == "fire":
                stops = [(254, 240, 138), (251, 113, 133), (236, 72, 153)]
                glow_rgb = (244, 63, 94)
            elif st == "emerald":
                stops = [(220, 252, 231), (52, 211, 153), (34, 211, 238)]
                glow_rgb = (52, 211, 153)
            elif st == "rainbow":
                stops = [(34, 211, 238), (168, 85, 247), (244, 63, 94), (251, 191, 36)]
                glow_rgb = (168, 85, 247)
            elif st == "neon" and accent_rgb is not None:
                acc = hex_to_rgb(accent_rgb)
                stops = [(255, 255, 255), lerp_color((255, 255, 255), acc, 0.55), acc]
                glow_rgb = acc
            else:  # cyber (electric white-cyan -> sky -> neon violet)
                stops = [(235, 252, 255), (56, 189, 248), (192, 132, 252)]
                glow_rgb = hex_to_rgb(accent_rgb) if accent_rgb else (56, 189, 248)

            # Horizontal + slight vertical glossy sweep across the title span
            x_left = max(0, (self.w - tw) // 2)
            x_span = max(1.0, float(tw))
            gx = np.clip((np.arange(self.w, dtype=np.float32) - x_left) / x_span, 0.0, 1.0)[None, :]
            gy = np.linspace(0.0, 1.0, band_h, dtype=np.float32)[:, None]
            grad_u = np.clip(gx * 0.72 + gy * 0.28, 0.0, 1.0)
            n_seg = len(stops) - 1
            grad_bgr = np.zeros((band_h, self.w, 3), dtype=np.float32)
            for s_i in range(n_seg):
                lo_u = s_i / float(n_seg)
                hi_u = (s_i + 1) / float(n_seg)
                local_t = np.clip((grad_u - lo_u) / max(1e-5, hi_u - lo_u), 0.0, 1.0)
                mask_seg = (grad_u >= lo_u) & (grad_u <= hi_u + (1e-3 if s_i == n_seg - 1 else 0.0))
                c0 = np.array([stops[s_i][2], stops[s_i][1], stops[s_i][0]], dtype=np.float32)
                c1 = np.array([stops[s_i + 1][2], stops[s_i + 1][1], stops[s_i + 1][0]], dtype=np.float32)
                blended = c0[None, None, :] * (1.0 - local_t[:, :, None]) + c1[None, None, :] * local_t[:, :, None]
                grad_bgr = np.where(mask_seg[:, :, None], blended, grad_bgr)

            # Subtle tapered glowing underline bar below title
            bar_y = pad_top + th + 9
            bar_half = min(int(tw * 0.42), int(self.w * 0.34))
            bar_mask = np.zeros((band_h, self.w), dtype=np.float32)
            if 0 <= bar_y < band_h - 3 and bar_half > 10:
                xs = np.abs(np.arange(self.w, dtype=np.float32) - self.w * 0.5)
                bar_profile = np.clip(1.0 - xs / float(bar_half), 0.0, 1.0) ** 1.4
                bar_mask[bar_y : bar_y + 3, :] = bar_profile[None, :]

            # Optional crisp spaced subtitle below accent bar
            sub_mask = np.zeros((band_h, self.w), dtype=np.float32)
            if sub_s:
                sub_font = _load_bold_font(20)
                spaced = "  ".join(sub_s) if len(sub_s) <= 18 else sub_s
                sbb = tmp_probe.textbbox((0, 0), spaced, font=sub_font)
                stw = max(1, sbb[2] - sbb[0])
                if stw > int(self.w * 0.88):
                    spaced = sub_s
                    sbb = tmp_probe.textbbox((0, 0), spaced, font=sub_font)
                    stw = max(1, sbb[2] - sbb[0])
                sub_img = Image.new("L", (self.w, band_h), 0)
                ImageDraw.Draw(sub_img).text(((self.w - stw) // 2 - sbb[0], bar_y + 9 - sbb[1]), spaced, font=sub_font, fill=255)
                sub_mask = np.asarray(sub_img, dtype=np.float32) / 255.0

            glow_col_bgr = np.array([glow_rgb[2], glow_rgb[1], glow_rgb[0]], dtype=np.float32)[None, None, :]
            cached = (band_h, tmask[:, :, None], smask[:, :, None], shadow[:, :, None], grad_bgr, bar_mask[:, :, None], sub_mask[:, :, None], glow_col_bgr)
            if len(_HEADING_CACHE) > 32:
                _HEADING_CACHE.clear()
            _HEADING_CACHE[cache_key] = cached

        band_h, tm, sm, sh, grad_bgr, bm, subm, glow_col = cached
        y0 = max(0, int(y))
        y1 = min(self.h, y0 + band_h)
        mh = y1 - y0
        if mh <= 0:
            return
        roi = self.base[y0:y1]
        # Dark drop shadow + dark crisp outline stroke
        roi = roi * (1.0 - sh[:mh] * 0.70)
        roi = roi * (1.0 - sm[:mh] * 0.88) + np.array([8.0, 10.0, 18.0], dtype=np.float32) * (sm[:mh] * 0.88)
        # Gradient text fill + luminous accent bar + crisp silver-white subtitle
        roi = roi * (1.0 - tm[:mh]) + grad_bgr[:mh] * tm[:mh]
        roi = np.clip(roi + glow_col * bm[:mh] * 0.95, 0.0, 255.0)
        roi = roi * (1.0 - subm[:mh] * 0.92) + np.array([245.0, 232.0, 220.0], dtype=np.float32) * (subm[:mh] * 0.92)
        self.base[y0:y1] = roi
        # Colored neon outer glow for bloom pass
        self.glow[y0:y1] += grad_bgr[:mh] * tm[:mh] * 0.45 + glow_col * bm[:mh] * 0.95

    def draw_scoreboard(
        self,
        items: list[tuple[str, int | float, object]],
        y: int = 152,
    ) -> None:
        """
        Draws sleek live neon team/category score indicators horizontally across the top:
        items = [("CYAN", 14, "#22d3ee"), ("PINK", 19, "#f43f5e"), ("GOLD", 11, "#fbbf24")]
        """
        if not items:
            return
        n = len(items)
        margin = 34
        usable_w = self.w - 2 * margin
        slot_w = usable_w / float(n)
        max_val = max([float(v) for _, v, _ in items] + [1.0])
        font = _load_bold_font(22)
        tmp_probe = ImageDraw.Draw(Image.new("L", (16, 16), 0))
        for i, (label, val, col) in enumerate(items):
            cx = margin + slot_w * (i + 0.5)
            c_rgb = hex_to_rgb(col)
            # Glowing team dot + crisp text
            txt = f"{str(label).upper()}  {int(round(float(val)))}"
            bb = tmp_probe.textbbox((0, 0), txt, font=font)
            tw = max(1, bb[2] - bb[0])
            th = max(1, bb[3] - bb[1])
            dot_x = cx - tw * 0.5 - 12
            self.draw_orb(dot_x, y + th * 0.5, radius=6.5, color_rgb=c_rgb, alpha=1.0, glow_boost=0.85, hot_core=0.5)
            # Render label text into small strip
            img_t = Image.new("L", (tw + 10, th + 10), 0)
            ImageDraw.Draw(img_t).text((2 - bb[0], 2 - bb[1]), txt, font=font, fill=255)
            m = (np.asarray(img_t, dtype=np.float32) / 255.0)[:, :, None]
            x0 = max(0, int(round(cx - tw * 0.5 + 4)))
            y0 = max(0, int(round(y - 2)))
            x1 = min(self.w, x0 + m.shape[1])
            y1 = min(self.h, y0 + m.shape[0])
            if x1 > x0 and y1 > y0:
                mm = m[: y1 - y0, : x1 - x0]
                tcol = np.array([252.0, 246.0, 240.0], dtype=np.float32)[None, None, :]
                self.base[y0:y1, x0:x1] = self.base[y0:y1, x0:x1] * (1.0 - mm) + tcol * mm
            # Sleek mini progress bar under each team score
            bar_w = min(slot_w * 0.72, 120.0)
            bx0 = cx - bar_w * 0.5
            by = y + th + 10
            self.draw_rect(bx0, by, bx0 + bar_w, by + 4, (32, 40, 62), filled=True, glow_boost=0.0)
            fill_w = max(4.0, bar_w * (max(0.0, float(val)) / max_val))
            self.draw_rect(bx0, by, bx0 + fill_w, by + 4, c_rgb, filled=True, glow_boost=0.75)

    def draw_winner_banner(
        self,
        text: str,
        color_rgb,
        y: int | None = None,
        progress: float = 1.0,
        subtitle: str = "",
    ) -> None:
        """Draws a dramatic glowing finale banner (e.g., 'CYAN WINS!') + optional debate subtitle for YT Shorts comments."""
        p = max(0.0, min(1.0, float(progress)))
        if p <= 0.01 or not text:
            return
        cy = int(self.h * 0.48) if y is None else int(y)
        c_rgb = hex_to_rgb(color_rgb)
        sub_s = str(subtitle or "").strip()
        half_h = int((86 if sub_s else 66) * min(1.0, p * 1.4))
        y0, y1 = max(0, cy - half_h), min(self.h, cy + half_h)
        if y1 > y0:
            self.base[y0:y1] = self.base[y0:y1] * (1.0 - 0.78 * p)
            self.glow[y0:y1] = self.glow[y0:y1] * (1.0 - 0.88 * p)
            self.draw_line((40, y0), (self.w - 40, y0), c_rgb, thickness=3, glow_boost=1.05 * p)
            self.draw_line((40, y1 - 1), (self.w - 40, y1 - 1), c_rgb, thickness=3, glow_boost=1.05 * p)
        head_y = cy - (56 if sub_s else 34)
        self.draw_heading(str(text), subtitle=sub_s, y=head_y, style="neon", accent_rgb=c_rgb, size=int(56 * (0.85 + 0.15 * p)))

    def draw_callout(
        self,
        x: float,
        y: float,
        text: str,
        color_rgb=(255, 255, 255),
        progress: float = 0.0,
        size: int = 24,
    ) -> None:
        """Draws a crisp floating impact micro-callout (e.g., '+1', '2x!', 'RING 9!') rising & fading smoothly."""
        p = max(0.0, min(1.0, float(progress)))
        s = str(text or "").strip()
        if not s or p >= 0.99:
            return
        alpha = min(1.0, p * 5.0) * ((1.0 - p) ** 1.35)
        if alpha <= 0.04:
            return
        c_rgb = hex_to_rgb(color_rgb)
        font = _load_bold_font(max(14, min(42, int(size))))
        probe = ImageDraw.Draw(Image.new("L", (16, 16), 0))
        bb = probe.textbbox((0, 0), s, font=font)
        tw = max(1, bb[2] - bb[0])
        th = max(1, bb[3] - bb[1])
        pad = 6
        img_t = Image.new("L", (tw + pad * 2, th + pad * 2), 0)
        ImageDraw.Draw(img_t).text((pad - bb[0], pad - bb[1]), s, font=font, fill=255)
        mask = np.asarray(img_t, dtype=np.float32) / 255.0
        stroke = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
        cx = int(round(float(x)))
        cy = int(round(float(y) - p * 46.0))
        x0 = cx - mask.shape[1] // 2
        y0 = cy - mask.shape[0] // 2
        x1 = x0 + mask.shape[1]
        y1 = y0 + mask.shape[0]
        sx0, sy0 = max(0, x0), max(0, y0)
        sx1, sy1 = min(self.w, x1), min(self.h, y1)
        if sx1 <= sx0 or sy1 <= sy0:
            return
        mm = mask[sy0 - y0 : sy1 - y0, sx0 - x0 : sx1 - x0, None] * alpha
        sm = stroke[sy0 - y0 : sy1 - y0, sx0 - x0 : sx1 - x0, None] * (alpha * 0.85)
        col_bgr = np.array([float(c_rgb[2]), float(c_rgb[1]), float(c_rgb[0])], dtype=np.float32)[None, None, :]
        roi = self.base[sy0:sy1, sx0:sx1]
        roi = roi * (1.0 - sm) + np.array([6.0, 8.0, 14.0], dtype=np.float32) * sm
        roi = roi * (1.0 - mm) + col_bgr * mm
        self.base[sy0:sy1, sx0:sx1] = roi
        self.glow[sy0:sy1, sx0:sx1] += col_bgr * mm * 0.55

    def draw_vignette_pulse(self, color_rgb, intensity: float = 0.35) -> None:
        """Adds a sleek radial neon border pulse on breakthroughs, ring shatters & finale climaxes (<1ms)."""
        inten = max(0.0, min(0.85, float(intensity)))
        if inten <= 0.01:
            return
        c_rgb = hex_to_rgb(color_rgb)
        col_bgr = np.array([float(c_rgb[2]), float(c_rgb[1]), float(c_rgb[0])], dtype=np.float32)[None, None, :]
        ring_mask = _get_edge_pulse_mask(self.w, self.h)
        add = col_bgr * (ring_mask[:, :, None] * (inten * 0.55))
        self.base = np.clip(self.base + add * 0.55, 0.0, 255.0)
        self.glow += add * 0.90

    def apply_camera_shake(self, dx: float = 0.0, dy: float = 0.0, zoom: float = 1.0) -> None:
        """Applies fast climax micro-shake and subtle impact zoom pulse without black border artifacts."""
        z = max(1.0, min(1.20, float(zoom)))
        ox = max(-36.0, min(36.0, float(dx)))
        oy = max(-36.0, min(36.0, float(dy)))
        if abs(ox) < 0.25 and abs(oy) < 0.25 and abs(z - 1.0) < 0.002:
            return
        cx, cy = self.w * 0.5, self.h * 0.5
        M = np.array(
            [[z, 0.0, cx * (1.0 - z) + ox], [0.0, z, cy * (1.0 - z) + oy]],
            dtype=np.float32,
        )
        self.base = cv2.warpAffine(self.base, M, (self.w, self.h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        self.glow = cv2.warpAffine(self.glow, M, (self.w, self.h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0.0, 0.0, 0.0))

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
_HEADING_CACHE: dict[tuple, tuple] = {}
_EDGE_PULSE_CACHE: dict[tuple[int, int], np.ndarray] = {}


def _get_edge_pulse_mask(w: int, h: int) -> np.ndarray:
    key = (int(w), int(h))
    cached = _EDGE_PULSE_CACHE.get(key)
    if cached is not None:
        return cached
    ys = np.linspace(-1.0, 1.0, h, dtype=np.float32)[:, None]
    xs = np.linspace(-1.0, 1.0, w, dtype=np.float32)[None, :]
    edge = np.maximum(np.abs(xs), np.abs(ys))
    mask = np.clip((edge - 0.72) / 0.28, 0.0, 1.0) ** 2.1
    _EDGE_PULSE_CACHE[key] = mask
    return mask


# ==============================================================================
# ZERO-OVERLAP 2D RIGID-BODY PHYSICS ENGINE (`PhysicsWorld2D`)
# General-purpose flat 2D physics for races, mazes, plinko, escape rings, funnels,
# multiplying balls, breakable HP blocks, portals, pinball arenas & column stacking!
# ==============================================================================

class PhysicsWorld2D:
    """
    Rock-solid sub-stepped 2D physics engine with spatial-hash O(N) non-overlapping ball-ball
    collisions (supports 250+ balls smoothly), ball-peg impacts, ball-segment walls, breakable
    HP neon blocks, teleport portals, rotating spinners, and rotating slotted rings.
    """

    def __init__(
        self,
        width: float = 720.0,
        height: float = 1280.0,
        gravity: float = 920.0,
        restitution: float = 0.82,
        damping: float = 0.9992,
        substeps: int = 4,
        max_speed: float = 1500.0,
    ):
        self.width = float(width)
        self.height = float(height)
        self.gravity = float(gravity)
        self.restitution = float(restitution)
        self.damping = float(damping)
        self.substeps = max(1, min(12, int(substeps)))
        self.max_speed = float(max_speed)
        self.balls: list[dict] = []
        self.pegs: list[dict] = []
        self.segments: list[dict] = []
        self.rings: list[dict] = []
        self.spinners: list[dict] = []
        self.blocks: list[dict] = []
        self.portals: list[dict] = []
        self.shockwaves: list[list] = []  # [x, y, max_r, color_rgb, age, life]
        self.callouts: list[list] = []    # [x, y, text, color_rgb, age, life]
        self._sim_time: float = 0.0

    def spawn_shockwave(
        self,
        x: float,
        y: float,
        color=(56, 189, 248),
        max_radius: float = 95.0,
        life_sec: float = 0.35,
    ) -> None:
        """Queues an expanding neon impact shockwave rendered automatically by draw_snapshot()."""
        self.shockwaves.append([float(x), float(y), max(12.0, float(max_radius)), hex_to_rgb(color), 0.0, max(0.08, float(life_sec))])
        if len(self.shockwaves) > 28:
            self.shockwaves = self.shockwaves[-28:]

    def spawn_callout(
        self,
        x: float,
        y: float,
        text: str,
        color=(255, 255, 255),
        life_sec: float = 0.65,
    ) -> None:
        """Queues a floating impact micro-callout (e.g., '+1', 'BREAK!', '2x!') drawn by draw_snapshot()."""
        s = str(text or "").strip()[:16]
        if not s:
            return
        self.callouts.append([float(x), float(y), s, hex_to_rgb(color), 0.0, max(0.18, float(life_sec))])
        if len(self.callouts) > 18:
            self.callouts = self.callouts[-18:]

    def add_block(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        hp: int = 3,
        color=(56, 189, 248),
        restitution: float | None = None,
        label: str = "",
    ) -> dict:
        """Adds a glowing breakable neon HP block (x, y = top-left). Shatters with shockwave when hp hits 0."""
        blk = {
            "x": float(x),
            "y": float(y),
            "w": max(10.0, float(w)),
            "h": max(10.0, float(h)),
            "hp": max(1, int(hp)),
            "max_hp": max(1, int(hp)),
            "color": hex_to_rgb(color),
            "restitution": self.restitution if restitution is None else float(restitution),
            "label": str(label or ""),
            "flash": 0.0,
            "alive": True,
        }
        self.blocks.append(blk)
        return blk

    def add_portal(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        radius: float = 28.0,
        color1=(34, 211, 238),
        color2=(249, 115, 22),
        cooldown_sec: float = 0.35,
    ) -> dict:
        """Adds a paired glowing teleport portal (entering A warps out B and vice versa, preserving velocity)."""
        pt = {
            "x1": float(x1),
            "y1": float(y1),
            "x2": float(x2),
            "y2": float(y2),
            "r": max(12.0, float(radius)),
            "color1": hex_to_rgb(color1),
            "color2": hex_to_rgb(color2),
            "cooldown": max(0.1, float(cooldown_sec)),
            "flash": 0.0,
            "alive": True,
        }
        self.portals.append(pt)
        return pt

    def add_ball(
        self,
        x: float,
        y: float,
        vx: float = 0.0,
        vy: float = 0.0,
        radius: float = 13.0,
        color=(56, 189, 248),
        team: str = "",
        trail_len: int = 14,
        restitution: float | None = None,
        grow_on_bounce: float = 0.0,
        speed_boost_on_bounce: float = 1.0,
        max_radius: float = 92.0,
    ) -> dict:
        b = {
            "x": float(x),
            "y": float(y),
            "vx": float(vx),
            "vy": float(vy),
            "r": max(3.0, float(radius)),
            "color": hex_to_rgb(color),
            "team": str(team or ""),
            "trail": [(float(x), float(y))],
            "trail_len": max(0, int(trail_len)),
            "restitution": self.restitution if restitution is None else float(restitution),
            "grow_on_bounce": max(0.0, min(8.0, float(grow_on_bounce))),
            "speed_boost_on_bounce": max(0.85, min(1.18, float(speed_boost_on_bounce))),
            "max_radius": max(float(radius), min(160.0, float(max_radius))),
            "escaped_rings": set(),
            "portal_cd_until": 0.0,
            "active": True,
        }
        self.balls.append(b)
        return b

    def add_peg(
        self,
        x: float,
        y: float,
        radius: float = 7.0,
        color=(135, 155, 200),
        flash_color=None,
        restitution: float | None = None,
    ) -> dict:
        p = {
            "x": float(x),
            "y": float(y),
            "r": max(2.0, float(radius)),
            "color": hex_to_rgb(color),
            "flash_color": hex_to_rgb(flash_color) if flash_color else (255, 255, 255),
            "flash": 0.0,
            "restitution": self.restitution if restitution is None else float(restitution),
        }
        self.pegs.append(p)
        return p

    def add_segment(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        thickness: float = 4.0,
        color=(80, 130, 210),
        restitution: float | None = None,
        flash_color=None,
    ) -> dict:
        s = {
            "x1": float(x1),
            "y1": float(y1),
            "x2": float(x2),
            "y2": float(y2),
            "thickness": max(1.0, float(thickness)),
            "half_t": max(1.0, float(thickness) * 0.5),
            "color": hex_to_rgb(color),
            "flash_color": hex_to_rgb(flash_color) if flash_color else (220, 245, 255),
            "flash": 0.0,
            "restitution": self.restitution if restitution is None else float(restitution),
        }
        self.segments.append(s)
        return s

    def add_ring(
        self,
        cx: float,
        cy: float,
        radius: float,
        gap_angle_deg: float = 0.0,
        gap_size_deg: float = 48.0,
        angular_vel_deg: float = 55.0,
        color=(56, 189, 248),
        thickness: float = 4.0,
        restitution: float = 0.98,
    ) -> dict:
        r = {
            "cx": float(cx),
            "cy": float(cy),
            "r": max(10.0, float(radius)),
            "gap_angle": float(gap_angle_deg),
            "gap_size": max(0.0, min(350.0, float(gap_size_deg))),
            "omega": float(angular_vel_deg),
            "color": hex_to_rgb(color),
            "thickness": max(2.0, float(thickness)),
            "restitution": float(restitution),
            "flash": 0.0,
            "alive": True,
        }
        self.rings.append(r)
        return r

    def add_spinner(
        self,
        cx: float,
        cy: float,
        length: float = 110.0,
        angle_deg: float = 0.0,
        angular_vel_deg: float = 95.0,
        thickness: float = 6.0,
        color=(56, 189, 248),
        restitution: float = 0.92,
        blades: int = 2,
    ) -> dict:
        """Adds a rotating rigid paddle/sweeper/gate with tangential impulse transfer on ball hits."""
        sp = {
            "cx": float(cx),
            "cy": float(cy),
            "half_len": max(12.0, float(length) * 0.5),
            "angle": float(angle_deg),
            "omega": float(angular_vel_deg),
            "thickness": max(2.0, float(thickness)),
            "half_t": max(1.5, float(thickness) * 0.5),
            "color": hex_to_rgb(color),
            "flash_color": (255, 255, 255),
            "flash": 0.0,
            "restitution": float(restitution),
            "blades": max(1, min(6, int(blades))),
            "alive": True,
        }
        self.spinners.append(sp)
        return sp

    def step(
        self,
        dt: float,
        ball_collisions: bool = True,
        bounds: tuple[float, float, float, float] | None = None,
    ) -> list[dict]:
        """Advances simulation by `dt` seconds with sub-stepping; returns list of collision events."""
        events: list[dict] = []
        sub_dt = float(dt) / float(self.substeps)
        bx0, by0, bx1, by1 = bounds if bounds is not None else (14.0, 14.0, self.width - 14.0, self.height - 14.0)

        # Decay visual impact flashes once per frame
        for p in self.pegs:
            if p["flash"] > 0.0:
                p["flash"] = max(0.0, p["flash"] - dt * 5.5)
        for s in self.segments:
            if s["flash"] > 0.0:
                s["flash"] = max(0.0, s["flash"] - dt * 5.0)
        for rg in self.rings:
            if rg["flash"] > 0.0:
                rg["flash"] = max(0.0, rg["flash"] - dt * 5.0)
        for sp in self.spinners:
            if sp["flash"] > 0.0:
                sp["flash"] = max(0.0, sp["flash"] - dt * 5.5)

        for _ in range(self.substeps):
            # Rotate rings & spinners
            for rg in self.rings:
                if rg["alive"]:
                    rg["gap_angle"] = (rg["gap_angle"] + rg["omega"] * sub_dt) % 360.0
            for sp in self.spinners:
                if sp["alive"]:
                    sp["angle"] = (sp["angle"] + sp["omega"] * sub_dt) % 360.0

            # Integrate balls
            for b in self.balls:
                if not b["active"]:
                    continue
                b["vy"] += self.gravity * sub_dt
                b["vx"] *= self.damping
                b["vy"] *= self.damping
                spd2 = b["vx"] * b["vx"] + b["vy"] * b["vy"]
                if spd2 > self.max_speed * self.max_speed:
                    sc = self.max_speed / math.sqrt(spd2)
                    b["vx"] *= sc
                    b["vy"] *= sc
                b["x"] += b["vx"] * sub_dt
                b["y"] += b["vy"] * sub_dt

            # Ball vs Peg collisions
            for bi, b in enumerate(self.balls):
                if not b["active"]:
                    continue
                bx, by, br = b["x"], b["y"], b["r"]
                for pi, p in enumerate(self.pegs):
                    dx = bx - p["x"]
                    dy = by - p["y"]
                    min_d = br + p["r"]
                    d2 = dx * dx + dy * dy
                    if 1e-6 < d2 < min_d * min_d:
                        d = math.sqrt(d2)
                        nx, ny = dx / d, dy / d
                        overlap = min_d - d
                        bx += nx * overlap
                        by += ny * overlap
                        vn = b["vx"] * nx + b["vy"] * ny
                        if vn < 0.0:
                            e = min(b["restitution"], p["restitution"])
                            b["vx"] -= (1.0 + e) * vn * nx
                            b["vy"] -= (1.0 + e) * vn * ny
                            p["flash"] = 1.0
                            p["flash_color"] = b["color"]
                            if -vn > 35.0:
                                events.append({"kind": "peg", "x": p["x"], "y": p["y"], "speed": -vn, "ball_idx": bi, "other_idx": pi, "color": b["color"]})
                b["x"], b["y"] = bx, by

            # Ball vs Segment (maze walls, ramps, funnels, column dividers)
            for bi, b in enumerate(self.balls):
                if not b["active"]:
                    continue
                bx, by, br = b["x"], b["y"], b["r"]
                for si, s in enumerate(self.segments):
                    sx, sy = s["x2"] - s["x1"], s["y2"] - s["y1"]
                    seg_len2 = sx * sx + sy * sy
                    if seg_len2 < 1e-6:
                        continue
                    t = max(0.0, min(1.0, ((bx - s["x1"]) * sx + (by - s["y1"]) * sy) / seg_len2))
                    cx = s["x1"] + t * sx
                    cy = s["y1"] + t * sy
                    dx, dy = bx - cx, by - cy
                    min_d = br + s["half_t"]
                    d2 = dx * dx + dy * dy
                    if 1e-6 < d2 < min_d * min_d:
                        d = math.sqrt(d2)
                        nx, ny = dx / d, dy / d
                        overlap = min_d - d
                        bx += nx * overlap
                        by += ny * overlap
                        vn = b["vx"] * nx + b["vy"] * ny
                        if vn < 0.0:
                            e = min(b["restitution"], s["restitution"])
                            b["vx"] -= (1.0 + e) * vn * nx
                            b["vy"] -= (1.0 + e) * vn * ny
                            if -vn > 45.0:
                                s["flash"] = 1.0
                                events.append({"kind": "segment", "x": cx, "y": cy, "speed": -vn, "ball_idx": bi, "other_idx": si, "color": b["color"]})
                b["x"], b["y"] = bx, by

            # Ball vs Rotating Spinners / Paddles (with tangential velocity impulse!)
            if self.spinners:
                for bi, b in enumerate(self.balls):
                    if not b["active"]:
                        continue
                    bx, by, br = b["x"], b["y"], b["r"]
                    for spi, sp in enumerate(self.spinners):
                        if not sp["alive"]:
                            continue
                        omega_rad = math.radians(sp["omega"])
                        blades = sp["blades"]
                        step_deg = 180.0 / blades if blades == 2 else (360.0 / blades)
                        n_segs = 1 if blades == 2 else blades
                        for k in range(n_segs):
                            ang = math.radians(sp["angle"] + k * step_deg)
                            ux, uy = math.cos(ang), math.sin(ang)
                            if blades == 2:
                                x1 = sp["cx"] - ux * sp["half_len"]
                                y1 = sp["cy"] - uy * sp["half_len"]
                                x2 = sp["cx"] + ux * sp["half_len"]
                                y2 = sp["cy"] + uy * sp["half_len"]
                            else:
                                x1, y1 = sp["cx"], sp["cy"]
                                x2 = sp["cx"] + ux * sp["half_len"]
                                y2 = sp["cy"] + uy * sp["half_len"]
                            sx, sy = x2 - x1, y2 - y1
                            seg_len2 = sx * sx + sy * sy
                            if seg_len2 < 1e-6:
                                continue
                            t = max(0.0, min(1.0, ((bx - x1) * sx + (by - y1) * sy) / seg_len2))
                            cx, cy = x1 + t * sx, y1 + t * sy
                            dx, dy = bx - cx, by - cy
                            min_d = br + sp["half_t"]
                            d2 = dx * dx + dy * dy
                            if 1e-6 < d2 < min_d * min_d:
                                d = math.sqrt(d2)
                                nx, ny = dx / d, dy / d
                                overlap = min_d - d
                                bx += nx * overlap
                                by += ny * overlap
                                # Contact point velocity on rotating paddle: v_surf = omega x r
                                rx, ry = cx - sp["cx"], cy - sp["cy"]
                                svx, svy = -omega_rad * ry, omega_rad * rx
                                rvx, rvy = b["vx"] - svx, b["vy"] - svy
                                vn = rvx * nx + rvy * ny
                                if vn < 0.0:
                                    e = min(b["restitution"], sp["restitution"])
                                    b["vx"] -= (1.0 + e) * vn * nx
                                    b["vy"] -= (1.0 + e) * vn * ny
                                    sp["flash"] = 1.0
                                    sp["flash_color"] = b["color"]
                                    if -vn > 40.0:
                                        events.append({"kind": "spinner", "x": cx, "y": cy, "speed": -vn, "ball_idx": bi, "other_idx": spi, "color": b["color"]})
                    b["x"], b["y"] = bx, by

            # Ball vs Rotating Slotted Rings
            for bi, b in enumerate(self.balls):
                if not b["active"]:
                    continue
                for ri, rg in enumerate(self.rings):
                    if not rg["alive"] or ri in b["escaped_rings"]:
                        continue
                    dx = b["x"] - rg["cx"]
                    dy = b["y"] - rg["cy"]
                    dist = math.hypot(dx, dy)
                    if dist < 1e-4:
                        continue
                    ang = (math.degrees(math.atan2(dy, dx)) + 360.0) % 360.0
                    gap_diff = abs(((ang - rg["gap_angle"] + 180.0) % 360.0) - 180.0)
                    in_gap = gap_diff <= (rg["gap_size"] * 0.5)
                    inner_lim = rg["r"] - rg["thickness"] * 0.5 - b["r"]
                    outer_lim = rg["r"] + rg["thickness"] * 0.5 + b["r"]
                    if inner_lim <= dist <= outer_lim:
                        if in_gap:
                            if dist > rg["r"] + b["r"] * 0.35:
                                b["escaped_rings"].add(ri)
                                events.append({"kind": "ring_escape", "x": b["x"], "y": b["y"], "speed": math.hypot(b["vx"], b["vy"]), "ball_idx": bi, "other_idx": ri, "color": rg["color"]})
                        else:
                            nx, ny = dx / dist, dy / dist
                            b["x"] = rg["cx"] + nx * inner_lim
                            b["y"] = rg["cy"] + ny * inner_lim
                            vn = b["vx"] * nx + b["vy"] * ny
                            if vn > 0.0:
                                e = rg["restitution"]
                                b["vx"] -= (1.0 + e) * vn * nx
                                b["vy"] -= (1.0 + e) * vn * ny
                                rg["flash"] = 1.0
                                if vn > 30.0:
                                    events.append({"kind": "ring", "x": b["x"], "y": b["y"], "speed": vn, "ball_idx": bi, "other_idx": ri, "color": rg["color"]})

            # Ball vs Breakable HP Neon Blocks (AABB exact bounce + shatter at hp=0)
            if self.blocks:
                for blk in self.blocks:
                    if not blk["alive"]:
                        continue
                    bx_l, by_t = blk["x"], blk["y"]
                    bx_r, by_b = bx_l + blk["w"], by_t + blk["h"]
                    for bi, b in enumerate(self.balls):
                        if not b["active"] or not blk["alive"]:
                            continue
                        cx_cl = max(bx_l, min(b["x"], bx_r))
                        cy_cl = max(by_t, min(b["y"], by_b))
                        dx = b["x"] - cx_cl
                        dy = b["y"] - cy_cl
                        d2 = dx * dx + dy * dy
                        r = b["r"]
                        if d2 < r * r:
                            if d2 < 1e-6:
                                # Ball center inside box: push out along nearest edge
                                dl, dr = b["x"] - bx_l, bx_r - b["x"]
                                dt_e, db_e = b["y"] - by_t, by_b - b["y"]
                                m_e = min(dl, dr, dt_e, db_e)
                                if m_e == dl:
                                    nx, ny, pen = -1.0, 0.0, dl + r
                                elif m_e == dr:
                                    nx, ny, pen = 1.0, 0.0, dr + r
                                elif m_e == dt_e:
                                    nx, ny, pen = 0.0, -1.0, dt_e + r
                                else:
                                    nx, ny, pen = 0.0, 1.0, db_e + r
                            else:
                                d = math.sqrt(d2)
                                nx, ny, pen = dx / d, dy / d, r - d
                            b["x"] += nx * (pen + 0.25)
                            b["y"] += ny * (pen + 0.25)
                            vn = b["vx"] * nx + b["vy"] * ny
                            if vn < 0.0:
                                e = min(b["restitution"], blk["restitution"])
                                b["vx"] -= (1.0 + e) * vn * nx
                                b["vy"] -= (1.0 + e) * vn * ny
                                blk["flash"] = 1.0
                                blk["hp"] -= 1
                                b_cx = bx_l + blk["w"] * 0.5
                                b_cy = by_t + blk["h"] * 0.5
                                if blk["hp"] <= 0:
                                    blk["alive"] = False
                                    events.append({"kind": "block_break", "x": b_cx, "y": b_cy, "speed": -vn, "ball_idx": bi, "other_idx": 0, "color": blk["color"]})
                                else:
                                    events.append({"kind": "block_hit", "x": cx_cl, "y": cy_cl, "speed": -vn, "ball_idx": bi, "other_idx": blk["hp"], "color": blk["color"]})

            # Ball vs Paired Teleport Portals
            if self.portals:
                cur_t = self._sim_time
                for pi, pt in enumerate(self.portals):
                    if not pt["alive"]:
                        continue
                    pr2 = (pt["r"] * 0.92) ** 2
                    for bi, b in enumerate(self.balls):
                        if not b["active"] or cur_t < b.get("portal_cd_until", 0.0):
                            continue
                        d1 = (b["x"] - pt["x1"]) ** 2 + (b["y"] - pt["y1"]) ** 2
                        d2 = (b["x"] - pt["x2"]) ** 2 + (b["y"] - pt["y2"]) ** 2
                        if d1 <= pr2:
                            b["x"], b["y"] = pt["x2"], pt["y2"]
                            b["trail"] = [(pt["x2"], pt["y2"])]
                            b["portal_cd_until"] = cur_t + pt["cooldown"]
                            pt["flash"] = 1.0
                            events.append({"kind": "portal", "x": pt["x2"], "y": pt["y2"], "speed": math.hypot(b["vx"], b["vy"]), "ball_idx": bi, "other_idx": pi, "color": pt["color2"], "from_xy": (pt["x1"], pt["y1"]), "from_color": pt["color1"]})
                        elif d2 <= pr2:
                            b["x"], b["y"] = pt["x1"], pt["y1"]
                            b["trail"] = [(pt["x1"], pt["y1"])]
                            b["portal_cd_until"] = cur_t + pt["cooldown"]
                            pt["flash"] = 1.0
                            events.append({"kind": "portal", "x": pt["x1"], "y": pt["y1"], "speed": math.hypot(b["vx"], b["vy"]), "ball_idx": bi, "other_idx": pi, "color": pt["color1"], "from_xy": (pt["x2"], pt["y2"]), "from_color": pt["color2"]})

            # Ball vs Ball non-overlapping elastic collisions (Spatial-Hash O(N) for 24+ balls, 2 separation passes -> ZERO overlap!)
            if ball_collisions and len(self.balls) > 1:
                n_b = len(self.balls)
                if n_b < 24:
                    for p_iter in range(2):
                        for i in range(n_b):
                            bi = self.balls[i]
                            if not bi["active"]:
                                continue
                            xi, yi, ri = bi["x"], bi["y"], bi["r"]
                            for j in range(i + 1, n_b):
                                bj = self.balls[j]
                                if not bj["active"]:
                                    continue
                                dx = bj["x"] - xi
                                dy = bj["y"] - yi
                                min_d = ri + bj["r"]
                                d2 = dx * dx + dy * dy
                                if d2 < min_d * min_d:
                                    if d2 < 1e-6:
                                        nx, ny, d = 1.0, 0.0, 0.01
                                    else:
                                        d = math.sqrt(d2)
                                        nx, ny = dx / d, dy / d
                                    overlap = (min_d - d) * 0.505
                                    xi -= nx * overlap
                                    yi -= ny * overlap
                                    bj["x"] += nx * overlap
                                    bj["y"] += ny * overlap
                                    if p_iter == 0:
                                        rvx = bj["vx"] - bi["vx"]
                                        rvy = bj["vy"] - bi["vy"]
                                        vn = rvx * nx + rvy * ny
                                        if vn < 0.0:
                                            e = min(bi["restitution"], bj["restitution"]) * 0.85
                                            imp = -(1.0 + e) * vn * 0.5
                                            bi["vx"] -= imp * nx
                                            bi["vy"] -= imp * ny
                                            bj["vx"] += imp * nx
                                            bj["vy"] += imp * ny
                                            if -vn > 80.0:
                                                events.append({"kind": "ball", "x": (xi + bj["x"]) * 0.5, "y": (yi + bj["y"]) * 0.5, "speed": -vn, "ball_idx": i, "other_idx": j, "color": bi["color"]})
                            bi["x"], bi["y"] = xi, yi
                else:
                    max_r = max((b["r"] for b in self.balls if b["active"]), default=14.0)
                    inv_cell = 1.0 / max(18.0, 2.08 * max_r)
                    for p_iter in range(2):
                        grid: dict[tuple[int, int], list[int]] = {}
                        for idx, b in enumerate(self.balls):
                            if not b["active"]:
                                continue
                            ck = (int(b["x"] * inv_cell), int(b["y"] * inv_cell))
                            bucket = grid.get(ck)
                            if bucket is None:
                                grid[ck] = [idx]
                            else:
                                bucket.append(idx)
                        for (gx, gy), cell_ids in grid.items():
                            # Pairwise inside same cell + 4 forward neighbor cells -> checks every pair exactly once!
                            nc_len = len(cell_ids)
                            for a_i in range(nc_len):
                                i = cell_ids[a_i]
                                bi = self.balls[i]
                                xi, yi, ri = bi["x"], bi["y"], bi["r"]
                                for a_j in range(a_i + 1, nc_len):
                                    j = cell_ids[a_j]
                                    bj = self.balls[j]
                                    dx = bj["x"] - xi
                                    dy = bj["y"] - yi
                                    min_d = ri + bj["r"]
                                    d2 = dx * dx + dy * dy
                                    if d2 < min_d * min_d:
                                        if d2 < 1e-6:
                                            nx, ny, d = 1.0, 0.0, 0.01
                                        else:
                                            d = math.sqrt(d2)
                                            nx, ny = dx / d, dy / d
                                        overlap = (min_d - d) * 0.505
                                        xi -= nx * overlap
                                        yi -= ny * overlap
                                        bj["x"] += nx * overlap
                                        bj["y"] += ny * overlap
                                        if p_iter == 0:
                                            rvx = bj["vx"] - bi["vx"]
                                            rvy = bj["vy"] - bi["vy"]
                                            vn = rvx * nx + rvy * ny
                                            if vn < 0.0:
                                                e = min(bi["restitution"], bj["restitution"]) * 0.85
                                                imp = -(1.0 + e) * vn * 0.5
                                                bi["vx"] -= imp * nx
                                                bi["vy"] -= imp * ny
                                                bj["vx"] += imp * nx
                                                bj["vy"] += imp * ny
                                                if -vn > 80.0 and len(events) < 40:
                                                    events.append({"kind": "ball", "x": (xi + bj["x"]) * 0.5, "y": (yi + bj["y"]) * 0.5, "speed": -vn, "ball_idx": i, "other_idx": j, "color": bi["color"]})
                                bi["x"], bi["y"] = xi, yi
                            for ox, oy in ((1, 0), (-1, 1), (0, 1), (1, 1)):
                                nb_ids = grid.get((gx + ox, gy + oy))
                                if not nb_ids:
                                    continue
                                for i in cell_ids:
                                    bi = self.balls[i]
                                    xi, yi, ri = bi["x"], bi["y"], bi["r"]
                                    for j in nb_ids:
                                        bj = self.balls[j]
                                        dx = bj["x"] - xi
                                        dy = bj["y"] - yi
                                        min_d = ri + bj["r"]
                                        d2 = dx * dx + dy * dy
                                        if d2 < min_d * min_d:
                                            if d2 < 1e-6:
                                                nx, ny, d = 1.0, 0.0, 0.01
                                            else:
                                                d = math.sqrt(d2)
                                                nx, ny = dx / d, dy / d
                                            overlap = (min_d - d) * 0.505
                                            xi -= nx * overlap
                                            yi -= ny * overlap
                                            bj["x"] += nx * overlap
                                            bj["y"] += ny * overlap
                                            if p_iter == 0:
                                                rvx = bj["vx"] - bi["vx"]
                                                rvy = bj["vy"] - bi["vy"]
                                                vn = rvx * nx + rvy * ny
                                                if vn < 0.0:
                                                    e = min(bi["restitution"], bj["restitution"]) * 0.85
                                                    imp = -(1.0 + e) * vn * 0.5
                                                    bi["vx"] -= imp * nx
                                                    bi["vy"] -= imp * ny
                                                    bj["vx"] += imp * nx
                                                    bj["vy"] += imp * ny
                                                    if -vn > 80.0 and len(events) < 40:
                                                        events.append({"kind": "ball", "x": (xi + bj["x"]) * 0.5, "y": (yi + bj["y"]) * 0.5, "speed": -vn, "ball_idx": i, "other_idx": j, "color": bi["color"]})
                                    bi["x"], bi["y"] = xi, yi

            # Stage bounds
            for bi, b in enumerate(self.balls):
                if not b["active"]:
                    continue
                r = b["r"]
                if b["x"] - r < bx0:
                    b["x"] = bx0 + r
                    if b["vx"] < 0:
                        b["vx"] = -b["vx"] * b["restitution"]
                elif b["x"] + r > bx1:
                    b["x"] = bx1 - r
                    if b["vx"] > 0:
                        b["vx"] = -b["vx"] * b["restitution"]
                if b["y"] - r < by0:
                    b["y"] = by0 + r
                    if b["vy"] < 0:
                        b["vy"] = -b["vy"] * b["restitution"]
                elif b["y"] + r > by1:
                    b["y"] = by1 - r
                    if b["vy"] > 0:
                        spd = b["vy"]
                        b["vy"] = -b["vy"] * b["restitution"] * 0.72
                        b["vx"] *= 0.94
                        if spd > 70.0:
                            events.append({"kind": "wall", "x": b["x"], "y": by1, "speed": spd, "ball_idx": bi, "other_idx": -1, "color": b["color"]})

            self._sim_time += sub_dt

        # Decay block & portal flash
        for blk in self.blocks:
            if blk["flash"] > 0.0:
                blk["flash"] = max(0.0, blk["flash"] - dt * 5.0)
        for pt in self.portals:
            if pt["flash"] > 0.0:
                pt["flash"] = max(0.0, pt["flash"] - dt * 4.2)

        # Apply per-frame opt-in viral escalation rules (grow_on_bounce / speed_boost_on_bounce) & impact shockwaves
        boosted_balls: set[int] = set()
        for ev in events:
            bi = ev.get("ball_idx", -1)
            kind = ev.get("kind", "")
            spd = float(ev.get("speed", 0.0))
            if kind == "ring_escape":
                self.spawn_shockwave(ev["x"], ev["y"], ev.get("color", (56, 189, 248)), max_radius=135.0, life_sec=0.42)
            elif kind == "block_break":
                self.spawn_shockwave(ev["x"], ev["y"], ev.get("color", (56, 189, 248)), max_radius=120.0, life_sec=0.38)
                self.spawn_callout(ev["x"], ev["y"], "BREAK!", ev.get("color", (255, 255, 255)), life_sec=0.58)
            elif kind == "portal":
                self.spawn_shockwave(ev["x"], ev["y"], ev.get("color", (56, 189, 248)), max_radius=92.0, life_sec=0.32)
                if "from_xy" in ev:
                    fx_p, fy_p = ev["from_xy"]
                    self.spawn_shockwave(fx_p, fy_p, ev.get("from_color", (34, 211, 238)), max_radius=82.0, life_sec=0.28)
            elif kind in ("ring", "spinner", "peg", "segment", "block_hit") and spd > 380.0 and len(self.shockwaves) < 18:
                self.spawn_shockwave(ev["x"], ev["y"], ev.get("color", (56, 189, 248)), max_radius=min(90.0, 32.0 + spd * 0.06), life_sec=0.28)
            if 0 <= bi < len(self.balls) and bi not in boosted_balls and kind in ("ring", "peg", "segment", "spinner", "block_hit", "block_break", "wall"):
                b = self.balls[bi]
                if b["active"]:
                    boosted_balls.add(bi)
                    if b["grow_on_bounce"] > 0.0 and b["r"] < b["max_radius"]:
                        b["r"] = min(b["max_radius"], b["r"] + b["grow_on_bounce"])
                    if b["speed_boost_on_bounce"] > 1.0001:
                        b["vx"] *= b["speed_boost_on_bounce"]
                        b["vy"] *= b["speed_boost_on_bounce"]
                        cur_spd = math.hypot(b["vx"], b["vy"])
                        if cur_spd > self.max_speed:
                            sc = self.max_speed / cur_spd
                            b["vx"] *= sc
                            b["vy"] *= sc

        # Advance active shockwaves & floating callouts
        if self.shockwaves:
            alive_sw = []
            for sw in self.shockwaves:
                sw[4] += dt
                if sw[4] < sw[5]:
                    alive_sw.append(sw)
            self.shockwaves = alive_sw
        if self.callouts:
            alive_co = []
            for co in self.callouts:
                co[4] += dt
                if co[4] < co[5]:
                    alive_co.append(co)
            self.callouts = alive_co

        # Append trail positions once per frame
        for b in self.balls:
            if b["active"] and b["trail_len"] > 0:
                b["trail"].append((b["x"], b["y"]))
                if len(b["trail"]) > b["trail_len"]:
                    b["trail"] = b["trail"][-b["trail_len"] :]

        return events

    def snapshot(self) -> dict:
        """Captures a lightweight render snapshot of all balls, blocks, portals, pegs, segments, spinners, rings, shockwaves & callouts."""
        return {
            "balls": [(b["x"], b["y"], b["r"], b["color"], list(b["trail"])) for b in self.balls if b["active"]],
            "pegs": [(p["x"], p["y"], p["r"], p["color"], p["flash"], p["flash_color"]) for p in self.pegs],
            "segments": [(s["x1"], s["y1"], s["x2"], s["y2"], s["thickness"], s["color"], s["flash"], s["flash_color"]) for s in self.segments],
            "blocks": [(blk["x"], blk["y"], blk["w"], blk["h"], blk["hp"], blk["max_hp"], blk["color"], blk["flash"], blk["label"]) for blk in self.blocks if blk["alive"]],
            "portals": [(pt["x1"], pt["y1"], pt["x2"], pt["y2"], pt["r"], pt["color1"], pt["color2"], pt["flash"], self._sim_time) for pt in self.portals if pt["alive"]],
            "rings": [(rg["cx"], rg["cy"], rg["r"], rg["gap_angle"], rg["gap_size"], rg["color"], rg["thickness"], rg["flash"]) for rg in self.rings if rg["alive"]],
            "spinners": [(sp["cx"], sp["cy"], sp["half_len"], sp["angle"], sp["thickness"], sp["color"], sp["flash"], sp["flash_color"], sp["blades"]) for sp in self.spinners if sp["alive"]],
            "shockwaves": [(sw[0], sw[1], sw[2], sw[3], sw[4] / max(1e-4, sw[5])) for sw in self.shockwaves],
            "callouts": [(co[0], co[1], co[2], co[3], co[4] / max(1e-4, co[5])) for co in self.callouts],
        }

    @staticmethod
    def draw_snapshot(frame: StudioFrame, snap: dict, orb_glow: float = 0.95, trail_alpha: float = 0.62) -> None:
        """Renders a snapshot onto a StudioFrame with glowing walls, HP blocks, portals, spinners, shockwaves, velocity ribbons, orbs & callouts."""
        for x1, y1, x2, y2, th, col, fl, fcol in snap.get("segments", ()):
            c = lerp_color(col, fcol, fl * 0.85) if fl > 0.02 else col
            frame.draw_line((x1, y1), (x2, y2), c, thickness=max(2, int(round(th))), glow_boost=0.45 + fl * 0.8)
        for bx, by, bw, bh, hp, max_hp, col, fl, lbl in snap.get("blocks", ()):
            c = lerp_color(col, (255, 255, 255), fl * 0.78) if fl > 0.02 else col
            fill_c = lerp_color((14, 18, 34), c, 0.35 + 0.35 * (hp / max(1, max_hp)))
            frame.draw_rect(bx, by, bx + bw, by + bh, fill_c, filled=True, glow_boost=0.25 + fl * 0.55)
            frame.draw_rect(bx, by, bx + bw, by + bh, c, filled=False, thickness=2, glow_boost=0.80 + fl * 0.65)
            txt = lbl if lbl else str(hp)
            if bw >= 26 and bh >= 22:
                frame.draw_callout(bx + bw * 0.5, by + bh * 0.5 + 1.0, txt, color_rgb=(255, 255, 255), progress=0.05, size=max(14, min(26, int(min(bw, bh) * 0.48))))
        for px1, py1, px2, py2, pr, c1, c2, fl, stime in snap.get("portals", ()):
            spin = (stime * 165.0) % 360.0
            for px, py, pc in ((px1, py1, c1), (px2, py2, c2)):
                c = lerp_color(pc, (255, 255, 255), fl * 0.65) if fl > 0.02 else pc
                frame.draw_circle(px, py, pr * 0.88, lerp_color((8, 10, 22), c, 0.25), filled=True, alpha=0.85, glow_boost=0.35)
                frame.draw_ring(px, py, pr, c, thickness=3, glow_boost=0.95 + fl * 0.6, start_deg=spin, end_deg=spin + 255.0)
                frame.draw_ring(px, py, pr * 0.64, lerp_color(c, (255, 255, 255), 0.45), thickness=2, glow_boost=0.85, start_deg=-spin * 1.4, end_deg=-spin * 1.4 + 210.0)
        for cx, cy, half_len, ang_deg, th, col, fl, fcol, blades in snap.get("spinners", ()):
            c = lerp_color(col, fcol, fl * 0.85) if fl > 0.02 else col
            step_deg = 180.0 / blades if blades == 2 else (360.0 / blades)
            n_segs = 1 if blades == 2 else blades
            for k in range(n_segs):
                a = math.radians(ang_deg + k * step_deg)
                ux, uy = math.cos(a), math.sin(a)
                if blades == 2:
                    p1 = (cx - ux * half_len, cy - uy * half_len)
                    p2 = (cx + ux * half_len, cy + uy * half_len)
                else:
                    p1 = (cx, cy)
                    p2 = (cx + ux * half_len, cy + uy * half_len)
                frame.draw_line(p1, p2, c, thickness=max(3, int(round(th))), glow_boost=0.75 + fl * 0.75)
            frame.draw_circle(cx, cy, max(4.0, th * 0.95), c, filled=True, glow_boost=0.9)
        for cx, cy, r, ga, gs, col, th, fl in snap.get("rings", ()):
            c = lerp_color(col, (255, 255, 255), fl * 0.65) if fl > 0.02 else col
            start_d = ga + gs * 0.5
            end_d = ga + 360.0 - gs * 0.5
            frame.draw_ring(cx, cy, r, c, thickness=max(2, int(round(th))), glow_boost=0.75 + fl * 0.65, start_deg=start_d, end_deg=end_d)
        for sx, sy, max_r, scol, prog in snap.get("shockwaves", ()):
            frame.draw_shockwave(sx, sy, max_r * (0.2 + 0.8 * prog), scol, progress=prog, thickness=4)
        for x, y, r, col, fl, fcol in snap.get("pegs", ()):
            frame.draw_peg(x, y, r, base_rgb=col, flash=fl, flash_rgb=fcol)
        for x, y, r, col, trail in snap.get("balls", ()):
            if len(trail) >= 2 and trail_alpha > 0.01:
                frame.draw_velocity_ribbon(trail, max_radius=r * 0.92, color_rgb=col, max_alpha=trail_alpha, glow_boost=0.68)
            frame.draw_orb(x, y, radius=r, color_rgb=col, alpha=1.0, glow_boost=orb_glow, hot_core=0.60)
        for cx, cy, txt, ccol, prog in snap.get("callouts", ()):
            frame.draw_callout(cx, cy, txt, color_rgb=ccol, progress=prog, size=24)


class ParticleBurstSystem:
    """
    Lightweight neon spark / debris emitter for high-dopamine impact bursts, ring shatters & finale reveals.
    Pre-simulate alongside `PhysicsWorld2D` in `init_state`, store `sparks.snapshot()`, and draw with
    `ParticleBurstSystem.draw_snapshot(frame, snap)`!
    """

    def __init__(self, max_particles: int = 360, seed: int = 42):
        self.max_particles = max(32, min(800, int(max_particles)))
        self._rng = np.random.default_rng(int(seed))
        self.particles: list[list] = []  # [x, y, vx, vy, r, color_rgb, age, life, gravity]

    def emit(
        self,
        x: float,
        y: float,
        color_rgb=(56, 189, 248),
        count: int = 12,
        speed_range: tuple[float, float] = (110.0, 420.0),
        life_sec: float = 0.42,
        gravity: float = 280.0,
        radius: float = 3.2,
    ) -> None:
        c = hex_to_rgb(color_rgb)
        n = max(1, min(40, int(count)))
        lo, hi = float(speed_range[0]), max(float(speed_range[0]) + 1.0, float(speed_range[1]))
        angles = self._rng.uniform(0.0, 2.0 * math.pi, size=n)
        speeds = self._rng.uniform(lo, hi, size=n)
        lives = self._rng.uniform(0.65, 1.15, size=n) * max(0.08, float(life_sec))
        for ang, spd, lf in zip(angles, speeds, lives):
            self.particles.append([float(x), float(y), math.cos(ang) * float(spd), math.sin(ang) * float(spd), float(radius), c, 0.0, float(lf), float(gravity)])
        if len(self.particles) > self.max_particles:
            self.particles = self.particles[-self.max_particles :]

    def step(self, dt: float) -> None:
        d = float(dt)
        drag = max(0.85, 1.0 - 1.8 * d)
        alive = []
        for p in self.particles:
            p[6] += d
            if p[6] >= p[7]:
                continue
            p[3] += p[8] * d
            p[2] *= drag
            p[3] *= drag
            p[0] += p[2] * d
            p[1] += p[3] * d
            alive.append(p)
        self.particles = alive

    def snapshot(self) -> list[tuple]:
        out = []
        for x, y, vx, vy, r, col, age, life, _g in self.particles:
            alpha = max(0.0, 1.0 - age / max(1e-4, life))
            out.append((x, y, r * (0.45 + 0.55 * alpha), col, alpha))
        return out

    @staticmethod
    def draw_snapshot(frame: StudioFrame, snap: list[tuple]) -> None:
        for x, y, r, col, alpha in snap or ():
            if alpha <= 0.04:
                continue
            frame.draw_orb(x, y, radius=max(1.5, r), color_rgb=col, alpha=alpha, glow_boost=0.85 * alpha, hot_core=0.7)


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
        elif tb == "jelly":
            attack = 1.0 - np.exp(-t * 220.0)
            f_j = max(65.0, f * 0.55)
            glide = f_j * (1.0 + 0.72 * np.exp(-t * 28.0)) * (1.0 + 0.08 * np.sin(2.0 * np.pi * 14.0 * t) * np.exp(-t * 7.0))
            phase = 2.0 * np.pi * np.cumsum(glide) / float(self.sr)
            sig = (np.sin(phase) * np.exp(-t * (6.5 / dur)) + 0.28 * np.sin(phase * 1.5) * np.exp(-t * (12.0 / dur))) * attack * 1.15
        elif tb == "handpan":
            attack = 1.0 - np.exp(-t * 260.0)
            f_h = max(80.0, f * 0.85)
            sig = (
                0.32 * np.sin(2.0 * np.pi * (f_h * 0.5) * t) * np.exp(-t * (2.6 / dur))
                + np.sin(2.0 * np.pi * f_h * t) * np.exp(-t * (3.4 / dur))
                + 0.36 * np.sin(2.0 * np.pi * (f_h * 2.0) * t) * np.exp(-t * (6.2 / dur))
                + 0.14 * np.sin(2.0 * np.pi * (f_h * 3.0) * t) * np.exp(-t * (11.0 / dur))
            ) * attack
        elif tb == "pluck":
            attack = 1.0 - np.exp(-t * 1400.0)
            sig = (
                np.sin(2.0 * np.pi * f * t) * np.exp(-t * (8.5 / dur))
                + 0.42 * np.sin(2.0 * np.pi * (f * 2.0) * t) * np.exp(-t * (16.0 / dur))
                + 0.16 * np.sin(2.0 * np.pi * (f * 3.0) * t) * np.exp(-t * (26.0 / dur))
            ) * attack * 1.05
        elif tb == "bass_drop":
            attack = 1.0 - np.exp(-t * 320.0)
            f_b = max(48.0, min(145.0, f * 0.5))
            glide = f_b * (1.0 + 0.85 * np.exp(-t * 16.0))
            phase = 2.0 * np.pi * np.cumsum(glide) / float(self.sr)
            sig = (np.sin(phase) + 0.25 * np.sin(phase * 2.0) * np.exp(-t * 14.0)) * np.exp(-t * (3.6 / dur)) * attack * 1.25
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

    def add_chord(
        self,
        t_sec: float,
        freqs_hz,
        pan: float = 0.0,
        velocity: float = 0.65,
        timbre: str = "piano",
        decay_sec: float = 0.85,
        strum_sec: float = 0.018,
    ) -> None:
        """Plays a lush multi-voice harmonic chord with gentle stereo spread and optional strum."""
        freqs = [float(f) for f in (freqs_hz or []) if float(f) > 20.0][:6]
        if not freqs:
            return
        per_vel = float(velocity) / math.sqrt(len(freqs))
        spread = max(1, len(freqs) - 1)
        for idx, f in enumerate(freqs):
            voice_pan = max(-0.85, min(0.85, float(pan) + ((idx / spread) - 0.5) * 0.45)) if len(freqs) > 1 else float(pan)
            self.add_note(
                t_sec=float(t_sec) + idx * max(0.0, float(strum_sec)),
                freq_hz=f,
                pan=voice_pan,
                velocity=per_vel,
                timbre=timbre,
                decay_sec=decay_sec,
            )

    def add_riser(
        self,
        t_start: float,
        duration: float = 2.0,
        f_start: float = 180.0,
        f_end: float = 880.0,
        volume: float = 0.22,
        pan: float = 0.0,
    ) -> None:
        """Synthesizes a smooth exponential pitch-rising tension sweep for pre-climax build-ups."""
        s0 = max(0, int(round(float(t_start) * self.sr)))
        n = min(int(round(max(0.1, min(8.0, float(duration))) * self.sr)), self.n_samples - s0)
        if n <= 64:
            return
        u = np.linspace(0.0, 1.0, n, dtype=np.float64)
        f0 = max(40.0, min(2000.0, float(f_start)))
        f1 = max(f0 + 10.0, min(4000.0, float(f_end)))
        inst_freq = f0 * ((f1 / f0) ** u)
        phase = 2.0 * np.pi * np.cumsum(inst_freq) / float(self.sr)
        env = (u ** 1.4) * np.minimum(1.0, (1.0 - u) * 18.0)
        sig = (np.sin(phase) + 0.35 * np.sin(2.0 * phase)) * env * max(0.01, min(0.55, float(volume))) * 0.24
        p = max(-0.92, min(0.92, float(pan)))
        self.left[s0 : s0 + n] += sig.astype(np.float32) * math.sqrt(0.5 * (1.0 - p))
        self.right[s0 : s0 + n] += sig.astype(np.float32) * math.sqrt(0.5 * (1.0 + p))

    MELODY_MOTIFS: dict[str, tuple[int, ...]] = {
        "euphoria": (0, 4, 7, 11, 12, 11, 7, 4, 2, 5, 9, 12, 14, 12, 9, 5),
        "tension_climb": (0, 3, 7, 10, 12, 15, 19, 15, 14, 12, 10, 7, 10, 12, 15, 19),
        "cyber_pulse": (0, 7, 12, 14, 15, 14, 12, 7, 3, 10, 15, 17, 19, 17, 15, 10),
        "royal_chimes": (0, 2, 7, 9, 12, 14, 16, 19, 16, 14, 12, 9, 7, 9, 12, 16),
        "dream_cascade": (0, 4, 7, 14, 12, 7, 4, 9, 5, 9, 12, 16, 14, 12, 9, 7),
        "boss_drop": (0, 0, 7, 3, 5, 7, 10, 12, 15, 12, 10, 7, 3, 5, 7, 12),
        "arcade_rush": (0, 4, 7, 12, 7, 12, 16, 19, 16, 12, 9, 12, 14, 16, 19, 24),
        "midnight_synth": (0, 3, 7, 10, 14, 10, 7, 3, 5, 8, 12, 15, 12, 8, 7, 10),
        "neon_arpeggio": (0, 7, 11, 12, 16, 12, 11, 7, 2, 9, 12, 14, 17, 14, 12, 9),
        "victory_fanfare": (0, 4, 7, 12, 12, 14, 16, 19, 16, 14, 12, 16, 19, 21, 24, 24),
    }

    def play_melody_note(
        self,
        t_sec: float,
        step_idx: int,
        motif: str = "euphoria",
        root_midi: int = 60,
        pan: float = 0.0,
        velocity: float = 0.76,
        timbre: str = "marimba",
        decay_sec: float = 0.48,
        add_bass_every: int = 8,
    ) -> float:
        """Advances through a catchy harmonic motif on every bounce/impact, with optional sub-bass anchor."""
        seq = self.MELODY_MOTIFS.get(str(motif or "euphoria").lower(), self.MELODY_MOTIFS["euphoria"])
        idx = int(step_idx)
        semi = seq[idx % len(seq)]
        # Gentle phrase octave lift every 2 full bars (capped at +12 semitones so it never gets shrill)
        phrase_lift = 12 if ((idx // (len(seq) * 2)) % 2 == 1) else 0
        midi = max(36, min(92, int(root_midi) + semi + phrase_lift))
        freq = 440.0 * (2.0 ** ((midi - 69) / 12.0))
        self.add_note(t_sec=t_sec, freq_hz=freq, pan=pan, velocity=velocity, timbre=timbre, decay_sec=decay_sec)
        if add_bass_every and add_bass_every > 0 and (idx % int(add_bass_every) == 0):
            bass_midi = max(32, int(root_midi) - 12 + (semi % 12))
            bass_freq = 440.0 * (2.0 ** ((bass_midi - 69) / 12.0))
            self.add_note(t_sec=t_sec, freq_hz=bass_freq, pan=0.0, velocity=velocity * 0.55, timbre="sub", decay_sec=0.38)
        return freq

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
